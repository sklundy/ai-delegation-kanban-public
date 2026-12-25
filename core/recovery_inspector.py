# TIMESTAMP START 2026-12-24T15:35:20-05:00 | REVISION R000092
# TIMESTAMP START 2026-12-24T13:48:01-05:00 | REVISION R000071
"""Synchronous fail-closed read-only recovery classification.
Never dispatch, refund, unpause, start a daemon or repair a database.
Trusted coordinator supplies current external/worker/owner facts and uses the
same exclusive coordinator lock as all writers. Lack of this contract blocks.
"""
import json,sqlite3,time,stat
from pathlib import Path
# TIMESTAMP START 2026-12-24T14:05:19-05:00 | REVISION R000074
from anchor import Anchor,TABLES,ROUTE_TABLES,FULL_TABLES,STANDING_TABLES,STANDING_FULL_TABLES,anchor_table_scope,PREFERENCE_TABLES
# TIMESTAMP END 2026-12-24T14:05:19-05:00 | REVISION R000074
from broker import digest,serial,Refusal,require
from process_fence import KernelLease

def inspect(db,external,*,generation,now,worker_ready,anchor_reachable,exclusive_owner,board_consistent,terminal_verified):
    result={"state":"BOOT_DEFERRED","admit":False,"writes":0}
    if not all(x is True for x in (worker_ready,anchor_reachable,exclusive_owner)):
        return result
    try:
        p=Path(db)
        require(p.is_absolute() and p.resolve(strict=True)==p and stat.S_ISREG(p.lstat().st_mode),"unverified ledger path")
        c=sqlite3.connect(p.as_uri()+"?mode=ro&immutable=0",uri=True,isolation_level=None,timeout=1)
        c.row_factory=sqlite3.Row
        try:
            c.execute("PRAGMA query_only=ON");c.execute("PRAGMA trusted_schema=OFF");c.execute("BEGIN")
            require(c.execute("PRAGMA quick_check(1)").fetchone()[0]=="ok","integrity check failed")
            names={r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            # TIMESTAMP START 2026-12-24T14:05:19-05:00 | REVISION R000074
            tables=anchor_table_scope(names)
            require(set(ROUTE_TABLES)<=set(tables),"strict route schema not verified")
            require(set(tables)<=names and {"anchor_state","clock_guard"}<=names,"strict recovery schema not verified")
            # TIMESTAMP END 2026-12-24T14:05:19-05:00 | REVISION R000074
            # TIMESTAMP START 2026-12-24T16:48:38-05:00 | REVISION R000106
            if set(PREFERENCE_TABLES)<=names:
                require(c.execute("""SELECT 1 FROM owner_preference_dispatch p LEFT JOIN claims c USING(dispatch) LEFT JOIN intents i USING(dispatch) WHERE c.dispatch IS NULL OR i.dispatch IS NULL LIMIT 1""").fetchone() is None,"orphaned preference dispatch stamp")
                require(c.execute("""SELECT 1 FROM claims c LEFT JOIN owner_preference_dispatch p USING(dispatch) WHERE p.dispatch IS NULL LIMIT 1""").fetchone() is None,"registered preference claim missing stamp")
            # TIMESTAMP END 2026-12-24T16:48:38-05:00 | REVISION R000106
            st=c.execute("SELECT * FROM anchor_state WHERE singleton=1").fetchone()
            require(st is not None and st["generation"]==generation,"ledger generation mismatch")
            tasks=[dict(r) for r in c.execute("SELECT state FROM tasks")]
            active=[dict(r) for r in c.execute("SELECT dispatch,expires,native_job,stop_requested,state FROM claims WHERE active=1")]
            outbox=[dict(r) for r in c.execute("SELECT status FROM outbox WHERE status NOT IN ('acked','superseded')")]
            result.update(active=len(active),pending=len(outbox),tasks=len(tasks),anchor_seq=st["seq"])
            high=c.execute("SELECT high FROM clock_guard WHERE singleton=1").fetchone()
            # TIMESTAMP START 2026-12-24T14:05:19-05:00 | REVISION R000074
            parts={table:digest(sorted(serial(dict(r)) for r in c.execute("SELECT * FROM "+table))) for table in tables}
            # TIMESTAMP END 2026-12-24T14:05:19-05:00 | REVISION R000074
            current=digest(parts)
            try:
                valid=(Anchor.validate(external) and external["generation"]==generation and external["seq"]==st["seq"]
                       # TIMESTAMP START 2026-12-24T14:05:19-05:00 | REVISION R000074
                       and set(external["parts"])==set(tables)
                       # TIMESTAMP END 2026-12-24T14:05:19-05:00 | REVISION R000074
                       and st["pending"] is None and external==json.loads(st["confirmed"])
                       and external["state_digest"]==current and (external["wall_high"] is None or high is not None and high[0]>=external["wall_high"]))
            except (Refusal,TypeError,ValueError,KeyError):valid=False
            if not valid:result["state"]="ANCHOR_UNRECONCILED";return result
            if high is not None and now<high[0]:result["state"]="CLOCK_ROLLBACK";return result
            ambiguous=any(x["native_job"] is None and c.execute("SELECT 1 FROM route_egress WHERE dispatch=?",(x["dispatch"],)).fetchone() for x in active)
            if ambiguous:result["state"]="AMBIGUOUS_TICKET";return result
            if board_consistent is not True:result["state"]="OWNER_CONFLICT_OR_UNVERIFIED";return result
            if any(now>=x["expires"] for x in active):result["state"]="EXPIRED_LEASE_RECONCILE";return result
            if c.execute("SELECT stopped FROM stop_switch WHERE singleton=1").fetchone()[0] or any(x["stop_requested"] for x in active):
                result["state"]="STOPPED_RECONCILE";return result
            if active:result["state"]="NATIVE_EFFECT_RECONCILE";return result
            if any(x["status"]=="inflight" for x in outbox):result["state"]="DELIVERY_UNCERTAIN";return result
            if outbox:result["state"]="PENDING_DELIVERY";return result
            if tasks and all(x["state"]=="Done" for x in tasks):
                result["state"]="VERIFIED_TERMINAL" if terminal_verified is True else "TERMINAL_READBACK_REQUIRED"
            else:result["state"]="WAITING_FOR_EXACT_AUTHORITY"
            return result
        finally:c.close()
    except (OSError,sqlite3.Error,Refusal,ValueError,TypeError):
        result["state"]="INTEGRITY_OR_LEDGER_BLOCKED";return result

def locked_inspect(db,external,*,lockpath,generation,**kw):
    # No sqlite writes, no separate watcher. The coordinator's lock is an
    # operational kernel lock, not evidence of worker identity.
    lock=KernelLease(lockpath)
    try:lock.acquire(generation)
    except (Refusal,OSError):return {"state":"COORDINATOR_BUSY","admit":False,"writes":0}
    try:return inspect(db,external,generation=generation,exclusive_owner=True,**kw)
    finally:lock.release()
# TIMESTAMP END 2026-12-24T13:48:01-05:00 | REVISION R000071
# TIMESTAMP END 2026-12-24T15:35:20-05:00 | REVISION R000092
