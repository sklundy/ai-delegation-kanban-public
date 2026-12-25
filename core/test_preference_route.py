# TIMESTAMP START 2026-12-24T16:48:38-05:00 | REVISION R000106
import tempfile,unittest,hashlib
from pathlib import Path
from dataclasses import replace
from anchor import SyntheticAppendOnly
from broker import Refusal,digest
from adapters import scope_digest
from capability_evidence import Policy,OwnerPreference,policy_digest,preference_digest
from owner_preferences import PreferenceUpdate
from provider_registry import register,AdapterBinding
from preference_route import PreferenceRouteBroker,Selection,SelectionRecheck
from quota_pacing import Pool,Job
from consumption_mode import ModeEvidence

def h(x):return hashlib.sha256(x.encode()).hexdigest()
class PreferenceRouteTests(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.path=Path(self.tmp.name)/'db';self.now=100;self.ext=SyntheticAppendOnly();self.sel=None;self.check_ok=True;self.stale_check=False;self.bad_check=False;self.critical=False
  self.reg=register([AdapterBinding('Claude','r1',h('config'),'included',h('native'),('extract',))],verify_registration=lambda _:True)
  self.policy=Policy('extract',h('suite'),h('rubric'),h('evaluator'),('a','b','c'),8000,9500,8000,300)
  self.scope={'target':'P','template':'test','input_ids':[],'tools':[],'destinations':[],'cost_tier':'included'};self.sh=scope_digest(self.scope);self.board={}
  self.obs={'receipt_id':'native-1','grant_id':'grant','worker':'Claude','route_id':'r1','pool_id':'pool','window_id':'w','window_end':180,'observed':100,'remaining_units':100,'unit':'unit','billing_mode':'included','metered_enabled':False,'config_digest':h('config')}
  self.grant={'id':'grant','worker':'Claude','units':1,'expires':170,'cost_tier':'included'}
  self.env={'envelope_id':'E','issuer_id':'OWNER','source':'verified_owner_chat','source_receipt':'MSG','card':'C','revision':1,'scope_hash':self.sh,'not_before':90,'expires':160,'worker':'Claude','provider_registry_digest':self.reg.fingerprint}
  self.b=PreferenceRouteBroker(self.path,lambda:self.now,lambda:1,'boot',lambda _:True,lambda _:True,lambda:self.b.preferences.anchor.verify(self.ext.latest('g')),lambda *a:True,lambda _:True,read_route=lambda *a:self.obs,verify_route=lambda _:True,registry=self.reg,read_pacing=self.pacing,verify_pacing=lambda *a:True,preference_generation='g',preference_options=dict(read_external=lambda:self.ext.latest('g'),verify_external=lambda e:e==self.ext.latest('g'),verify_update=lambda *a:True,verify_policy=lambda p,t:p==self.policy),read_selection=lambda *a:self.sel,verify_selection=lambda s:s==self.sel,read_recheck=self.recheck,verify_recheck=lambda c:True)
  self.b.enroll('Coordinator','C','P','Claude','Coordinator','sender',self.sh,'unit',verified_owner=True)
  self.b.record_observation('Coordinator','grant','Claude');self.checkpoint(True);self.clear(0);self.checkpoint();self.sel=self.selection()
 def tearDown(self):self.b.db.close();self.tmp.cleanup()
 def pacing(self,*a):
  p=Pool('pool','w','unit','exact',100,100,100,0,180,h('config'),True,True)
  j=Job('C',1,self.sh,'MEDIUM');m=ModeEvidence('Claude','r1','normal','standard',h('config'),'unit',1,1,True)
  return dict(pool=p,job=j,cost_upper=1,uncertainty=0,duration_upper=1,applicable_pool_ids=['pool'],mode_evidence=m,mode_approval=None)
 def checkpoint(self,bootstrap=False):
  a=self.b.preferences.anchor;r=a.stage(self.ext.latest('g'),bootstrap_verified=bootstrap);self.ext.put(r);a.acknowledge(r,verify_effects=lambda _:True);return r
 def clear(self,g,prior=None,pref=None):
  u=PreferenceUpdate('C',1,self.sh,policy_digest(self.policy),self.reg.fingerprint,g,prior,preference_digest(pref) if pref else None,90,160,h('receipt'+str(g)))
  self.b.preferences.record(u,self.policy,pref)
 def selection(self):
  pref,s=self.b.preferences.resolve('C',1,self.sh,self.policy)
  return Selection('C',1,self.sh,s.policy_digest,s.registry_digest,s.generation,s.preference_digest,s.anchor_digest,'Claude','r1',h('config'),'grant','unit',1,'included',self.now,h('measured'))
 def recheck(self,d,sel_digest):
  s=self.sel
  return SelectionRecheck(d,sel_digest,self.ext.latest('g')['digest'],s.preference_generation,s.preference_digest,s.provider,s.route_id,h('bad') if self.bad_check else s.config_digest,s.policy_digest,s.registry_digest,self.check_ok,self.critical,h('capability-current'),self.now-31 if self.stale_check else self.now,h('check'))
 def admit(self,**kw):return self.b.admit('Coordinator','C',1,'Claude',self.scope,self.env,self.grant,self.board,seconds=30,**kw)
 def counts(self):return tuple(self.b.db.execute('SELECT count(*) FROM '+t).fetchone()[0] for t in ('claims','grants','outbox','intents','owner_preference_dispatch','route_egress'))
 def test_fresh_stamp_and_full_one_shot_transport(self):
  d,e=self.admit();row=self.b._row('SELECT * FROM owner_preference_dispatch WHERE dispatch=?',(d,));self.assertEqual(row['generation'],1);self.assertEqual(row['selection_digest'],digest(self.sel.__dict__))
  self.checkpoint();self.b.begin_dispatch('Coordinator',d,e,scope=self.scope,board=self.board);self.checkpoint();ticket=self.b.consume_egress('Coordinator',d,e,scope=self.scope,board=self.board);self.checkpoint()
  self.assertTrue(self.b.authorize_transport('Coordinator',d,e,ticket,scope=self.scope,board=self.board))
  with self.assertRaises(Refusal):self.b.authorize_transport('Coordinator',d,e,ticket,scope=self.scope,board=self.board)
 def test_selection_drift_no_claim_or_debit(self):
  p=OwnerPreference('C',1,self.sh,policy_digest(self.policy),self.reg.fingerprint,('r1',),False,90,160,h('pref'))
  self.clear(1,pref=p);self.checkpoint();before=self.counts()
  with self.assertRaises(Refusal):self.admit()
  self.assertEqual(self.counts(),before);self.sel=self.selection();self.admit()
 def test_recommendation_uses_actual_measured_cases(self):
  from preference_route import recommend
  from capability_evidence import CapabilityLedger,Candidate,Evidence
  from quota_pacing import Route
  p=self.pacing();j=p['job'];m=p['mode_evidence'];c=Candidate('Claude',h('config'),Route('r1','included',True,True,True,1,(("pool",1),),True,m))
  ledger=CapabilityLedger(Path(self.tmp.name)/'caps.db',self.reg,verify_evidence=lambda e:e.evaluator_id=='evaluator')
  try:
   def plan():return recommend(self.b.preferences,j,self.policy,[c],ledger,{'pool':p['pool']},{},{},self.now,grant=self.grant,units=1,unit='unit',verify_candidate=lambda _:True)
   self.assertIsNone(plan())
   for case in self.policy.required_cases:
    ledger.append(Evidence('Claude','r1',h('config'),'extract',self.policy.suite_digest,self.policy.rubric_digest,self.policy.evaluator_digest,'evaluator','benchmark',case,'run-'+case,h('receipt-'+case),9800,True,True,False,500,100,1,'unit',self.now),self.now)
   self.sel=plan();self.assertIsInstance(self.sel,Selection);self.assertEqual(self.sel.route_id,'r1');self.admit()
  finally:ledger.close()
 def test_tampered_preference_after_ticket_holds(self):
  d,e=self.admit();self.checkpoint();self.b.begin_dispatch('Coordinator',d,e,scope=self.scope,board=self.board);self.checkpoint();ticket=self.b.consume_egress('Coordinator',d,e,scope=self.scope,board=self.board);self.checkpoint()
  self.b.db.execute("UPDATE owner_preference_state SET generation=2 WHERE card='C'")
  # Even if a fixture anchor advances to the drifted rows, immutable stamp wins.
  self.checkpoint()
  with self.assertRaises(Refusal):self.b.authorize_transport('Coordinator',d,e,ticket,scope=self.scope,board=self.board)
 def test_old_broker_cannot_bypass_installed_gate(self):
  from route_budget import RouteAuthorityBroker
  b=RouteAuthorityBroker(self.path,lambda:self.now,lambda:1,'boot',lambda _:True,lambda _:True,lambda:True,lambda *a:True,lambda _:True,read_route=lambda *a:self.obs,verify_route=lambda _:True,registry=self.reg)
  try:
   with self.assertRaises(Refusal):b.admit('Coordinator','C',1,'Claude',self.scope,self.env,self.grant,self.board,seconds=30)
  finally:b.db.close()
 def test_short_preference_and_fk_denied_before_claim(self):
  p=OwnerPreference('C',1,self.sh,policy_digest(self.policy),self.reg.fingerprint,('r1',),False,90,115,h('short'))
  self.clear(1,pref=p);self.checkpoint();self.sel=self.selection();before=self.counts()
  with self.assertRaises(Refusal):self.admit()
  self.assertEqual(self.counts(),before)
 def test_disabled_foreign_keys_refused(self):
  self.b.db.execute('PRAGMA foreign_keys=OFF');before=self.counts()
  with self.assertRaises(Refusal):self.admit()
  self.assertEqual(self.counts(),before)
 def test_refresh_pre_ticket_and_critical_error_gate(self):
  d,e=self.admit();self.checkpoint();self.b.begin_dispatch('Coordinator',d,e,scope=self.scope,board=self.board);self.checkpoint()
  self.stale_check=True
  with self.assertRaises(Refusal):self.b.consume_egress('Coordinator',d,e,scope=self.scope,board=self.board)
  self.assertEqual(self.counts()[-1],0);self.stale_check=False;self.critical=True
  with self.assertRaises(Refusal):self.b.consume_egress('Coordinator',d,e,scope=self.scope,board=self.board)
  self.assertEqual(self.counts()[-1],0);self.critical=False
  self.b.consume_egress('Coordinator',d,e,scope=self.scope,board=self.board)
  self.assertEqual(self.counts()[-1],1)
 def test_real_critical_evidence_revalidation(self):
  from preference_route import revalidate_selection
  from capability_evidence import CapabilityLedger,Evidence
  ledger=CapabilityLedger(Path(self.tmp.name)/'crit.db',self.reg,verify_evidence=lambda _:True)
  try:
   def e(case,kind='benchmark',critical=False):return Evidence('Claude','r1',h('config'),'extract',self.policy.suite_digest,self.policy.rubric_digest,self.policy.evaluator_digest,'grader',kind,case,'run-'+case,h('ev-'+case),0 if critical else 9800,not critical,not critical,critical,100,10,1,'unit',self.now)
   for case in self.policy.required_cases:ledger.append(e(case),self.now)
   first=revalidate_selection(self.sel,'dispatch',self.ext.latest('g')['digest'],self.policy,ledger,self.now,receipt_digest=h('check1'));self.assertTrue(first.quality_eligible);self.assertFalse(first.unresolved_critical_error)
   ledger.append(e('critical','job',True),self.now)
   second=revalidate_selection(self.sel,'dispatch',self.ext.latest('g')['digest'],self.policy,ledger,self.now,receipt_digest=h('check2'));self.assertFalse(second.quality_eligible);self.assertTrue(second.unresolved_critical_error);self.assertNotEqual(first.capability_digest,second.capability_digest)
  finally:ledger.close()
 def test_atomic_stamp_rollback(self):
  before=self.counts()
  for phase in ('debit','claim','intent','outbox'):
   def fail(p):
    if p==phase:raise RuntimeError('fixture fault')
   with self.assertRaises(RuntimeError):self.admit(fault=fail)
   self.assertEqual(self.counts(),before)
 def test_final_egress_quality_or_binding_fails_before_ticket(self):
  d,e=self.admit();self.checkpoint();self.b.begin_dispatch('Coordinator',d,e,scope=self.scope,board=self.board);self.checkpoint()
  for attr in ('stale_check','bad_check'):
   setattr(self,attr,True)
   with self.assertRaises(Refusal):self.b.consume_egress('Coordinator',d,e,scope=self.scope,board=self.board)
   self.assertEqual(self.counts()[-1],0);setattr(self,attr,False)
  self.check_ok=False
  with self.assertRaises(Refusal):self.b.consume_egress('Coordinator',d,e,scope=self.scope,board=self.board)
  self.assertEqual(self.counts()[-1],0)
 def test_final_transport_recheck_cannot_be_replayed(self):
  d,e=self.admit();self.checkpoint();self.b.begin_dispatch('Coordinator',d,e,scope=self.scope,board=self.board);self.checkpoint();ticket=self.b.consume_egress('Coordinator',d,e,scope=self.scope,board=self.board);self.checkpoint();self.check_ok=False
  with self.assertRaises(Refusal):self.b.authorize_transport('Coordinator',d,e,ticket,scope=self.scope,board=self.board)
  self.check_ok=True
  with self.assertRaises(Refusal):self.b.authorize_transport('Coordinator',d,e,ticket,scope=self.scope,board=self.board)
# TIMESTAMP END 2026-12-24T16:48:38-05:00 | REVISION R000106
