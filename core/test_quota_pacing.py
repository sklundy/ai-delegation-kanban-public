# TIMESTAMP START 2026-12-24T15:35:20-05:00 | REVISION R000092
# TIMESTAMP START 2026-12-24T15:26:11-05:00 | REVISION R000090
import unittest,tempfile
from pathlib import Path
from dataclasses import replace
from quota_pacing import *
from consumption_mode import ModeEvidence,ModeApproval,mode_fingerprint
from adapters import scope_digest
from broker import Refusal
class PacingTests(unittest.TestCase):
 def setUp(self):
  self.now=5000
  self.p=Pool("shared","window","credits","exact",1000,600,self.now,0,10000,"a"*64,True,True)
  self.j=Job("card",1,"b"*64,"MEDIUM")
 def test_no_fixed_reserve_uses_last_exact_unit_near_reset(self):
  p=replace(self.p,remaining=3,observed=9700)
  r=decide(p,self.j,3,9700,duration_upper=20)
  self.assertEqual((r.status,r.remaining_after),("ALLOW_NEAR_RESET",0))
 def test_exact_no_reserve_linear_boundary_and_cost_variance(self):
  p=Pool("shared","w","credits","exact",100,60,4000,0,10000,"a"*64,True,True)
  # At next 1000s tick, target exactly 50.
  r=decide(p,self.j,10,4000,poll_seconds=1000)
  self.assertEqual((r.status,r.pacing_target,r.remaining_after),("ALLOW_PACED",50,50))
  self.assertEqual(decide(p,self.j,12,4000,poll_seconds=1000).status,"DEFER_PACING")
 def test_short_window_near_reset_not_all_six_hours(self):
  p=replace(self.p,window_start=0,reset_at=10000,observed=5000,remaining=100)
  self.assertEqual(decide(p,self.j,1,5000).status,"DEFER_PACING")
 def test_tighter_secondary_window_controls_shadow_plan(self):
  a=replace(self.p,pool_id="short",remaining=900)
  # Target = 440; 449 - 10 = 439 is truly below it.
  b=replace(self.p,pool_id="weekly",remaining=449)
  r=Route("A","included",True,True,True,10,(("short",10),("weekly",10)),True,ModeEvidence("p","A","normal","standard","a"*64,"credits",10,10,True))
  self.assertIsNone(choose(self.j,[r],{"short":a,"weekly":b},{},{},self.now)[0])
 def test_genuinely_urgent_bypasses_pacing_not_hard_quota(self):
  p=replace(self.p,remaining=100)
  self.assertEqual(decide(p,self.j,1,self.now).status,"DEFER_PACING")
  u=replace(self.j,priority="URGENT",urgent_owner_verified=True)
  self.assertEqual(decide(p,u,100,self.now).status,"ALLOW_URGENT")
  self.assertEqual(decide(p,u,101,self.now).status,"HOLD_HARD_QUOTA")
  self.assertEqual(decide(p,replace(u,urgent_owner_verified=False),1,self.now).status,"DEFER_PACING")
 def test_high_not_urgent_cannot_bypass_pacing(self):
  self.assertEqual(decide(replace(self.p,remaining=100),replace(self.j,priority="HIGH",deadline=5200),1,self.now).status,"DEFER_PACING")
 def test_no_automatic_refill_at_reset(self):
  self.assertEqual(decide(replace(self.p,observed=10000),self.j,1,10000).status,"HOLD_RESET_OR_WINDOW_UNVERIFIED")
  self.assertEqual(decide(replace(self.p,observed=9990),self.j,1,10000).status,"HOLD_RESET_OR_WINDOW_UNVERIFIED")
 def test_stale_halted_unknown_metered_and_coarse_hold(self):
  for p in [replace(self.p,observed=self.now-31),replace(self.p,verified=False),replace(self.p,halted=True),replace(self.p,included_only=False)]:
   self.assertEqual(decide(p,self.j,1,self.now).status,"HOLD_QUOTA_OR_COST_ROUTE")
  self.assertEqual(decide(replace(self.p,kind="unknown",capacity=None),self.j,1,self.now).status,"HOLD_QUOTA_UNKNOWN")
  p=replace(self.p,kind="percent",unit="basis-points",capacity=10000,remaining=1107)
  self.assertEqual(decide(p,self.j,1,self.now).status,"ADVISORY_PERCENT_ONLY")
 def test_active_jobs_and_uncertainty_are_not_fixed_reserve(self):
  p=replace(self.p,remaining=10,observed=9900)
  self.assertEqual(decide(p,self.j,5,9900,pending_units=5).remaining_after,0)
  self.assertEqual(decide(p,self.j,5,9900,pending_units=5,uncertain_cost_units=1).status,"HOLD_HARD_QUOTA")
 def test_near_reset_duration_fit(self):
  self.assertEqual(decide(replace(self.p,observed=9990),self.j,1,9990,duration_upper=10).status,"HOLD_WINDOW_RUNTIME")
 def test_shared_pool_count_once_and_all_limits_must_pass(self):
  p=replace(self.p,remaining=10,observed=9900)
  p2=replace(p,pool_id="daily",remaining=4)
  r1=Route("A","included",True,True,True,10,(("shared",6),),True,ModeEvidence("p","A","normal","standard","a"*64,"credits",6,6,True))
  r2=Route("B","included",True,True,True,10,(("shared",6),("daily",6)),True,ModeEvidence("p","B","normal","standard","a"*64,"credits",6,6,True))
  picked,_=choose(self.j,[r1,r2],{"shared":p,"daily":p2},{},{},9900)
  self.assertEqual(picked,r1)
  picked,_=choose(self.j,[r1,r2],{"shared":p,"daily":p2},{"shared":6},{},9900)
  self.assertIsNone(picked)
  dup=replace(r1,costs=(("shared",2),("shared",2)))
  self.assertIsNone(choose(self.j,[dup],{"shared":p},{},{},9900)[0])
 def test_free_first_if_quality_and_deadline(self):
  a=Route("local","local_free",True,True,True,10)
  b=Route("included","included",True,True,True,5,(("shared",1),),True,ModeEvidence("p","included","normal","standard","a"*64,"credits",1,1,True))
  self.assertEqual(choose(self.j,[a,b],{"shared":self.p},{},{},self.now)[0],a)
  self.assertEqual(choose(replace(self.j,deadline=self.now+8),[a,b],{"shared":self.p},{},{},self.now)[0],b)
# TIMESTAMP START 2026-12-24T15:41:26-05:00 | REVISION R000095
 def test_impending_reset_wins_among_suitable_included_routes(self):
  near=replace(self.p,pool_id="near",window_start=0,reset_at=10000,observed=9900,remaining=100)
  far=replace(self.p,pool_id="far",window_start=9000,reset_at=20000,observed=9900,remaining=1000)
  a=Route("A","included",True,True,True,10,(("near",20),),True,ModeEvidence("p","A","normal","standard","a"*64,"credits",20,20,True))
  b=Route("B","included",True,True,True,5,(("far",1),),True,ModeEvidence("p","B","normal","standard","a"*64,"credits",1,1,True))
  pools={"near":near,"far":far}
  self.assertEqual(choose(self.j,[a,b],pools,{},{},9900)[0],a)
  self.assertEqual(choose(self.j,[a,b],dict(pools,near=replace(near,remaining=0)),{},{},9900)[0],b)
  self.assertEqual(choose(self.j,[replace(a,quality_verified=False),b],pools,{},{},9900)[0],b)
  self.assertEqual(choose(self.j,[a,b],dict(pools,far=replace(far,remaining=0)),{},{},9900)[0],a)
  self.assertEqual(choose(self.j,[replace(a,duration_upper=101),b],pools,{},{},9900)[0],b)
  self.assertEqual(choose(self.j,[replace(a,duration_upper=90,setup_upper=11),b],pools,{},{},9900)[0],b)
  self.assertEqual(choose(self.j,[replace(a,setup_upper=-1),b],pools,{},{},9900)[0],b)
  near_b=replace(b,costs=(("near",1),));self.assertEqual(choose(self.j,[a,near_b],pools,{},{},9900)[0],near_b)
# TIMESTAMP END 2026-12-24T15:41:26-05:00 | REVISION R000095
 def test_no_busywork_or_uncertain_duplicate(self):
  self.assertFalse(ordered_jobs([],self.now))
  self.assertFalse(ordered_jobs([replace(self.j,useful=False),replace(self.j,previous_effect="uncertain")],self.now))
  self.assertFalse(may_switch("uncertain",["a"],["b"]))
  self.assertFalse(may_switch("none",["a"],["a"]))
  self.assertTrue(may_switch("settled_no_effect",["a"],["b"]))
 def test_urgent_order_only_if_owner_verified(self):
  a=replace(self.j,card="A",priority="URGENT",urgent_owner_verified=False)
  b=replace(self.j,card="B",priority="URGENT",urgent_owner_verified=True)
  self.assertEqual([x.card for x in ordered_jobs([a,b],self.now)],["B","A"])
# TIMESTAMP START 2026-12-24T15:32:44-05:00 | REVISION R000091
class UrgentBatchTests(unittest.TestCase):
 def setUp(self):
  self.now=100;self.a=Job("a",1,"a"*64,"LOW");self.b=Job("b",1,"b"*64,"HIGH");self.c=Job("c",1,"c"*64,"MEDIUM")
 def test_one_and_many_selected_only(self):
  for selected in [(target(self.a),),(target(self.a),target(self.b))]:
   grant=create_urgent_override("owner-receipt",[self.a,self.b,self.c],selected,"selected",self.now)
   out=apply_urgent_override([self.a,self.b,self.c],grant,self.now,verify_owner=lambda x:x==grant,verify_not_revoked=lambda _:True)
   self.assertEqual({target(j) for j in out if j.urgent_owner_verified},set(selected))
 def test_all_current_not_future_or_scope_changed(self):
  grant=create_urgent_override("owner-receipt",[self.a,self.b],None,"all-current",self.now,verified_complete_snapshot=True)
  changed=replace(self.b,revision=2)
  out=apply_urgent_override([self.a,changed,self.c],grant,self.now,verify_owner=lambda x:x==grant,verify_not_revoked=lambda _:True)
  self.assertEqual([j.card for j in out if j.urgent_owner_verified],["a"])
 def test_all_requires_complete_snapshot_and_unknown_target_denied(self):
  with self.assertRaises(Refusal):create_urgent_override("r",[self.a],None,"all-current",self.now)
  with self.assertRaises(Refusal):create_urgent_override("r",[self.a],[target(self.b)],"selected",self.now)
 def test_unverified_revoked_or_expired_does_not_bypass(self):
  grant=create_urgent_override("r",[self.a],[target(self.a)],"selected",self.now,expires=101)
  for n,v,r in [(100,False,True),(100,True,False),(102,True,True)]:
   out=apply_urgent_override([self.a],grant,n,verify_owner=lambda _:v,verify_not_revoked=lambda _:r)
   self.assertFalse(out[0].urgent_owner_verified)
 def test_running_task_priority_never_creates_second_writer(self):
  running=replace(self.a,previous_effect="running")
  grant=create_urgent_override("r",[running],None,"all-current",self.now,verified_complete_snapshot=True)
  out=apply_urgent_override([running],grant,self.now,verify_owner=lambda _:True,verify_not_revoked=lambda _:True)
  self.assertEqual(out[0].priority,"URGENT");self.assertFalse(eligible_job(out[0],self.now))
# TIMESTAMP END 2026-12-24T15:32:44-05:00 | REVISION R000091
class BrokerPacingTests(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.now=5000.;self.mono=1
  self.scope={"target":"P","template":"test","input_ids":[],"tools":[],"destinations":[],"cost_tier":"included"}
  self.grant={"id":"g","worker":"Antigravity","units":4,"expires":7000,"cost_tier":"included"}
  self.board={"snapshot":"A"}
  self.obs={"receipt_id":"native-1","grant_id":"g","worker":"Antigravity","route_id":"included-a","pool_id":"shared","window_id":"w","window_end":10000,"observed":5000.,"remaining_units":100,"unit":"bounded-invocation","billing_mode":"included","metered_enabled":False,"config_digest":"a"*64}
  self.pool=Pool("shared","w","bounded-invocation","exact",1000,100,5000.,0,10000,"a"*64,True,True)
  self.job=Job("C1",1,scope_digest(self.scope),"MEDIUM")
  self.env={"envelope_id":"E1","issuer_id":"OWNER","source":"verified_owner_chat","source_receipt":"MSG1","card":"C1","revision":1,"scope_hash":scope_digest(self.scope),"not_before":4990,"expires":7000,"worker":"Antigravity"}
  self.mode=ModeEvidence("Antigravity","included-a","normal","standard","a"*64,"bounded-invocation",4,4,True);self.mode_approval=None
  self.policy=lambda *a:{"pool":self.pool,"job":self.job,"cost_upper":4,"uncertainty":0,"duration_upper":1,"applicable_pool_ids":["shared"],"mode_evidence":self.mode,"mode_approval":self.mode_approval}
  self.b=PacedRouteAuthorityBroker(Path(self.tmp.name)/"b.sqlite",lambda:self.now,lambda:self.mono,"boot",lambda e:True,lambda g:True,lambda:True,lambda *a:True,lambda s:True,read_route=lambda *a:self.obs,verify_route=lambda r:r==self.obs,read_pacing=lambda *a:self.policy(*a),verify_pacing=lambda *a:True,verify_mode_owner=lambda a:a==self.mode_approval)
  self.b.enroll("Coordinator","C1","P","Antigravity","Coordinator","sender",scope_digest(self.scope),"bounded-invocation",verified_owner=True)
  self.b.record_observation("Coordinator","g","Antigravity")
 def tearDown(self):self.b.db.close();self.tmp.cleanup()
 def admit(self):return self.b.admit("Coordinator","C1",1,"Antigravity",self.scope,self.env,self.grant,self.board,units=4,seconds=200)
 def test_pacing_denial_atomic(self):
  with self.assertRaises(Refusal):self.admit()
  self.assertEqual(self.b.db.execute("SELECT count(*) FROM claims").fetchone()[0],0)
  self.assertEqual(self.b.db.execute("SELECT count(*) FROM route_grants").fetchone()[0],0)
 def test_authenticated_urgent_admits_then_priority_change_blocks_egress(self):
  self.job=replace(self.job,priority="URGENT",urgent_owner_verified=True);d,e=self.admit()
  self.b.begin_dispatch("Coordinator",d,e,scope=self.scope,board=self.board)
  self.job=replace(self.job,urgent_owner_verified=False)
  self.assertFalse(self.b.dispatch_permitted("Coordinator",d,e,scope=self.scope,board=self.board))
 def test_urgent_does_not_approve_fast_mode(self):
  self.job=replace(self.job,priority="URGENT",urgent_owner_verified=True)
  self.mode=replace(self.mode,mode_id="Fast",classification="increased")
  with self.assertRaises(Refusal):self.admit()
  self.mode_approval=ModeApproval("owner",mode_fingerprint(self.mode),(target(self.job),),4900,5100)
  d,e=self.admit();self.b.begin_dispatch("Coordinator",d,e,scope=self.scope,board=self.board)
  self.assertTrue(self.b.dispatch_permitted("Coordinator",d,e,scope=self.scope,board=self.board))
  self.mode_approval=None
  self.assertFalse(self.b.dispatch_permitted("Coordinator",d,e,scope=self.scope,board=self.board))
 def test_increased_mode_debit_exact_bound(self):
  self.job=replace(self.job,priority="URGENT",urgent_owner_verified=True)
  self.mode=replace(self.mode,mode_id="Fast",classification="increased",cost_upper=3)
  self.mode_approval=ModeApproval("owner",mode_fingerprint(self.mode),(target(self.job),),4900,5100)
  old=self.policy;self.policy=lambda *a:dict(old(*a),cost_upper=3)
  with self.assertRaises(Refusal):self.admit()  # actual broker debit is 4, not approved 3
 def test_runtime_fit_after_ticket_before_final_egress(self):
  self.job=replace(self.job,priority="URGENT",urgent_owner_verified=True)
  d,e=self.admit();self.b.begin_dispatch("Coordinator",d,e,scope=self.scope,board=self.board)
  ticket=self.b.consume_egress("Coordinator",d,e,scope=self.scope,board=self.board)
  old=self.policy;self.policy=lambda *a:dict(old(*a),duration_upper=5000)
  with self.assertRaises(Refusal):self.b.authorize_transport("Coordinator",d,e,ticket,scope=self.scope,board=self.board)
 def test_multi_window_not_autodispatched_by_single_pool_adapter(self):
  self.job=replace(self.job,priority="URGENT",urgent_owner_verified=True)
  old=self.policy;self.policy=lambda *a:dict(old(*a),applicable_pool_ids=["shared","daily"])
  with self.assertRaises(Refusal):self.admit()
# TIMESTAMP END 2026-12-24T15:26:11-05:00 | REVISION R000090
# TIMESTAMP END 2026-12-24T15:35:20-05:00 | REVISION R000092
