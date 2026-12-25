# TIMESTAMP START 2026-12-24T16:10:28-05:00 | REVISION R000099
import unittest,tempfile,hashlib
from pathlib import Path
from dataclasses import replace
from capability_evidence import *
from provider_registry import AdapterBinding,register
from quota_pacing import Job,Pool
from consumption_mode import ModeEvidence
def h(s):return hashlib.sha256(s.encode()).hexdigest()
class CapabilityTests(unittest.TestCase):
 def setUp(self):
  self.local=AdapterBinding("Hermes","local","a"*64,"local","b"*64,("extract",))
  self.c=AdapterBinding("Claude","claude","c"*64,"included","d"*64,("extract",))
  self.g=AdapterBinding("Grok","grok","e"*64,"included","f"*64,("extract",))
  self.reg=register([self.local,self.c,self.g],verify_registration=lambda _:True)
  self.policy=Policy("extract",h("suite"),h("rubric"),h("deterministic-evaluator"),("a","b","c"),8000,9500,6500,300)
  self.now=500
  self.tmp=tempfile.TemporaryDirectory();self.ledger=CapabilityLedger(Path(self.tmp.name)/"caps.db",self.reg,verify_evidence=lambda x:x.evaluator_id=="grader")
 def tearDown(self):self.ledger.close();self.tmp.cleanup()
 def record(self,entry,case,score=9000,**kw):
  v=Evidence(entry.provider,entry.route_id,entry.config_digest,"extract",self.policy.suite_digest,self.policy.rubric_digest,self.policy.evaluator_digest,"grader","benchmark",case,"run-"+case,h(entry.provider+case),score,True,True,False,1000,100,2,"units",self.now)
  v=replace(v,**kw);self.ledger.append(v,self.now);return v
 def complete(self,entry,score):
  for c in self.policy.required_cases:self.record(entry,c,score)
 def assess(self,entry,policy=None,now=None):
  now=self.now if now is None else now
  return assess(policy or self.policy,self.ledger.observations(now),entry.provider,entry.route_id,entry.config_digest,now)
 def test_unknown_partial_and_excellent(self):
  self.assertEqual(self.assess(self.c).status,"PILOT_ELIGIBLE")
  self.record(self.c,"a",9800)
  self.assertEqual(self.assess(self.c).status,"INCOMPLETE_BENCHMARK")
  for c in ("b","c"):self.record(self.c,c,9800)
  a=self.assess(self.c);self.assertEqual((a.status,a.score_bps,a.paired_cases,a.p90_ms),("EXCELLENT",9800,3,1000))
 def test_stale_and_evaluator_suite_drift(self):
  self.complete(self.c,9800)
  self.assertEqual(self.assess(self.c,now=801).status,"STALE_ADVISORY")
  self.assertEqual(self.assess(self.c,replace(self.policy,evaluator_digest=h("new"))).status,"INCOMPARABLE")
  self.assertEqual(self.assess(self.c,replace(self.policy,suite_digest=h("other-suite"))).status,"INCOMPARABLE")
 def test_no_self_grading_or_unverified_receipt_or_future(self):
  for kw in [{"evaluator_id":"Claude"},{"evaluator_id":"other"},{"observed":501},{"kind":"marketing"}]:
   with self.assertRaises(ValueError):self.record(self.c,"a",**kw)
 def test_no_duplicate_case_weight_replay_or_conflicts(self):
  v=self.record(self.c,"a",9000)
  self.assertFalse(self.ledger.append(v,self.now))
  with self.assertRaises(ValueError):self.ledger.append(replace(v,score_bps=10000),self.now)
  with self.assertRaises(ValueError):self.ledger.append(replace(v,receipt_digest=h("fresh-receipt")),self.now)
  self.record(self.c,"a",10000,run_id="run-a2",receipt_digest=h("second-trial"))
  self.assertEqual(self.assess(self.c).paired_cases,1)
  for c in ("b","c"):self.record(self.c,c,9000)
  self.assertEqual(self.assess(self.c).score_bps,9000)
 def test_live_job_mix_not_used_for_paired_ranking(self):
  self.complete(self.c,9800);self.complete(self.local,9000)
  for i in range(3):self.record(self.c,"j"+str(i),7000,kind="job",passed=False,first_pass=False)
  a=self.assess(self.c);self.assertEqual(a.score_bps,9800);self.assertEqual(a.status,"HOLD_PRODUCTION_REGRESSION")
  self.assertEqual(self.assess(self.local).score_bps,9000)
 def test_critical_error_holds_even_when_old(self):
  self.complete(self.c,9800);self.record(self.c,"bad",0,kind="job",passed=False,first_pass=False,critical_error=True,observed=100)
  self.assertEqual(self.assess(self.c).status,"HOLD_CRITICAL_ERROR")
  self.assertEqual(self.assess(self.c,replace(self.policy,rubric_digest=h("new"))).status,"HOLD_CRITICAL_ERROR")
 def test_tampered_evidence_refused(self):
  self.record(self.c,"a")
  with self.ledger.db:self.ledger.db.execute("UPDATE evidence SET body='{}'")
  with self.assertRaises(ValueError):self.ledger.observations(self.now)
 def current_preference_state(self,job,policy,pref=None,**kw):
  return replace(PreferenceState(job.card,job.revision,job.scope_hash,policy_digest(policy),self.reg.fingerprint,preference_digest(pref) if pref else None,False,job.previous_effect,1,h("anchor"),self.now,h("state-receipt")),**kw)
 def test_actual_measured_route_used_not_caller_flag_and_free_first(self):
  from consumption_mode import ModeEvidence
  l=Candidate("Hermes","a"*64,Route("local","local_free",True,True,True,1))
  r=Candidate("Claude","c"*64,Route("claude","included",True,True,False,2,(("p",1),),True,ModeEvidence("Claude","claude","normal","standard","c"*64,"units",1,1,True)))
  j=Job("card",1,"a"*64,"MEDIUM");pool=Pool("p","w","units","exact",100,100,self.now,0,1000,"c"*64,True,True)
  def plan(policy):return choose_measured(j,policy,[l,r],self.ledger,{"p":pool},{},{},self.now,verify_candidate=lambda _:True,preference_state=self.current_preference_state(j,policy),verify_preference_state=lambda _:True)
  self.assertIsNone(plan(self.policy)[0])
  self.complete(self.c,9800)
  self.assertEqual(plan(self.policy)[0].route_id,"claude")
  self.complete(self.local,9000)
  self.assertEqual(plan(self.policy)[0].route_id,"local")
  self.assertEqual(plan(replace(self.policy,require_excellent=True))[0].route_id,"claude")

 # TIMESTAMP START 2026-12-24T16:21:26-05:00 | REVISION R000102
 def test_exhaustion_never_downgrades_quality(self):
  l=Candidate("Hermes","a"*64,Route("local","local_free",True,True,True,1))
  r=Candidate("Claude","c"*64,Route("claude","included",True,True,True,2,(("p",1),),True,ModeEvidence("Claude","claude","normal","standard","c"*64,"units",1,1,True)))
  g=Candidate("Grok","e"*64,Route("grok","included",True,True,True,1,(("gpool",1),),True,ModeEvidence("Grok","grok","normal","standard","e"*64,"units",1,1,True)))
  self.complete(self.local,7000);self.complete(self.c,9800)
  job=Job("card",1,"a"*64,"URGENT",True)
  pool=Pool("p","w","units","exact",100,0,self.now,0,1000,"c"*64,True,True)
  policy=replace(self.policy,require_excellent=True)
  route,diagnostics,held=choose_measured(job,policy,[l,r,g],self.ledger,{"p":pool},{},{},self.now,verify_candidate=lambda _:True,preference_state=self.current_preference_state(job,policy),verify_preference_state=lambda _:True)
  self.assertIsNone(route)
  self.assertEqual(diagnostics["local"].status,"NOT_QUALIFIED")
  self.assertEqual(diagnostics["grok"].status,"PILOT_ELIGIBLE")
  self.assertEqual(diagnostics["claude"].status,"EXCELLENT")
  self.assertIn("HOLD",held["claude"])
 # TIMESTAMP END 2026-12-24T16:21:26-05:00 | REVISION R000102

 # TIMESTAMP START 2026-12-24T16:36:09-05:00 | REVISION R000104
 def test_owner_preference_order_pinned_fallback_and_quality(self):
  l=Candidate("Hermes","a"*64,Route("local","local_free",True,True,True,1))
  r=Candidate("Claude","c"*64,Route("claude","included",True,True,True,2,(("p",1),),True,ModeEvidence("Claude","claude","normal","standard","c"*64,"units",1,1,True)))
  job=Job("card",1,"a"*64,"MEDIUM");pool=Pool("p","w","units","exact",100,100,self.now,0,1000,"c"*64,True,True)
  self.complete(self.local,9000);self.complete(self.c,9800)
  pref=OwnerPreference(job.card,job.revision,job.scope_hash,policy_digest(self.policy),self.reg.fingerprint,("claude",),False,490,600,h("owner-receipt"))
  def plan(p=None,pool=pool,policy=self.policy,verifier=lambda _:True,j=job,state=None,state_verifier=lambda _:True):return choose_measured(j,policy,[l,r],self.ledger,{"p":pool},{},{},self.now,verify_candidate=lambda _:True,preference=p,verify_preference=verifier,preference_state=state or self.current_preference_state(j,policy,p),verify_preference_state=state_verifier)
  self.assertEqual(plan()[0].route_id,"local")
  self.assertEqual(plan(pref)[0].route_id,"claude")
  exhausted=replace(pool,remaining=0)
  self.assertIsNone(plan(pref,exhausted)[0])
  self.assertEqual(plan(replace(pref,allow_unlisted=True),exhausted)[0].route_id,"local")
  self.assertEqual(plan(replace(pref,routes=("claude","local")),exhausted)[0].route_id,"local")
  excellent=replace(self.policy,require_excellent=True)
  strict=replace(pref,policy_digest=policy_digest(excellent),routes=("local",))
  self.assertIsNone(plan(strict,policy=excellent)[0])
  self.assertEqual(plan(replace(strict,allow_unlisted=True),policy=excellent)[0].route_id,"claude")
  for bad in (replace(pref,expires=499),replace(pref,routes=("missing",)),replace(pref,registry_digest=h("different")),replace(pref,routes=("claude","claude"))):
   with self.assertRaises(ValueError):plan(bad)
  with self.assertRaises(ValueError):plan(pref,verifier=lambda _:False)
  with self.assertRaises(ValueError):plan(pref,j=replace(job,revision=2))
  with self.assertRaises(ValueError):plan(pref,policy=excellent)
  active=self.current_preference_state(job,self.policy,pref)
  with self.assertRaises(ValueError):plan(None,state=active)
  with self.assertRaises(ValueError):plan(pref,state=replace(active,observed=469))
  with self.assertRaises(ValueError):plan(pref,state_verifier=lambda _:False)
  self.assertIsNone(plan(pref,state=replace(active,active_claim=True))[0])
  with self.assertRaises(ValueError):plan(replace(pref,issued=501))
  # At 500s, long window with quota consumed past the current pacing target.
  paced=replace(pool,window_start=0,reset_at=10000,remaining=10)
  ordered=replace(pref,routes=("claude","local"))
  self.assertIsNone(plan(ordered,paced)[0])
  self.assertEqual(plan(replace(ordered,allow_pacing_fallback=True),paced)[0].route_id,"local")
  with self.assertRaises(ValueError):choose_measured(job,self.policy,[l,r],self.ledger,{"p":pool},{},{},self.now,verify_candidate=lambda _:True)
 # TIMESTAMP END 2026-12-24T16:36:09-05:00 | REVISION R000104
 def test_ranking_is_paired_and_refresh_is_deduplicated(self):
  self.complete(self.c,9800);self.complete(self.local,9000)
  a=Candidate("Claude","c"*64,Route("claude","included",True,True,False,2))
  b=Candidate("Hermes","a"*64,Route("local","local_free",True,True,True,1))
  g=Candidate("Grok","e"*64,Route("grok","included",True,True,True,1))
  ranked,unknown=ranking(self.policy,[b,a,g],self.ledger,self.now)
  self.assertEqual([x[0].provider for x in ranked],["Claude","Hermes"])
  self.assertEqual(unknown[0][1].status,"PILOT_ELIGIBLE")
  proposed=refresh_proposals(self.policy,[a,b,g],self.ledger,self.now)
  self.assertEqual(len(proposed),1);self.assertIs(proposed[0]["automatic_dispatch"],False)
  self.assertEqual(refresh_proposals(self.policy,[a,b,g],self.ledger,self.now,[proposed[0]["key"]]),[])
# TIMESTAMP END 2026-12-24T16:10:28-05:00 | REVISION R000099
