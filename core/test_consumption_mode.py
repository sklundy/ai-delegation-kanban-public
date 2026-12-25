# TIMESTAMP START 2026-12-24T15:46:31-05:00 | REVISION R000096
# TIMESTAMP START 2026-12-24T15:36:24-05:00 | REVISION R000093
import unittest
from dataclasses import replace
from consumption_mode import *
class ModeTests(unittest.TestCase):
 def setUp(self):
  self.target=("card",1,"a"*64);self.other=("other",1,"b"*64)
  self.m=ModeEvidence("provider","route","Fast","increased","c"*64,"units",4,2,True)
  self.grant=ModeApproval("owner-receipt",mode_fingerprint(self.m),(self.target,self.other),10,40)
 def test_warning_exact_impact_selected_tasks(self):
  w=confirmation_warning(self.m,[self.target,self.other])
  self.assertEqual(w["comparison"],{"numerator":4,"denominator":2});self.assertEqual(w["selected_tasks"],[self.target,self.other])
  self.assertEqual(w["total_upper"],8);self.assertTrue(w["requires_owner_confirmation"]);self.assertFalse(w["purchase_authorized"])
 def test_higher_requires_verified_owner_even_if_urgent_elsewhere(self):
  self.assertFalse(mode_allowed(self.m,self.target,None,20,verify_owner=lambda _:True))
  self.assertFalse(mode_allowed(self.m,self.target,self.grant,20,verify_owner=lambda _:False))
  self.assertTrue(mode_allowed(self.m,self.target,self.grant,20,verify_owner=lambda x:x==self.grant))
 def test_new_rate_revision_unknown_or_expiry_requires_new_confirmation(self):
  for m,t,n in [(replace(self.m,cost_upper=5),self.target,20),(self.m,("card",2,"a"*64),20),(self.m,self.target,40),(replace(self.m,classification="unknown"),self.target,20)]:
   self.assertFalse(mode_allowed(m,t,self.grant,n,verify_owner=lambda _:True))
 def test_no_purchase_metered_or_repeat_approval(self):
  for m in [replace(self.m,metered=True),replace(self.m,purchase_or_plan_change=True)]:
   self.assertFalse(mode_allowed(m,self.target,self.grant,20,verify_owner=lambda _:True))
  self.assertFalse(mode_allowed(self.m,self.target,self.grant,20,verify_owner=lambda _:True,attempt=2))
 def test_standard_no_extra_approval_and_unknown_ratio_not_invented(self):
  self.assertFalse(mode_allowed(replace(self.m,classification="standard"),self.target,None,20,verify_owner=lambda _:True))
  self.assertFalse(mode_allowed(replace(self.m,mode_id="Fast+Ultra"),self.target,self.grant,20,verify_owner=lambda _:True))
  s=replace(self.m,mode_id="standard",classification="standard",cost_upper=2)
  self.assertTrue(mode_allowed(s,self.target,None,20,verify_owner=lambda _:False))
  self.assertEqual(confirmation_warning(replace(self.m,standard_cost_upper=None),[self.target])["comparison"],"unknown")
# TIMESTAMP END 2026-12-24T15:36:24-05:00 | REVISION R000093
# TIMESTAMP END 2026-12-24T15:46:31-05:00 | REVISION R000096
