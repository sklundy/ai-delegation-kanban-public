# TIMESTAMP START 2026-12-24T15:35:20-05:00 | REVISION R000092
# TIMESTAMP START 2026-12-24T14:05:19-05:00 | REVISION R000074
"""Optional atomic standing-rule candidate. No production transport or activation.
A trusted coordinator must supply independently authenticated native facts. The
existing exact finite owner route remains default; no generic card can invoke
this class through the board. Existing non-standing ledgers are not migrated.
"""
from pathlib import Path
import sqlite3
# TIMESTAMP START 2026-12-24T14:19:20-05:00 | REVISION R000077
import re,math
# TIMESTAMP END 2026-12-24T14:19:20-05:00 | REVISION R000077
from types import SimpleNamespace
from broker import digest,require
from adapters import scope_digest
from route_budget import RouteAuthorityBroker
from standing_intake import StandingShadow,parse
from anchor import STANDING_TABLES
class StandingRouteBroker(RouteAuthorityBroker):
    def __init__(self,database,*args,read_standing_grant,read_standing_card,verify_standing_grant,
                 verify_standing_card,verify_public,verify_toolfree_config,is_standing_revoked,verify_retry_evidence=None,**kw):
        path=Path(database)
        if path.exists():
            c=sqlite3.connect(path.resolve().as_uri()+"?mode=ro",uri=True)
            try:
                names={r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table'")}
                require(not names or set(STANDING_TABLES)<=names,"standing mode requires a separate new or standing ledger")
            finally:c.close()
        super().__init__(database,*args,**kw)
        # TIMESTAMP START 2026-12-24T14:19:20-05:00 | REVISION R000077
        self._context=None;self._retry_context=None
        self.verify_retry_evidence=verify_retry_evidence if callable(verify_retry_evidence) else lambda _:False
        # TIMESTAMP END 2026-12-24T14:19:20-05:00 | REVISION R000077
        self.read_standing_grant=read_standing_grant;self.read_standing_card=read_standing_card
        self.validator=SimpleNamespace(verify_grant=verify_standing_grant,verify_card=verify_standing_card,
            verify_public=verify_public,verify_route=verify_toolfree_config,is_revoked=is_standing_revoked)
        self.db.executescript("""
        CREATE TABLE IF NOT EXISTS standing_grants(id TEXT PRIMARY KEY,fingerprint TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS standing_attempts(
         dispatch TEXT PRIMARY KEY REFERENCES intents(dispatch), grant_id TEXT NOT NULL REFERENCES standing_grants(id),
         card TEXT NOT NULL, native_revision TEXT NOT NULL,raw_sha TEXT NOT NULL,dedup TEXT NOT NULL,
         ticket TEXT NOT NULL UNIQUE,at REAL NOT NULL,
         UNIQUE(grant_id,card,native_revision),UNIQUE(grant_id,dedup));
        CREATE TABLE IF NOT EXISTS standing_retries(parent_dispatch TEXT PRIMARY KEY REFERENCES standing_attempts(dispatch), dispatch TEXT UNIQUE NOT NULL REFERENCES intents(dispatch), evidence_digest TEXT NOT NULL, classification TEXT NOT NULL, at REAL NOT NULL);
        """)
    def details(self,gid,card,now):
        g=self.read_standing_grant(gid);c=self.read_standing_card(card)
        require(isinstance(g,dict) and g.get("grant_id")==gid and isinstance(c,dict) and c.get("card")==card,"unmatched standing readback")
        ticket,h,dup=StandingShadow.fresh(self.validator,g,c,now)
        op,_,_,_=parse(c["description"])
        scope={"target":"hermes-standing-local","template":"hermes-text-v1-"+op,"input_ids":[h],
               "tools":[],"destinations":[card],"cost_tier":"free"}
        return g,c,ticket,h,dup,scope
    @staticmethod
    def derived(g,c,ticket,scope,revision,parent=None):
        return {"envelope_id":digest(["standing-authorized-v1",ticket,revision] if parent is None else ["standing-linked-retry-v1",ticket,revision,parent]),"issuer_id":g["owner"],
                "source":"verified_standing_grant","source_receipt":g["receipt"],"card":c["card"],"revision":revision,
                "scope_hash":scope_digest(scope),"not_before":g["not_before"],"expires":g["expires"],"worker":"Hermes"}
    def admit_standing(self,principal,gid,card,revision,grant,board,*,seconds=60,fault=None):
        self._coordinator(principal);require(self._context is None,"concurrent standing admission")
        # Observe wall high-water even for failed external readback.
        now=self._observe()
        g,c,t,h,dup,scope=self.details(gid,card,now);env=self.derived(g,c,t,scope,revision)
        self._context=(gid,card,env,grant["id"])
        try:return self.admit(principal,card,revision,"Hermes",scope,env,grant,board,units=1,seconds=seconds,fault=fault)
        finally:self._context=None
    # TIMESTAMP START 2026-12-24T14:19:20-05:00 | REVISION R000077
    def _check_retry(self,parent,evidence,g,c,t,now,*,before_reserve):
        require(type(evidence) is dict and set(evidence)=={"parent","classification","receipt","new_evidence","observed","worker_stopped","model_request_stopped","never_invoked","no_result","no_external_effect","health_changed","priority_clear"},"incomplete retry evidence")
        require(evidence["parent"]==parent and evidence["classification"] in ("A","B")
                and all(isinstance(evidence[k],str) and re.fullmatch(r"[a-f0-9]{64}",evidence[k]) for k in ("receipt","new_evidence"))
                and evidence["receipt"]!=evidence["new_evidence"],"retry evidence not linked")
        require(type(evidence["observed"]) in (float,int) and math.isfinite(evidence["observed"]) and 0<=now-evidence["observed"]<=30,"retry evidence stale")
        require(all(evidence[k] is True for k in ("worker_stopped","model_request_stopped","no_result","no_external_effect","health_changed","priority_clear")),"prior effect/request uncertain or no new readiness")
        require(evidence["never_invoked"] is (evidence["classification"]=="A") and self.verify_retry_evidence(evidence) is True,"unverified retry classification")
        old=self._row("SELECT a.*,g.fingerprint,c.active,c.state,c.revision FROM standing_attempts a JOIN standing_grants g ON a.grant_id=g.id JOIN claims c ON a.dispatch=c.dispatch WHERE a.dispatch=?",(parent,))
        require(old is not None and old["active"]==0 and old["state"]=="Reconciled","parent is not an initial reconciled attempt")
        require(old["grant_id"]==g["grant_id"] and old["fingerprint"]==digest(g) and old["card"]==c["card"]
                and old["native_revision"]==c["revision"] and old["ticket"]==t,"retry changed logical identity")
        require(now-old["at"]>=600,"bounded retry backoff")
        require(not self._row("SELECT 1 FROM standing_retries WHERE parent_dispatch=?",(parent,)),"one retry already used")
        if before_reserve:
            task=self.task(c["card"])
            require(task["state"]=="Stuck" and task["current_dispatch"]==parent and task["revision"]==old["revision"],"prior task not reconciled stuck")
        return old
    def admit_linked_retry(self,principal,parent,evidence,gid,card,revision,grant,board,*,seconds=60,fault=None):
        self._coordinator(principal);require(self._context is None and self._retry_context is None,"concurrent standing admission")
        now=self._observe();g,c,t,h,dup,scope=self.details(gid,card,now)
        self._check_retry(parent,evidence,g,c,t,now,before_reserve=True)
        env=self.derived(g,c,t,scope,revision,parent)
        self._context=(gid,card,env,grant["id"]);self._retry_context=(parent,evidence)
        try:return self.admit(principal,card,revision,"Hermes",scope,env,grant,board,units=1,seconds=seconds,fault=fault)
        finally:self._context=None;self._retry_context=None
    def _standing_before_reserve_locked(self,envelope,scope,now):
        if self._retry_context is None:return
        require(self._context is not None and envelope["source"]=="verified_standing_grant","retry context mismatch")
        gid,card,_,native_grant=self._context;parent,evidence=self._retry_context
        g,c,t,h,dup,actual=self.details(gid,card,now)
        prior=self._check_retry(parent,evidence,g,c,t,now,before_reserve=True)
        require(actual==scope and prior["revision"]==envelope["revision"] and self._row("SELECT grant_id FROM intents WHERE dispatch=?",(parent,))[0]==native_grant,"retry scope or route grant changed")
        # Only inside existing atomic broker transaction; rollback returns task
        # to Stuck, never grants a general requeue or reconstructs parent ticket.
        self.db.execute("UPDATE tasks SET state='Waiting' WHERE card=? AND state='Stuck'",(card,))

    # TIMESTAMP END 2026-12-24T14:19:20-05:00 | REVISION R000077
    def _standing_origin(self,envelope,card,revision,scope,now):
        if self._context is None:return False
        gid,expected_card,expected_env,_=self._context
        if card!=expected_card or envelope!=expected_env:return False
        g,c,t,_,_,s=self.details(gid,card,now)
        # TIMESTAMP START 2026-12-24T14:19:20-05:00 | REVISION R000077
        parent=self._retry_context[0] if self._retry_context else None
        return s==scope and self.derived(g,c,t,s,revision,parent)==envelope
        # TIMESTAMP END 2026-12-24T14:19:20-05:00 | REVISION R000077
    def _standing_commit_locked(self,envelope,scope,board,now,dispatch):
        if envelope["source"]!="verified_standing_grant":
            require(scope["target"]!="hermes-standing-local","reserved standing target requires exact derived authority")
            return super()._standing_commit_locked(envelope,scope,board,now,dispatch)
        require(self.db.in_transaction and self._context is not None,"standing atomic context absent")
        gid,card,expected_env,native_grant=self._context
        g,c,t,h,dup,s=self.details(gid,card,now)
        # TIMESTAMP START 2026-12-24T14:19:20-05:00 | REVISION R000077
        parent=self._retry_context[0] if self._retry_context else None
        require(s==scope and self.derived(g,c,t,s,envelope["revision"],parent)==envelope==expected_env,"standing authority changed")
        # TIMESTAMP END 2026-12-24T14:19:20-05:00 | REVISION R000077
        intent=self._row("SELECT grant_id FROM intents WHERE dispatch=?",(dispatch,))
        require(intent is not None and intent[0]==native_grant,"standing route grant changed")
        r=self._read(native_grant,"Hermes",now,1)
        require(r["billing_mode"]=="local" and r["metered_enabled"] is False and r["config_digest"]==g["route"],"standing exact local route changed")
        self.db.execute("INSERT OR IGNORE INTO standing_grants VALUES(?,?)",(gid,digest(g)))
        require(self._row("SELECT fingerprint FROM standing_grants WHERE id=?",(gid,))[0]==digest(g),"standing grant mutated")
        # TIMESTAMP START 2026-12-24T14:19:20-05:00 | REVISION R000077
        count=self._row("SELECT count(*) FROM standing_attempts WHERE at>?",(now-86400,))[0]+self._row("SELECT count(*) FROM standing_retries WHERE at>?",(now-86400,))[0]
        require(count<4,"rolling attempt cap")
        if parent is not None:
            evidence=self._retry_context[1]
            self._check_retry(parent,evidence,g,c,t,now,before_reserve=False)
            self.db.execute("INSERT INTO standing_retries VALUES(?,?,?,?,?)",(parent,dispatch,digest(evidence),evidence["classification"],now))
            return
        require(not self._row("SELECT 1 FROM standing_retries r JOIN standing_attempts a ON r.parent_dispatch=a.dispatch WHERE a.card=? AND r.at>?",(card,now-7200)),"card cooldown after retry")
        # TIMESTAMP END 2026-12-24T14:19:20-05:00 | REVISION R000077
        require(not self._row("SELECT 1 FROM standing_attempts WHERE card=? AND at>?",(card,now-7200)),"card cooldown")
        require(not self._row("SELECT 1 FROM standing_attempts WHERE grant_id=? AND (dedup=? OR (card=? AND native_revision=?))",(gid,dup,card,c["revision"])),"standing duplicate")
        require(not self._row("SELECT 1 FROM standing_attempts a JOIN claims c ON a.dispatch=c.dispatch WHERE c.active=1",()),"standing active/unreconciled claim")
        self.db.execute("INSERT INTO standing_attempts VALUES(?,?,?,?,?,?,?,?)",(dispatch,gid,card,c["revision"],h,dup,t,now))
    def _standing_egress_locked(self,intent,claim,scope,board,now):
        r=self._row("SELECT a.*,g.fingerprint FROM standing_attempts a JOIN standing_grants g ON a.grant_id=g.id WHERE a.dispatch=?",(claim["dispatch"],))
        # TIMESTAMP START 2026-12-24T14:19:20-05:00 | REVISION R000077
        parent=None
        if r is None:
            r=self._row("SELECT a.*,g.fingerprint,rr.parent_dispatch FROM standing_retries rr JOIN standing_attempts a ON rr.parent_dispatch=a.dispatch JOIN standing_grants g ON a.grant_id=g.id WHERE rr.dispatch=?",(claim["dispatch"],))
            if r is not None:parent=r["parent_dispatch"]
        # TIMESTAMP END 2026-12-24T14:19:20-05:00 | REVISION R000077
        if r is None:
            # Any standing task target with missing attempt is a hard hold.
            require(claim["target"]!="hermes-standing-local","standing attempt missing")
            return
        g,c,t,h,dup,s=self.details(r["grant_id"],r["card"],now)
        require(digest(g)==r["fingerprint"] and s==scope and (t,h,dup,c["revision"])==(r["ticket"],r["raw_sha"],r["dedup"],r["native_revision"]),"standing source or grant drift")
        require(digest(self.derived(g,c,t,s,claim["revision"],parent))==intent["envelope_hash"],"standing envelope changed")
        route=self._read(intent["grant_id"],"Hermes",now,1)
        require(route["billing_mode"]=="local" and route["config_digest"]==g["route"] and route["metered_enabled"] is False,"standing route drift")

# TIMESTAMP END 2026-12-24T14:05:19-05:00 | REVISION R000074
# TIMESTAMP END 2026-12-24T15:35:20-05:00 | REVISION R000092
