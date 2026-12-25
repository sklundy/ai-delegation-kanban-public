# TIMESTAMP START 2026-12-24T15:35:20-05:00 | REVISION R000092
# TIMESTAMP START 2026-12-24T12:28:20-05:00 | REVISION R000055
import copy
import unittest
import tempfile
from pathlib import Path
from authority import AuthorityBroker
from adapters import scope_digest
from datetime import datetime,timezone
from broker import Refusal
from owner_intake import owner_receipt,approval_challenge,approve_finite_tasks

class Intake(unittest.TestCase):
    def setUp(self):
        self.now=1000
        self.scope={"target":"P","template":"read-only","input_ids":["H1","H2"],"tools":[],"destinations":[],"cost_tier":"free"}
        self.tasks=[{"card":"C1","revision":1,"worker":"Hermes","scope":self.scope,"expires":1100}]
        self.command="AUTHORIZE TASK SET "+approval_challenge(self.tasks)
        self.record={"room_id":"ROOM1","partial":False,"message":{"message_id":"M1","author":"user",
                     "author_id":"OWNER","channel":"chatgpt","request_id":"REQ1","deleted_at":None,
                     "sent_at":datetime.fromtimestamp(995,timezone.utc).isoformat(),
                     "content":{"text":self.command},"reply_to_id":None}}
    def receipt(self,record=None,now=None):
        return owner_receipt(record or self.record,owner_id="OWNER",room_id="ROOM1",message_id="M1",
                             now=self.now if now is None else now)
    def test_exact_approval_deterministic_nonce(self):
        r=self.receipt()
        e=approve_finite_tasks(r,self.tasks,now=self.now)
        self.assertEqual(e,approve_finite_tasks(r,self.tasks,now=self.now))
        self.assertEqual(e[0]["worker"],"Hermes")
    def test_contextual_continue_no_unrelated_permission(self):
        self.record["message"]["content"]["text"]="okay continue"
        with self.assertRaises(Refusal):approve_finite_tasks(self.receipt(),self.tasks,now=self.now)
    def test_wrong_room_role_actor_or_deleted(self):
        for k,v in (("author","aeon"),("author_id","OTHER"),("deleted_at","now"),("channel","slack"),("request_id",None)):
            x=copy.deepcopy(self.record);x["message"][k]=v
            with self.assertRaises(Refusal):self.receipt(x)
        for k,v in (("partial",True),("room_id","OTHER")):
            with self.assertRaises(Refusal):self.receipt(dict(self.record,**{k:v}))
    def test_future_or_stale(self):
        with self.assertRaises(Refusal):self.receipt(now=994)
        with self.assertRaises(Refusal):self.receipt(now=2000)
    def test_approval_cannot_broaden(self):
        r=self.receipt()
        for p in (dict(self.tasks[0],worker="Gemini"),dict(self.tasks[0],revision=2),
                  dict(self.tasks[0],scope=dict(self.scope,input_ids=["H2","H1"])),dict(self.tasks[0],expires=1200)):
            with self.assertRaises(Refusal):approve_finite_tasks(r,[p],now=self.now)
    def test_finite_set_no_new_card(self):
        cards=self.tasks+[dict(self.tasks[0],card="C2")]
        self.record["message"]["content"]["text"]="AUTHORIZE TASK SET "+approval_challenge(cards)
        e=approve_finite_tasks(self.receipt(),cards,now=self.now)
        self.assertEqual(len({v["envelope_id"] for v in e}),2)
        with self.assertRaises(Refusal):approve_finite_tasks(self.receipt(),cards+[dict(self.tasks[0],card="C3")],now=self.now)
    def test_duplicate_card_and_wrong_cost(self):
        with self.assertRaises(Refusal):approval_challenge(self.tasks*2)
        with self.assertRaises(Refusal):approval_challenge([dict(self.tasks[0],scope=dict(self.scope,cost_tier="metered"))])
    def test_targeted_reply_exact_prompt(self):
        self.record["message"]["content"]["text"]="yes";self.record["message"]["reply_to_id"]="PROMPT"
        prompt={"message_id":"PROMPT","author":"aeon","author_id":"DOT","channel":"chatgpt","deleted_at":None,
                "sent_at":datetime.fromtimestamp(990,timezone.utc).isoformat(),"content":{"text":"Approve the explicitly displayed bounded tasks?\n"+self.command}}
        self.assertEqual(len(approve_finite_tasks(self.receipt(),self.tasks,now=self.now,prior_prompt=prompt,verified_dot_id="DOT",verify_pending_prompt=lambda *a:True)),1)
        with self.assertRaises(Refusal):approve_finite_tasks(self.receipt(),self.tasks,now=self.now,prior_prompt=prompt,verified_dot_id="DOT")
        for k,v in (("message_id","OTHER"),("author_id","OTHER"),("deleted_at","now")):
            with self.assertRaises(Refusal):approve_finite_tasks(self.receipt(),self.tasks,now=self.now,
                                                               prior_prompt=dict(prompt,**{k:v}),verified_dot_id="DOT",verify_pending_prompt=lambda *a:True)
    # TIMESTAMP START 2026-12-24T12:32:11-05:00 | REVISION R000056
    def test_room_qualified_picker_reply_exact(self):
        self.record["message"]["content"]["text"]="Approve"
        self.record["message"]["reply_to_id"]="ROOM1~ROOM1~CalpicoMessage~PROMPT"
        prompt={"message_id":"PROMPT","author":"aeon","author_id":"DOT","channel":"chatgpt","deleted_at":None,
                "sent_at":datetime.fromtimestamp(990,timezone.utc).isoformat(),"content":{"text":"Narrow test?\n"+self.command}}
        observed=[]
        e=approve_finite_tasks(self.receipt(),self.tasks,now=self.now,prior_prompt=prompt,verified_dot_id="DOT",
                               verify_pending_prompt=lambda *a:observed.append(a) or True)
        self.assertEqual(len(e),1)
        self.assertEqual(observed[0][0:2],("ROOM1","PROMPT"))
        for bad in ("OTHER~ROOM1~CalpicoMessage~PROMPT","ROOM1~OTHER~CalpicoMessage~PROMPT","OTHER~OTHER~CalpicoMessage~PROMPT"):
            self.record["message"]["reply_to_id"]=bad
            with self.assertRaises(Refusal):
                approve_finite_tasks(self.receipt(),self.tasks,now=self.now,prior_prompt=prompt,verified_dot_id="DOT",
                                     verify_pending_prompt=lambda *a:True)
    # TIMESTAMP END 2026-12-24T12:32:11-05:00 | REVISION R000056
    def test_scope_expiry_cannot_exceed_day(self):
        tasks=[dict(self.tasks[0],expires=999999)]
        self.record["message"]["content"]["text"]="AUTHORIZE TASK SET "+approval_challenge(tasks)
        with self.assertRaises(Refusal):approve_finite_tasks(self.receipt(),tasks,now=self.now)
    def test_atomic_admission_with_finite_envelope(self):
        second=dict(self.scope,target="P2")
        cards=self.tasks+[dict(self.tasks[0],card="C2",scope=second)]
        self.record["message"]["content"]["text"]="AUTHORIZE TASK SET "+approval_challenge(cards)
        envelopes=approve_finite_tasks(self.receipt(),cards,now=self.now)
        grant={"id":"LOCAL-Q","worker":"Hermes","units":2,"expires":1100,"cost_tier":"free"}
        board={"snapshot":"fresh"}
        with tempfile.TemporaryDirectory() as d:
            b=AuthorityBroker(Path(d)/"q.sqlite",lambda:self.now,lambda:20,"boot",
                lambda e:e in envelopes,lambda g:g==grant,lambda:True,lambda *a:True,lambda *a:True)
            try:
                for card,scope in (("C1",self.scope),("C2",second),("C3",dict(self.scope,target="P3"))):
                    b.enroll("Coordinator",card,scope["target"],"Hermes","Codex","SENDER",scope_digest(scope),"units",verified_owner=True)
                for task,env in zip(cards,envelopes):
                    b.admit("Coordinator",task["card"],1,"Hermes",task["scope"],env,grant,board)
                self.assertEqual(b.db.execute("SELECT remaining FROM grants").fetchone()[0],0)
                with self.assertRaises(Refusal):
                    b.admit("Coordinator","C1",1,"Hermes",self.scope,envelopes[0],grant,board)
                forged=dict(envelopes[0],card="C3",scope_hash=scope_digest(dict(self.scope,target="P3")))
                with self.assertRaises(Refusal):
                    b.admit("Coordinator","C3",1,"Hermes",dict(self.scope,target="P3"),forged,grant,board)
                self.assertEqual(b.task("C3")["state"],"Waiting")
            finally:b.db.close()
    def test_same_actor_card_not_owner_chat(self):
        x=copy.deepcopy(self.record);x["message"]["channel"]="trello"
        with self.assertRaises(Refusal):self.receipt(x)

if __name__=="__main__":unittest.main()
# TIMESTAMP END 2026-12-24T12:28:20-05:00 | REVISION R000055
# TIMESTAMP END 2026-12-24T15:35:20-05:00 | REVISION R000092
