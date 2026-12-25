# TIMESTAMP START 2026-12-24T15:35:20-05:00 | REVISION R000092
# TIMESTAMP START 2026-12-24T13:13:48-05:00 | REVISION R000063
"""Quota-pool guard for authorized included routes.
Provider observation must be obtained and authenticated independently before
the transaction. No network call, meter conversion, credentials or real provider
implementation is supplied here. Unknown or stale capacity fails closed.
"""
import re
from authority import AuthorityBroker,finite
from broker import require,Refusal,ident,digest

FIELDS={"receipt_id","grant_id","worker","route_id","pool_id","window_id",
        "window_end","observed","remaining_units","unit","billing_mode",
        "metered_enabled","config_digest"}
HEX=re.compile(r"[a-f0-9]{64}\Z")

class RouteAuthorityBroker(AuthorityBroker):
    def __init__(self,*args,read_route,verify_route,**kwargs):
        require(callable(read_route) and callable(verify_route),"independent quota adapter required")
        self.read_route=read_route
        self.verify_route=verify_route
        # TIMESTAMP START 2026-12-24T13:23:34-05:00 | REVISION R000066
        self._issued={}
        self._active_transport={}
        # TIMESTAMP END 2026-12-24T13:23:34-05:00 | REVISION R000066
        super().__init__(*args,**kwargs)
        self._registry_route_gate=True
        self.db.executescript("""
        CREATE TABLE IF NOT EXISTS route_grants(
            grant_id TEXT PRIMARY KEY, pool_id TEXT NOT NULL UNIQUE,
            binding TEXT NOT NULL, window_end REAL NOT NULL);
        """)
    # TIMESTAMP START 2026-12-24T13:17:49-05:00 | REVISION R000064
        self.db.executescript("""
        CREATE TABLE IF NOT EXISTS route_observations(
            pool_id TEXT PRIMARY KEY, binding TEXT NOT NULL, observed REAL NOT NULL,
            receipt_id TEXT NOT NULL UNIQUE, receipt_digest TEXT NOT NULL,
            capacity_floor INTEGER NOT NULL);
        CREATE TABLE IF NOT EXISTS route_receipt_history(
            receipt_id TEXT PRIMARY KEY, receipt_digest TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS route_egress(
            dispatch TEXT PRIMARY KEY, grant_id TEXT NOT NULL, receipt_digest TEXT NOT NULL, units INTEGER NOT NULL);
        """)
    def record_observation(self,principal,gid,worker):
        """Trusted adapter must record every independently read observation,
        including zero capacity, BEFORE admission/egress. This commits even
        when a subsequent admission refuses. Never replenish implicitly."""
        self._coordinator(principal)
        now=self._observe()
        r=self._read(gid,worker,now,0)
        binding=self._binding(r);fingerprint=digest(r)
        with self.tx():
            previous=self._row("SELECT receipt_digest FROM route_receipt_history WHERE receipt_id=?",(r["receipt_id"],))
            require(previous is None or previous[0]==fingerprint,"quota receipt identity reused with different evidence")
            self.db.execute("INSERT OR IGNORE INTO route_receipt_history VALUES(?,?)",(r["receipt_id"],fingerprint))
            q=self._row("SELECT * FROM route_observations WHERE pool_id=?",(r["pool_id"],))
            if q:
                require(q["binding"]==binding and r["observed"]>=q["observed"],"quota observation route changed or regressed")
                if r["observed"]==q["observed"] or r["receipt_id"]==q["receipt_id"]:
                    require(q["receipt_id"]==r["receipt_id"] and q["receipt_digest"]==fingerprint,"quota observation conflicting replay")
                    return q["capacity_floor"]
                floor=min(q["capacity_floor"],r["remaining_units"])
                self.db.execute("UPDATE route_observations SET observed=?,receipt_id=?,receipt_digest=?,capacity_floor=? WHERE pool_id=?",
                                (r["observed"],r["receipt_id"],fingerprint,floor,r["pool_id"]))
            else:
                floor=r["remaining_units"]
                self.db.execute("INSERT INTO route_observations VALUES(?,?,?,?,?,?)",
                                (r["pool_id"],binding,r["observed"],r["receipt_id"],fingerprint,floor))
            return floor
    def _recorded_locked(self,r,units):
        q=self._row("SELECT * FROM route_observations WHERE pool_id=?",(r["pool_id"],))
        require(q is not None and q["binding"]==self._binding(r) and q["receipt_digest"]==digest(r)
                and q["capacity_floor"]>=units,"quota evidence not recorded, changed or conservatively depleted")
        return q
    # TIMESTAMP END 2026-12-24T13:17:49-05:00 | REVISION R000064
    def _read(self,gid,worker,now,units):
        # Cached exact native observation, not a call into the model or provider.
        r=self.read_route(gid,worker)
        require(isinstance(r,dict) and set(r)==FIELDS,"unavailable exact native quota evidence")
        require(self.verify_route(r) is True,"quota observation not authenticated")
        for field in ("receipt_id","grant_id","worker","route_id","pool_id","window_id","unit"):
            ident(r[field])
        require(r["grant_id"]==gid and r["worker"]==worker,"route/worker grant mismatch")
        require(type(r["remaining_units"]) is int and r["remaining_units"]>=units,
                "route quota exhausted or unknown")
        require(finite(r["observed"]) and 0<=now-r["observed"]<=30
                and finite(r["window_end"]) and now<r["window_end"],"stale quota or expired window")
        require(r["billing_mode"] in ("local","included","free") and r["metered_enabled"] is False,
                "metered or unverified paid fallback disabled")
        require(isinstance(r["config_digest"],str) and HEX.fullmatch(r["config_digest"]),"exact transport configuration digest required")
        self.check_registry()
        require(self.registry.route_allowed(worker,r["route_id"],r["config_digest"],r["billing_mode"]),"registered adapter route/config mismatch")
        return r
    @staticmethod
    def _binding(r):
        return digest({k:r[k] for k in ("grant_id","worker","route_id","pool_id","window_id","window_end","unit","billing_mode","metered_enabled","config_digest")})
    def _require_preference_gate(self):
        # TIMESTAMP START 2026-12-24T16:48:38-05:00 | REVISION R000106
        # Older fixture brokers cannot silently bypass an installed preference ledger.
        from anchor import PREFERENCE_TABLES
        names={r[0] for r in self.db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        present=set(PREFERENCE_TABLES)&names
        require(not present or (present==set(PREFERENCE_TABLES) and getattr(self,"_preference_gate",False) is True),"installed preference gate unavailable")
        # TIMESTAMP END 2026-12-24T16:48:38-05:00 | REVISION R000106
    def _route_admission_locked(self,grant,scope,units,now,task):
        self._require_preference_gate()
        r=self._read(grant["id"],grant["worker"],now,max(units,grant["units"]))
        require(grant["expires"]<=r["window_end"],"grant exceeds native quota window")
        require(r["unit"]==task["unit"],"native quota units do not match enrolled task")
        # TIMESTAMP START 2026-12-24T13:17:49-05:00 | REVISION R000064
        self._recorded_locked(r,units)
        require(not self._row("SELECT 1 FROM intents i JOIN claims c ON c.dispatch=i.dispatch WHERE i.grant_id=? AND c.active=1",(grant["id"],)),
                "same pool already active or unreconciled")
        # TIMESTAMP END 2026-12-24T13:17:49-05:00 | REVISION R000064
        # A different grant/alias sharing the same pool cannot create a second
        # local allowance. Rollovers need explicit reconciliation; fail closed.
        old=self._row("SELECT * FROM route_grants WHERE pool_id=?",(r["pool_id"],))
        binding=self._binding(r)
        if old:
            require(old["grant_id"]==grant["id"] and old["binding"]==binding,"shared quota pool already bound or route changed")
        else:
            require(not self._row("SELECT 1 FROM route_grants WHERE grant_id=?",(grant["id"],)),"grant route already bound")
            self.db.execute("INSERT INTO route_grants VALUES(?,?,?,?)",(grant["id"],r["pool_id"],binding,r["window_end"]))
    # TIMESTAMP START 2026-12-24T13:23:34-05:00 | REVISION R000066
    def _route_egress_locked(self,intent,claim,now,*,consumed=False):
        # TIMESTAMP END 2026-12-24T13:23:34-05:00 | REVISION R000066
        self._require_preference_gate()
        gid=intent["grant_id"]
        r=self._read(gid,claim["worker"],now,intent["units"])
        require(r["unit"]==self.task(claim["card"])["unit"],"native quota unit changed")
        old=self._row("SELECT * FROM route_grants WHERE grant_id=?",(gid,))
        require(old is not None and old["pool_id"]==r["pool_id"] and old["binding"]==self._binding(r),"route changed before egress")
        # TIMESTAMP START 2026-12-24T13:17:49-05:00 | REVISION R000064
        # TIMESTAMP START 2026-12-24T13:23:34-05:00 | REVISION R000066
        self._recorded_locked(r,0 if consumed else intent["units"])
        ticket=self._row("SELECT * FROM route_egress WHERE dispatch=?",(claim["dispatch"],))
        if consumed:
            require(ticket is not None and ticket["grant_id"]==gid and ticket["units"]==intent["units"] and ticket["receipt_digest"]==digest(r),
                    "ticket observation changed; hold and reconcile")
        else:
            require(ticket is None,"egress ticket already consumed; reconcile")
        # TIMESTAMP END 2026-12-24T13:23:34-05:00 | REVISION R000066
        # TIMESTAMP END 2026-12-24T13:17:49-05:00 | REVISION R000064
    # TIMESTAMP START 2026-12-24T13:17:49-05:00 | REVISION R000064
    def consume_egress(self,principal,dispatch,epoch,*,scope,board):
        """One-shot durable ticket immediately before bounded adapter egress.
        A positive ticket is not provider execution. No refund/retry on loss.
        The sole trusted transport must use this, not a boolean preflight.
        """
        self._coordinator(principal)
        now=self._observe()
        with self.tx():
            c,t=self._egress_locked(dispatch,epoch,now,scope,board)
            require(t["state"]=="Dispatching" and c["native_job"] is None,"not an undispatched claim")
            i=self._row("SELECT * FROM intents WHERE dispatch=?",(dispatch,))
            b=self._row("SELECT * FROM route_grants WHERE grant_id=?",(i["grant_id"],))
            q=self._row("SELECT * FROM route_observations WHERE pool_id=?",(b["pool_id"],))
            require(q["capacity_floor"]>=i["units"],"quota floor depleted")
            self.db.execute("INSERT INTO route_egress VALUES(?,?,?,?)",(dispatch,i["grant_id"],q["receipt_digest"],i["units"]))
            self.db.execute("UPDATE route_observations SET capacity_floor=capacity_floor-? WHERE pool_id=?",(i["units"],b["pool_id"]))
            ticket=digest([dispatch,epoch,q["receipt_digest"],i["units"]])
        # TIMESTAMP START 2026-12-24T13:23:34-05:00 | REVISION R000066
        # Only created after the durable transaction returns; cannot be
        # reconstructed from an old DB after process restart.
        self._issued[dispatch]=(ticket,epoch)
        return ticket
    def authorize_transport(self,principal,dispatch,epoch,ticket,*,scope,board):
        """Consume the same-process permit once AFTER independently anchored
        ticket readback. A failed check also burns the permit. Native send
        remains a separate physical effect; this is not exactly-once IO."""
        self._coordinator(principal)
        require(self._issued.pop(dispatch,None)==(ticket,epoch),"missing or already used in-memory permit")
        now=self._observe()
        with self.tx():
            c,t=self._egress_locked(dispatch,epoch,now,scope,board,consumed=True)
            require(t["state"]=="Dispatching" and c["native_job"] is None,"not an undispatched claim")
        self._active_transport[dispatch]=(ticket,epoch)
        return True
    def transport_alive(self,principal,dispatch,epoch,ticket,*,scope,board):
        """Only the live transport can query its continuing exact authority."""
        self._coordinator(principal)
        if self._active_transport.get(dispatch)!=(ticket,epoch) and self._issued.get(dispatch)!=(ticket,epoch):return False
        try:
            now=self._observe()
            with self.tx():
                c,t=self._egress_locked(dispatch,epoch,now,scope,board,consumed=True)
                return t["state"]=="Dispatching" and c["native_job"] is None
        except Refusal:return False
    def retire_transport(self,principal,dispatch):
        self._coordinator(principal)
        self._active_transport.pop(dispatch,None)
        self._issued.pop(dispatch,None)
    # TIMESTAMP END 2026-12-24T13:23:34-05:00 | REVISION R000066
    # TIMESTAMP END 2026-12-24T13:17:49-05:00 | REVISION R000064
# TIMESTAMP END 2026-12-24T13:13:48-05:00 | REVISION R000063
# TIMESTAMP END 2026-12-24T15:35:20-05:00 | REVISION R000092
