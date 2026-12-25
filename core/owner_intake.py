# TIMESTAMP START 2026-12-24T15:35:20-05:00 | REVISION R000092
# TIMESTAMP START 2026-12-24T12:28:20-05:00 | REVISION R000055
"""Owner-chat intake contract for exact tasks or finite approved task sets.

Only a trusted coordinator may feed actual authenticated message-connector
responses into this module. No public endpoint and no assumption that Trello
comments, labels or a shared connector identity convey approval. Generated
envelopes are accepted only by atomic AuthorityBroker admission.
"""
from dataclasses import dataclass
from datetime import datetime
import math
from broker import digest,ident,require
from adapters import scope_digest
from provider_registry import FIXTURE_REGISTRY,ProviderRegistry

@dataclass(frozen=True)
class OwnerReceipt:
    owner: str
    room: str
    message_id: str
    request_id: str
    sent: float
    text: str
    reply_to: str | None

def _utc(value):
    require(isinstance(value,str),"missing timestamp")
    try: parsed=datetime.fromisoformat(value.replace("Z","+00:00"))
    except ValueError:require(False,"invalid timestamp")
    require(parsed.tzinfo is not None,"timestamp must include zone")
    return parsed.timestamp()

def owner_receipt(readback,*,owner_id,room_id,message_id,now,max_age=900):
    """Validates connector readback shape; provenance is supplied by caller.
    Receipt from a user model, board comment, copied JSON or file is untrusted.
    """
    require(type(now) in (int,float) and math.isfinite(now) and type(max_age) is int
            and 1<=max_age<=3600,"bad clock bound")
    for x in (owner_id,room_id,message_id):ident(x)
    require(isinstance(readback,dict) and readback.get("room_id")==room_id
            and readback.get("partial") is False,"wrong or incomplete owner room")
    m=readback.get("message")
    require(isinstance(m,dict) and m.get("message_id")==message_id
            and m.get("author")=="user" and m.get("author_id")==owner_id and m.get("channel")=="chatgpt"
            and "deleted_at" in m and m["deleted_at"] is None,"unverified owner message")
    request=ident(m.get("request_id"))
    content=m.get("content")
    require(isinstance(content,dict) and isinstance(content.get("text"),str),"missing owner text")
    sent=_utc(m.get("sent_at"))
    require(math.isfinite(sent) and 0<=now-sent<=max_age,"owner receipt stale or future")
    reply=m.get("reply_to_id")
    if reply is not None:ident(reply)
    return OwnerReceipt(owner_id,room_id,message_id,request,sent,content["text"],reply)

def _finite_tasks(tasks,registry=FIXTURE_REGISTRY):
    require(isinstance(tasks,list) and 1<=len(tasks)<=32,"bounded exact assignment set required")
    clean=[]
    for t in tasks:
        require(isinstance(t,dict) and set(t)=={"card","revision","worker","scope","expires"},"invalid task authority request")
        card=ident(t["card"]);worker=t["worker"]
        require(type(registry) is ProviderRegistry and registry.worker_allowed(worker),"unknown worker")
        require(type(t["revision"]) is int and t["revision"]>=1,"invalid revision")
        require(type(t["expires"]) in (int,float) and math.isfinite(t["expires"]),"invalid expiration")
        clean.append({"card":card,"revision":t["revision"],"worker":worker,
                      "scope_hash":scope_digest(t["scope"]),"expires":t["expires"]})
    require(len({(v["card"],v["revision"]) for v in clean})==len(clean),"duplicate task/revision")
    return clean

def approval_challenge(tasks,registry=FIXTURE_REGISTRY):
    """Canonical finite grant; exact input order/material scope is covered."""
    return digest({"template":"owner-finite-assignments-v2","registry":registry.fingerprint,"tasks":_finite_tasks(tasks,registry)})

def approve_finite_tasks(receipt,tasks,*,now,prior_prompt=None,verified_dot_id=None,verify_pending_prompt=None,registry=FIXTURE_REGISTRY):
    """A direct digest-bound text or exact reply to a verified Dot prompt.
    The finite set prevents newly invented future assignments. An ordinary
    'continue' or same-account Trello card cannot authorize this set.
    """
    require(isinstance(receipt,OwnerReceipt) and type(now) in (int,float)
            and math.isfinite(now) and receipt.sent<=now<=receipt.sent+900,"invalid or stale approval")
    clean=_finite_tasks(tasks,registry); fp=approval_challenge(tasks,registry)
    command="AUTHORIZE TASK SET "+fp
    approved=receipt.text.strip()==command
    if not approved and prior_prompt is not None:
        # Only actual connector-returned, directly targeted prior prompt, not
        # adjacent unrelated text or a model's reconstruction. Caller also
        # verifies prompt belongs to this same room and still-pending request.
        # TIMESTAMP START 2026-12-24T12:32:11-05:00 | REVISION R000056
        require(isinstance(prior_prompt,dict),"missing exact prompt")
        prompt_id=ident(prior_prompt.get("message_id"))
        # Actual ChatGPT picker returns a room-qualified reply root. Accept
        # only the exact two known forms, never a suffix or other room.
        allowed_replies=(prompt_id,receipt.room+"~"+receipt.room+"~CalpicoMessage~"+prompt_id)
        require(verified_dot_id is not None
                and prior_prompt.get("author")=="aeon" and prior_prompt.get("author_id")==verified_dot_id
                and prior_prompt.get("channel")=="chatgpt" and "deleted_at" in prior_prompt and prior_prompt["deleted_at"] is None
                and receipt.reply_to in allowed_replies
                and _utc(prior_prompt.get("sent_at"))<=receipt.sent,"approval not directed to exact pending prompt")
        require(callable(verify_pending_prompt) and verify_pending_prompt(receipt.room,prompt_id,fp) is True,
                "still-pending exact prompt not independently verified")
        # TIMESTAMP END 2026-12-24T12:32:11-05:00 | REVISION R000056
        text=prior_prompt.get("content",{}).get("text","")
        approved=(isinstance(text,str) and text.endswith("\n"+command)
                  and receipt.text.strip().casefold() in ("approve","yes","approved"))
    require(approved,"owner did not authorize this exact task set")
    envelopes=[]
    for t in clean:
        require(now<t["expires"]<=receipt.sent+86400,"expiration outside approved bounded window")
        # Same receipt + exact task is the same one-use nonce on replay.
        # Atomic AuthorityBroker consumes this unique identifier.
        eid=digest(["owner-chat",receipt.room,receipt.message_id,receipt.request_id,
                    t["card"],t["revision"],t["worker"],t["scope_hash"],t["expires"]])
        envelopes.append({"envelope_id":eid,"issuer_id":receipt.owner,"source":"verified_owner_chat",
                          "source_receipt":receipt.message_id,"card":t["card"],"revision":t["revision"],
                          "scope_hash":t["scope_hash"],"not_before":receipt.sent,
                          "expires":t["expires"],"worker":t["worker"]})
    if not registry.fixture_only:
        for env in envelopes:env["provider_registry_digest"]=registry.fingerprint
    return envelopes
# TIMESTAMP END 2026-12-24T12:28:20-05:00 | REVISION R000055
# TIMESTAMP END 2026-12-24T15:35:20-05:00 | REVISION R000092
