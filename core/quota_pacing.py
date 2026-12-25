# TIMESTAMP START 2026-12-24T15:35:20-05:00 | REVISION R000092
# TIMESTAMP START 2026-12-24T15:26:11-05:00 | REVISION R000090
"""No-reserve, quota-aware route planning and opt-in exact admission gate.

Planning is not execution permission. Trusted adapters supply actual provider
observations, bounded costs, route/quality/privacy eligibility, and authenticated
urgency. Included-only execution is enforced separately by the existing broker.
Percentages never become fabricated integer credits.
"""
from dataclasses import dataclass,replace
import math
from fractions import Fraction
from broker import require,digest
from route_budget import RouteAuthorityBroker
from consumption_mode import ModeEvidence,mode_allowed

PRIORITIES={"LOW":0,"MEDIUM":1,"HIGH":2,"URGENT":3}
POLL_SECONDS=600
def finite(x): return type(x) in (int,float) and math.isfinite(x)
def positive_int(x): return type(x) is int and x>0
def nonnegative_int(x): return type(x) is int and x>=0
@dataclass(frozen=True)
class Pool:
    pool_id:str
    window_id:str
    unit:str
    kind:str                 # exact | percent | unknown
    capacity:int|None
    remaining:int|None
    observed:float
    window_start:float|None
    reset_at:float|None
    config_digest:str
    verified:bool
    included_only:bool       # independently verified hard stop, not a prompt
    halted:bool=False
@dataclass(frozen=True)
class Job:
    card:str
    revision:int
    scope_hash:str
    priority:str
    urgent_owner_verified:bool=False
    deadline:float|None=None
    useful:bool=True
    previous_effect:str="none" # none | settled_no_effect | completed | uncertain | running
@dataclass(frozen=True)
class Route:
    route_id:str
    tier:str
    eligible:bool
    ready:bool
    quality_verified:bool
    duration_upper:int  # verified execution cap, not an average
    costs:tuple[tuple[str,int],...]=()
    included_only_verified:bool=False
    mode_evidence:ModeEvidence|None=None
    mode_approval:object=None
    setup_upper:int=0  # independently bounded queue/setup overhead
@dataclass(frozen=True)
class Decision:
    status:str
    remaining_after:int|None=None
    pacing_target:int|None=None
    detail:str=""
def priority(job):
    if job.priority=="URGENT" and job.urgent_owner_verified is not True:return PRIORITIES["HIGH"]
    return PRIORITIES.get(job.priority,-1)
def eligible_job(j,now):
    return type(j.revision) is int and j.revision>=1 and j.useful is True and priority(j)>=0 and j.previous_effect in ("none","settled_no_effect") and (j.deadline is None or finite(j.deadline) and j.deadline>now)
def decide(pool,job,cost_upper,now,*,pending_units=0,uncertain_cost_units=0,duration_upper=1,poll_seconds=POLL_SECONDS):
    # No fixed percentage reserve: only actual pending debits and an
    # evidence-backed cost uncertainty term, both in the exact native unit.
    if not finite(now) or not eligible_job(job,now):return Decision("HOLD_TASK")
    if (not pool.verified or pool.halted or not finite(pool.observed)
        or not 0<=now-pool.observed<=30 or not pool.included_only):return Decision("HOLD_QUOTA_OR_COST_ROUTE")
    if pool.kind=="percent":
        if pool.unit!="basis-points" or pool.capacity!=10000 or not nonnegative_int(pool.remaining) or pool.remaining>10000:
            return Decision("HOLD_QUOTA_UNKNOWN")
        # Provider percent is a genuine fraction, not a count of purchasable
        # credits. Even Urgent cannot turn it into automatic paid authority.
        return Decision("ADVISORY_PERCENT_ONLY",detail="No independently verified exact bounded quota")
    if pool.kind!="exact" or not positive_int(pool.capacity) or not nonnegative_int(pool.remaining) or pool.remaining>pool.capacity or not pool.unit:
        return Decision("HOLD_QUOTA_UNKNOWN")
    if not all((positive_int(cost_upper),nonnegative_int(pending_units),nonnegative_int(uncertain_cost_units),
                positive_int(duration_upper),positive_int(poll_seconds))):return Decision("HOLD_COST_UNKNOWN")
    if not finite(pool.window_start) or not finite(pool.reset_at) or not pool.window_start<=now<pool.reset_at or pool.observed<pool.window_start:
        return Decision("HOLD_RESET_OR_WINDOW_UNVERIFIED")
    if now+duration_upper>=pool.reset_at:return Decision("HOLD_WINDOW_RUNTIME")
    if job.deadline is not None and now+duration_upper>job.deadline:return Decision("HOLD_DEADLINE")
    after=pool.remaining-pending_units-uncertain_cost_units-cost_upper
    if after<0:return Decision("HOLD_HARD_QUOTA",after)
    # Target at next poll, rounded upward using exact integer/rational
    # arithmetic. At reset the target tends to zero; no quota is set aside.
    # Last 10% of the window capped at six hours: useful jobs that can
    # finish before reset may run against actual verified headroom.
    span=Fraction(str(pool.reset_at))-Fraction(str(pool.window_start))
    left=Fraction(str(pool.reset_at))-Fraction(str(now))
    near=left<=min(span/10,Fraction(21600))
    horizon=min(left,Fraction(poll_seconds))
    raw=pool.capacity*(left-horizon)/span
    target=0 if near else math.ceil(raw)
    if priority(job)==PRIORITIES["URGENT"]:
        return Decision("ALLOW_URGENT",after,target)
    if after<target:return Decision("DEFER_PACING",after,target)
    return Decision("ALLOW_NEAR_RESET" if near else "ALLOW_PACED",after,target)
# TIMESTAMP START 2026-12-24T15:32:44-05:00 | REVISION R000091
@dataclass(frozen=True)
class UrgentOverride:
    receipt:str
    targets:tuple[tuple[str,int,str],...] # card, revision, exact scope hash
    selection:str                        # selected | all-current
    snapshot_digest:str
    issued:float
    expires:float|None=None

def target(job):return (job.card,job.revision,job.scope_hash)
def create_urgent_override(receipt,visible_jobs,selected,selection,now,*,verified_complete_snapshot=False,expires=None):
    """Construct a proposal for a user-confirmed exact priority change only.
    The adapter must separately present/verify the actual owner receipt.
    No implicit future cards or spend authority.
    """
    require(isinstance(receipt,str) and bool(receipt) and finite(now) and selection in ("selected","all-current"),"invalid urgency proposal")
    ids=tuple(sorted(target(j) for j in visible_jobs if j.useful and j.previous_effect!="completed"))
    require(len(ids)==len(set(ids)) and len(ids)>0 and len({k[0] for k in ids})==len(ids),"invalid current snapshot")
    if selection=="all-current":
        require(verified_complete_snapshot is True and selected is None,"complete exact current snapshot required")
        wanted=ids
    else:
        require(isinstance(selected,(tuple,list)) and bool(selected) and len(set(selected))==len(selected) and set(selected)<=set(ids),"unknown or repeated selected task")
        wanted=tuple(sorted(selected))
    require(expires is None or finite(expires) and expires>now,"invalid urgency expiry")
    return UrgentOverride(receipt,wanted,selection,digest(list(ids)),now,expires)

def apply_urgent_override(base_jobs,override,now,*,verify_owner,verify_not_revoked):
    """Resolve from base priorities at each planning/egress boundary.
    Owner may clear the override; changed task scope/revision is not urgent.
    Do not persist derived urgency as a permanent base priority.
    """
    require(isinstance(override,UrgentOverride) and callable(verify_owner) and callable(verify_not_revoked),"trusted urgency receipt adapter required")
    clean=[replace(j,urgent_owner_verified=False) for j in base_jobs]
    if (not finite(now) or not finite(override.issued) or now<override.issued
        or override.expires is not None and now>=override.expires
        or verify_owner(override) is not True or verify_not_revoked(override.receipt) is not True):
        return clean
    wanted=set(override.targets)
    require(len(wanted)==len(override.targets),"duplicate override target")
    return [replace(j,priority="URGENT",urgent_owner_verified=True) if target(j) in wanted and j.previous_effect!="completed" and j.useful else j for j in clean]
# TIMESTAMP END 2026-12-24T15:32:44-05:00 | REVISION R000091
def ordered_jobs(jobs,now):
    return sorted((j for j in jobs if eligible_job(j,now)),key=lambda j:(-priority(j),math.inf if j.deadline is None else j.deadline,j.card,j.revision))
def route_runtime(r):return r.duration_upper+r.setup_upper
def choose(job,routes,pools,pending,uncertainty,now,*,verify_mode_owner=lambda _:False):
    if not eligible_job(job,now):return None,{"task":"HOLD_TASK"}
    valid=[r for r in routes if r.eligible is True and r.ready is True and r.quality_verified is True and positive_int(r.duration_upper) and nonnegative_int(r.setup_upper)
           and (job.deadline is None or now+route_runtime(r)<=job.deadline)]
    free=sorted((r for r in valid if r.tier in ("deterministic","local_free") and not r.costs),key=lambda r:(r.tier!="deterministic",route_runtime(r),r.route_id))
    if free:return free[0],{}
    choices=[];held={}
    for r in valid:
        if r.tier!="included" or r.included_only_verified is not True or not r.costs:
            held[r.route_id]="HOLD_COST_ROUTE";continue
        mode=r.mode_evidence
        if (not isinstance(mode,ModeEvidence) or mode.route_id!=r.route_id
            or not mode_allowed(mode,target(job),r.mode_approval,now,verify_owner=verify_mode_owner)):
            held[r.route_id]="HOLD_MODE_CONFIRMATION";continue
        if mode.classification=="increased" and (len(r.costs)!=1 or mode.cost_upper!=r.costs[0][1]):
            held[r.route_id]="HOLD_MODE_SCOPE";continue
        ids=[p for p,_ in r.costs]
        if len(ids)!=len(set(ids)) or any(i not in pools or pools[i].pool_id!=i for i in ids):
            held[r.route_id]="HOLD_CANONICAL_POOL";continue
        ds=[decide(pools[i],job,cost,now,pending_units=pending.get(i,0),uncertain_cost_units=uncertainty.get(i,0),duration_upper=route_runtime(r)) for i,cost in r.costs]
        if not all(d.status.startswith("ALLOW") for d in ds):
            held[r.route_id]=",".join(d.status for d in ds);continue
        # Normalized maximum fraction consumed, not apples-to-oranges token counts.
        strain=max(Fraction(cost,pools[i].capacity) for i,cost in r.costs)
    # TIMESTAMP START 2026-12-24T15:41:26-05:00 | REVISION R000095
        # Impending reset preference only after every applicable quota and
        # access gate passed. Shared multi-window routes rank as near only when
        # all applicable windows are near; do not consume a distant scarce pool
        # just because another one resets soon.
        near=all(0<pools[i].reset_at-now<=min((pools[i].reset_at-pools[i].window_start)/10,21600) for i in ids)
        reset_distance=max(pools[i].reset_at-now for i in ids) if near else math.inf
        choices.append((not near,strain,reset_distance,route_runtime(r),r.route_id,r))
    if not choices:return None,held
    return min(choices,key=lambda x:x[:5])[5],held
    # TIMESTAMP END 2026-12-24T15:41:26-05:00 | REVISION R000095
def may_switch(previous_effect,old_pools,new_pools):
    # Actual broker must reconcile old claim/intent and debit before a new
    # dispatch. A route alias with an exhausted shared pool is not new quota.
    return previous_effect in ("none","settled_no_effect") and bool(new_pools) and not set(old_pools)&set(new_pools)

class PacedRouteAuthorityBroker(RouteAuthorityBroker):
    """Optional exact single-pool adapter; multi-window automatic egress is
    held until all applicable limits have atomic write-side enforcement.
    No changes to ordinary local/Hermes standing path or existing ledgers.
    """
    def __init__(self,*a,read_pacing,verify_pacing,verify_mode_owner=lambda _:False,**kw):
        require(callable(read_pacing) and callable(verify_pacing),"trusted quota pacing adapter required")
        self.read_pacing=read_pacing;self.verify_pacing=verify_pacing;self.verify_mode_owner=verify_mode_owner
        super().__init__(*a,**kw)
    def _pacing_locked(self,r,task,units,now,dispatch=None,check_pacing=True):
        if r["billing_mode"] in ("local","free"):return
        require(r["billing_mode"]=="included","metered route forbidden")
        proof=self.read_pacing(task["card"],task["scope"],r)
        require(isinstance(proof,dict) and set(proof)=={"pool","job","cost_upper","uncertainty","duration_upper","applicable_pool_ids","mode_evidence","mode_approval"} and self.verify_pacing(proof,r,task) is True,"unverified pacing evidence")
        p,j=proof["pool"],proof["job"];require(isinstance(p,Pool) and isinstance(j,Job),"invalid pacing evidence")
        require(j.card==task["card"] and j.revision==task["revision"] and j.scope_hash==task["scope"],"pacing task binding changed")
        m=proof["mode_evidence"]
        require(isinstance(m,ModeEvidence) and (m.provider,m.route_id,m.config_digest,m.unit,m.cost_upper)==
                (r["worker"],r["route_id"],r["config_digest"],r["unit"],proof["cost_upper"]),"consumption mode evidence not bound to actual route")
        attempt=task["attempt"]+(1 if dispatch is None else 0)
        require(mode_allowed(m,target(j),proof["mode_approval"],now,verify_owner=self.verify_mode_owner,attempt=attempt),"higher-consumption mode requires exact owner confirmation")
        if m.classification=='increased':
            require(units==m.cost_upper,"increased-mode debit must match exact approved bound")
        # At final physical egress, recheck the independently verified total
        # wall-time cap against the reset and deadline, even after the ticket
        # was consumed. Do not debit the consumed ticket a second time.
        require(positive_int(proof["duration_upper"]) and now+proof["duration_upper"]<r["window_end"]
                and (j.deadline is None or finite(j.deadline) and now+proof["duration_upper"]<=j.deadline),
                "runtime no longer fits verified window")
        if not check_pacing:return
        # Each actual provider window needs its own atomic reservation. The
        # current broker supports one; do not allow a partial multi-pool gate.
        require(proof["applicable_pool_ids"]==[p.pool_id] and p.kind=="exact","multi-window or coarse quota needs independently verified enforcement")
        require((p.pool_id,p.window_id,p.unit,p.remaining,p.reset_at,p.observed,p.config_digest)==
                (r["pool_id"],r["window_id"],r["unit"],r["remaining_units"],r["window_end"],r["observed"],r["config_digest"]),"pacing observation is not the exact live route receipt")
        require(positive_int(proof["cost_upper"]) and proof["cost_upper"]<=units,"grant does not bound this job's conservative cost")
        floor=self._row("SELECT capacity_floor FROM route_observations WHERE pool_id=?",(p.pool_id,))
        require(floor is not None,"missing durable quota floor")
        pending=self._row("""SELECT COALESCE(SUM(i.units),0) FROM intents i JOIN claims c ON c.dispatch=i.dispatch
          JOIN route_grants g ON g.grant_id=i.grant_id LEFT JOIN route_egress e ON e.dispatch=i.dispatch
          WHERE g.pool_id=? AND c.active=1 AND e.dispatch IS NULL AND (? IS NULL OR c.dispatch<>?)""",(p.pool_id,dispatch,dispatch))[0]
        # Actual current floor already captures prior consumed tickets.
        p=Pool(p.pool_id,p.window_id,p.unit,p.kind,p.capacity,min(p.remaining,floor[0]),p.observed,p.window_start,p.reset_at,p.config_digest,p.verified,p.included_only,p.halted)
        decision=decide(p,j,units,now,pending_units=pending,uncertain_cost_units=proof["uncertainty"],duration_upper=proof["duration_upper"])
        require(decision.status.startswith("ALLOW"),"quota pacing: "+decision.status)
    def _route_admission_locked(self,grant,scope,units,now,task):
        super()._route_admission_locked(grant,scope,units,now,task)
        self._pacing_locked(self._read(grant["id"],grant["worker"],now,units),task,units,now)
    def _route_egress_locked(self,intent,claim,now,*,consumed=False):
        super()._route_egress_locked(intent,claim,now,consumed=consumed)
        self._pacing_locked(self._read(intent["grant_id"],claim["worker"],now,intent["units"]),self.task(claim["card"]),intent["units"],now,claim["dispatch"],check_pacing=not consumed)
# TIMESTAMP END 2026-12-24T15:26:11-05:00 | REVISION R000090
# TIMESTAMP END 2026-12-24T15:35:20-05:00 | REVISION R000092
