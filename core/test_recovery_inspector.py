# TIMESTAMP START 2026-12-24T15:35:20-05:00 | REVISION R000092
import os
# TIMESTAMP START 2026-12-24T13:48:01-05:00 | REVISION R000071
import copy
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from anchor import Anchor,SyntheticAppendOnly
from broker import Broker
from recovery_inspector import inspect,locked_inspect
from process_fence import KernelLease
import test_route_budget

@unittest.skipUnless(os.name=='posix','native Windows adapter not yet verified')
class RecoveryTests(unittest.TestCase):
    def setUp(self):
        self.f=test_route_budget.RouteBudgetTests()
        self.f.setUp()
        self.b=self.f.b
        self.db=Path(self.f.tmp.name,"fixture.sqlite").resolve()
        self.a=Anchor(self.b,"inspect-fixture")
        self.store=SyntheticAppendOnly();self.current=None
        self.sync()
        self.kw={"generation":"inspect-fixture","now":100,"worker_ready":True,"anchor_reachable":True,
                 "exclusive_owner":True,"board_consistent":True,"terminal_verified":True}
    def tearDown(self):self.f.tearDown()
    def sync(self):
        self.current=self.store.put(self.a.stage(self.current,bootstrap_verified=self.current is None))
        self.a.acknowledge(self.current,verify_effects=lambda x:True)
    def check(self,**over):
        kw=dict(self.kw,**over)
        return inspect(self.db,self.current,**kw)
    def test_boot_and_wrong_anchor_precedence(self):
        self.assertEqual(self.check(worker_ready=False)["state"],"BOOT_DEFERRED")
        self.assertEqual(self.check(anchor_reachable=False)["state"],"BOOT_DEFERRED")
        self.f.admit()
        self.assertEqual(self.check()["state"],"ANCHOR_UNRECONCILED")
    def test_ambiguous_ticket_survives_restart_and_expiry(self):
        d,e=self.f.admit();self.sync()
        self.b.begin_dispatch("Coordinator",d,e,scope=self.f.scope,board=self.f.board);self.sync()
        self.b.consume_egress("Coordinator",d,e,scope=self.f.scope,board=self.f.board);self.sync()
        self.assertEqual(self.check(now=500)["state"],"AMBIGUOUS_TICKET")
        self.assertEqual(self.b.claim(d)["active"],1)
        self.assertEqual(self.b.db.execute("SELECT capacity_floor FROM route_observations").fetchone()[0],1)
    def test_owner_conflict_and_expired_lease(self):
        self.f.admit();self.sync()
        self.assertEqual(self.check(board_consistent=False,now=500)["state"],"OWNER_CONFLICT_OR_UNVERIFIED")
        self.assertEqual(self.check(now=500)["state"],"EXPIRED_LEASE_RECONCILE")
    def test_terminal_needs_actual_readback(self):
        self.b.db.execute("UPDATE tasks SET state='Done'")
        self.sync()
        self.assertEqual(self.check(terminal_verified=False)["state"],"TERMINAL_READBACK_REQUIRED")
        self.assertEqual(self.check()["state"],"VERIFIED_TERMINAL")
    def test_read_only_does_not_mutate_and_competing_lock(self):
        initial=self.a.capture()
        lockpath=Path(self.f.tmp.name,"coord.lock")
        owner=KernelLease(lockpath);owner.acquire("inspect-fixture")
        try:
            kw={k:v for k,v in self.kw.items() if k!="exclusive_owner"}
            self.assertEqual(locked_inspect(self.db,self.current,lockpath=lockpath,**kw)["state"],"COORDINATOR_BUSY")
        finally:owner.release()
        self.assertEqual(locked_inspect(self.db,self.current,lockpath=lockpath,**kw)["state"],"WAITING_FOR_EXACT_AUTHORITY")
        self.assertEqual(initial,self.a.capture())
    def test_actual_wal_committed_child_crash_sees_new_state(self):
        # Parent SQLite keeps WAL alive. Abrupt child exits AFTER COMMIT.
        self.b.db.execute("PRAGMA journal_mode=WAL")
        code="import sqlite3,os,sys;c=sqlite3.connect(sys.argv[1]);c.execute(\"UPDATE tasks SET state='Done'\");c.commit();os._exit(71)"
        p=subprocess.run([sys.executable,"-B","-c",code,str(self.db)])
        self.assertEqual(p.returncode,71)
        self.assertTrue(Path(str(self.db)+"-wal").exists())
        self.assertEqual(self.check()["state"],"ANCHOR_UNRECONCILED")
        self.sync()
        self.assertEqual(self.check()["state"],"VERIFIED_TERMINAL")
# TIMESTAMP END 2026-12-24T13:48:01-05:00 | REVISION R000071
# TIMESTAMP END 2026-12-24T15:35:20-05:00 | REVISION R000092
