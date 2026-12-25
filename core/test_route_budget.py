# TIMESTAMP START 2026-12-24T15:35:20-05:00 | REVISION R000092
# TIMESTAMP START 2026-12-24T13:13:48-05:00 | REVISION R000063
import copy
import tempfile
from pathlib import Path
import unittest
from broker import Refusal
from adapters import scope_digest
from route_budget import RouteAuthorityBroker

class RouteBudgetTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.now=100;self.mono=1
        self.scope={"target":"P","template":"test","input_ids":[],"tools":[],"destinations":[],"cost_tier":"free"}
        self.grant={"id":"grant-one","worker":"Hermes","units":2,"expires":160,"cost_tier":"free"}
        self.board={"snapshot":"A"}
        self.obs={"receipt_id":"native-1","grant_id":"grant-one","worker":"Hermes","route_id":"local-a","pool_id":"pool-a","window_id":"win-a","window_end":180,
                  "observed":100,"remaining_units":2,"unit":"bounded-invocation","billing_mode":"local","metered_enabled":False,"config_digest":"a"*64}
        self.trusted=copy.deepcopy(self.obs)
        self.envelope={"envelope_id":"E1","issuer_id":"OWNER","source":"verified_owner_chat","source_receipt":"MSG1",
            "card":"C1","revision":1,"scope_hash":scope_digest(self.scope),"not_before":90,"expires":150,"worker":"Hermes"}
        self.b=RouteAuthorityBroker(Path(self.tmp.name)/"fixture.sqlite",lambda:self.now,lambda:self.mono,"boot-a",
            lambda e:True,lambda g:True,lambda:True,lambda *args:True,lambda s:True,
            read_route=lambda gid,worker:self.obs,verify_route=lambda r:r==self.trusted)
        self.b.enroll("Coordinator","C1","P","Hermes","Codex","sender",scope_digest(self.scope),"bounded-invocation",verified_owner=True)
        # TIMESTAMP START 2026-12-24T13:17:49-05:00 | REVISION R000064
        self.b.record_observation("Coordinator","grant-one","Hermes")
        # TIMESTAMP END 2026-12-24T13:17:49-05:00 | REVISION R000064
    def tearDown(self):
        self.b.db.close();self.tmp.cleanup()
    def attest(self,**updates):
        self.obs.update(updates);self.trusted=copy.deepcopy(self.obs)
    def admit(self):
        return self.b.admit("Coordinator","C1",1,"Hermes",self.scope,self.envelope,self.grant,self.board,seconds=30)
    def allowed(self,d,e):
        return self.b.dispatch_permitted("Coordinator",d,e,scope=self.scope,board=self.board)
    def test_exact_fresh_route(self):
        d,e=self.admit()
        self.b.begin_dispatch("Coordinator",d,e,scope=self.scope,board=self.board)
        self.assertTrue(self.allowed(d,e))
        self.attest(remaining_units=0)
        self.assertFalse(self.allowed(d,e))
    def test_meter_and_unknown_or_forged_never_admitted(self):
        for delta in ({"metered_enabled":True},{"billing_mode":"metered"},{"remaining_units":None},{"remaining_units":1},{"observed":65},{"unit":"tokens"}):
            self.obs=copy.deepcopy(self.trusted)
            original=copy.deepcopy(self.obs)
            self.attest(**delta)
            with self.assertRaises(Refusal):self.admit()
            self.trusted=original;self.obs=copy.deepcopy(original)
        self.obs["config_digest"]="b"*64
        with self.assertRaises(Refusal):self.admit()
        self.assertEqual(self.b.db.execute("SELECT count(*) FROM route_grants").fetchone()[0],0)
    def test_route_change_during_claim(self):
        d,e=self.admit()
        self.b.begin_dispatch("Coordinator",d,e,scope=self.scope,board=self.board)
        self.attest(config_digest="b"*64)
        self.assertFalse(self.allowed(d,e))
    def test_shared_pool_alias_denied(self):
        self.admit()
        scope=dict(self.scope,target="Q")
        self.b.enroll("Coordinator","C2","Q","Hermes","Codex","sender",scope_digest(scope),"bounded-invocation",verified_owner=True)
        env=dict(self.envelope,envelope_id="E2",card="C2",scope_hash=scope_digest(scope))
        grant=dict(self.grant,id="grant-alias")
        self.attest(grant_id="grant-alias",route_id="local-b")
        with self.assertRaises(Refusal):self.b.admit("Coordinator","C2",1,"Hermes",scope,env,grant,self.board,seconds=30)
        self.assertEqual(self.b.db.execute("SELECT count(*) FROM route_grants").fetchone()[0],1)
    def test_atomic_route_and_grant_rollback(self):
        with self.assertRaises(RuntimeError):
            self.b.admit("Coordinator","C1",1,"Hermes",self.scope,self.envelope,self.grant,self.board,seconds=30,
                         fault=lambda step:(_ for _ in ()).throw(RuntimeError()) if step=="debit" else None)
        self.assertEqual(self.b.db.execute("SELECT count(*) FROM route_grants").fetchone()[0],0)
        self.assertEqual(self.b.db.execute("SELECT count(*) FROM grants").fetchone()[0],0)
    # TIMESTAMP START 2026-12-24T13:17:49-05:00 | REVISION R000064
    def test_zero_balance_persisted_replay_cannot_restore(self):
        older=copy.deepcopy(self.obs)
        self.now=101
        self.attest(observed=101,receipt_id="native-2",remaining_units=0)
        self.assertEqual(self.b.record_observation("Coordinator","grant-one","Hermes"),0)
        self.obs=older;self.trusted=copy.deepcopy(older)
        with self.assertRaises(Refusal):self.b.record_observation("Coordinator","grant-one","Hermes")
        with self.assertRaises(Refusal):self.admit()
        self.now=102
        self.attest(observed=102,receipt_id="native-3",remaining_units=2)
        self.assertEqual(self.b.record_observation("Coordinator","grant-one","Hermes"),0)
        with self.assertRaises(Refusal):self.admit()
    def test_historical_receipt_id_cannot_be_reissued(self):
        self.now=101
        self.attest(observed=101,receipt_id="native-2",remaining_units=1)
        self.b.record_observation("Coordinator","grant-one","Hermes")
        self.now=102
        self.attest(observed=102,receipt_id="native-1",remaining_units=2)
        with self.assertRaises(Refusal):self.b.record_observation("Coordinator","grant-one","Hermes")
        self.assertEqual(self.b.db.execute("SELECT capacity_floor FROM route_observations").fetchone()[0],1)
    def test_one_shot_egress_no_implicit_refund(self):
        d,e=self.admit()
        self.b.begin_dispatch("Coordinator",d,e,scope=self.scope,board=self.board)
        ticket=self.b.consume_egress("Coordinator",d,e,scope=self.scope,board=self.board)
        self.assertEqual(len(ticket),64)
        self.assertFalse(self.allowed(d,e))
        with self.assertRaises(Refusal):self.b.consume_egress("Coordinator",d,e,scope=self.scope,board=self.board)
        self.assertEqual(self.b.db.execute("SELECT capacity_floor FROM route_observations").fetchone()[0],1)
        self.assertEqual(self.b.db.execute("SELECT count(*) FROM route_egress").fetchone()[0],1)
    def test_same_pool_active_even_same_grant(self):
        self.admit()
        scope=dict(self.scope,target="Q")
        self.b.enroll("Coordinator","C2","Q","Hermes","Codex","sender",scope_digest(scope),"bounded-invocation",verified_owner=True)
        env=dict(self.envelope,envelope_id="E2",card="C2",scope_hash=scope_digest(scope))
        with self.assertRaises(Refusal):self.b.admit("Coordinator","C2",1,"Hermes",scope,env,self.grant,self.board,seconds=30)
        self.assertEqual(self.b.db.execute("SELECT count(*) FROM intents").fetchone()[0],1)
    # TIMESTAMP END 2026-12-24T13:17:49-05:00 | REVISION R000064
    # TIMESTAMP START 2026-12-24T13:21:25-05:00 | REVISION R000065
    def test_anchor_covers_route_and_ticket(self):
        from anchor import Anchor, SyntheticAppendOnly, FULL_TABLES
        a=Anchor(self.b,"route-shadow");outside=SyntheticAppendOnly()
        first=outside.put(a.stage(None,bootstrap_verified=True))
        a.acknowledge(first,verify_effects=lambda r:True)
        self.assertEqual(set(first["parts"]),set(FULL_TABLES))
        self.assertTrue(a.verify(first))
        d,e=self.admit()
        self.assertFalse(a.verify(first))
        second=outside.put(a.stage(first))
        a.acknowledge(second,verify_effects=lambda r:True)
        self.assertTrue(a.verify(second))
        self.b.begin_dispatch("Coordinator",d,e,scope=self.scope,board=self.board)
        third=outside.put(a.stage(second))
        a.acknowledge(third,verify_effects=lambda r:True)
        self.b.consume_egress("Coordinator",d,e,scope=self.scope,board=self.board)
        self.assertFalse(a.verify(third))
        fourth=outside.put(a.stage(third))
        a.acknowledge(fourth,verify_effects=lambda r:True)
        self.assertTrue(a.verify(fourth))
        self.assertNotEqual(third["parts"]["route_egress"],fourth["parts"]["route_egress"])
        self.b.db.execute("UPDATE route_observations SET capacity_floor=2")
        self.assertFalse(a.verify(fourth))
    # TIMESTAMP END 2026-12-24T13:21:25-05:00 | REVISION R000065
    # TIMESTAMP START 2026-12-24T13:23:34-05:00 | REVISION R000066
    def prepared(self):
        from anchor import Anchor,SyntheticAppendOnly
        a=Anchor(self.b,"final-permit")
        external=SyntheticAppendOnly()
        current=[None]
        def commit():
            current[0]=external.put(a.stage(current[0],bootstrap_verified=current[0] is None))
            a.acknowledge(current[0],verify_effects=lambda r:True)
        commit()
        self.b.verify_anchor=lambda:a.verify(current[0])
        d,e=self.admit();commit()
        self.b.begin_dispatch("Coordinator",d,e,scope=self.scope,board=self.board);commit()
        ticket=self.b.consume_egress("Coordinator",d,e,scope=self.scope,board=self.board)
        return d,e,ticket,commit
    def test_post_ticket_anchor_required_and_one_use(self):
        d,e,ticket,commit=self.prepared()
        self.assertFalse(self.b.transport_alive("Coordinator",d,e,ticket,scope=self.scope,board=self.board))
        commit()
        self.assertTrue(self.b.transport_alive("Coordinator",d,e,ticket,scope=self.scope,board=self.board))
        self.assertTrue(self.b.authorize_transport("Coordinator",d,e,ticket,scope=self.scope,board=self.board))
        with self.assertRaises(Refusal):self.b.authorize_transport("Coordinator",d,e,ticket,scope=self.scope,board=self.board)
        self.b.retire_transport("Coordinator",d)
        self.assertFalse(self.b.transport_alive("Coordinator",d,e,ticket,scope=self.scope,board=self.board))
    def test_restart_cannot_reconstruct_permit(self):
        d,e,ticket,commit=self.prepared();commit()
        other=RouteAuthorityBroker(self.b.db.execute("PRAGMA database_list").fetchone()[2],
            lambda:self.now,lambda:self.mono,"boot-a",lambda e:True,lambda g:True,lambda:True,lambda *a:True,lambda s:True,
            read_route=lambda *a:self.obs,verify_route=lambda r:r==self.trusted)
        try:
            with self.assertRaises(Refusal):other.authorize_transport("Coordinator",d,e,ticket,scope=self.scope,board=self.board)
            self.assertEqual(other.claim(d)["active"],1)
        finally:other.db.close()
    def test_failed_final_check_burns_memory_permit(self):
        d,e,ticket,commit=self.prepared()
        with self.assertRaises(Refusal):self.b.authorize_transport("Coordinator",d,e,ticket,scope=self.scope,board=self.board)
        commit()
        with self.assertRaises(Refusal):self.b.authorize_transport("Coordinator",d,e,ticket,scope=self.scope,board=self.board)
    # TIMESTAMP END 2026-12-24T13:23:34-05:00 | REVISION R000066
# TIMESTAMP END 2026-12-24T13:13:48-05:00 | REVISION R000063
# TIMESTAMP END 2026-12-24T15:35:20-05:00 | REVISION R000092
