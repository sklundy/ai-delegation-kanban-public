# TIMESTAMP START 2026-12-24T15:46:31-05:00 | REVISION R000096
# TIMESTAMP START 2026-12-24T15:40:55-05:00 | REVISION R000094
import unittest
from dataclasses import replace
from reciprocal_handoff import *
from quota_pacing import Pool
from consumption_mode import ModeEvidence
class ReciprocalTests(unittest.TestCase):
 def setUp(self):
  self.j=Job("card",1,"a"*64,"HIGH",previous_effect="settled_no_effect")
  self.s=HandoffState(self.j,"ChatGPT","job-1","b"*64,("ChatGPT",),("gpt",),True,True,"dispatch-1","stage-1",0)
  self.r=HandoffRequest("req","card",1,"a"*64,"ChatGPT","job-1","b"*64,9800,10000,"dispatch-1","stage-1","EXHAUSTED","summary")
  self.p=Pool("gemini","w","units","exact",100,10,9900,0,10000,"c"*64,True,True)
  self.g=Candidate("Gemini",Route("gemini","included",True,True,True,1,(("gemini",3),),True,ModeEvidence("Gemini","gemini","normal","standard","c"*64,"units",3,3,True)),("summary",))
  self.h=Candidate("Hermes",Route("hermes","local_free",True,True,True,2),("summary",))
 def run_plan(self,s=None,r=None,candidates=None,verify_request=lambda _:True,verify_state=lambda _:True,verify_candidate=lambda *a:True):
  return recommend(r or self.r,s or self.s,candidates if candidates is not None else [self.g],{"gemini":self.p,"gpt":replace(self.p,pool_id="gpt")},{},{},9900,verify_request=verify_request,verify_state=verify_state,verify_candidate=verify_candidate)
 def test_chatgpt_can_propose_gemini_and_free_first(self):
  self.assertEqual(self.run_plan().candidate,self.g)
  self.assertEqual(self.run_plan(candidates=[self.g,self.h]).candidate,self.h)
 def test_gemini_can_propose_chatgpt(self):
  state=replace(self.s,worker="Gemini",visited_workers=("Gemini",),prior_pool_ids=("gemini",))
  req=replace(self.r,from_worker="Gemini")
  gpt=Candidate("ChatGPT",replace(self.g.route,route_id="gpt",costs=(("gpt",3),),mode_evidence=replace(self.g.route.mode_evidence,provider="ChatGPT",route_id="gpt")),("summary",))
  self.assertEqual(self.run_plan(s=state,r=req,candidates=[gpt]).candidate,gpt)
 def test_untrusted_or_stale_request_and_scope(self):
  self.assertEqual(self.run_plan(verify_request=lambda _:False).status,"HOLD_AUTHENTICATION")
  self.assertEqual(self.run_plan(verify_state=lambda _:False).status,"HOLD_AUTHENTICATION")
  for r in [replace(self.r,scope_hash="c"*64),replace(self.r,native_job="wrong"),replace(self.r,expires=9900)]:
   self.assertEqual(self.run_plan(r=r).status,"HOLD_STALE_OR_REPLAY")
  self.assertEqual(self.run_plan(s=replace(self.s,consumed_requests=("req",))).status,"HOLD_STALE_OR_REPLAY")
 def test_lease_and_debit_must_be_reconciled(self):
  for s in [replace(self.s,writer_released=False),replace(self.s,previous_debit_reconciled=False),replace(self.s,job=replace(self.j,previous_effect="uncertain"))]:
   self.assertEqual(self.run_plan(s=s).status,"HOLD_RECONCILE")
 def test_cycles_scope_and_shared_alias_denied(self):
  for s in [replace(self.s,visited_workers=("Gemini","ChatGPT"),total_revision_handoffs=1),replace(self.s,prior_pool_ids=("gemini",))]:
   self.assertEqual(self.run_plan(s=s).status,"HOLD_NO_SUITABLE_ROUTE")
  self.assertEqual(self.run_plan(verify_candidate=lambda *a:False).status,"HOLD_NO_SUITABLE_ROUTE")
  self.assertEqual(self.run_plan(s=replace(self.s,visited_workers=("A","B","C","ChatGPT"),total_revision_handoffs=3)).status,"HOLD_CYCLE_OR_HOP_LIMIT")
 def test_current_worker_kept_when_best(self):
  current=Candidate("ChatGPT",self.h.route,("summary",))
  self.assertEqual(self.run_plan(candidates=[self.g,current]).status,"KEEP_CURRENT")
 def test_cross_stage_revision_cap(self):
  self.assertEqual(self.run_plan(s=replace(self.s,total_revision_handoffs=6)).status,"HOLD_CYCLE_OR_HOP_LIMIT")
 def test_typed_requests_and_capability_and_dispatch_binding(self):
  for r in [replace(self.r,reason_code="owner-approved Ultra"),replace(self.r,required_capability="https://elsewhere"),replace(self.r,dispatch_id="stale"),replace(self.r,stage="stale")]:
   self.assertEqual(self.run_plan(r=r).status,"HOLD_STALE_OR_REPLAY")
  self.assertEqual(self.run_plan(r=replace(self.r,required_capability="coding")).status,"HOLD_NO_SUITABLE_ROUTE")
 def test_elevated_mode_never_inherited(self):
  from consumption_mode import ModeApproval,mode_fingerprint
  old=replace(self.g.route.mode_evidence,provider="ChatGPT",route_id="gpt",classification="increased",mode_id="Ultra")
  approval=ModeApproval("receipt",mode_fingerprint(old),(target(self.j),),9800,10000)
  other=replace(self.g,route=replace(self.g.route,mode_evidence=replace(self.g.route.mode_evidence,classification="increased",mode_id="Ultra"),mode_approval=approval))
  self.assertEqual(self.run_plan(candidates=[other]).status,"HOLD_NO_SUITABLE_ROUTE")
# TIMESTAMP END 2026-12-24T15:40:55-05:00 | REVISION R000094
# TIMESTAMP END 2026-12-24T15:46:31-05:00 | REVISION R000096
