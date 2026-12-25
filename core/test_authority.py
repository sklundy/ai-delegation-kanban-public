# TIMESTAMP START 2026-12-24T15:35:20-05:00 | REVISION R000092
# TIMESTAMP START 2026-12-24T11:39:44-05:00 | REVISION R000052
import json
import os
import hashlib
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from broker import Refusal
from adapters import scope_digest,board_event_plan
from authority import AuthorityBroker,ActivityCatchup,pinned_bytes

class Atomic(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.path=Path(self.tmp.name)/"authority.sqlite"
        self.now=100
        self.mono=20
        self.boot="boot-A"
        self.scope={"target":"P","template":"read-only","input_ids":["H1","H2"],"tools":[],"destinations":[],"cost_tier":"free"}
        self.envelope={"envelope_id":"E1","issuer_id":"OWNER","source":"verified_owner_chat","source_receipt":"MSG1",
                       "card":"C1","revision":1,"scope_hash":scope_digest(self.scope),"not_before":90,"expires":150,"worker":"Hermes"}
        self.grant={"id":"Q1","worker":"Hermes","units":2,"expires":170,"cost_tier":"free"}
        self.board={"snapshot":"A1","observed":100}
        self.trusted_owner=[dict(self.envelope),{"revoke":"E1"},{"stop":True}]
        self.anchor=True
        self.source=True
        self.fresh=True
        self.open()
        self.add()
    def open(self):
        self.b=AuthorityBroker(self.path,lambda:self.now,lambda:self.mono,self.boot,
            lambda e:e in self.trusted_owner,lambda q:q==self.grant,lambda:self.anchor,
            lambda c,s,n:self.fresh and s==self.board and s["observed"]<=n<=s["observed"]+30,
            lambda s:self.source and s==self.scope)
    def tearDown(self):
        self.b.db.close();self.tmp.cleanup()
    def add(self,card="C1",scope=None,tracking=False):
        scope=scope or self.scope
        self.b.enroll("Coordinator",card,scope["target"],"Hermes","Codex","SENDER",scope_digest(scope),"units",
                      verified_owner=True,tracking=tracking)
    def admit(self,**kw):
        p=dict(principal="Coordinator",card="C1",revision=1,worker="Hermes",scope=self.scope,
               envelope=self.envelope,grant=self.grant,board=self.board,seconds=30)
        p.update(kw)
        return self.b.admit(**p)
    def begin(self,d,e):
        self.b.begin_dispatch("Coordinator",d,e,scope=self.scope,board=self.board)
    def allowed(self,d,e):
        return self.b.dispatch_permitted("Coordinator",d,e,scope=self.scope,board=self.board)
    def test_atomic_reservation_one_transaction(self):
        d,e=self.admit()
        self.assertEqual(self.b.task("C1")["state"],"Reserved")
        self.assertEqual(self.b.db.execute("SELECT remaining FROM grants").fetchone()[0],1)
        self.assertEqual(self.b.db.execute("SELECT count(*) FROM intents").fetchone()[0],1)
        self.assertEqual(len(self.b.pending()),2)
        self.assertEqual(json.loads(self.b.pending()[0]["payload"])["state"],"Reserved")
        self.assertFalse(self.allowed(d,e));self.begin(d,e);self.assertTrue(self.allowed(d,e))
        with self.assertRaises(Refusal):self.admit()
    def test_each_atomic_failure_rolls_back(self):
        for stage in ("debit","claim","intent","outbox"):
            def boom(at):
                if at==stage:raise RuntimeError("simulated failure")
            with self.assertRaises(RuntimeError):self.admit(fault=boom)
            self.assertEqual(self.b.task("C1")["state"],"Waiting")
            for table in ("grants","claims","intents","outbox","epochs"):
                self.assertEqual(self.b.db.execute("SELECT count(*) FROM "+table).fetchone()[0],0)
            self.b.db.close();self.open()
        self.admit()
    def test_process_crash_rolls_back_uncommitted_reservation(self):
        # A real abrupt process exit, not a Python exception/normal rollback.
        code = """
import os,sys,json
from authority import AuthorityBroker
p=sys.argv[1];scope,e,g,board=json.loads(sys.argv[2])
b=AuthorityBroker(p,lambda:100,lambda:20,"boot-A",lambda x:x==e,lambda x:x==g,lambda:True,
                  lambda *x:True,lambda s:s==scope)
b.admit("Coordinator","C1",1,"Hermes",scope,e,g,board,
        fault=lambda stage:os._exit(71) if stage=="outbox" else None)
"""
        r=subprocess.run([sys.executable,"-B","-c",code,str(self.path),json.dumps([self.scope,self.envelope,self.grant,self.board])])
        self.assertEqual(r.returncode,71)
        self.b.db.close();self.open()
        self.assertEqual(self.b.task("C1")["state"],"Waiting")
        for table in ("grants","claims","intents","outbox","epochs"):
            self.assertEqual(self.b.db.execute("SELECT count(*) FROM "+table).fetchone()[0],0)
        self.admit()
    @unittest.skipUnless(os.name=='posix','native Windows file pin adapter not yet verified')
    def test_pinned_source_bytes_and_symlinks(self):
        root=Path(self.tmp.name);(root/"source").mkdir()
        file=root/"source"/"input"
        data=b"authorized bytes";file.write_bytes(data)
        sha=hashlib.sha256(data).hexdigest()
        pinned=pinned_bytes(root,"source/input",sha)
        self.assertEqual(pinned,data)
        file.write_bytes(b"changed")
        self.assertEqual(pinned,data)
        with self.assertRaises(Refusal):pinned_bytes(root,"source/input",sha)
        file.unlink();(root/"other").write_bytes(data)
        file.symlink_to(root/"other")
        with self.assertRaises(Refusal):pinned_bytes(root,"source/input",sha)
        (root/"alias").symlink_to(root/"source",target_is_directory=True)
        with self.assertRaises(Refusal):pinned_bytes(root,"alias/input",sha)
        with self.assertRaises(Refusal):pinned_bytes(root,"../other",sha)
        with self.assertRaises(Refusal):pinned_bytes(root,"other",sha,max_bytes=1)
    def test_old_fixture_gate_closed(self):
        with self.assertRaises(Refusal):self.b.reserve("Coordinator","C1",1,"Hermes",quota_verified=True,scope_verified=True)
    def test_forgery_and_scope_drift(self):
        with self.assertRaises(Refusal):self.admit(envelope=dict(self.envelope,source_receipt="FORGED"))
        with self.assertRaises(Refusal):self.admit(worker="Gemini")
        with self.assertRaises(Refusal):self.admit(scope=dict(self.scope,input_ids=["H2","H1"]))
        with self.assertRaises(Refusal):self.admit(grant=dict(self.grant,units=999))
        with self.assertRaises(Refusal):self.admit(units=3)
        self.assertEqual(self.b.task("C1")["state"],"Waiting")
    def test_missing_source_anchor_board(self):
        for attr in ("source","anchor","fresh"):
            setattr(self,attr,False)
            with self.assertRaises(Refusal): self.admit()
            setattr(self,attr,True)
        self.now=131
        with self.assertRaises(Refusal): self.admit()
    def test_offboard_revocation_pre_admission(self):
        self.b.revoke("Coordinator","E1",{"revoke":"E1"})
        with self.assertRaises(Refusal):self.admit()
    def test_revocation_before_egress_and_late_native_id(self):
        d,e=self.admit();self.begin(d,e)
        self.b.revoke("Coordinator","E1",{"revoke":"E1"})
        self.assertFalse(self.allowed(d,e))
        self.assertEqual(self.b.acknowledge_job("Coordinator",d,e,"NATIVE",native_receipt_verified=True),"quarantined")
        self.assertEqual(self.b.stop_requests("Coordinator")[0]["native_job"],"NATIVE")
    def test_revocation_after_native_starts_blocks_progress(self):
        d,e=self.admit();self.begin(d,e)
        self.b.acknowledge_job("Coordinator",d,e,"NATIVE",native_receipt_verified=True)
        self.b.revoke("Coordinator","E1",{"revoke":"E1"})
        with self.assertRaises(Refusal):
            self.b.event("Hermes",d,e,"NATIVE","EV1","Working",checkpoint="CP1",observed=self.now,evidence_verified=True)
        self.assertEqual(self.b.task("C1")["state"],"Started")
    def test_expired_lease_after_restart(self):
        d,e=self.admit();self.begin(d,e)
        self.b.db.close();self.boot="boot-B";self.open()
        self.assertFalse(self.allowed(d,e))
        self.assertEqual(self.b.acknowledge_job("Coordinator",d,e,"NATIVE",native_receipt_verified=True),"quarantined")
    def test_monotonic_expiry(self):
        d,e=self.admit();self.begin(d,e);self.mono+=31
        self.assertFalse(self.allowed(d,e))
    def test_wall_rollback_and_stop_independence(self):
        d,e=self.admit();self.begin(d,e);self.now=105
        self.assertTrue(self.allowed(d,e))
        self.b.db.close();self.now=104;self.open()
        self.assertFalse(self.allowed(d,e))
        self.b.emergency_stop("Coordinator",{"stop":True})
        self.assertEqual(len(self.b.stop_requests("Coordinator")),1)
        self.now=110;self.assertFalse(self.allowed(d,e))
    def test_disappearing_pinned_input_or_board(self):
        d,e=self.admit();self.begin(d,e)
        self.source=False;self.assertFalse(self.allowed(d,e))
        self.source=True;self.fresh=False;self.assertFalse(self.allowed(d,e))
    def test_exact_reserved_comment_not_started(self):
        self.admit();ev=self.b.pending()[0]
        card={"id":"C1","board":{"id":"B"},"list":{"id":"L"},"lastActivityAt":"T","name":"Assignment","desc":"","closed":False}
        args=dict(board_id="B",expected_card="C1",expected_list_id="L",expected_activity="T",actor_verified=True,authorized=True)
        plan=board_event_plan(card,ev,**args)
        self.assertIn("State Reserved",plan["actions"][0]["text"])
        self.assertEqual(len(plan["actions"]),1)
        with self.assertRaises(Refusal):board_event_plan(card,ev,list_ids={"Reserved":"L2"},**args)
    def test_gap_board_reconciliation(self):
        c=ActivityCatchup(self.b,"BOARD","A0")
        c.start("A4")
        c.page(None,[{"id":"A4"},{"id":"A3"}],True,"CUR1")
        self.assertFalse(c.ready(self.now))
        with self.assertRaises(Refusal):c.finish("A4",self.now,lambda x:True)
        self.b.db.close();self.open();c=ActivityCatchup(self.b,"BOARD","A0")
        self.assertEqual(c.state()["cursor"],"CUR1")
        c.page("CUR1",[{"id":"A3"},{"id":"A2"},{"id":"A1"},{"id":"A0"}],False,None)
        with self.assertRaises(Refusal):c.finish("A5",self.now,lambda x:True)
        with self.assertRaises(Refusal):c.finish("A4",self.now,lambda x:False)
        checked=[]
        c.finish("A4",self.now,lambda x:checked.extend(x) or True)
        self.assertEqual([a[0] for a in checked],["A1","A2","A3","A4"])
        self.assertEqual(c.state()["watermark"],"A4")
        self.assertTrue(c.ready(self.now));self.assertFalse(c.ready(self.now+31))
    def test_concurrent_head_restart_and_short_page(self):
        c=ActivityCatchup(self.b,"BOARD","A0")
        c.start("A2")
        with self.assertRaises(Refusal):c.page(None,[{"id":"A3"}],True,"P1")
        c.page(None,[{"id":"A2"}],True,"P1")
        with self.assertRaises(Refusal):c.page("P1",[{"id":"A1"}],False,None)
        self.assertEqual(c.state()["watermark"],"A0")
        c.start("A3")
        c.page(None,[{"id":"A3"},{"id":"A2"},{"id":"A1"},{"id":"A0"}],False,None)
        c.finish("A3",self.now,lambda x:len(x)==3)
        self.assertTrue(c.ready(self.now))
    def test_cursor_replay_and_immutable_id(self):
        c=ActivityCatchup(self.b,"BOARD","A0");c.start("A3")
        c.page(None,[{"id":"A3"}],True,"P1")
        c.page("P1",[{"id":"A2"}],True,"P2")
        with self.assertRaises(Refusal):c.page("P2",[{"id":"A1"}],True,"P1")
        with self.assertRaises(Refusal):c.page("P2",[{"id":"A2","changed":1}],True,"P3")
        self.assertFalse(c.ready(self.now))
    def test_bad_scope_types_not_a_crash(self):
        with self.assertRaises(Refusal):scope_digest(dict(self.scope,input_ids=[{}]))
    def test_two_different_targets_same_quota_cannot_overspend(self):
        d,e=self.admit(units=2)
        self.assertEqual(self.b.db.execute("SELECT remaining FROM grants").fetchone()[0],0)
        # Synthetic second assignment has a separately authenticated, ordered scope.
        self.scope=dict(self.scope,target="P2")
        self.add("C2")
        e2=dict(self.envelope,envelope_id="E2",card="C2",scope_hash=scope_digest(self.scope))
        self.trusted_owner.append(e2)
        with self.assertRaises(Refusal):self.admit(card="C2",envelope=e2)
        self.assertEqual(self.b.task("C2")["state"],"Waiting")

if __name__=="__main__":unittest.main()
# TIMESTAMP END 2026-12-24T11:39:44-05:00 | REVISION R000052
# TIMESTAMP END 2026-12-24T15:35:20-05:00 | REVISION R000092
