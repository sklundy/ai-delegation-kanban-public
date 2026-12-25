# TIMESTAMP START 2026-12-24T15:35:20-05:00 | REVISION R000092
# TIMESTAMP START 2026-12-24T10:56:39-05:00 | REVISION R000049
import tempfile
import threading
import unittest
from pathlib import Path
from broker import Broker, Refusal

class TestBroker(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.path=Path(self.tmp.name)/"synthetic.db"
        self.now=1000
        self.b=Broker(self.path,lambda:self.now)
    def tearDown(self):
        self.b.db.close();self.tmp.cleanup()
    def add(self,card="C1",target="P1",worker="Hermes",**kw):
        self.b.enroll("Coordinator",card,target,worker,"Codex","SENDER1","a"*64,"items",
                      verified_owner=True,**kw)
    def reserve(self,card="C1",worker="Hermes",seconds=600):
        return self.b.reserve("Coordinator",card,1,worker,quota_verified=True,scope_verified=True,seconds=seconds)
    def start(self,**kw):
        self.add(**kw);d,e=self.reserve()
        self.b.begin_dispatch("Coordinator",d,e)
        self.b.acknowledge_job("Coordinator",d,e,"JOB1",native_receipt_verified=True)
        return d,e
    def event(self,d,e,state="Working",event="EV1",**kw):
        p=dict(checkpoint="CP1",observed=self.now,progress=1,total=5,evidence_verified=True)
        p.update(kw);return self.b.event("Hermes",d,e,"JOB1",event,state,**p)
    def deliver(self):
        for r in self.b.pending():
            self.b.begin_delivery("Coordinator",r["seq"],destination_verified=True,expected_state_verified=True)
            self.b.ack_delivery("Coordinator",r["seq"],f"ACK{r['seq']}",readback_verified=True)
    def stopped(self,d,e):
        self.b.reconcile_stopped("Coordinator",d,e,stopped_verified=True,side_effects_reconciled=True)
    def test_tracking_never_dispatch(self):
        self.add(tracking=True)
        with self.assertRaises(Refusal): self.reserve()
    def test_unverified_owner(self):
        with self.assertRaises(Refusal):
            self.b.enroll("Coordinator","C1","P1","Hermes","Codex","S1","a"*64,"items")
    def test_no_quota_or_scope(self):
        self.add()
        with self.assertRaises(Refusal): self.b.reserve("Coordinator","C1",1,"Hermes")
    def test_single_target_no_duplicate_even_expired(self):
        self.add();self.add("C2");d,e=self.reserve(seconds=1);self.now+=2
        with self.assertRaises(Refusal): self.reserve("C2")
        self.stopped(d,e)
        d2,e2=self.reserve("C2");self.assertGreater(e2,e)
    def test_distinct_targets_parallel(self):
        self.add();self.add("C2","P2")
        self.assertNotEqual(self.reserve()[0],self.reserve("C2")[0])
    def test_dispatch_uncertainty_restart(self):
        self.add();d,e=self.reserve();self.b.begin_dispatch("Coordinator",d,e)
        self.b.db.close();self.b=Broker(self.path,lambda:self.now)
        with self.assertRaises(Refusal): self.b.begin_dispatch("Coordinator",d,e)
        with self.assertRaises(Refusal): self.b.requeue("Coordinator","C1",1,verified_owner=True,material_change=True)
    def test_ack_requires_native_evidence(self):
        self.add();d,e=self.reserve();self.b.begin_dispatch("Coordinator",d,e)
        with self.assertRaises(Refusal): self.b.acknowledge_job("Coordinator",d,e,"JOB1")
    def test_duplicate_ack_and_event(self):
        d,e=self.start()
        self.assertEqual(self.b.acknowledge_job("Coordinator",d,e,"JOB1",native_receipt_verified=True),"duplicate")
        self.assertEqual(self.event(d,e),"accepted");self.assertEqual(self.event(d,e),"duplicate")
        self.assertEqual(len(self.b.pending()),4)
    def test_event_replay_conflict(self):
        d,e=self.start();self.event(d,e)
        with self.assertRaises(Refusal): self.event(d,e,progress=2)
    def test_wrong_worker_or_native_job(self):
        d,e=self.start()
        with self.assertRaises(Refusal):
            self.b.event("Gemini",d,e,"JOB1","EV1","Working",checkpoint="CP",observed=self.now,evidence_verified=True)
        with self.assertRaises(Refusal):
            self.b.event("Hermes",d,e,"JOB2","EV1","Working",checkpoint="CP",observed=self.now,evidence_verified=True)
    def test_no_invented_progress(self):
        d,e=self.start()
        for v,n in [(6,5),(True,5),(-1,5),(1,None),(0,0)]:
            with self.assertRaises(Refusal): self.event(d,e,progress=v,total=n)
        self.event(d,e,progress=None,total=None)
        self.assertIsNone(self.b.task("C1")["progress"])
    def test_out_of_order_or_regressing_progress(self):
        d,e=self.start();self.event(d,e,progress=2)
        self.assertEqual(self.event(d,e,event="EV2",progress=3),"quarantined")
        self.now+=1
        self.assertEqual(self.event(d,e,event="EV3",progress=1),"quarantined")
        self.assertEqual(self.event(d,e,event="EV4",total=6,progress=3),"quarantined")
        self.assertEqual(self.b.task("C1")["progress"],2)
        self.assertEqual(self.b.db.execute("SELECT count(*) FROM events WHERE disposition='quarantined'").fetchone()[0],3)
    def test_stuck_routes_exact_commander(self):
        d,e=self.start();self.event(d,e,state="Stuck",blocker="PERMISSION")
        p=self.b.pending()
        self.assertEqual(p[-1]["recipient"],"Codex:SENDER1")
        self.assertIn("PERMISSION",p[-1]["payload"])
        with self.assertRaises(Refusal): self.event(d,e,event="EV2")
    def test_worker_never_done(self):
        d,e=self.start()
        with self.assertRaises(Refusal): self.event(d,e,state="Done")
    def test_expired_worker_and_unverified_stop(self):
        d,e=self.start();self.now+=601
        with self.assertRaises(Refusal): self.event(d,e)
        with self.assertRaises(Refusal): self.b.reconcile_stopped("Coordinator",d,e,stopped_verified=True)
        self.stopped(d,e)
    def test_owner_pause_fences_event(self):
        d,e=self.start();self.b.override("Coordinator","C1",1,"Paused",verified_owner=True)
        with self.assertRaises(Refusal): self.event(d,e)
        self.stopped(d,e);self.deliver()
        self.b.requeue("Coordinator","C1",1,verified_owner=True,material_change=True)
        self.assertEqual(self.b.task("C1")["revision"],2)
        with self.assertRaises(Refusal): self.event(d,e)
    def test_uncertain_outbox_never_resend(self):
        d,e=self.start();p=self.b.pending();seq=p[0]["seq"]
        self.b.begin_delivery("Coordinator",seq,destination_verified=True,expected_state_verified=True)
        self.b.db.close();self.b=Broker(self.path,lambda:self.now)
        with self.assertRaises(Refusal): self.b.begin_delivery("Coordinator",seq,destination_verified=True,expected_state_verified=True)
        # Commander notification advances independently of uncertain Trello write.
        self.b.begin_delivery("Coordinator",p[1]["seq"],destination_verified=True,expected_state_verified=True)
        self.b.ack_delivery("Coordinator",p[1]["seq"],"CM1",readback_verified=True)
        with self.assertRaises(Refusal): self.b.ack_delivery("Coordinator",seq,"R1")
        self.b.ack_delivery("Coordinator",seq,"R1",readback_verified=True)
        self.assertEqual(self.b.ack_delivery("Coordinator",seq,"R1",readback_verified=True),"duplicate")
        with self.assertRaises(Refusal): self.b.ack_delivery("Coordinator",seq,"R2",readback_verified=True)
    def test_review_then_verified_release(self):
        d,e=self.start(release_required=True);self.event(d,e,state="Review",progress=5)
        with self.assertRaises(Refusal): self.b.verify_done("Coordinator","C1",1,acceptance_verified=True,hosted_verified=True)
        self.stopped(d,e)
        with self.assertRaises(Refusal): self.b.verify_done("Coordinator","C1",1,acceptance_verified=True,hosted_verified=True)
        self.deliver()
        with self.assertRaises(Refusal): self.b.verify_done("Coordinator","C1",1,acceptance_verified=True)
        self.b.verify_done("Coordinator","C1",1,acceptance_verified=True,hosted_verified=True)
        self.assertEqual(self.b.task("C1")["state"],"Done")
    def test_late_terminal_evidence_quarantined(self):
        d,e=self.start();self.now+=601
        self.assertEqual(self.event(d,e,state="Review",progress=5),"quarantined")
        self.assertEqual(self.b.task("C1")["state"],"Started")
        self.assertEqual(len(self.b.stop_requests("Coordinator")),1)
        self.assertEqual(self.b.db.execute("SELECT disposition FROM events WHERE event='EV1'").fetchone()[0],"quarantined")
        with self.assertRaises(Refusal): self.reserve()
    def test_cancel_race_late_native_id(self):
        self.add();d,e=self.reserve();self.b.begin_dispatch("Coordinator",d,e)
        self.assertTrue(self.b.dispatch_permitted("Coordinator",d,e))
        self.b.override("Coordinator","C1",1,"Cancelled",verified_owner=True)
        self.assertFalse(self.b.dispatch_permitted("Coordinator",d,e))
        self.assertEqual(self.b.acknowledge_job("Coordinator",d,e,"JOB1",native_receipt_verified=True),"quarantined")
        req=self.b.stop_requests("Coordinator")
        self.assertEqual(req[0]["native_job"],"JOB1")
        self.assertEqual(self.b.task("C1")["state"],"Cancelled")
        self.stopped(d,e)
        self.assertEqual(self.b.stop_requests("Coordinator"),[])
    def test_absent_write_proof_only_then_superseded(self):
        d,e=self.start();seq=self.b.pending()[0]["seq"]
        self.b.begin_delivery("Coordinator",seq,destination_verified=True,expected_state_verified=True)
        self.b.override("Coordinator","C1",1,"Cancelled",verified_owner=True)
        with self.assertRaises(Refusal):
            self.b.reconcile_absent_delivery("Coordinator",seq,"PROOF",absence_verified=True)
        self.assertEqual(self.b.reconcile_absent_delivery("Coordinator",seq,"PROOF",absence_verified=True,request_settled=True),"superseded")
        self.deliver();self.assertFalse(self.b.pending())
    def test_only_one_corrected_delivery_retry(self):
        d,e=self.start();seq=self.b.pending()[0]["seq"]
        self.b.begin_delivery("Coordinator",seq,destination_verified=True,expected_state_verified=True)
        with self.assertRaises(Refusal):
            self.b.reconcile_absent_delivery("Coordinator",seq,"PROOF",absence_verified=True,request_settled=True)
        self.assertEqual(self.b.reconcile_absent_delivery("Coordinator",seq,"PROOF",absence_verified=True,request_settled=True,corrected_retry=True),"retry_pending")
        self.b.begin_delivery("Coordinator",seq,destination_verified=True,expected_state_verified=True)
        with self.assertRaises(Refusal):
            self.b.reconcile_absent_delivery("Coordinator",seq,"PROOF2",absence_verified=True,request_settled=True,corrected_retry=True)
    def test_pause_does_not_replay_old_unsent_board_updates(self):
        d,e=self.start();self.event(d,e)
        self.assertEqual(self.b.override("Coordinator","C1",1,"Paused",verified_owner=True),"accepted")
        self.assertEqual(self.b.override("Coordinator","C1",1,"Paused",verified_owner=True),"duplicate")
        self.assertEqual(len(self.b.pending()),2)
        self.assertTrue(all("Paused" in r["payload"] for r in self.b.pending()))
    def test_crash_provider_job_reconciles_via_verified_native_receipt(self):
        self.add();d,e=self.reserve();self.b.begin_dispatch("Coordinator",d,e)
        self.b.db.close();self.b=Broker(self.path,lambda:self.now)
        with self.assertRaises(Refusal): self.b.begin_dispatch("Coordinator",d,e)
        self.assertEqual(self.b.acknowledge_job("Coordinator",d,e,"JOB1",native_receipt_verified=True),"accepted")
        self.assertEqual(self.b.claim(d)["native_job"],"JOB1")
    def test_native_identity_reuse_rejected(self):
        d,e=self.start();self.add("C2","P2");d2,e2=self.reserve("C2")
        self.b.begin_dispatch("Coordinator",d2,e2)
        with self.assertRaises(Refusal): self.b.acknowledge_job("Coordinator",d2,e2,"JOB1",native_receipt_verified=True)
    def test_new_revision_requires_verified_material_action(self):
        d,e=self.start();self.event(d,e,state="Stuck",blocker="QUOTA");self.stopped(d,e);self.deliver()
        with self.assertRaises(Refusal):self.b.requeue("Coordinator","C1",1,verified_owner=True,material_change=False)
        self.b.requeue("Coordinator","C1",1,verified_owner=True,material_change=True)
        d2,e2=self.b.reserve("Coordinator","C1",2,"Hermes",quota_verified=True,scope_verified=True)
        self.assertGreater(e2,e);self.assertNotEqual(d2,d)
    def test_two_connections_race_single_writer(self):
        self.add();self.add("C2")
        barrier=threading.Barrier(2);out=[]
        def race(card):
            b=Broker(self.path,lambda:self.now)
            try:
                barrier.wait(timeout=3)
                b.reserve("Coordinator",card,1,"Hermes",quota_verified=True,scope_verified=True)
                out.append("claimed")
            except Refusal: out.append("blocked")
            finally: b.db.close()
        a=threading.Thread(target=race,args=("C1",));c=threading.Thread(target=race,args=("C2",))
        a.start();c.start();a.join(5);c.join(5)
        self.assertEqual(sorted(out),["blocked","claimed"])
        self.assertEqual(self.b.db.execute("SELECT count(*) FROM claims WHERE active=1").fetchone()[0],1)
    def test_fallback_revision_requires_scope_and_reconciliation(self):
        d,e=self.start();self.event(d,e,state="Stuck",blocker="QUOTA")
        with self.assertRaises(Refusal):
            self.b.requeue("Coordinator","C1",1,verified_owner=True,material_change=True,new_worker="Antigravity")
        self.stopped(d,e);self.deliver()
        self.b.requeue("Coordinator","C1",1,verified_owner=True,material_change=True,new_worker="Antigravity",new_scope_hash="b"*64)
        with self.assertRaises(Refusal):
            self.b.reserve("Coordinator","C1",2,"Hermes",scope_verified=True,quota_verified=True)
        d2,e2=self.b.reserve("Coordinator","C1",2,"Antigravity",scope_verified=True,quota_verified=True)
        self.assertEqual(self.b.claim(d2)["worker"],"Antigravity");self.assertGreater(e2,e)
    def test_safe_fields_reject_payloads(self):
        d,e=self.start()
        with self.assertRaises(Refusal): self.event(d,e,checkpoint="private contents with spaces")
    def test_noncoordinator_cannot_enroll_or_deliver(self):
        with self.assertRaises(Refusal): self.b.enroll("Hermes","C1","P1","Hermes","Codex","S1","a"*64,"items",verified_owner=True)
        d,e=self.start()
        with self.assertRaises(Refusal): self.b.begin_delivery("Hermes",1,destination_verified=True,expected_state_verified=True)
if __name__=="__main__": unittest.main()
# TIMESTAMP END 2026-12-24T10:56:39-05:00 | REVISION R000049
# TIMESTAMP END 2026-12-24T15:35:20-05:00 | REVISION R000092
