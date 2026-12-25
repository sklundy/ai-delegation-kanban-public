# TIMESTAMP START 2026-12-24T15:46:31-05:00 | REVISION R000096
# TIMESTAMP START 2026-12-24T15:36:24-05:00 | REVISION R000093
"""Explicit consumption-mode approval, distinct from scheduling urgency.
A plan purchase, external billing change or metered route has no authority here.
"""
from dataclasses import dataclass,asdict
import math
from broker import digest,require
@dataclass(frozen=True)
class ModeEvidence:
    provider:str
    route_id:str
    mode_id:str
    classification:str  # standard | increased | unknown, trusted native adapter
    config_digest:str
    unit:str
    cost_upper:int
    standard_cost_upper:int|None
    verified:bool
    metered:bool=False
    purchase_or_plan_change:bool=False
@dataclass(frozen=True)
class ModeApproval:
    owner_receipt:str
    mode_digest:str
    targets:tuple[tuple[str,int,str],...]
    not_before:float
    expires:float
def valid_mode(m):
    return (isinstance(m,ModeEvidence) and m.verified is True and m.classification in ("standard","increased")
            and all(isinstance(x,str) and x for x in (m.provider,m.route_id,m.mode_id,m.config_digest,m.unit))
            and type(m.cost_upper) is int and m.cost_upper>0
            and (m.standard_cost_upper is None or type(m.standard_cost_upper) is int and m.standard_cost_upper>0)
            and not (m.classification=="standard" and m.standard_cost_upper is not None and m.cost_upper>m.standard_cost_upper)
            and m.metered is False and m.purchase_or_plan_change is False)
def mode_fingerprint(m):
    require(valid_mode(m),"mode evidence or cost cap unavailable")
    return digest(asdict(m))
def confirmation_warning(m,targets):
    require(valid_mode(m) and m.classification=="increased","exact increased-consumption evidence required")
    require(isinstance(targets,(tuple,list)) and bool(targets) and len(set(targets))==len(targets),"exact selected tasks required")
    # Report known estimates, not a fabricated multiplier.
    return {"provider":m.provider,"mode":m.mode_id,"per_task_upper":m.cost_upper,"total_upper":m.cost_upper*len(targets),"unit":m.unit,
            "standard_upper":m.standard_cost_upper,"comparison":"unknown" if m.standard_cost_upper is None else {"numerator":m.cost_upper,"denominator":m.standard_cost_upper},
            "selected_tasks":list(targets),"mode_digest":mode_fingerprint(m),"requires_owner_confirmation":True,
            "purchase_authorized":False}
def mode_allowed(m,target,approval,now,*,verify_owner,attempt=1):
    if not valid_mode(m):return False
    if m.classification=="standard":return True
    # Urgency is deliberately not an input. Each exact selected task may
    # execute at the increased rate once under this confirmation.
    if not isinstance(approval,ModeApproval) or not callable(verify_owner) or type(now) not in (float,int) or not math.isfinite(now):return False
    if not (type(attempt) is int and attempt==1 and all(type(v) in (int,float) and math.isfinite(v) for v in (approval.not_before,approval.expires)) and approval.not_before<=now<approval.expires and approval.expires<=approval.not_before+604800):return False
    return (approval.mode_digest==mode_fingerprint(m) and target in approval.targets
            and len(set(approval.targets))==len(approval.targets) and bool(approval.owner_receipt)
            and verify_owner(approval) is True)
# TIMESTAMP END 2026-12-24T15:36:24-05:00 | REVISION R000093
# TIMESTAMP END 2026-12-24T15:46:31-05:00 | REVISION R000096
