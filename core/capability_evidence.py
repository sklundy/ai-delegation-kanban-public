# TIMESTAMP START 2026-12-24T16:10:28-05:00 | REVISION R000099
"""Task-specific evidence, not authority, reputation, or a paid benchmark runner."""
from dataclasses import asdict,dataclass,replace
import hashlib,json,math,sqlite3
from provider_registry import ProviderRegistry,ID,HEX
from quota_pacing import Route,choose,route_runtime

def need(ok,msg):
    if not ok:raise ValueError(msg)
def sid(x):return isinstance(x,str) and bool(ID.fullmatch(x))
def sha(x):return isinstance(x,str) and bool(HEX.fullmatch(x))
def uint(x):return type(x) is int and x>=0
def time_ok(x):return type(x) in (int,float) and math.isfinite(x) and x>=0
def packed(x):return json.dumps(x,sort_keys=True,separators=(",",":"),allow_nan=False)
def hashval(s):return hashlib.sha256(s.encode()).hexdigest()

@dataclass(frozen=True)
class Policy:
    task_type:str
    suite_digest:str
    rubric_digest:str
    evaluator_digest:str
    required_cases:tuple[str,...]
    quality_floor_bps:int
    excellent_floor_bps:int
    first_pass_floor_bps:int
    max_age_seconds:int
    production_min_jobs:int=3
    require_excellent:bool=False

@dataclass(frozen=True)
class Evidence:
    provider:str
    route_id:str
    config_digest:str
    task_type:str
    suite_digest:str
    rubric_digest:str
    evaluator_digest:str
    evaluator_id:str
    kind:str               # paired held-out benchmark, or actual independently reviewed job
    case_id:str            # approved pseudonymous case / job identity
    run_id:str
    receipt_digest:str
    score_bps:int
    passed:bool
    first_pass:bool
    critical_error:bool
    elapsed_ms:int         # end-to-end to acceptance or failure, includes retry and review
    review_ms:int
    measured_cost:int|None
    cost_unit:str|None
    observed:float

@dataclass(frozen=True)
class Assessment:
    status:str
    score_bps:int|None
    first_pass_bps:int|None
    paired_cases:int
    required_cases:int
    p50_ms:int|None
    p90_ms:int|None
    production_jobs:int
    production_pass_bps:int|None
    newest_observation:float|None
    note:str=""

def validate_policy(p):
    need(type(p) is Policy and sid(p.task_type) and all(sha(x) for x in (p.suite_digest,p.rubric_digest,p.evaluator_digest)),"exact suite/rubric/evaluator policy required")
    need(type(p.required_cases) is tuple and 3<=len(p.required_cases)<=128 and all(sid(x) for x in p.required_cases) and len(set(p.required_cases))==len(p.required_cases),"unique common benchmark cases required")
    need(all(uint(x) and x<=10000 for x in (p.quality_floor_bps,p.excellent_floor_bps,p.first_pass_floor_bps)) and p.excellent_floor_bps>=p.quality_floor_bps,"invalid acceptance thresholds")
    need(type(p.max_age_seconds) is int and 60<=p.max_age_seconds<=31536000 and type(p.production_min_jobs) is int and 1<=p.production_min_jobs<=100 and type(p.require_excellent) is bool,"invalid freshness/acceptance policy")

def validate_evidence(v,registry,now):
    need(type(v) is Evidence and type(registry) is ProviderRegistry and not registry.fixture_only,"explicit verified registry required")
    need(all(sid(x) for x in (v.provider,v.route_id,v.task_type,v.evaluator_id,v.case_id,v.run_id)) and all(sha(x) for x in (v.config_digest,v.suite_digest,v.rubric_digest,v.evaluator_digest,v.receipt_digest)),"invalid evidence identity")
    b=registry.binding(v.provider,v.route_id,v.config_digest)
    need(b is not None and v.task_type in b.capabilities,"unregistered capability/config")
    need(v.evaluator_id.casefold()!=v.provider.casefold(),"self grading forbidden")
    need(v.kind in ("benchmark","job"),"marketing claims are not qualifying observations")
    need(uint(v.score_bps) and v.score_bps<=10000 and all(type(x) is bool for x in (v.passed,v.first_pass,v.critical_error)) and (not v.first_pass or v.passed) and (not v.critical_error or not v.passed),"invalid evidence result")
    need(uint(v.elapsed_ms) and uint(v.review_ms) and v.review_ms<=v.elapsed_ms,"invalid end-to-end timing")
    need((v.measured_cost is None and v.cost_unit is None) or (uint(v.measured_cost) and sid(v.cost_unit)),"invalid native measured cost")
    need(time_ok(now) and time_ok(v.observed) and v.observed<=now,"future or invalid observation")

class CapabilityLedger:
    """Append receipts, never raw prompts. Trusted coordinator supplies independent verifier.
    A receipt is re-verified when read. This is advisory data, not an egress permit."""
    def __init__(self,path,registry,*,verify_evidence):
        need(type(registry) is ProviderRegistry and not registry.fixture_only and callable(verify_evidence),"verified registry and evidence adapter required")
        self.registry=registry;self.verify=verify_evidence;self.db=sqlite3.connect(path,timeout=5)
        self.db.execute("CREATE TABLE IF NOT EXISTS evidence(receipt TEXT PRIMARY KEY,identity TEXT UNIQUE NOT NULL,body TEXT NOT NULL,digest TEXT NOT NULL)")
        self.db.commit()
    def append(self,v,now):
        validate_evidence(v,self.registry,now)
        need(self.verify(v) is True,"independently verified evaluation required")
        body=packed(asdict(v));dg=hashval(body)
        identity=hashval(packed([v.provider,v.route_id,v.config_digest,v.task_type,v.kind,v.suite_digest,v.rubric_digest,v.evaluator_digest,v.case_id,v.run_id]))
        with self.db:
            found=self.db.execute("SELECT receipt,digest FROM evidence WHERE receipt=? OR identity=?",(v.receipt_digest,identity)).fetchall()
            if found:
                need(found==[(v.receipt_digest,dg)],"conflicting or replayed evaluation")
                return False
            self.db.execute("INSERT INTO evidence VALUES(?,?,?,?)",(v.receipt_digest,identity,body,dg))
        return True
    def observations(self,now):
        out=[]
        for receipt,identity,body,dg in self.db.execute("SELECT receipt,identity,body,digest FROM evidence"):
            need(hashval(body)==dg,"capability evidence integrity mismatch")
            v=Evidence(**json.loads(body))
            need(v.receipt_digest==receipt and identity==hashval(packed([v.provider,v.route_id,v.config_digest,v.task_type,v.kind,v.suite_digest,v.rubric_digest,v.evaluator_digest,v.case_id,v.run_id])),"capability receipt identity mismatch")
            # Old, removed provider configs stay archived but do not qualify.
            if self.registry.binding(v.provider,v.route_id,v.config_digest) is None:continue
            validate_evidence(v,self.registry,now);need(self.verify(v) is True,"evaluation no longer authenticated");out.append(v)
        return out
    def close(self):self.db.close()

def percentile(values,q):
    return sorted(values)[max(0,math.ceil(q*len(values))-1)] if values else None
def assess(policy,observations,provider,route,config,now):
    validate_policy(policy);need(time_ok(now),"invalid assessment clock")
    rows=[x for x in observations if (x.provider,x.route_id,x.config_digest,x.task_type)==(provider,route,config,policy.task_type)]
    exact=[x for x in rows if (x.suite_digest,x.rubric_digest,x.evaluator_digest)==(policy.suite_digest,policy.rubric_digest,policy.evaluator_digest)]
    recent=[x for x in exact if 0<=now-x.observed<=policy.max_age_seconds]
    base=dict(score_bps=None,first_pass_bps=None,paired_cases=0,required_cases=len(policy.required_cases),p50_ms=None,p90_ms=None,production_jobs=0,production_pass_bps=None,newest_observation=max((x.observed for x in exact),default=None))
    if any(x.critical_error for x in rows):return Assessment("HOLD_CRITICAL_ERROR",**base,note="A verified critical result remains unresolved for this configuration/rubric.")
    if not exact:return Assessment("INCOMPARABLE" if rows else "PILOT_ELIGIBLE",**base,note="No matching independently scored suite; pilot requires separate authorization.")
    if not recent:return Assessment("STALE_ADVISORY",**base,note="Historical evidence only; refresh before autonomous routing.")
    cases={}
    for x in recent:
        if x.kind=="benchmark" and x.case_id in policy.required_cases:cases.setdefault(x.case_id,[]).append(x)
    # Repeating a benchmark case never raises its weight or hides its failures.
    n=len(cases);base["paired_cases"]=n
    actual={}
    for x in recent:
        if x.kind=="job":actual.setdefault(x.case_id,[]).append(x)
    base["production_jobs"]=len(actual)
    if actual:base["production_pass_bps"]=10000*sum(all(x.passed for x in a) for a in actual.values())//len(actual)
    if n!=len(policy.required_cases):return Assessment("INCOMPLETE_BENCHMARK",**base,note="All common held-out cases must be covered before comparing providers.")
    base["score_bps"]=sum(min(x.score_bps for x in a) for a in cases.values())//n
    base["first_pass_bps"]=10000*sum(all(x.first_pass for x in a) for a in cases.values())//n
    elapsed=[max(x.elapsed_ms for x in a) for a in cases.values()]
    base["p50_ms"]=percentile(elapsed,.5);base["p90_ms"]=percentile(elapsed,.9)
    # Live job mix is not paired. Production results can trigger a regression
    # hold relative to this provider's acceptance floor, never reorder raw rankings.
    if len(actual)>=policy.production_min_jobs and base["production_pass_bps"]<policy.first_pass_floor_bps:
        return Assessment("HOLD_PRODUCTION_REGRESSION",**base,note="Review this provider's own outcomes; do not compare unequal job mixes.")
    if not all(all(x.passed for x in a) for a in cases.values()) or base["score_bps"]<policy.quality_floor_bps or base["first_pass_bps"]<policy.first_pass_floor_bps:
        return Assessment("NOT_QUALIFIED",**base)
    return Assessment("EXCELLENT" if base["score_bps"]>=policy.excellent_floor_bps else "QUALIFIED",**base)

@dataclass(frozen=True)
class Candidate:
    provider:str
    config_digest:str
    route:Route

# TIMESTAMP START 2026-12-24T16:36:09-05:00 | REVISION R000104
@dataclass(frozen=True)
class OwnerPreference:
    card:str
    revision:int
    scope_hash:str
    policy_digest:str
    registry_digest:str
    routes:tuple[str,...]    # exact ordered qualified routes, a single route is a pin
    allow_unlisted:bool      # owner explicitly permits adaptive alternatives
    issued:float
    expires:float
    receipt_digest:str
    allow_pacing_fallback:bool=False

@dataclass(frozen=True)
class PreferenceState:
    card:str
    revision:int
    scope_hash:str
    policy_digest:str
    registry_digest:str
    preference_digest:str|None   # None only when independently confirmed clear/never set
    active_claim:bool
    previous_effect:str
    generation:int
    anchor_digest:str
    observed:float
    receipt_digest:str

def preference_digest(pref):return hashval(packed(asdict(pref)))

def validate_preference_state(state,pref,job,policy,registry,now,verify_state):
    # The host must authenticate current anchored owner/claim state, not a
    # cached signed blob. Absence is an assertion to verify, not a default.
    need(type(state) is PreferenceState and callable(verify_state),"current authenticated preference state required")
    need((state.card,state.revision,state.scope_hash,state.previous_effect)==(job.card,job.revision,job.scope_hash,job.previous_effect),"preference state task/claim changed")
    need(state.policy_digest==policy_digest(policy) and state.registry_digest==registry.fingerprint and sha(state.receipt_digest) and sha(state.anchor_digest),"preference state configuration changed")
    need(type(state.generation) is int and state.generation>=1 and type(state.active_claim) is bool and time_ok(now) and time_ok(state.observed) and 0<=now-state.observed<=30,"preference state stale or malformed")
    need(verify_state(state) is True,"current anchored preference state unavailable")
    if state.preference_digest is None:need(pref is None,"unexpected owner preference")
    else:need(sha(state.preference_digest) and type(pref) is OwnerPreference and preference_digest(pref)==state.preference_digest,"active owner preference missing or changed")
    return not state.active_claim and state.previous_effect in ("none","settled_no_effect")

def policy_digest(policy):
    validate_policy(policy)
    return hashval(packed(asdict(policy)))

def validate_preference(pref,job,policy,registry,now,verify_owner):
    need(type(pref) is OwnerPreference and callable(verify_owner),"authenticated exact owner preference required")
    need((pref.card,pref.revision,pref.scope_hash)==(job.card,job.revision,job.scope_hash) and type(pref.revision) is int and pref.revision>=1 and sha(pref.scope_hash),"owner preference task changed")
    need(pref.policy_digest==policy_digest(policy) and pref.registry_digest==registry.fingerprint and sha(pref.receipt_digest),"owner preference configuration changed")
    need(type(pref.routes) is tuple and 1<=len(pref.routes)<=128 and len(set(pref.routes))==len(pref.routes) and all(sid(x) for x in pref.routes) and type(pref.allow_unlisted) is bool and type(pref.allow_pacing_fallback) is bool,"invalid preference order")
    need(all(any(x.route_id==r and policy.task_type in x.capabilities for x in registry.bindings) for r in pref.routes),"owner preference route not registered for task")
    need(time_ok(now) and uint(pref.issued) and uint(pref.expires) and pref.issued<=now<pref.expires<=pref.issued+604800,"owner preference expired or invalid")
    need(verify_owner(pref) is True,"owner preference proof unavailable")
# TIMESTAMP END 2026-12-24T16:36:09-05:00 | REVISION R000104

def choose_measured(job,policy,candidates,ledger,pools,pending,uncertainty,now,*,verify_candidate,verify_mode_owner=lambda _:False,preference=None,verify_preference=None,preference_state=None,verify_preference_state=None):
    """Planner: replace a caller's quality claim with verified evidence.
    Runtime consent, budgets, authority and native egress remain independent."""
    need(callable(verify_candidate),"trusted candidate verifier required")
    validate_policy(policy)
    inactive=validate_preference_state(preference_state,preference,job,policy,ledger.registry,now,verify_preference_state)
    if preference is not None:validate_preference(preference,job,policy,ledger.registry,now,verify_preference)
    if not inactive:return None,{}, {"_owner_preference":"HOLD_ACTIVE_OR_UNRECONCILED_CLAIM"}
    rows=ledger.observations(now);diagnostics={};eligible=[]
    need(len({c.route.route_id for c in candidates})==len(candidates),"ambiguous route IDs")
    for c in candidates:
        r=c.route
        b=ledger.registry.binding(c.provider,r.route_id,c.config_digest)
        if b is None or policy.task_type not in b.capabilities or verify_candidate(c) is not True:
            diagnostics[r.route_id]="UNREGISTERED_OR_UNVERIFIED_ROUTE";continue
        if (r.tier=="included" and (b.billing_mode!="included" or r.mode_evidence is None or (r.mode_evidence.provider,r.mode_evidence.config_digest)!=(c.provider,c.config_digest))) or (r.tier in ("deterministic","local_free") and b.billing_mode not in ("local","free")):
            diagnostics[r.route_id]="BILLING_OR_CONFIG_MISMATCH";continue
        a=assess(policy,rows,c.provider,r.route_id,c.config_digest,now)
        diagnostics[r.route_id]=a
        if a.status=="EXCELLENT" or (a.status=="QUALIFIED" and not policy.require_excellent):
            # p90 is not a reliable hard deadline cap; only increase the supplied
            # independently verified conservative time estimate, never shorten it.
            eligible.append(replace(r,quality_verified=True,duration_upper=max(r.duration_upper,math.ceil(a.p90_ms/1000))))
    # TIMESTAMP START 2026-12-24T16:36:09-05:00 | REVISION R000104
    # Exact owner order is separate from the public advisory ranking. Each
    # preferred route must still pass the ordinary quota, mode, runtime and
    # task quality gates. Fallback is allowed only as the owner specified.
    prior={}
    if preference is not None:
        by_id={r.route_id:r for r in eligible}
        for rid in preference.routes:
            r=by_id.get(rid)
            if r is None:prior[rid]="HOLD_PREFERRED_QUALITY_OR_ROUTE";continue
            route,held=choose(job,[r],pools,pending,uncertainty,now,verify_mode_owner=verify_mode_owner)
            prior.update(held)
            if route is not None:return route,diagnostics,prior
            statuses=held.get(rid,"").split(",")
            if not preference.allow_pacing_fallback and "DEFER_PACING" in statuses and all(x=="DEFER_PACING" or x.startswith("ALLOW") for x in statuses):
                return None,diagnostics,dict(prior,_owner_preference="HOLD_PREFERRED_PACING")
        if not preference.allow_unlisted:return None,diagnostics,dict(prior,_owner_preference="HOLD_OWNER_PREFERENCE")
        eligible=[r for r in eligible if r.route_id not in preference.routes]
    route,held=choose(job,eligible,pools,pending,uncertainty,now,verify_mode_owner=verify_mode_owner)
    return route,diagnostics,dict(prior,**held)
    # TIMESTAMP END 2026-12-24T16:36:09-05:00 | REVISION R000104

def ranking(policy,candidates,ledger,now):
    """Comparable ranking only within this exact policy/suite/evaluator.
    Production pass rates are displayed separately and cannot sort rivals."""
    validate_policy(policy);rows=ledger.observations(now);ranked=[];unranked=[]
    for c in candidates:
        b=ledger.registry.binding(c.provider,c.route.route_id,c.config_digest)
        if b is None or policy.task_type not in b.capabilities:
            unranked.append((c,"UNREGISTERED_CAPABILITY"));continue
        a=assess(policy,rows,c.provider,c.route.route_id,c.config_digest,now)
        if a.status in ("QUALIFIED","EXCELLENT","NOT_QUALIFIED","HOLD_PRODUCTION_REGRESSION"):
            # The regression hold remains visible but comparisons never use job-mix scores.
            ranked.append((c,a))
        else:unranked.append((c,a))
    ranked.sort(key=lambda x:(-x[1].score_bps,-x[1].first_pass_bps,x[1].p90_ms,x[0].provider,x[0].route.route_id))
    return ranked,unranked

def refresh_proposals(policy,candidates,ledger,now,already_reported=()):
    """No inference or spend. Stable keys let the coordinator deduplicate a
    material stale/unseen/regression signal before considering a finite pilot."""
    ranked,unranked=ranking(policy,candidates,ledger,now)
    seen=set(already_reported);out=[]
    for c,a in ranked+unranked:
        if not isinstance(a,Assessment) or a.status not in ("PILOT_ELIGIBLE","STALE_ADVISORY","INCOMPARABLE","INCOMPLETE_BENCHMARK","HOLD_PRODUCTION_REGRESSION","HOLD_CRITICAL_ERROR"):
            continue
        key=hashval(packed([c.provider,c.route.route_id,c.config_digest,policy.task_type,policy.suite_digest,policy.rubric_digest,policy.evaluator_digest,a.status,a.newest_observation,a.paired_cases,a.production_jobs]))
        if key in seen:continue
        seen.add(key);out.append({"key":key,"provider":c.provider,"route_id":c.route.route_id,"task_type":policy.task_type,"status":a.status,"requires_new_verified_evidence":True,"automatic_dispatch":False})
    return out
# TIMESTAMP END 2026-12-24T16:10:28-05:00 | REVISION R000099
