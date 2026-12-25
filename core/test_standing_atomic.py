# TIMESTAMP START 2026-12-24T15:35:20-05:00 | REVISION R000092
# TIMESTAMP START 2026-12-24T14:05:19-05:00 | REVISION R000074
import json, tempfile, unittest, copy
from pathlib import Path
from adapters import scope_digest
from broker import Refusal,digest
from standing_atomic import StandingRouteBroker
from anchor import Anchor,STANDING_FULL_TABLES
class AtomicStandingTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.now=1000.;self.mono=1.;self.revoked=False;self.public=True;self.grant_ok=True
        self.g={"grant_id":"standing-grant","owner":"owner","receipt":"receipt","board":"board","list":"list","not_before":990,"expires":2000,"route":"b"*64,"template":"hermes-text-v1"}
        self.cards={"C1":self.card("C1","The flower blooms.")}
        self.obs={"receipt_id":"obs1","grant_id":"native1","worker":"Hermes","route_id":"local","pool_id":"pool","window_id":"window","window_end":2100,"observed":1000,"remaining_units":4,"unit":"bounded-invocation","billing_mode":"local","metered_enabled":False,"config_digest":"b"*64}
        self.quota={"id":"native1","worker":"Hermes","units":4,"expires":2000,"cost_tier":"free"};self.board={"synthetic":True}
        self.b=StandingRouteBroker(Path(self.tmp.name)/"exact.sqlite",lambda:self.now,lambda:self.mono,"boot",
            lambda e:True,lambda q:q==self.quota,lambda:True,lambda *x:True,lambda s:True,
            read_route=lambda *x:self.obs,verify_route=lambda r:r==self.obs,
            read_standing_grant=lambda gid:self.g if gid==self.g["grant_id"] else None,read_standing_card=lambda c:self.cards[c],
            verify_standing_grant=lambda g:self.grant_ok,verify_standing_card=lambda c:True,verify_public=lambda h,s:self.public,
            verify_toolfree_config=lambda h:h==self.g["route"],is_standing_revoked=lambda gid:self.revoked,verify_retry_evidence=lambda e:True)
        *_,self.scope=self.b.details("standing-grant","C1",self.now)
        self.b.enroll("Coordinator","C1",self.scope["target"],"Hermes","Coordinator","sender",scope_digest(self.scope),"bounded-invocation",verified_owner=True)
        self.b.record_observation("Coordinator","native1","Hermes")
    def tearDown(self):self.b.db.close();self.tmp.cleanup()
    def card(self,card,s):
        return {"card":card,"board":"board","list":"list","revision":"r1","description":json.dumps({"version":"hermes-text-v1","op":"summarize","text":s}),"private":True,"closed":False,"attachments":0,"observed":self.now}
    def admit(self,**kw):return self.b.admit_standing("Coordinator","standing-grant","C1",1,self.quota,self.board,**kw)
    def n(self,t):return self.b.db.execute("SELECT count(*) FROM "+t).fetchone()[0]
    def test_atomic_claim(self):
        d,e=self.admit();self.assertEqual(self.n("intents"),1);self.assertEqual(self.n("standing_attempts"),1)
        self.assertEqual(self.b.db.execute("SELECT dispatch FROM standing_attempts").fetchone()[0],d)
        self.b.begin_dispatch("Coordinator",d,e,scope=self.scope,board=self.board)
        self.assertTrue(self.b.dispatch_permitted("Coordinator",d,e,scope=self.scope,board=self.board))
    def test_fault_rollback(self):
        def fault(stage):
            if stage=="outbox":raise RuntimeError("synthetic crash")
        with self.assertRaises(RuntimeError):self.admit(fault=fault)
        for t in ("standing_attempts","standing_grants","intents","claims","grants","route_grants"):self.assertEqual(self.n(t),0)
    def test_revocation_at_egress(self):
        d,e=self.admit();self.b.begin_dispatch("Coordinator",d,e,scope=self.scope,board=self.board);self.revoked=True
        self.assertFalse(self.b.dispatch_permitted("Coordinator",d,e,scope=self.scope,board=self.board))
        with self.assertRaises(Refusal):self.b.consume_egress("Coordinator",d,e,scope=self.scope,board=self.board)
    def test_card_drift(self):
        d,e=self.admit();self.b.begin_dispatch("Coordinator",d,e,scope=self.scope,board=self.board);self.cards["C1"]["list"]="other"
        self.assertFalse(self.b.dispatch_permitted("Coordinator",d,e,scope=self.scope,board=self.board))
    def test_public_unknown(self):
        self.public=False
        with self.assertRaises(Refusal):self.admit()
        self.assertEqual(self.n("standing_attempts"),0)
    def test_standing_source_rejects_direct_admit(self):
        g,c,t,h,dup,s=self.b.details("standing-grant","C1",self.now);env=self.b.derived(g,c,t,s,1)
        with self.assertRaises(Refusal):self.b.admit("Coordinator","C1",1,"Hermes",s,env,self.quota,self.board)
    def test_anchor_detects_tamper(self):
        self.admit();a=Anchor(self.b,"synthetic-standing");r=a.stage(None,bootstrap_verified=True);a.acknowledge(r,verify_effects=lambda _:True)
        self.assertEqual(set(r["parts"]),set(STANDING_FULL_TABLES));self.assertTrue(a.verify(r))
        self.b.db.execute("UPDATE standing_attempts SET at=at-1");self.assertFalse(a.verify(r))

    def enroll_other(self,card,text):
        self.cards[card]=self.card(card,text)
        *_,scope=self.b.details("standing-grant",card,self.now)
        self.b.enroll("Coordinator",card,scope["target"],"Hermes","Coordinator","sender",scope_digest(scope),"bounded-invocation",verified_owner=True)
    def stop_synthetic(self,d,e):
        self.b.reconcile_stopped("Coordinator",d,e,stopped_verified=True,side_effects_reconciled=True)
    def test_cross_card_replay_preserves_atomic_quota(self):
        d,e=self.admit();self.stop_synthetic(d,e);self.enroll_other("C2","The  flower\nblooms.")
        with self.assertRaises(Refusal):self.b.admit_standing("Coordinator","standing-grant","C2",1,self.quota,self.board)
        self.assertEqual(self.n("standing_attempts"),1);self.assertEqual(self.n("claims"),1)
        self.assertEqual(self.b.db.execute("SELECT remaining FROM grants").fetchone()[0],3)
    def test_standing_route_cannot_use_included_cloud(self):
        self.obs["billing_mode"]="included"
        # Exact new receipt, no previous reservation.
        self.obs["receipt_id"]="obs2";self.now=1001;self.obs["observed"]=1001;self.cards["C1"]["observed"]=1001
        with self.assertRaises(Refusal):self.admit()
        self.assertEqual(self.n("standing_attempts"),0)
    def test_no_standing_bypass_with_exact_owner_source(self):
        g,c,t,h,dup,s=self.b.details("standing-grant","C1",self.now);env=self.b.derived(g,c,t,s,1)
        env["source"]="verified_owner_chat"
        with self.assertRaises(Refusal):self.b.admit("Coordinator","C1",1,"Hermes",s,env,self.quota,self.board)
        self.assertEqual(self.n("claims"),0)
    def test_recovery_covers_optional_tables(self):
        from recovery_inspector import inspect
        self.admit();a=Anchor(self.b,"synthetic-standing");r=a.stage(None,bootstrap_verified=True);a.acknowledge(r,verify_effects=lambda _:True)
        p=(Path(self.tmp.name)/"exact.sqlite").resolve()
        kw=dict(generation="synthetic-standing",now=self.now,worker_ready=True,anchor_reachable=True,exclusive_owner=True,board_consistent=True,terminal_verified=False)
        self.assertEqual(inspect(p,r,**kw)["state"],"NATIVE_EFFECT_RECONCILE")
        self.b.db.execute("UPDATE standing_attempts SET at=at-1")
        self.assertEqual(inspect(p,r,**kw)["state"],"ANCHOR_UNRECONCILED")
    # TIMESTAMP START 2026-12-24T14:19:20-05:00 | REVISION R000077
    def retry_fixture(self):
        d,e=self.admit();self.stop_synthetic(d,e)
        self.now=1600.;self.cards["C1"]["observed"]=self.now
        self.obs["observed"]=self.now;self.obs["receipt_id"]="obs2"
        self.b.record_observation("Coordinator","native1","Hermes")
        proof={"parent":d,"classification":"A","receipt":"a"*64,"new_evidence":"c"*64,"observed":self.now,
               "worker_stopped":True,"model_request_stopped":True,"never_invoked":True,"no_result":True,
               "no_external_effect":True,"health_changed":True,"priority_clear":True}
        return d,e,proof
    def retry(self,parent,proof,card="C1",**kw):
        return self.b.admit_linked_retry("Coordinator",parent,proof,"standing-grant",card,1,self.quota,self.board,**kw)
    def test_linked_retry_one_fresh_ticket_and_no_refund(self):
        parent,ep,p=self.retry_fixture();child,new_epoch=self.retry(parent,p)
        self.assertNotEqual(parent,child);self.assertGreater(new_epoch,ep);self.assertEqual(self.n("standing_attempts"),1)
        self.assertEqual(self.n("standing_retries"),1);self.assertEqual(self.n("claims"),2)
        self.assertEqual(self.b.db.execute("SELECT remaining FROM grants").fetchone()[0],2)
        self.b.begin_dispatch("Coordinator",child,new_epoch,scope=self.scope,board=self.board)
        self.assertTrue(self.b.dispatch_permitted("Coordinator",child,new_epoch,scope=self.scope,board=self.board))
        self.stop_synthetic(child,new_epoch)
        self.now=1610.;self.cards["C1"]["observed"]=self.now;p["observed"]=self.now
        with self.assertRaises(Refusal):self.retry(parent,p)
        p["parent"]=child
        with self.assertRaises(Refusal):self.retry(child,p)
    def test_orphan_model_request_not_proven_stopped(self):
        parent,_,p=self.retry_fixture();p["classification"]="B";p["never_invoked"]=False;p["model_request_stopped"]=False
        with self.assertRaises(Refusal):self.retry(parent,p)
        self.assertEqual(self.n("standing_retries"),0)
    def test_durable_result_no_regenerate(self):
        parent,_,p=self.retry_fixture();p["no_result"]=False
        with self.assertRaises(Refusal):self.retry(parent,p)
        self.assertEqual(self.n("claims"),1)
    def test_copied_card_retry_hijack(self):
        parent,_,p=self.retry_fixture();self.enroll_other("C2","The flower blooms.")
        with self.assertRaises(Refusal):self.retry(parent,p,card="C2")
        self.assertEqual(self.n("standing_retries"),0)
    def test_revoked_or_changed_before_retry(self):
        parent,_,p=self.retry_fixture();self.revoked=True
        with self.assertRaises(Refusal):self.retry(parent,p)
        self.revoked=False;self.cards["C1"]["list"]="other"
        with self.assertRaises(Refusal):self.retry(parent,p)
    def test_retry_atomic_rollback_task_stays_stuck(self):
        parent,_,p=self.retry_fixture()
        def fault(stage):
            if stage=="outbox":raise RuntimeError("synthetic rollback")
        with self.assertRaises(RuntimeError):self.retry(parent,p,fault=fault)
        self.assertEqual(self.b.task("C1")["state"],"Stuck");self.assertEqual(self.n("standing_retries"),0)
        self.assertEqual(self.b.db.execute("SELECT remaining FROM grants").fetchone()[0],3)
    def test_retry_evidence_unverified_or_no_new_health(self):
        parent,_,p=self.retry_fixture();p["health_changed"]=False
        with self.assertRaises(Refusal):self.retry(parent,p)
        p["health_changed"]=True;self.b.verify_retry_evidence=lambda _:False
        with self.assertRaises(Refusal):self.retry(parent,p)
    def test_retry_anchor_tamper_detected(self):
        parent,_,p=self.retry_fixture();self.retry(parent,p)
        a=Anchor(self.b,"synthetic-retry");x=a.stage(None,bootstrap_verified=True);a.acknowledge(x,verify_effects=lambda _:True)
        self.assertIn("standing_retries",x["parts"]);self.b.db.execute("UPDATE standing_retries SET at=at-1");self.assertFalse(a.verify(x))
    # TIMESTAMP END 2026-12-24T14:19:20-05:00 | REVISION R000077
    # TIMESTAMP START 2026-12-24T14:24:58-05:00 | REVISION R000079
    def test_sleep_expired_grant_not_revived_by_monotonic(self):
        parent,ep,p=self.retry_fixture();old_mono=self.mono
        self.now=2001.;self.cards["C1"]["observed"]=self.now;p["observed"]=self.now
        self.assertEqual(self.mono,old_mono)
        with self.assertRaises(Refusal):self.retry(parent,p)
        self.assertEqual(self.n("standing_retries"),0)
    # TIMESTAMP END 2026-12-24T14:24:58-05:00 | REVISION R000079
# TIMESTAMP END 2026-12-24T14:05:19-05:00 | REVISION R000074
# TIMESTAMP END 2026-12-24T15:35:20-05:00 | REVISION R000092
