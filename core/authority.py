# TIMESTAMP START 2026-12-24T15:35:20-05:00 | REVISION R000092
# TIMESTAMP START 2026-12-24T11:39:44-05:00 | REVISION R000052
"""v1.4 local authority and activity contracts. No live provider or Trello IO.

Trusted boundary adapters are mandatory. The tests use synthetic authenticated
evidence, not real owner credentials, quota grants, or an independent backup
anchor. Do not expose this module as an endpoint or enable real-card dispatch
until those adapters, physical egress and live stop semantics are verified.
"""
import math
import hashlib
import os
import stat
from broker import Broker, Refusal, digest, ident, require, serial
from adapters import owner_envelope_check, scope_digest

def finite(x):
    return type(x) in (int,float) and math.isfinite(x)

def pinned_bytes(root,relative,expected_sha256,max_bytes=16*1024*1024):
    require(os.name=='posix' and hasattr(os,'O_NOFOLLOW') and hasattr(os,'O_DIRECTORY'),'verified POSIX file pin adapter required')
    """Read through no-follow directory descriptors and return exact pinned
    bytes. The dispatcher must use these bytes, never reopen the path later.
    A trusted root and expected digest must be supplied independently.
    """
    require(isinstance(relative,str) and relative and not relative.startswith("/"),"relative path required")
    parts=relative.split("/")
    require(all(p not in ("",".","..") for p in parts),"invalid source path")
    require(isinstance(expected_sha256,str) and len(expected_sha256)==64 and
            all(x in "0123456789abcdef" for x in expected_sha256),"SHA-256 required")
    require(type(max_bytes) is int and 0<max_bytes<=16*1024*1024,"source size limit")
    flags=os.O_RDONLY|os.O_NOFOLLOW
    fds=[]
    try:
        fds.append(os.open(root,flags|os.O_DIRECTORY))
        for part in parts[:-1]:
            fds.append(os.open(part,flags|os.O_DIRECTORY,dir_fd=fds[-1]))
        fds.append(os.open(parts[-1],flags|os.O_NONBLOCK,dir_fd=fds[-1]))
        before=os.fstat(fds[-1])
        require(stat.S_ISREG(before.st_mode) and before.st_size<=max_bytes,"not a bounded regular file")
        chunks=[]; size=0
        while True:
            chunk=os.read(fds[-1],min(65536,max_bytes+1-size))
            if not chunk:break
            chunks.append(chunk);size+=len(chunk)
            require(size<=max_bytes,"source too large")
        after=os.fstat(fds[-1])
        data=b"".join(chunks)
        require((before.st_ino,before.st_dev,before.st_size,before.st_mtime_ns,before.st_ctime_ns)==
                (after.st_ino,after.st_dev,after.st_size,after.st_mtime_ns,after.st_ctime_ns)
                and size==before.st_size and hashlib.sha256(data).hexdigest()==expected_sha256,
                "source changed or digest mismatch")
        return data
    except OSError as exc:
        raise Refusal("source unavailable or symlink refused") from exc
    finally:
        for fd in reversed(fds):os.close(fd)

class AuthorityBroker(Broker):
    def __init__(self, database, clock, monotonic, boot_id, verify_owner, verify_budget,
                 verify_anchor, verify_board, verify_inputs, **kwargs):
        super().__init__(database,clock,**kwargs)
        self.monotonic=monotonic
        self.boot=ident(boot_id)
        (self.verify_owner,self.verify_budget,self.verify_anchor,self.verify_board,
         self.verify_inputs)=(verify_owner,verify_budget,verify_anchor,verify_board,verify_inputs)
        require(all(callable(x) for x in (verify_owner,verify_budget,verify_anchor,verify_board,verify_inputs)),
                "authenticated boundary adapters required")
        self.db.executescript("""
        CREATE TABLE IF NOT EXISTS clock_guard(singleton INTEGER PRIMARY KEY CHECK(singleton=1), high REAL NOT NULL);
        CREATE TABLE IF NOT EXISTS grants(id TEXT PRIMARY KEY, fingerprint TEXT NOT NULL, remaining INTEGER NOT NULL);
        CREATE TABLE IF NOT EXISTS revoked(id TEXT PRIMARY KEY);
        CREATE TABLE IF NOT EXISTS intents(
           dispatch TEXT PRIMARY KEY REFERENCES claims(dispatch),
           envelope TEXT NOT NULL UNIQUE, envelope_hash TEXT NOT NULL, grant_id TEXT NOT NULL,
           units INTEGER NOT NULL, scope_hash TEXT NOT NULL, expires REAL NOT NULL,
           mono_deadline REAL NOT NULL, boot TEXT NOT NULL, board_hash TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS stop_switch(singleton INTEGER PRIMARY KEY CHECK(singleton=1), stopped INTEGER NOT NULL);
        INSERT OR IGNORE INTO stop_switch VALUES(1,0);
        """)

    def reserve(self,*args,**kwargs):
        raise Refusal("use authenticated atomic admission; fixture reserve forbidden")

    def _observe(self):
        # Persist high-water before any later operation may refuse. An expired
        # or refused request must not allow the clock to resurrect authority.
        now=self.clock()
        require(finite(now),"invalid clock")
        with self.tx():
            r=self._row("SELECT high FROM clock_guard WHERE singleton=1",())
            require(r is None or now>=r[0],"wall clock rollback; freeze new effects")
            self.db.execute("INSERT INTO clock_guard VALUES(1,?) ON CONFLICT(singleton) DO UPDATE SET high=excluded.high",(now,))
        return now

    def _fresh_locked(self,now):
        require(self.db.in_transaction,"transaction required")
        require(self._row("SELECT high FROM clock_guard WHERE singleton=1",())[0]==now,
                "newer time observed; refresh")
        # This is an adapter boundary, not a backup-rollback implementation.
        require(self.verify_anchor() is True,"independent checkpoint anchor unavailable or mismatched")
        require(not self._row("SELECT stopped FROM stop_switch WHERE singleton=1",())[0],"owner stop active")

    # TIMESTAMP START 2026-12-24T13:13:48-05:00 | REVISION R000063
    # Fixture base leaves these inert; the route-aware production candidate
    # must use its stricter subclass, never the bare fixture contract.
    def _route_admission_locked(self,grant,scope,units,now,task):
        pass
    # TIMESTAMP START 2026-12-24T13:23:34-05:00 | REVISION R000066
    def _route_egress_locked(self,intent,claim,now,*,consumed=False):
        pass
    # TIMESTAMP END 2026-12-24T13:23:34-05:00 | REVISION R000066
    # TIMESTAMP END 2026-12-24T13:13:48-05:00 | REVISION R000063
    # TIMESTAMP START 2026-12-24T14:05:19-05:00 | REVISION R000074
    def _standing_origin(self,envelope,card,revision,scope,now):
        return False
    # TIMESTAMP START 2026-12-24T14:19:20-05:00 | REVISION R000077
    def _standing_before_reserve_locked(self,envelope,scope,now):
        pass
    # TIMESTAMP END 2026-12-24T14:19:20-05:00 | REVISION R000077
    def _standing_commit_locked(self,envelope,scope,board,now,dispatch):
        require(envelope["source"]!="verified_standing_grant","standing authority unavailable")
    def _standing_egress_locked(self,intent,claim,scope,board,now):
        pass
    # TIMESTAMP END 2026-12-24T14:05:19-05:00 | REVISION R000074
    def admit(self,principal,card,revision,worker,scope,envelope,grant,board,*,units=1,seconds=600,fault=None):
        self._coordinator(principal)
        require(type(units) is int and units>0 and type(seconds) is int and 1<=seconds<=3600,"invalid limits")
        now=self._observe()
        mono=self.monotonic()
        require(finite(mono),"invalid monotonic clock")
        require(isinstance(envelope,dict) and envelope.get("worker")==worker,"unbound worker")
        # Authenticate exact object, including bound worker, at the trusted adapter.
        # TIMESTAMP START 2026-12-24T14:05:19-05:00 | REVISION R000074
        standing=envelope.get("source")=="verified_standing_grant"
        if not self.registry.fixture_only:
            require(getattr(self,"_registry_route_gate",False) is True,"verified route broker required for registered provider")
            require(not standing and envelope.get("provider_registry_digest")==self.registry.fingerprint,"explicit registry-bound owner envelope required")
        else:require("provider_registry_digest" not in envelope,"fixture registry cannot admit live registry envelope")
        authorized=self._standing_origin(envelope,card,revision,scope,now) if standing else self.verify_owner(envelope)
        require(authorized is True,"owner source not authenticated")
        core={k:v for k,v in envelope.items() if k not in ("worker","provider_registry_digest")}
        eid=owner_envelope_check(card,revision,scope,core,now=now,trusted_origin=True,standing_origin=standing)
        # TIMESTAMP END 2026-12-24T14:05:19-05:00 | REVISION R000074
        require(isinstance(grant,dict) and set(grant)=={"id","worker","units","expires","cost_tier"}
                and grant["worker"]==worker and grant["cost_tier"]==scope["cost_tier"]
                and type(grant["units"]) is int and grant["units"]>0 and finite(grant["expires"])
                and now<grant["expires"],"invalid quota grant")
        gid=ident(grant["id"])
        require(self.verify_budget(grant) is True,"quota evidence not authenticated")
        require(self.verify_board(card,board,now) is True,"board stale or activity incomplete")
        require(self.verify_inputs(scope) is True,"pinned inputs not verified")
        scope_hash=scope_digest(scope)
        with self.tx():
            self._fresh_locked(now)
            t=self.task(card)
            require(t["scope"]==scope_hash and t["target"]==scope["target"],"enrolled scope changed")
            require(not self._row("SELECT 1 FROM revoked WHERE id=?",(eid,)),"authority revoked")
            require(not self._row("SELECT 1 FROM intents WHERE envelope=?",(eid,)),"envelope already consumed")
            # TIMESTAMP START 2026-12-24T13:13:48-05:00 | REVISION R000063
            self._route_admission_locked(grant,scope,units,now,t)
            # TIMESTAMP END 2026-12-24T13:13:48-05:00 | REVISION R000063
            self.db.execute("INSERT OR IGNORE INTO grants VALUES(?,?,?)",(gid,digest(grant),grant["units"]))
            found=self._row("SELECT * FROM grants WHERE id=?",(gid,))
            require(found["fingerprint"]==digest(grant) and found["remaining"]>=units,"quota exhausted or changed")
            self.db.execute("UPDATE grants SET remaining=remaining-? WHERE id=?",(units,gid))
            if fault: fault("debit")
            # TIMESTAMP START 2026-12-24T14:19:20-05:00 | REVISION R000077
            self._standing_before_reserve_locked(envelope,scope,now)
            # TIMESTAMP END 2026-12-24T14:19:20-05:00 | REVISION R000077
            d,e=self._reserve_locked(card,revision,worker,seconds,now=now)
            if fault: fault("claim")
            self.db.execute("INSERT INTO intents VALUES(?,?,?,?,?,?,?,?,?,?)",
                (d,eid,digest(envelope),gid,units,scope_hash,min(envelope["expires"],grant["expires"]),
                 mono+seconds,self.boot,digest(board)))
            # TIMESTAMP START 2026-12-24T14:05:19-05:00 | REVISION R000074
            self._standing_commit_locked(envelope,scope,board,now,d)
            # TIMESTAMP END 2026-12-24T14:05:19-05:00 | REVISION R000074
            if fault: fault("intent")
            self._queue(t,digest(["reserve",d]),{"card":card,"revision":revision,"worker":worker,
                        "dispatch":d,"state":"Reserved"},notify=True)
            if fault: fault("outbox")
            return d,e

    # TIMESTAMP START 2026-12-24T13:23:34-05:00 | REVISION R000066
    def _egress_locked(self,dispatch,epoch,now,scope,board,*,consumed=False):
        # TIMESTAMP END 2026-12-24T13:23:34-05:00 | REVISION R000066
        self._fresh_locked(now)
        self.check_registry()
        c,t=self._current(dispatch,epoch)
        i=self._row("SELECT * FROM intents WHERE dispatch=?",(dispatch,))
        require(i is not None and not c["stop_requested"],"missing or stopped dispatch")
        require(i["boot"]==self.boot and self.monotonic()<i["mono_deadline"],"lease restart or deadline; reconcile")
        require(now<i["expires"] and not self._row("SELECT 1 FROM revoked WHERE id=?",(i["envelope"],)),
                "expired or revoked authority")
        require(scope_digest(scope)==i["scope_hash"] and self.verify_inputs(scope) is True,"pinned source changed")
        require(digest(board)==i["board_hash"] and self.verify_board(t["card"],board,now) is True,
                "board changed or stale; reconcile")
        # TIMESTAMP START 2026-12-24T13:13:48-05:00 | REVISION R000063
        # TIMESTAMP START 2026-12-24T13:23:34-05:00 | REVISION R000066
        # TIMESTAMP START 2026-12-24T14:05:19-05:00 | REVISION R000074
        self._standing_egress_locked(i,c,scope,board,now)
        # TIMESTAMP END 2026-12-24T14:05:19-05:00 | REVISION R000074
        self._route_egress_locked(i,c,now,consumed=consumed)
        # TIMESTAMP END 2026-12-24T13:23:34-05:00 | REVISION R000066
        # TIMESTAMP END 2026-12-24T13:13:48-05:00 | REVISION R000063
        return c,t

    def begin_dispatch(self,principal,dispatch,epoch,*,scope=None,board=None):
        self._coordinator(principal)
        now=self._observe()
        with self.tx():
            c,t=self._egress_locked(dispatch,epoch,now,scope,board)
            require(t["state"]=="Reserved","uncertain dispatch; reconcile")
            self.db.execute("UPDATE claims SET state='Dispatching' WHERE dispatch=?",(dispatch,))
            self.db.execute("UPDATE tasks SET state='Dispatching' WHERE card=?",(t["card"],))

    def dispatch_permitted(self,principal,dispatch,epoch,*,scope=None,board=None):
        self._coordinator(principal)
        try:
            now=self._observe()
            with self.tx():
                c,t=self._egress_locked(dispatch,epoch,now,scope,board)
                return t["state"]=="Dispatching" and c["native_job"] is None
        except Refusal:
            return False

    def revoke(self,principal,envelope_id,revocation):
        """Off-board owner revocation: no dependency on board or clock."""
        self._coordinator(principal);ident(envelope_id)
        require(isinstance(revocation,dict) and revocation.get("revoke")==envelope_id
                and self.verify_owner(revocation) is True,"revocation unverified")
        with self.tx():
            self.db.execute("INSERT OR IGNORE INTO revoked VALUES(?)",(envelope_id,))
            self.db.execute("UPDATE claims SET stop_requested=1 WHERE active=1 AND dispatch IN (SELECT dispatch FROM intents WHERE envelope=?)",(envelope_id,))

    def emergency_stop(self,principal,authorization):
        self._coordinator(principal)
        require(isinstance(authorization,dict) and authorization.get("stop") is True
                and self.verify_owner(authorization) is True,"stop unverified")
        with self.tx():
            self.db.execute("UPDATE stop_switch SET stopped=1 WHERE singleton=1")
            self.db.execute("UPDATE claims SET stop_requested=1 WHERE active=1")
        # No automatic resume API. The real process/remote worker still must stop.

    def acknowledge_job(self,principal,dispatch,epoch,native_job,*,native_receipt_verified=False):
        # Never allow a late receipt to resurrect a revoked/rolled-back lease.
        self._coordinator(principal)
        bad=False
        try: now=self._observe()
        except Refusal: bad=True;now=None
        with self.tx():
            i=self._row("SELECT * FROM intents WHERE dispatch=?",(dispatch,))
            c=self.claim(dispatch)
            bad=bad or i is None or c["stop_requested"] or i["boot"]!=self.boot or (
                now is not None and (now>=i["expires"] or now>=c["expires"])) or self.monotonic()>=i["mono_deadline"]
            if bad: self.db.execute("UPDATE claims SET stop_requested=1 WHERE dispatch=? AND active=1",(dispatch,))
        return super().acknowledge_job(principal,dispatch,epoch,native_job,native_receipt_verified=native_receipt_verified)

    def event(self,principal,dispatch,epoch,native_job,event_id,state,**kw):
        self._observe()
        return super().event(principal,dispatch,epoch,native_job,event_id,state,**kw)

    def _event_guard_locked(self,c,t):
        i=self._row("SELECT * FROM intents WHERE dispatch=?",(c["dispatch"],))
        now=self.clock()
        high=self._row("SELECT high FROM clock_guard WHERE singleton=1",())
        require(i is not None and not c["stop_requested"] and not self._row("SELECT stopped FROM stop_switch WHERE singleton=1",())[0]
                and finite(now) and high is not None and now>=high[0] and now<i["expires"]
                and i["boot"]==self.boot and self.monotonic()<i["mono_deadline"]
                and not self._row("SELECT 1 FROM revoked WHERE id=?",(i["envelope"],)),
                "authority stale or stopped; reconcile instead of accepting worker progress")

class ActivityCatchup:
    """Durable cursor and immutable action watermark, no provider action execution."""
    def __init__(self,broker,board_id,watermark):
        self.b=broker;self.board=ident(board_id);ident(watermark)
        self.b.db.executescript("""
        CREATE TABLE IF NOT EXISTS catchup(
          board TEXT PRIMARY KEY, watermark TEXT NOT NULL, head TEXT, cursor TEXT,
          covered INTEGER NOT NULL DEFAULT 0, ready INTEGER NOT NULL DEFAULT 0,
          checked REAL
        );
        CREATE TABLE IF NOT EXISTS catchup_cursors(board TEXT NOT NULL, cursor TEXT NOT NULL, PRIMARY KEY(board,cursor));
        CREATE TABLE IF NOT EXISTS catchup_actions(board TEXT NOT NULL, id TEXT NOT NULL, PRIMARY KEY(board,id));
        CREATE TABLE IF NOT EXISTS action_seen(
          board TEXT NOT NULL, id TEXT NOT NULL, fingerprint TEXT NOT NULL,
          PRIMARY KEY(board,id)
        );
        """)
        with self.b.tx():
            self.b.db.execute("INSERT OR IGNORE INTO catchup(board,watermark) VALUES(?,?)",(self.board,watermark))

    def state(self):
        return dict(self.b._row("SELECT * FROM catchup WHERE board=?",(self.board,)))

    def start(self,head):
        ident(head)
        with self.b.tx():
            self.b.db.execute("DELETE FROM catchup_cursors WHERE board=?",(self.board,))
            self.b.db.execute("DELETE FROM catchup_actions WHERE board=?",(self.board,))
            self.b.db.execute("UPDATE catchup SET head=?,cursor=NULL,covered=?,ready=0,checked=NULL WHERE board=?",
                (head,int(self.state()["watermark"]==head),self.board))

    def page(self,requested_cursor,actions,has_more,next_cursor):
        require(type(has_more) is bool and isinstance(actions,list),"invalid activity page")
        if requested_cursor is not None: ident(requested_cursor)
        if has_more: ident(next_cursor);require(next_cursor!=requested_cursor,"repeated cursor")
        else: require(next_cursor is None,"unexpected next cursor")
        with self.b.tx():
            s=self.state()
            require(s["head"] is not None and not s["covered"] and s["cursor"]==requested_cursor,"wrong or stale page")
            require(actions and (requested_cursor is not None or actions[0].get("id")==s["head"]),
                    "head moved or missing activity")
            if has_more:
                require(not self.b._row("SELECT 1 FROM catchup_cursors WHERE board=? AND cursor=?",(self.board,next_cursor)),
                        "activity cursor repeated")
                self.b.db.execute("INSERT INTO catchup_cursors VALUES(?,?)",(self.board,next_cursor))
            covered=False
            for event in actions:
                eid=ident(event["id"])
                if eid==s["watermark"]: covered=True;break
                fp=digest(event)
                old=self.b._row("SELECT fingerprint FROM action_seen WHERE board=? AND id=?",(self.board,eid))
                require(old is None or old[0]==fp,"immutable action altered")
                self.b.db.execute("INSERT OR IGNORE INTO action_seen VALUES(?,?,?)",(self.board,eid,fp))
                self.b.db.execute("INSERT OR IGNORE INTO catchup_actions VALUES(?,?)",(self.board,eid))
            # Even a short page is incomplete unless known previous watermark appears.
            require(covered or has_more,"watermark absent; full reconciliation required")
            self.b.db.execute("UPDATE catchup SET cursor=?,covered=? WHERE board=?",(next_cursor,int(covered),self.board))

    def finish(self,fresh_head,checked,verify_reconciliation):
        ident(fresh_head);require(finite(checked),"invalid observation time")
        require(callable(verify_reconciliation),"trusted reconciliation required")
        with self.b.tx():
            s=self.state()
            require(s["covered"] and s["head"]==fresh_head,"incomplete catch-up or head changed")
            evidence=[tuple(r) for r in self.b.db.execute("""SELECT a.id,a.fingerprint FROM action_seen a
                JOIN catchup_actions b ON a.board=b.board AND a.id=b.id WHERE a.board=? ORDER BY a.id""",(self.board,))]
            # Generic updateCard is not proof of a list transition. Adapter must
            # reconcile all observed actions against fresh authoritative state.
            require(verify_reconciliation(evidence) is True,"intervening activity has unresolved effects")
            self.b.db.execute("UPDATE catchup SET watermark=?,head=NULL,cursor=NULL,covered=0,ready=1,checked=? WHERE board=?",
                (fresh_head,checked,self.board))

    def ready(self,now,max_age=30):
        s=self.state()
        return bool(s["ready"] and finite(now) and s["checked"]<=now<=s["checked"]+max_age)
# TIMESTAMP END 2026-12-24T11:39:44-05:00 | REVISION R000052
# TIMESTAMP END 2026-12-24T15:35:20-05:00 | REVISION R000092
