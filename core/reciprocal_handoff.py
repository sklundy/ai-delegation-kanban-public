# TIMESTAMP START 2026-12-24T15:46:31-05:00 | REVISION R000096
# TIMESTAMP START 2026-12-24T15:40:55-05:00 | REVISION R000094
"""Provider-neutral, proposal-only reciprocal routing. The broker remains the
sole dispatch authority; an AI message never becomes a lease or grant."""
from dataclasses import dataclass
import re
from quota_pacing import Job,Route,choose,target,eligible_job,finite

@dataclass(frozen=True)
class HandoffRequest:
    request_id:str
    card:str
    revision:int
    scope_hash:str
    from_worker:str
    native_job:str
    checkpoint_digest:str
    issued:float
    expires:float
    dispatch_id:str
    stage:str
    reason_code:str
    required_capability:str

@dataclass(frozen=True)
class HandoffState:
    job:Job
    worker:str
    native_job:str
    checkpoint_digest:str
    visited_workers:tuple[str,...]
    prior_pool_ids:tuple[str,...]
    previous_debit_reconciled:bool
    writer_released:bool
    dispatch_id:str
    stage:str
    total_revision_handoffs:int
    consumed_requests:tuple[str,...]=()

@dataclass(frozen=True)
class Candidate:
    worker:str
    route:Route
    capabilities:tuple[str,...]=()

@dataclass(frozen=True)
class Recommendation:
    status:str
    candidate:Candidate|None=None
    detail:str=""
    # No code in this module can transfer ownership or invoke a model.

def recommend(request,state,candidates,pools,pending,uncertainty,now,*,
              verify_request,verify_state,verify_candidate,verify_mode_owner=lambda _:False):
    if type(request) is not HandoffRequest or type(state) is not HandoffState or not finite(now):
        return Recommendation("HOLD_INVALID")
    if (not callable(verify_request) or not callable(verify_state) or not callable(verify_candidate)
        or verify_request(request) is not True or verify_state(state) is not True):
        return Recommendation("HOLD_AUTHENTICATION")
    if ((request.card,request.revision,request.scope_hash)!=target(state.job)
        or (request.from_worker,request.native_job,request.checkpoint_digest)!=(state.worker,state.native_job,state.checkpoint_digest)
        or (request.dispatch_id,request.stage)!=(state.dispatch_id,state.stage)
        or not request.dispatch_id or not request.stage
        or request.reason_code not in ('CAPABILITY','STRAIN','EXHAUSTED','REVIEW')
        or not isinstance(request.required_capability,str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,64}',request.required_capability)
        or not finite(request.issued) or not finite(request.expires) or not request.issued<=now<request.expires
        or request.expires-request.issued>600 or not request.request_id or request.request_id in state.consumed_requests):
        return Recommendation("HOLD_STALE_OR_REPLAY")
    if not eligible_job(state.job,now) or state.writer_released is not True or state.previous_debit_reconciled is not True:
        return Recommendation("HOLD_RECONCILE")
    # The trusted checkpoint contains the actual sequence, not the requester's
    # account of it. Same-stage round trips are disallowed; new work can be a
    # separately authorized task/revision with its own acceptance criteria.
    visited=state.visited_workers
    if (not visited or visited[-1]!=state.worker or len(visited)!=len(set(visited))
        or type(state.total_revision_handoffs) is not int or state.total_revision_handoffs< len(visited)-1
        or state.total_revision_handoffs>=6 or len(visited)>=4):
        return Recommendation("HOLD_CYCLE_OR_HOP_LIMIT")
    allowed=[c for c in candidates if isinstance(c,Candidate) and c.worker and isinstance(c.route,Route)
             and request.required_capability in c.capabilities and verify_candidate(c,state,request) is True
             and (c.route.tier!='included' or c.route.mode_evidence is not None and c.route.mode_evidence.provider==c.worker)
             and (c.worker==state.worker or c.worker not in visited)
             and (c.worker==state.worker or not set(state.prior_pool_ids)&{p for p,_ in c.route.costs})]
    by_route={c.route.route_id:c for c in allowed}
    if len(by_route)!=len(allowed):return Recommendation("HOLD_AMBIGUOUS_ROUTE")
    picked,held=choose(state.job,[c.route for c in allowed],pools,pending,uncertainty,now,verify_mode_owner=verify_mode_owner)
    if picked is None:return Recommendation("HOLD_NO_SUITABLE_ROUTE",detail=str(held))
    candidate=by_route[picked.route_id]
    if candidate.worker==state.worker:return Recommendation("KEEP_CURRENT",candidate)
    return Recommendation("PROPOSE_HANDOFF",candidate,
         "Coordinator must verify checkpoint, fresh scope/quota and exclusive writer admission; recommendation is not authority.")
# TIMESTAMP END 2026-12-24T15:40:55-05:00 | REVISION R000094
# TIMESTAMP END 2026-12-24T15:46:31-05:00 | REVISION R000096
