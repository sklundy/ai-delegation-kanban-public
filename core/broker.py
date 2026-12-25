# TIMESTAMP START 2026-12-24T15:35:20-05:00 | REVISION R000092
# TIMESTAMP START 2026-12-24T10:56:39-05:00 | REVISION R000049
"""Local deterministic broker contract. No network, inference or credentials.
Trusted adapter supplies authenticated principals, native receipts and readback.
Not an exposed API or a live Trello adapter; never authorize from card text.
"""
import hashlib
import json
import math
import re
import sqlite3
# TIMESTAMP START 2026-12-24T16:10:28-05:00 | REVISION R000099
from provider_registry import ProviderRegistry,FIXTURE_REGISTRY
# TIMESTAMP END 2026-12-24T16:10:28-05:00 | REVISION R000099
from contextlib import contextmanager

# TIMESTAMP START 2026-12-24T16:10:28-05:00 | REVISION R000099
# Fixed names removed; explicit runtime registration is authoritative.
# TIMESTAMP END 2026-12-24T16:10:28-05:00 | REVISION R000099
ACTIVE = {"Reserved", "Dispatching", "Started", "Working"}
BLOCKERS = {"PERMISSION", "QUOTA", "MISSING_SOURCE", "CONFLICT", "OUTAGE",
            "QUALITY_GATE", "DECISION", "UNCERTAIN_WRITE", "STOPPED"}
SAFE = re.compile(r"[A-Za-z0-9._:/~-]{1,200}\Z")
class Refusal(Exception): pass

def require(condition, reason):
    if not condition: raise Refusal(reason)

def ident(value):
    require(isinstance(value, str) and SAFE.fullmatch(value), "invalid identifier")
    return value

def serial(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)

def digest(value):
    return hashlib.sha256(serial(value).encode()).hexdigest()

class Broker:
    # TIMESTAMP START 2026-12-24T16:10:28-05:00 | REVISION R000099
    def __init__(self, database, clock, *, registry=FIXTURE_REGISTRY):
        require(type(registry) is ProviderRegistry,"trusted provider registry required")
        self.registry=registry
        self.clock = clock
    # TIMESTAMP END 2026-12-24T16:10:28-05:00 | REVISION R000099
        self.db = sqlite3.connect(database, isolation_level=None, timeout=5)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA foreign_keys=ON")
        self.db.execute("PRAGMA busy_timeout=5000")
        # A registry change is a material authority change. Existing ledgers
        # cannot silently acquire new adapters or lose the old identity.
        names={r[0] for r in self.db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if names and "provider_registry_binding" not in names:
            self.db.close();raise Refusal("existing ledger requires verified registry migration")
        self.db.executescript("""
        CREATE TABLE IF NOT EXISTS provider_registry_binding(singleton INTEGER PRIMARY KEY CHECK(singleton=1),fingerprint TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS tasks(
          card TEXT PRIMARY KEY, revision INTEGER NOT NULL, target TEXT NOT NULL,
          worker TEXT NOT NULL, commander TEXT NOT NULL, sender TEXT NOT NULL,
          scope TEXT NOT NULL, unit TEXT NOT NULL, tracking INTEGER NOT NULL,
          release_required INTEGER NOT NULL, state TEXT NOT NULL,
          attempt INTEGER NOT NULL DEFAULT 0, current_dispatch TEXT,
          progress INTEGER, total INTEGER, observed REAL, checkpoint TEXT
        );
        CREATE TABLE IF NOT EXISTS epochs(target TEXT PRIMARY KEY, epoch INTEGER NOT NULL);
        CREATE TABLE IF NOT EXISTS claims(
          dispatch TEXT PRIMARY KEY, card TEXT NOT NULL REFERENCES tasks(card),
          revision INTEGER NOT NULL, attempt INTEGER NOT NULL, target TEXT NOT NULL,
          epoch INTEGER NOT NULL, worker TEXT NOT NULL, native_job TEXT,
          state TEXT NOT NULL, expires REAL NOT NULL, active INTEGER NOT NULL,
          stop_requested INTEGER NOT NULL DEFAULT 0,
          UNIQUE(worker,native_job), UNIQUE(card,revision,attempt)
        );
        CREATE UNIQUE INDEX IF NOT EXISTS single_target ON claims(target) WHERE active=1;
        CREATE TABLE IF NOT EXISTS events(
          event TEXT PRIMARY KEY, hash TEXT NOT NULL, dispatch TEXT,
          payload TEXT NOT NULL, recorded REAL NOT NULL, disposition TEXT NOT NULL DEFAULT 'accepted'
        );
        CREATE TABLE IF NOT EXISTS outbox(
          seq INTEGER PRIMARY KEY AUTOINCREMENT, event TEXT NOT NULL,
          card TEXT NOT NULL REFERENCES tasks(card), revision INTEGER NOT NULL,
          kind TEXT NOT NULL, recipient TEXT NOT NULL, payload TEXT NOT NULL,
          status TEXT NOT NULL DEFAULT 'pending', receipt TEXT, attempts INTEGER NOT NULL DEFAULT 0,
          UNIQUE(event,kind)
        );
        """)
        try:
            with self.tx():
                self.db.execute("INSERT OR IGNORE INTO provider_registry_binding VALUES(1,?)",(registry.fingerprint,))
                self.check_registry()
        except BaseException:
            self.db.close();raise
    def check_registry(self):
        r=self._row("SELECT fingerprint FROM provider_registry_binding WHERE singleton=1",())
        require(r is not None and r[0]==self.registry.fingerprint,"provider registry changed; reconcile and create verified generation")

    @contextmanager
    def tx(self):
        self.db.execute("BEGIN IMMEDIATE")
        try:
            yield
            self.db.execute("COMMIT")
        except BaseException:
            self.db.execute("ROLLBACK")
            raise

    def _row(self, sql, args):
        return self.db.execute(sql,args).fetchone()

    def task(self, card):
        row=self._row("SELECT * FROM tasks WHERE card=?", (card,))
        require(row is not None,"unknown card")
        return dict(row)

    def claim(self, dispatch):
        row=self._row("SELECT * FROM claims WHERE dispatch=?", (dispatch,))
        require(row is not None,"unknown dispatch")
        return dict(row)

    def _coordinator(self, principal):
        require(principal == "Coordinator", "trusted coordinator required")

    def enroll(self, principal, card, target, worker, commander, sender, scope_hash,
               unit, *, verified_owner=False, tracking=False, release_required=False):
        self._coordinator(principal)
        require(verified_owner is True, "verified owner action required")
        for val in (card,target,sender,unit): ident(val)
        self.check_registry()
        require(self.registry.worker_allowed(worker) and self.registry.commander_allowed(commander), "unknown worker")
        require(isinstance(scope_hash,str) and re.fullmatch(r"[0-9a-f]{64}",scope_hash), "scope hash required")
        with self.tx():
            require(not self._row("SELECT 1 FROM tasks WHERE card=?", (card,)), "already enrolled")
            self.db.execute("""INSERT INTO tasks(card,revision,target,worker,commander,sender,scope,unit,
              tracking,release_required,state) VALUES (?,1,?,?,?,?,?,?,?,?,?)""",
              (card,target,worker,commander,sender,scope_hash,unit,int(tracking),int(release_required),
               "Tracking" if tracking else "Waiting"))

    def reserve(self, principal, card, revision, worker, *, quota_verified=False,
                scope_verified=False, seconds=600):
        self._coordinator(principal)
        # TIMESTAMP START 2026-12-24T16:48:38-05:00 | REVISION R000106
        require(self.registry.fixture_only,"registered provider requires authenticated route admission")
        # TIMESTAMP END 2026-12-24T16:48:38-05:00 | REVISION R000106
        require(quota_verified is True and scope_verified is True, "route not verified")
        require(type(seconds) is int and 1<=seconds<=3600,"invalid lease duration")
        with self.tx():
            # TIMESTAMP START 2026-12-24T11:39:44-05:00 | REVISION R000052
            return self._reserve_locked(card, revision, worker, seconds)
            # TIMESTAMP END 2026-12-24T11:39:44-05:00 | REVISION R000052

    # TIMESTAMP START 2026-12-24T11:39:44-05:00 | REVISION R000052
    def _reserve_locked(self, card, revision, worker, seconds, *, now=None):
        """Only callable inside the current writer transaction."""
        require(self.db.in_transaction,"reservation requires writer transaction")
        self.check_registry()
        require(self.registry.worker_allowed(worker),"unregistered worker")
        t=self.task(card)
        require(t["revision"]==revision and t["worker"]==worker and not t["tracking"],"wrong task scope")
        require(t["state"]=="Waiting","task not waiting")
        require(not self._row("SELECT 1 FROM claims WHERE target=? AND active=1",(t["target"],)),
                "existing target claim; reconcile even if expired")
        self.db.execute("""INSERT INTO epochs VALUES (?,1)
            ON CONFLICT(target) DO UPDATE SET epoch=epoch+1""",(t["target"],))
        epoch=self._row("SELECT epoch FROM epochs WHERE target=?",(t["target"],))[0]
        attempt=t["attempt"]+1
        dispatch=digest([card,revision,attempt])
        self.db.execute("""INSERT INTO claims(dispatch,card,revision,attempt,target,epoch,worker,
            state,expires,active) VALUES (?,?,?,?,?,?,?,'Reserved',?,1)""",
            (dispatch,card,revision,attempt,t["target"],epoch,worker,(self.clock() if now is None else now)+seconds))
        self.db.execute("UPDATE tasks SET state='Reserved',attempt=?,current_dispatch=? WHERE card=?",
                        (attempt,dispatch,card))
        return dispatch,epoch
    # TIMESTAMP END 2026-12-24T11:39:44-05:00 | REVISION R000052

    def _current(self, dispatch, epoch, *, require_unexpired=True):
        c=self.claim(dispatch);t=self.task(c["card"])
        require(c["active"]==1 and c["epoch"]==epoch and t["revision"]==c["revision"]
                and t["current_dispatch"]==dispatch,"stale or fenced claim")
        if require_unexpired: require(self.clock()<c["expires"],"expired claim; reconcile")
        return c,t

    def begin_dispatch(self, principal, dispatch, epoch):
        self._coordinator(principal)
        with self.tx():
            c,t=self._current(dispatch,epoch)
            require(t["state"]=="Reserved","dispatch already attempted; reconcile")
            self.db.execute("UPDATE claims SET state='Dispatching' WHERE dispatch=?",(dispatch,))
            self.db.execute("UPDATE tasks SET state='Dispatching' WHERE card=?",(t["card"],))

    def dispatch_permitted(self,principal,dispatch,epoch):
        """The adapter must call this at the provider boundary, not cache it.
        A remote race is still possible; active stop intent remains authoritative.
        """
        self._coordinator(principal)
        with self.tx():
            c,t=self._current(dispatch,epoch)
            return t["state"]=="Dispatching" and not c["stop_requested"] and c["native_job"] is None

    def stop_requests(self,principal):
        self._coordinator(principal)
        return [dict(r) for r in self.db.execute(
            "SELECT * FROM claims WHERE active=1 AND stop_requested=1 ORDER BY dispatch")]

    def acknowledge_job(self, principal, dispatch, epoch, native_job, *, native_receipt_verified=False):
        self._coordinator(principal);ident(native_job)
        require(native_receipt_verified is True,"native receipt required")
        with self.tx():
            c,t=self._current(dispatch,epoch,require_unexpired=False)
            if c["native_job"]==native_job:
                return "duplicate"
            require(c["state"]=="Dispatching" and c["native_job"] is None,"unexpected or conflicting receipt")
            require(not self._row("SELECT 1 FROM claims WHERE worker=? AND native_job=?",(c["worker"],native_job)),
                    "native job already bound")
            if t["state"]!="Dispatching" or c["stop_requested"] or self.clock()>=c["expires"]:
                self.db.execute("UPDATE claims SET native_job=?,stop_requested=1,state='StopPending' WHERE dispatch=?",(native_job,dispatch))
                # Preserve owner override and uncertainty, not a resurrected task.
                return "quarantined"
            self.db.execute("UPDATE claims SET native_job=?,state='Started' WHERE dispatch=?",(native_job,dispatch))
            self.db.execute("UPDATE tasks SET state='Started' WHERE card=?",(t["card"],))
            payload={"state":"Started","card":t["card"],"revision":t["revision"],
                     "dispatch":dispatch,"worker":c["worker"],"native_job":native_job}
            self._queue(t,digest(["ack",dispatch,native_job]),payload,notify=True)
            return "accepted"

    def _queue(self,t,event,payload,notify=False):
        data=serial(payload)
        self.db.execute("INSERT INTO outbox(event,card,revision,kind,recipient,payload) VALUES(?,?,?,'board','Trello',?)",
                        (event,t["card"],t["revision"],data))
        if notify:
            self.db.execute("INSERT INTO outbox(event,card,revision,kind,recipient,payload) VALUES(?,?,?,'commander',?,?)",
                            (event,t["card"],t["revision"],t["commander"]+":"+t["sender"],data))

    # TIMESTAMP START 2026-12-24T11:39:44-05:00 | REVISION R000052
    def _event_guard_locked(self,c,t):
        """Legacy fixture behavior; authority subclass enforces stronger boundary."""
        pass
    # TIMESTAMP END 2026-12-24T11:39:44-05:00 | REVISION R000052

    def event(self, principal, dispatch, epoch, native_job, event_id, state, *,
              checkpoint, observed, progress=None, total=None, blocker=None, evidence_verified=False):
        """Authenticated principal comes from adapter, never from event payload."""
        for val in (native_job,event_id,checkpoint): ident(val)
        require(evidence_verified is True,"unverified evidence")
        require(type(observed) in (float,int) and math.isfinite(observed) and observed<=self.clock(),
                "invalid observation")
        require(state in ("Working","Stuck","Review"),"worker cannot mark done or override")
        require((state=="Stuck" and blocker in BLOCKERS) or (state!="Stuck" and blocker is None),
                "blocker invalid")
        require((progress is None and total is None) or
                (type(progress) is int and type(total) is int and 0<=progress<=total and total>0),
                "invalid progress")
        payload=dict(dispatch=dispatch,epoch=epoch,native_job=native_job,event_id=event_id,state=state,
                     checkpoint=checkpoint,observed=observed,progress=progress,total=total,blocker=blocker)
        fingerprint=digest(payload)
        with self.tx():
            c=self.claim(dispatch)
            require(principal==c["worker"] and c["native_job"]==native_job,"wrong authenticated worker or job")
            prev=self._row("SELECT hash FROM events WHERE event=?",(event_id,))
            if prev:
                require(prev["hash"]==fingerprint,"conflicting event replay")
                return "duplicate"
            c,t=self._current(dispatch,epoch,require_unexpired=False)
            # TIMESTAMP START 2026-12-24T11:39:44-05:00 | REVISION R000052
            self._event_guard_locked(c,t)
            # TIMESTAMP END 2026-12-24T11:39:44-05:00 | REVISION R000052
            late=self.clock()>=c["expires"] or t["state"] not in ("Started","Working")
            stale=t["observed"] is not None and observed<=t["observed"]
            rescaled=t["total"] is not None and (total!=t["total"] or progress is None or progress<t["progress"])
            if late:
                # Only terminal evidence is accepted into quarantine; never progresses or releases a claim.
                require(state in ("Stuck","Review"),"late nonterminal event")
            if late or stale or rescaled:
                self.db.execute("INSERT INTO events VALUES (?,?,?,?,?,?)",
                                (event_id,fingerprint,dispatch,serial(payload),self.clock(),"quarantined"))
                if late and state in ("Stuck","Review"):
                    self.db.execute("UPDATE claims SET stop_requested=1 WHERE dispatch=?",(dispatch,))
                return "quarantined"
            self.db.execute("INSERT INTO events VALUES (?,?,?,?,?,?)",
                            (event_id,fingerprint,dispatch,serial(payload),self.clock(),"accepted"))
            self.db.execute("""UPDATE tasks SET state=?,observed=?,progress=?,total=?,checkpoint=?
                WHERE card=?""",(state,observed,progress,total,checkpoint,t["card"]))
            self.db.execute("UPDATE claims SET state=? WHERE dispatch=?",(state,dispatch))
            payload.update(card=t["card"],revision=t["revision"],worker=c["worker"],unit=t["unit"])
            self._queue(t,event_id,payload,notify=True)
            return "accepted"

    def reconcile_stopped(self, principal, dispatch, epoch, *, stopped_verified=False, side_effects_reconciled=False):
        """Never release merely because a deadline passed or worker said stopped."""
        self._coordinator(principal)
        require(stopped_verified is True and side_effects_reconciled is True,"stop/side effects unverified")
        with self.tx():
            c,t=self._current(dispatch,epoch,require_unexpired=False)
            require(t["state"] in ACTIVE | {"Stuck","Review","Paused","Cancelled"},"claim not reconcilable")
            new=t["state"] if t["state"] in ("Review","Paused","Cancelled") else "Stuck"
            self.db.execute("UPDATE claims SET active=0,state='Reconciled' WHERE dispatch=?",(dispatch,))
            self.db.execute("UPDATE tasks SET state=? WHERE card=?",(new,t["card"]))
            if new!=t["state"]:
                self._queue(t,digest(["reconciled",dispatch]),{"card":t["card"],"revision":t["revision"],
                    "dispatch":dispatch,"state":new,"blocker":"STOPPED"},notify=True)

    def override(self,principal,card,revision,state,*,verified_owner=False):
        self._coordinator(principal)
        require(verified_owner is True and state in ("Paused","Cancelled"),"owner action required")
        with self.tx():
            t=self.task(card)
            require(t["revision"]==revision,"stale task")
            if t["state"]==state: return "duplicate"
            require(t["state"] not in ("Done","Tracking","Cancelled"),"closed task")
            self.db.execute("UPDATE tasks SET state=? WHERE card=?",(state,card))
            self.db.execute("UPDATE claims SET stop_requested=1 WHERE card=? AND active=1",(card,))
            # Unsent obsolete events may be superseded, but never an uncertain/inflight effect.
            self.db.execute("UPDATE outbox SET status='superseded',receipt='owner_override' WHERE card=? AND status='pending'",(card,))
            self._queue(t,digest(["override",card,revision,state]),{"card":card,"revision":revision,"state":state},notify=True)
            return "accepted"

    def requeue(self,principal,card,revision,*,verified_owner=False,material_change=False,new_worker=None,new_scope_hash=None):
        self._coordinator(principal)
        require(verified_owner is True and material_change is True,"new verified direction required")
        self.check_registry()
        require(new_worker is None or self.registry.worker_allowed(new_worker),"unknown fallback worker")
        require(new_scope_hash is None or (isinstance(new_scope_hash,str) and re.fullmatch(r"[0-9a-f]{64}",new_scope_hash)),"invalid scope hash")
        with self.tx():
            t=self.task(card)
            require(t["revision"]==revision and t["state"] in ("Stuck","Paused","Review"),"cannot requeue")
            require(not self._row("SELECT 1 FROM claims WHERE card=? AND active=1",(card,)),"claim unreconciled")
            require(not self._row("SELECT 1 FROM outbox WHERE card=? AND status NOT IN ('acked','superseded')",(card,)),
                    "writeback unreconciled")
            self.db.execute("""UPDATE tasks SET revision=revision+1,state='Waiting',attempt=0,
                current_dispatch=NULL,progress=NULL,total=NULL,observed=NULL,checkpoint=NULL,worker=?,scope=? WHERE card=?""",
                (new_worker or t["worker"],new_scope_hash or t["scope"],card))

    def verify_done(self,principal,card,revision,*,acceptance_verified=False,hosted_verified=False):
        self._coordinator(principal)
        require(acceptance_verified is True,"acceptance evidence required")
        with self.tx():
            t=self.task(card)
            require(t["revision"]==revision and t["state"]=="Review","not review-ready")
            require(not t["release_required"] or hosted_verified is True,"hosted verification required")
            require(not self._row("SELECT 1 FROM claims WHERE card=? AND active=1",(card,)),"claim unreconciled")
            require(not self._row("SELECT 1 FROM outbox WHERE card=? AND status NOT IN ('acked','superseded')",(card,)),
                    "prior writeback unreconciled")
            self.db.execute("UPDATE tasks SET state='Done' WHERE card=?",(card,))
            self._queue(t,digest(["verified",card,revision]),{"card":card,"revision":revision,"state":"Done"},notify=True)

    def pending(self):
        return [dict(r) for r in self.db.execute("SELECT * FROM outbox WHERE status NOT IN ('acked','superseded') ORDER BY seq")]

    def begin_delivery(self,principal,seq,*,destination_verified=False, expected_state_verified=False):
        self._coordinator(principal)
        require(destination_verified is True and expected_state_verified is True,"destination/state unverified")
        with self.tx():
            r=self._row("SELECT * FROM outbox WHERE seq=?",(seq,))
            require(r is not None and r["status"]=="pending","delivery already attempted; reconcile")
            # Independent commander lane must not be blocked by uncertain board API.
            require(not self._row("SELECT 1 FROM outbox WHERE card=? AND kind=? AND seq<? AND status NOT IN ('acked','superseded')",(r["card"],r["kind"],seq)),
                    "earlier delivery in same lane unreconciled")
            require(self.task(r["card"])["revision"]==r["revision"],"stale writeback")
            self.db.execute("UPDATE outbox SET status='inflight',attempts=attempts+1 WHERE seq=?",(seq,))
            return dict(r)

    def reconcile_absent_delivery(self,principal,seq,proof,*,absence_verified=False,
                                  request_settled=False,corrected_retry=False):
        """Out-of-band adapter must prove no effect and no late request, not merely 404.
        At most one distinctly corrected resend, never if owner override supersedes it.
        """
        self._coordinator(principal);ident(proof)
        require(absence_verified is True and request_settled is True,"uncertain absence or late effect")
        with self.tx():
            row=self._row("SELECT * FROM outbox WHERE seq=?",(seq,))
            require(row is not None and row["status"]=="inflight","no uncertain delivery")
            t=self.task(row["card"])
            override=t["state"] in ("Paused","Cancelled") and json.loads(row["payload"])["state"]!=t["state"]
            if override:
                self.db.execute("UPDATE outbox SET status='superseded',receipt=? WHERE seq=?",(proof,seq))
                return "superseded"
            require(corrected_retry is True and row["attempts"]==1,"no corrected retry authorized")
            self.db.execute("UPDATE outbox SET status='pending',receipt=? WHERE seq=?",(proof,seq))
            return "retry_pending"

    def ack_delivery(self,principal,seq,receipt,*,readback_verified=False):
        self._coordinator(principal);ident(receipt)
        require(readback_verified is True,"actual readback required")
        with self.tx():
            row=self._row("SELECT * FROM outbox WHERE seq=?",(seq,))
            require(row is not None,"unknown delivery")
            if row["status"]=="acked":
                require(row["receipt"]==receipt,"conflicting acknowledgement")
                return "duplicate"
            require(row["status"]=="inflight","delivery not attempted")
            self.db.execute("UPDATE outbox SET status='acked',receipt=? WHERE seq=?",(receipt,seq))
            return "accepted"
# TIMESTAMP END 2026-12-24T10:56:39-05:00 | REVISION R000049
# TIMESTAMP END 2026-12-24T15:35:20-05:00 | REVISION R000092
