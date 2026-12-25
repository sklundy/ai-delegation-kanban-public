# TIMESTAMP START 2026-12-24T16:48:38-05:00 | REVISION R000106
"""Optional measured preference-aware admission contract.

No provider is contacted here. Trusted host adapters supply the actual verified
planner result and fresh exact quality rechecks; anchored state plus normal
owner, quota, mode, pacing, input, board and stop gates still control egress.
"""
import json
from dataclasses import dataclass,asdict
from broker import require,Refusal,digest,serial
from quota_pacing import PacedRouteAuthorityBroker
from owner_preferences import PreferenceLedger
from capability_evidence import OwnerPreference,preference_digest,sha,time_ok,policy_digest,choose_measured,assess

@dataclass(frozen=True)
class Selection:
    card:str
    revision:int
    scope_hash:str
    policy_digest:str
    registry_digest:str
    preference_generation:int
    preference_digest:str|None
    anchor_digest:str
    provider:str
    route_id:str
    config_digest:str
    grant_id:str
    unit:str
    units:int
    billing_mode:str
    observed:float
    evidence_digest:str

@dataclass(frozen=True)
class SelectionRecheck:
    dispatch:str
    selection_digest:str
    anchor_digest:str
    preference_generation:int
    preference_digest:str|None
    provider:str
    route_id:str
    config_digest:str
    policy_digest:str
    registry_digest:str
    quality_eligible:bool
    unresolved_critical_error:bool
    capability_digest:str
    observed:float
    receipt_digest:str

def exact_capability_snapshot(ledger,policy,provider,route,config,now):
    rows=ledger.observations(now)
    related=[x for x in rows if (x.provider,x.config_digest,x.task_type)==(provider,config,policy.task_type)]
    critical=any(x.critical_error for x in related)
    fingerprint=digest(sorted(serial(asdict(x)) for x in related))
    a=assess(policy,rows,provider,route,config,now)
    good=not critical and (a.status=="EXCELLENT" or a.status=="QUALIFIED" and not policy.require_excellent)
    return fingerprint,critical,good

def revalidate_selection(sel,dispatch,anchor_digest,policy,ledger,now,*,receipt_digest):
    require(policy_digest(policy)==sel.policy_digest and ledger.registry.fingerprint==sel.registry_digest and sha(receipt_digest),"current capability recheck configuration drift")
    fingerprint,critical,eligible=exact_capability_snapshot(ledger,policy,sel.provider,sel.route_id,sel.config_digest,now)
    return SelectionRecheck(dispatch,digest(asdict(sel)),anchor_digest,sel.preference_generation,sel.preference_digest,sel.provider,sel.route_id,sel.config_digest,sel.policy_digest,sel.registry_digest,eligible,critical,fingerprint,now,receipt_digest)

def recommend(store,job,policy,candidates,capability_ledger,pools,pending,uncertainty,now,*,grant,units,unit,verify_candidate,verify_mode_owner=lambda _:False):
    """Create a typed recommendation from actual measured selection. An
    authenticated host still verifies it; this is not an owner grant or permit.
    """
    require(type(units) is int and units>0,"verified native bound required")
    pref,state=store.resolve(job.card,job.revision,job.scope_hash,policy)
    selected,_,_=choose_measured(job,policy,candidates,capability_ledger,pools,pending,uncertainty,now,verify_candidate=verify_candidate,verify_mode_owner=verify_mode_owner,preference=pref,verify_preference=lambda p:store.verify_preference(p,policy),preference_state=state,verify_preference_state=lambda s:store.verify_current(s,policy))
    if selected is None:return None
    match=[c for c in candidates if c.route.route_id==selected.route_id]
    require(len(match)==1,"ambiguous selected configuration")
    c=match[0];binding=store.b.registry.binding(c.provider,selected.route_id,c.config_digest)
    require(binding is not None and grant["worker"]==c.provider and grant["cost_tier"]==binding.billing_mode and units<=grant["units"],"selection does not match exact grant")
    # A paid/included route must fit the already authorized native debit.
    require(selected.tier!="included" or len(selected.costs)==1 and selected.costs[0][1]<=units,"native debit is not bounded")
    evidence_digest,critical,eligible=exact_capability_snapshot(capability_ledger,policy,c.provider,selected.route_id,c.config_digest,now)
    if critical or not eligible:return None
    return Selection(job.card,job.revision,job.scope_hash,state.policy_digest,state.registry_digest,state.generation,state.preference_digest,state.anchor_digest,c.provider,selected.route_id,c.config_digest,grant["id"],unit,units,binding.billing_mode,now,evidence_digest)

class PreferenceRouteBroker(PacedRouteAuthorityBroker):
    def __init__(self,*args,preference_generation,preference_options,read_selection,verify_selection,read_recheck,verify_recheck,**kwargs):
        require(all(callable(x) for x in (read_selection,verify_selection,read_recheck,verify_recheck)),"trusted measured selection adapters required")
        super().__init__(*args,**kwargs)
        self.preferences=PreferenceLedger(self,preference_generation,**preference_options)
        self.read_selection=read_selection;self.verify_selection=verify_selection
        self.read_recheck=read_recheck;self.verify_recheck=verify_recheck
        self._preference_gate=True
    def _anchor_digest(self):
        # The existing parent _fresh_locked() has already independently checked
        # the current anchor within this transaction. Never use an old plan's
        # anchor as the current native-transport anchor.
        s=self.preferences.anchor.state()
        require(s["pending"] is None and s["confirmed"] is not None,"current preference anchor unavailable")
        return json.loads(s["confirmed"])["digest"]
    def _check_preference(self,sel,task,now,*,admission=False):
        row=self.preferences._row(task["card"],task["revision"])
        require(row is not None and (row["scope_hash"],row["policy_digest"],row["registry_digest"],row["generation"],row["preference_digest"])==(task["scope"],sel.policy_digest,sel.registry_digest,sel.preference_generation,sel.preference_digest),"preference generation or digest changed")
        pref=None
        if row["preference_digest"] is not None:
            body=json.loads(row["body"]);body["routes"]=tuple(body["routes"]);pref=OwnerPreference(**body)
            require(preference_digest(pref)==row["preference_digest"] and pref.issued<=now<pref.expires,"active preference expired or changed")
            require(pref.allow_unlisted is True or sel.route_id in pref.routes,"selected route outside owner preference")
            if admission:require(pref.expires-now>=60,"preference expires inside preflight margin")
        else:require(row["body"] is None,"invalid clear preference")
    def _check_native(self,s,task,r,gid,units):
        require((s.card,s.revision,s.scope_hash,s.registry_digest,s.provider,s.route_id,s.config_digest,s.grant_id,s.unit,s.units,s.billing_mode)==
                (task["card"],task["revision"],task["scope"],self.registry.fingerprint,r["worker"],r["route_id"],r["config_digest"],gid,task["unit"],units,r["billing_mode"]),"selected route/grant/task binding changed")
    def _route_admission_locked(self,grant,scope,units,now,task):
        require(self.db.execute("PRAGMA foreign_keys").fetchone()[0]==1,"foreign-key enforcement unavailable")
        super()._route_admission_locked(grant,scope,units,now,task)
        sel=self.read_selection(task["card"],task["revision"],grant["id"])
        require(type(sel) is Selection and sha(sel.evidence_digest) and sha(sel.anchor_digest) and time_ok(sel.observed) and 0<=now-sel.observed<=30 and self.verify_selection(sel) is True,"fresh measured selection receipt required")
        require(sel.anchor_digest==self._anchor_digest(),"selection checkpoint changed; replan before admission")
        r=self._read(grant["id"],grant["worker"],now,units);self._recorded_locked(r,units)
        self._check_native(sel,task,r,grant["id"],units);self._check_preference(sel,task,now,admission=True)
        require(not self.preferences._active(task) and not self.preferences._pending(task),"selected target or writeback unreconciled")
        # Existing broker computes this same dispatch id during reservation.
        # Deferred FK binds the stamp to the actual claim and rolls it back
        # together with debit, intent and outbox if admission fails.
        d=digest([task["card"],task["revision"],task["attempt"]+1]);body=asdict(sel)
        self.db.execute("INSERT INTO owner_preference_dispatch VALUES(?,?,?,?,?)",(d,digest(body),serial(body),sel.preference_generation,sel.preference_digest))
    def _route_egress_locked(self,intent,claim,now,*,consumed=False):
        super()._route_egress_locked(intent,claim,now,consumed=consumed)
        row=self._row("SELECT * FROM owner_preference_dispatch WHERE dispatch=?",(claim["dispatch"],))
        require(row is not None,"measured selection stamp absent")
        body=json.loads(row["body"]);sel=Selection(**body)
        require(digest(body)==row["selection_digest"] and (sel.preference_generation,sel.preference_digest)==(row["generation"],row["preference_digest"]),"selection stamp changed")
        task=self.task(claim["card"]);r=self._read(intent["grant_id"],claim["worker"],now,intent["units"])
        self._check_native(sel,task,r,intent["grant_id"],intent["units"]);self._check_preference(sel,task,now)
        check=self.read_recheck(claim["dispatch"],row["selection_digest"])
        require(type(check) is SelectionRecheck and check.quality_eligible is True and check.unresolved_critical_error is False and sha(check.capability_digest) and sha(check.receipt_digest) and time_ok(check.observed) and 0<=now-check.observed<=30 and self.verify_recheck(check) is True,"fresh selection quality/identity recheck required")
        require((check.dispatch,check.selection_digest,check.anchor_digest,check.preference_generation,check.preference_digest,check.provider,check.route_id,check.config_digest,check.policy_digest,check.registry_digest)==
                (claim["dispatch"],row["selection_digest"],self._anchor_digest(),sel.preference_generation,sel.preference_digest,sel.provider,sel.route_id,sel.config_digest,sel.policy_digest,sel.registry_digest),"selection recheck does not match immutable admission")
# TIMESTAMP END 2026-12-24T16:48:38-05:00 | REVISION R000106
