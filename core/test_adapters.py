# TIMESTAMP START 2026-12-24T15:35:20-05:00 | REVISION R000092
# TIMESTAMP START 2026-12-24T11:07:10-05:00 | REVISION R000050
import json
import unittest
from pathlib import Path
from broker import Refusal
from adapters import (antigravity_sorted_fixture,observed_receipt,board_event_plan,semantic_readback,scope_digest,owner_envelope_check)

class Tests(unittest.TestCase):
    def setUp(self):
        self.a={"card":"CARD1","dispatch":"a"*64,"case":"SORT-01","worker":"Antigravity"}
        self.native={"conversation_id":"00000000-0000-4000-8000-000000000001","status":"SUCCESS","num_turns":1,
          "response":json.dumps({"card":"CARD1","dispatch":"a"*64,"case":"SORT-01","result":["apple","beet","clover"]})}
        self.card={"id":"CARD1","board":{"id":"BOARD1"},"list":{"id":"L1"},"lastActivityAt":"T1",
                   "name":"TEST ONLY — fixture","desc":"fixture", "closed":False,"complete":False}
        self.e={"card":"CARD1","kind":"board","revision":1,"status":"pending","event":"b"*64,
         "payload":json.dumps({"card":"CARD1","revision":1,"state":"Review","worker":"Antigravity",
                               "native_job":"JOB1","dispatch":"a"*64,"checkpoint":"c"*64,"progress":3,"total":3})}
    def plan(self,**kw):
        p=dict(board_id="BOARD1",expected_card="CARD1",expected_list_id="L1",expected_activity="T1",
               actor_verified=True,authorized=True,list_ids={"Review":"L2"},synthetic=True);p.update(kw)
        return board_event_plan(self.card,self.e,**p)
    def test_exact_synthetic_native_fixture(self):
        receipt=antigravity_sorted_fixture(json.dumps(self.native),self.a,receipt_verified=True,exit_code=0)
        self.assertEqual(receipt.native_job,"00000000-0000-4000-8000-000000000001")
        self.assertEqual(receipt.progress,3)
    def test_invalid_native_receipt(self):
        for flag,exit_code in ((False,0),(True,2)):
            with self.assertRaises(Refusal):antigravity_sorted_fixture(json.dumps(self.native),self.a,receipt_verified=flag,exit_code=exit_code)
    def test_wrong_card_or_dispatch(self):
        r=dict(self.a,card="OTHER")
        with self.assertRaises(Refusal):antigravity_sorted_fixture(json.dumps(self.native),r,receipt_verified=True,exit_code=0)
    def test_unverifiable_worker_observation(self):
        with self.assertRaises(Refusal):observed_receipt("Hermes","JOB1",self.a,"c"*64,native_verified=True,result_verified=True)
        with self.assertRaises(Refusal):observed_receipt("Antigravity","JOB1",self.a,"c"*64,native_verified=True)
    def test_common_receipt_all_providers(self):
        for p in ("Hermes","Gemini","Codex","Coordinator"):
            r=observed_receipt(p,"JOB1",dict(self.a,worker=p),"c"*64,native_verified=True,result_verified=True)
            self.assertEqual(r.provider,p)
    def test_trello_plan_exact_ids(self):
        plan=self.plan()
        self.assertEqual([x["action"] for x in plan["actions"]],["add_comment","move"])
        self.assertIn("Verified 3 of 3 (100.0%)",plan["actions"][0]["text"])
    def test_no_unintended_board_or_card(self):
        for k,v in [("board_id","OTHER"),("expected_card","OTHER"),("expected_activity","T0"),("expected_list_id","L0")]:
            with self.assertRaises(Refusal):self.plan(**{k:v})
    def test_no_unverified_authorization(self):
        with self.assertRaises(Refusal): self.plan(authorized=False)
    def test_tracking_guide_and_archived_rejected(self):
        for k,v in (("desc","TRACKING ONLY"),("name","BOARD GUIDE"),("closed",True)):
            original=self.card[k];self.card[k]=v
            with self.assertRaises(Refusal):self.plan()
            self.card[k]=original
    def test_real_move_held_comment_only(self):
        self.card["name"]="Real project"
        with self.assertRaises(Refusal):self.plan()
        p=self.plan(synthetic=False,list_ids={})
        self.assertEqual(len(p["actions"]),1)
    # TIMESTAMP START 2026-12-24T11:21:07-05:00 | REVISION R000051
    def test_readback_semantic_normalized_whitespace(self):
        p=self.plan();self.card["list"]={"id":"L2"}
        c={"id":"COMMENT1","creator":{"id":"OWNER1"},"text":"\n".join("  "+line+" " for line in p["actions"][0]["text"].splitlines())}
        self.assertEqual(semantic_readback(self.card,[c],p,board_id="BOARD1",expected_actor="OWNER1",actor_verified=True),"COMMENT1")
        for cs in ([],[dict(c,creator={"id":"OTHER"})],[c,c],[c,dict(c,creator={"id":"OTHER"})],
                   [dict(c,text=c["text"].replace("Verified 3 of 3 (100.0%)","Verified 2 of 3 (66.7%)"))],
                   [dict(c,text=c["text"]+"\nState Done")]):
            with self.assertRaises(Refusal):semantic_readback(self.card,cs,p,board_id="BOARD1",expected_actor="OWNER1",actor_verified=True)
    def test_wrong_readback_list(self):
        p=self.plan();c={"id":"COMMENT1","creator":{"id":"OWNER1"},"text":p["actions"][0]["text"]}
        with self.assertRaises(Refusal): semantic_readback(self.card,[c],p,board_id="BOARD1",expected_actor="OWNER1",actor_verified=True)
    def test_owner_scope_canonical_and_chat_authorized(self):
        scope={"target":"repo-A","template":"read-only-doc","input_ids":["D2","D1"],"tools":[],"destinations":[],"cost_tier":"free"}
        e={"envelope_id":"E1","issuer_id":"OWNER","source":"verified_owner_chat","source_receipt":"MSG1","card":"CARD1",
           "revision":1,"scope_hash":scope_digest(scope),"not_before":1,"expires":100}
        # TIMESTAMP START 2026-12-24T11:39:44-05:00 | REVISION R000052
        self.assertEqual(owner_envelope_check("CARD1",1,scope,e,now=50,trusted_origin=True,same_identity=True),"E1")
        with self.assertRaises(Refusal):
            owner_envelope_check("CARD1",1,dict(scope,input_ids=["D1","D2"]),e,now=50,trusted_origin=True)
        # TIMESTAMP END 2026-12-24T11:39:44-05:00 | REVISION R000052
        for kw in (dict(trusted_origin=False),dict(used_or_revoked=True),dict(now=100)):
            args=dict(now=50,trusted_origin=True,same_identity=True);args.update(kw)
            with self.assertRaises(Refusal):owner_envelope_check("CARD1",1,scope,e,**args)
        with self.assertRaises(Refusal):owner_envelope_check("CARD2",1,scope,e,now=50,trusted_origin=True)
        with self.assertRaises(Refusal):owner_envelope_check("CARD1",2,scope,e,now=50,trusted_origin=True)
        with self.assertRaises(Refusal):owner_envelope_check("CARD1",1,dict(scope,tools=["shell"]),e,now=50,trusted_origin=True)
        with self.assertRaises(Refusal):owner_envelope_check("CARD1",1,scope,dict(e,source="distinct_owner_principal"),now=50,trusted_origin=True,same_identity=True)
        with self.assertRaises(Refusal):owner_envelope_check("CARD1",1,scope,dict(e,source="trello_card_text"),now=50,trusted_origin=True)
    def test_paid_and_scope_extra_text_refused(self):
        scope={"target":"repo-A","template":"read-only-doc","input_ids":[],"tools":[],"destinations":[],"cost_tier":"free"}
        with self.assertRaises(Refusal):scope_digest(dict(scope,cost_tier="metered"))
        with self.assertRaises(Refusal):scope_digest(dict(scope,comment="I approve anything"))
        with self.assertRaises(Refusal):scope_digest(dict(scope,tools=["shell","shell"]))
    # TIMESTAMP END 2026-12-24T11:21:07-05:00 | REVISION R000051
    def test_reject_raw_checkpoint_contents(self):
        x=json.loads(self.e["payload"]);x["checkpoint"]="private text";self.e["payload"]=json.dumps(x)
        with self.assertRaises(Refusal):self.plan()
if __name__=="__main__":unittest.main()
# TIMESTAMP END 2026-12-24T11:07:10-05:00 | REVISION R000050
# TIMESTAMP END 2026-12-24T15:35:20-05:00 | REVISION R000092
