# TIMESTAMP START 2026-12-24T15:35:20-05:00 | REVISION R000092
# TIMESTAMP START 2026-12-24T12:51:43-05:00 | REVISION R000059
import json
import pathlib
import sqlite3
# TIMESTAMP START 2026-12-24T18:04:37-05:00 | REVISION R000115
from contextlib import closing
# TIMESTAMP END 2026-12-24T18:04:37-05:00 | REVISION R000115
import tempfile
import unittest
from broker import Refusal,digest
from authority import AuthorityBroker
from adapters import scope_digest
from anchor import Anchor,SyntheticAppendOnly

class AnchorTest(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.path=pathlib.Path(self.tmp.name)/"db.sqlite"
        self.now=100;self.mono=10;self.store=SyntheticAppendOnly()
        self.scope={"target":"P","template":"read-only","input_ids":["A"],"tools":[],"destinations":[],"cost_tier":"free"}
        self.e={"envelope_id":"E1","issuer_id":"OWNER","source":"verified_owner_chat","source_receipt":"MSG1",
                "card":"C1","revision":1,"scope_hash":scope_digest(self.scope),"not_before":90,"expires":150,"worker":"Hermes"}
        self.grant={"id":"Q1","worker":"Hermes","units":1,"expires":150,"cost_tier":"free"}
        self.board={"snapshot":"fresh"}
        self.open()
        self.b.enroll("Coordinator","C1","P","Hermes","Coordinator","SENDER",scope_digest(self.scope),"units",verified_owner=True)
    def open(self):
        self.b=AuthorityBroker(self.path,lambda:self.now,lambda:self.mono,"boot",lambda e:e==self.e,
             lambda g:g==self.grant,lambda:self.a.verify(self.store.latest("GEN")),lambda *a:True,lambda s:s==self.scope)
        self.a=Anchor(self.b,"GEN")
    def tearDown(self):self.b.db.close();self.tmp.cleanup()
    def checkpoint(self,bootstrap=False):
        r=self.a.stage(self.store.latest("GEN"),bootstrap_verified=bootstrap);self.store.put(r)
        self.a.acknowledge(self.store.latest("GEN"),verify_effects=lambda r:True)
        return r
    def admit(self):
        return self.b.admit("Coordinator","C1",1,"Hermes",self.scope,self.e,self.grant,self.board,seconds=30)
    def test_real_admission_and_dispatch_require_each_checkpoint(self):
        with self.assertRaises(Refusal):self.admit()
        self.checkpoint(True);d,e=self.admit()
        self.assertFalse(self.a.verify(self.store.latest("GEN")))
        with self.assertRaises(Refusal):self.b.begin_dispatch("Coordinator",d,e,scope=self.scope,board=self.board)
        self.checkpoint();self.b.begin_dispatch("Coordinator",d,e,scope=self.scope,board=self.board)
        self.assertFalse(self.b.dispatch_permitted("Coordinator",d,e,scope=self.scope,board=self.board))
        self.checkpoint();self.assertTrue(self.b.dispatch_permitted("Coordinator",d,e,scope=self.scope,board=self.board))
    def test_reverse_split_brain_external_ahead_before_ack(self):
        self.checkpoint(True);self.admit()
        rec=self.a.stage(self.store.latest("GEN"));self.store.put(rec)
        self.b.db.close();self.open()
        self.assertFalse(self.a.verify(self.store.latest("GEN")))
        self.assertEqual(self.a.pending(),rec)
        with self.assertRaises(Refusal):self.a.stage(self.store.latest("GEN"))
        with self.assertRaises(Refusal):self.a.acknowledge(rec,verify_effects=lambda r:False)
        self.a.acknowledge(rec,verify_effects=lambda r:True)
        self.assertTrue(self.a.verify(self.store.latest("GEN")))
    def test_local_pending_before_external_write(self):
        self.checkpoint(True);self.admit();record=self.a.stage(self.store.latest("GEN"))
        self.b.db.close();self.open()
        self.assertFalse(self.a.verify(self.store.latest("GEN")))
        self.assertEqual(self.a.pending(),record)
        self.store.put(record);self.store.put(record)
        self.a.acknowledge(record,verify_effects=lambda r:True)
        self.assertTrue(self.a.verify(self.store.latest("GEN")))
    def test_conflicting_external_replay(self):
        rec=self.checkpoint(True)
        wrong=dict(rec,previous="changed");wrong["digest"]=digest({k:v for k,v in wrong.items() if k!="digest"})
        with self.assertRaises(Refusal):self.store.put(wrong)
        self.assertFalse(self.a.verify(wrong))
    def test_actual_older_database_restore_freezes(self):
        rec=self.checkpoint(True);backup=pathlib.Path(self.tmp.name)/"old.sqlite"
        # TIMESTAMP START 2026-12-24T18:04:37-05:00 | REVISION R000115
        with closing(sqlite3.connect(backup)) as dest:self.b.db.backup(dest)
        self.admit();self.checkpoint()
        self.b.db.close();self.path.write_bytes(backup.read_bytes());backup.unlink();self.open()
        # TIMESTAMP END 2026-12-24T18:04:37-05:00 | REVISION R000115
        self.assertFalse(self.a.verify(self.store.latest("GEN")))
        with self.assertRaises(Refusal):self.a.stage(self.store.latest("GEN"))
        with self.assertRaises(Refusal):self.admit()
    def test_missing_external_and_bootstrap_hold(self):
        with self.assertRaises(Refusal):self.a.stage(None)
        self.checkpoint(True)
        self.assertFalse(self.a.verify(None))
        with self.assertRaises(Refusal):self.a.stage(None)
    def test_local_state_drift_after_stage_refused(self):
        self.checkpoint(True);self.admit()
        r=self.a.stage(self.store.latest("GEN"));self.store.put(r)
        self.b.db.execute("UPDATE claims SET stop_requested=1")
        with self.assertRaises(Refusal):self.a.acknowledge(r,verify_effects=lambda r:True)
        self.assertFalse(self.a.verify(r))
    def test_malformed_external_fails_closed(self):
        r=self.checkpoint(True)
        for bad in (dict(r,wall_high=float("nan")),dict(r,digest="bad"),dict(r,parts={}),dict(r,previous="bad")):
            self.assertFalse(self.a.verify(bad))
            with self.assertRaises(Refusal):self.a.stage(bad)
    def test_anchor_contains_hashes_not_private_payload(self):
        e=self.checkpoint(True)
        self.assertNotIn("SENDER",json.dumps(e))
        self.assertEqual(len(e["state_digest"]),64)

if __name__=="__main__":unittest.main()
# TIMESTAMP END 2026-12-24T12:51:43-05:00 | REVISION R000059
# TIMESTAMP END 2026-12-24T15:35:20-05:00 | REVISION R000092
