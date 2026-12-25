# TIMESTAMP START 2026-12-24T16:44:28-05:00 | REVISION R000105
import tempfile,unittest,hashlib
from pathlib import Path
from dataclasses import replace
from anchor import Anchor,SyntheticAppendOnly,PREFERENCE_FULL_TABLES
from owner_preferences import PreferenceLedger,PreferenceUpdate
from capability_evidence import Policy,OwnerPreference,policy_digest,preference_digest
from provider_registry import register,AdapterBinding
from route_budget import RouteAuthorityBroker
from broker import Refusal
from recovery_inspector import inspect

def h(x):return hashlib.sha256(x.encode()).hexdigest()
class OwnerPreferencesTests(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.path=Path(self.tmp.name)/'db.sqlite';self.now=100;self.external=SyntheticAppendOnly();self.allowed=True
  self.reg=register([AdapterBinding('Claude','r1',h('config'),'included',h('native'),('extract',))],verify_registration=lambda _:True)
  self.policy=Policy('extract',h('suite'),h('rubric'),h('evaluator'),('a','b','c'),8000,9500,8000,300)
  self.b=self.broker(self.path);self.store=PreferenceLedger(self.b,'g',read_external=lambda:self.external.latest('g'),verify_external=lambda e:e==self.external.latest('g'),verify_update=lambda u,p:self.allowed,verify_policy=lambda p,t:p==self.policy)
  self.b.enroll('Coordinator','C','target','Claude','Coordinator','sender',h('scope'),'unit',verified_owner=True);self.checkpoint(True)
 def tearDown(self):self.b.db.close();self.tmp.cleanup()
 def broker(self,path):return RouteAuthorityBroker(path,lambda:self.now,lambda:1,'boot',lambda _:True,lambda _:True,lambda:True,lambda *a:True,lambda _:True,read_route=lambda *a:None,verify_route=lambda _:True,registry=self.reg)
 def checkpoint(self,bootstrap=False):
  a=self.store.anchor;record=a.stage(self.external.latest('g'),bootstrap_verified=bootstrap);self.external.put(record);a.acknowledge(record,verify_effects=lambda _:True);return record
 def pref(self):return OwnerPreference('C',1,h('scope'),policy_digest(self.policy),self.reg.fingerprint,('r1',),False,90,160,h('owner-pref'))
 def update(self,prior_gen,prior=None,pref=None,receipt='clear'):
  return PreferenceUpdate('C',1,h('scope'),policy_digest(self.policy),self.reg.fingerprint,prior_gen,prior,preference_digest(pref) if pref else None,90,170,h(receipt))
 def resolve(self):return self.store.resolve('C',1,h('scope'),self.policy)
 def test_missing_clear_and_anchor_before_reuse(self):
  with self.assertRaises(Refusal):self.resolve()
  u=self.update(0);self.assertEqual(self.store.record(u,self.policy),1)
  with self.assertRaises(Refusal):self.resolve()
  e=self.checkpoint();self.assertEqual(set(e['parts']),set(PREFERENCE_FULL_TABLES))
  pref,state=self.resolve();self.assertIsNone(pref);self.assertIsNone(state.preference_digest);self.assertTrue(self.store.verify_current(state,self.policy))
  self.assertEqual(self.store.record(u,self.policy),1)
 def test_set_replace_clear_stale_and_replay(self):
  p=self.pref();u=self.update(0,pref=p,receipt='set');self.assertEqual(self.store.record(u,self.policy,p),1);self.checkpoint();found,state=self.resolve();self.assertEqual(found,p);self.assertTrue(self.store.verify_preference(p,self.policy))
  self.allowed=False
  with self.assertRaises(Refusal):self.store.record(self.update(1,preference_digest(p),receipt='clear'),self.policy)
  self.allowed=True;clear=self.update(1,preference_digest(p),receipt='clear');self.assertEqual(self.store.record(clear,self.policy),2);self.checkpoint();self.assertFalse(self.store.verify_current(state,self.policy))
  self.assertIsNone(self.resolve()[0]);self.assertFalse(self.store.verify_preference(p,self.policy))
  with self.assertRaises(Refusal):self.store.record(u,self.policy,p)
  with self.assertRaises(Refusal):self.store.record(replace(clear,receipt_digest=h('stale')),self.policy)
 def test_active_alias_cannot_preempt_or_hide(self):
  self.store.record(self.update(0),self.policy);self.checkpoint()
  self.b.enroll('Coordinator','alias','target','Claude','Coordinator','sender',h('alias'),'unit',verified_owner=True)
  # Test fixture synthesizes actual ledger claim, no provider egress.
  with self.b.tx():self.b._reserve_locked('alias',1,'Claude',20)
  self.checkpoint();_,state=self.resolve();self.assertTrue(state.active_claim);self.assertEqual(state.previous_effect,'running')
  with self.assertRaises(Refusal):self.store.record(self.update(1,receipt='new'),self.policy)
 def test_tamper_gates_recovery(self):
  self.store.record(self.update(0),self.policy);external=self.checkpoint()
  self.b.db.execute("UPDATE owner_preference_state SET generation=99 WHERE card='C'")
  with self.assertRaises(Refusal):self.resolve()
  r=inspect(self.path.resolve(),external,generation='g',now=self.now,worker_ready=True,anchor_reachable=True,exclusive_owner=True,board_consistent=True,terminal_verified=False)
  self.assertEqual(r['state'],'ANCHOR_UNRECONCILED')
 def test_first_clear_replay_cannot_erase_later_set_or_clear(self):
  first=self.update(0,receipt='first-clear');self.store.record(first,self.policy);self.checkpoint()
  pref=self.pref();second=self.update(1,pref=pref,receipt='later-set');self.store.record(second,self.policy,pref);self.checkpoint()
  with self.assertRaises(Refusal):self.store.record(first,self.policy)
  self.assertEqual(self.resolve()[0],pref)
  third=self.update(2,preference_digest(pref),receipt='third-clear');self.store.record(third,self.policy);self.checkpoint()
  with self.assertRaises(Refusal):self.store.record(first,self.policy)
  self.assertEqual(self.resolve()[1].generation,3)
 def test_future_owner_time_does_not_advance_clock(self):
  first=self.update(0,receipt='first');self.store.record(first,self.policy);self.checkpoint()
  high=self.b._row('SELECT high FROM clock_guard WHERE singleton=1',())[0]
  with self.assertRaises(Refusal):self.store.record(replace(self.update(1,receipt='future'),issued=101),self.policy)
  self.assertEqual(self.b._row('SELECT high FROM clock_guard WHERE singleton=1',())[0],high)
 def test_prior_anchor_requires_new_generation(self):
  p=Path(self.tmp.name)/'older.sqlite';b=self.broker(p)
  try:
   Anchor(b,'old')
   with self.assertRaises(Refusal):PreferenceLedger(b,'old',read_external=lambda:None,verify_external=lambda _:True,verify_update=lambda *a:True,verify_policy=lambda *a:True)
  finally:b.db.close()
# TIMESTAMP END 2026-12-24T16:44:28-05:00 | REVISION R000105
