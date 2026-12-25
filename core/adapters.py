# TIMESTAMP START 2026-12-24T15:35:20-05:00 | REVISION R000092
# TIMESTAMP START 2026-12-24T11:07:10-05:00 | REVISION R000050
"""Scoped adapter contracts for existing authenticated connector and native receipts.

No tokens or network clients are stored. Trusted Coordinator caller obtains the
native receipt and Trello readback, executes only exact planned MCP operations,
and verifies them before ledger acknowledgment. Never expose these methods
directly to untrusted providers or to text from Trello cards.
"""
from dataclasses import dataclass
import json
# TIMESTAMP START 2026-12-24T11:39:44-05:00 | REVISION R000052
import math
# TIMESTAMP END 2026-12-24T11:39:44-05:00 | REVISION R000052
import re
from broker import digest, ident, require
from provider_registry import FIXTURE_REGISTRY,ProviderRegistry

UUID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\Z")
HEX64 = re.compile(r"[0-9a-f]{64}\Z")
# TIMESTAMP START 2026-12-24T16:10:28-05:00 | REVISION R000099
# Fixed names removed; explicit runtime registration is authoritative.
# TIMESTAMP END 2026-12-24T16:10:28-05:00 | REVISION R000099

@dataclass(frozen=True)
class NativeReceipt:
    provider: str
    native_job: str
    card: str
    dispatch: str
    checkpoint: str
    progress: int | None
    total: int | None
    native_source: str

def antigravity_sorted_fixture(raw,assignment,*,receipt_verified=False,exit_code=None):
    """Parse actual AG CLI JSON; fixture scope only, not a generic output executor."""
    require(receipt_verified is True and type(exit_code) is int and exit_code==0,
            "native receipt or process exit unverified")
    require(isinstance(raw,str) and len(raw.encode())<65536,"invalid or oversized receipt")
    native=json.loads(raw)
    require(isinstance(native,dict) and native.get("status")=="SUCCESS"
            and native.get("num_turns")==1,"unsuccessful or unexpected native turn")
    job=native.get("conversation_id")
    require(isinstance(job,str) and UUID.fullmatch(job),"invalid native identity")
    require(assignment.get("case")=="SORT-01","fixture scope only")
    result=json.loads(native["response"])
    expected={"card":assignment["card"],"dispatch":assignment["dispatch"],
              "case":"SORT-01","result":["apple","beet","clover"]}
    require(result==expected,"result or assigned identity mismatch")
    return NativeReceipt("Antigravity",job,expected["card"],expected["dispatch"],
                         digest(result),3,3,"native_cli_json")

def observed_receipt(provider,native_job,assignment,checkpoint,*,native_verified=False,
                     result_verified=False,progress=None,total=None,registry=FIXTURE_REGISTRY):
    """Common shape for supported, independently read native results.

    This is NOT a way to self-attest. Provider-specific connector/CLI/visible
    readback must authenticate the native identity at the call site. A generic
    model assertion cannot set either verified flag. No raw output retained.
    """
    require(type(registry) is ProviderRegistry and registry.worker_allowed(provider) and provider==assignment.get("worker"),"provider scope mismatch")
    require(native_verified is True and result_verified is True,"unverified receipt")
    ident(native_job);ident(assignment["card"])
    require(HEX64.fullmatch(assignment["dispatch"]) and HEX64.fullmatch(checkpoint),"exact hashes required")
    require((progress is None and total is None) or
            (type(progress) is int and type(total) is int and 0<=progress<=total and total>0),"invalid progress")
    return NativeReceipt(provider,native_job,assignment["card"],assignment["dispatch"],checkpoint,
                         progress,total,"authenticated_observation")

def event_marker(event):
    require(isinstance(event,str) and HEX64.fullmatch(event),"invalid event hash")
    return "TASK_EVENT_ID="+event

def check_scope(card,expected_board,expected_card):
    require(card.get("id")==expected_card and card.get("board",{}).get("id")==expected_board,
            "wrong board/card")
    require(card.get("closed") is False,"archived or unknown card")
    require(isinstance(card.get("list",{}).get("id"),str),"unknown list")
    require(isinstance(card.get("lastActivityAt"),str),"missing board snapshot")
    name=card.get("name","")
    require(isinstance(name,str) and not name.upper().startswith(("BOARD GUIDE","PROTOCOL","HERMES TASK TEMPLATE")),
            "guide is not executable")
    require("TRACKING ONLY" not in card.get("desc","").upper(),"tracking-only card")

def board_event_plan(card,event,*,board_id,expected_card,expected_list_id,expected_activity,
                     actor_verified=False,authorized=False,list_ids=None,synthetic=False,registry=FIXTURE_REGISTRY):
    """Return only bounded connector actions. Append-only comment avoids rewriting owner prose.
    A move requires a verified expected list/activity and a synthetic fixture or
    explicit same-transition authority supplied by trusted caller. Trello lacks
    transactional CAS; re-read and freeze on drift before each actual mutation.
    """
    require(actor_verified is True and authorized is True,"unverified board authority")
    check_scope(card,board_id,expected_card)
    require(card["list"]["id"]==expected_list_id and card["lastActivityAt"]==expected_activity,
            "owner or other writer changed card")
    require(event["kind"]=="board" and event["card"]==expected_card and event["status"] in ("pending","inflight"),
            "not this card's pending board event")
    p=json.loads(event["payload"])
    require(p.get("card")==expected_card and p.get("revision")==event["revision"],"scope/revision mismatch")
    state=p.get("state")
    # TIMESTAMP START 2026-12-24T11:39:44-05:00 | REVISION R000052
    require(state in ("Reserved","Started","Working","Stuck","Review","Done","Paused","Cancelled"),"unknown state")
    # A reservation is not a native start, and must not move the owner's card.
    if state=="Reserved": require(not p.get("native_job") and not (list_ids or {}).get(state),"reservation is not a start")
    # TIMESTAMP END 2026-12-24T11:39:44-05:00 | REVISION R000052
    marker=event_marker(event["event"])
    # Never put model prose, prompts, credentials, private files, or raw artifact content into Trello.
    parts=[marker,"Revision "+str(event["revision"]),"State "+state]
    if p.get("worker") is not None:
        require(type(registry) is ProviderRegistry and registry.worker_allowed(p["worker"]),"unregistered event provider")
        parts.append("Worker "+p["worker"])
    if p.get("native_job"): parts.append("Native ID "+ident(p["native_job"]))
    if p.get("dispatch"): parts.append("Dispatch "+ident(p["dispatch"]))
    if p.get("checkpoint"):
        require(isinstance(p["checkpoint"],str) and HEX64.fullmatch(p["checkpoint"]),"checkpoint must be a digest")
        parts.append("Evidence "+p["checkpoint"])
    if p.get("progress") is not None:
        n,t=p["progress"],p["total"]
        require(type(n) is int and type(t) is int and 0<=n<=t and t>0,"bad progress")
        parts.append(f"Verified {n} of {t} ({100*n/t:.1f}%)")
    if p.get("blocker"):
        require(p["blocker"] in {"PERMISSION","QUOTA","MISSING_SOURCE","CONFLICT","OUTAGE","QUALITY_GATE",
                                 "DECISION","UNCERTAIN_WRITE","STOPPED"},"bad blocker code")
        parts.append("Blocker "+p["blocker"])
    actions=[{"action":"add_comment","cardId":expected_card,"text":"\n".join(parts)}]
    target=(list_ids or {}).get(state)
    if target is not None:
        require(synthetic is True and name_is_fixture(card),"only synthetic move supported by this adapter")
        ident(target)
        if target!=expected_list_id:
            actions.append({"action":"move","cardId":expected_card,"listId":target})
        if state=="Done": actions.append({"action":"mark_done","cardId":expected_card})
    return {"card":expected_card,"event":event["event"],"expected_activity":expected_activity,
            "expected_list_id":expected_list_id,"target_list_id":target,"state":state,
            "actions":actions,"marker":marker}

def name_is_fixture(card):
    return card.get("name","").startswith("TEST ONLY —")

# TIMESTAMP START 2026-12-24T11:21:07-05:00 | REVISION R000051
def semantic_readback(card,comments,plan,*,board_id,expected_actor,actor_verified=False):
    """Correlate normalized receipt marker and exact actor, not byte formatting.
    Multiple matching comments are an error, not proof that duplicate sends are okay.
    """
    require(actor_verified is True and isinstance(expected_actor,str) and expected_actor,"actor unverified")
    check_scope(card,board_id,plan["card"])
    # Readback receipt is valid only for this exact comment and its semantic state.
    expected=[line.strip() for line in plan["actions"][0]["text"].splitlines() if line.strip()]
    require(len(expected)==len(set(expected)) and plan["marker"] in expected,"invalid planned receipt")
    found=[]
    for comment in comments:
        text=comment.get("text")
        actor=comment.get("creator",{}).get("id")
        if not isinstance(text,str): continue
        lines=[line.strip() for line in text.splitlines() if line.strip()]
        if plan["marker"] not in lines: continue
        # A duplicate marker from ANY actor is ambiguity; do not silently ignore it.
        found.append((comment,actor,lines))
    require(len(found)==1,"missing or duplicate correlated receipt")
    comment,actor,lines=found[0]
    require(actor==expected_actor,"correlated receipt actor mismatch")
    require(lines==expected,"semantic event fields differ from planned receipt")
    if plan["target_list_id"] is not None:
        require(card["list"]["id"]==plan["target_list_id"],"target list mismatch")
        if plan["state"]=="Done": require(card.get("complete") is True,"completion unverified")
    return ident(comment["id"])

def scope_digest(scope):
    """Canonical semantic fields only. Raw Trello text is never a scope envelope.
    Exact values must be supplied by a trusted authorized intake adapter.
    """
    require(isinstance(scope,dict) and set(scope)=={"target","template","input_ids","tools","destinations","cost_tier"},
            "unexpected/missing scope field")
    ident(scope["target"]);ident(scope["template"])
    # TIMESTAMP START 2026-12-24T11:39:44-05:00 | REVISION R000052
    for k in ("input_ids","tools","destinations"):
        items=scope[k]
        require(isinstance(items,list) and len(items)<=128,"invalid scope list")
        for i in items: ident(i)
        require(len(set(items))==len(items),"duplicate scope item")
    require(scope["cost_tier"] in ("free","included"),"paid or unknown cost prohibited")
    # Source order is material. Tool and destination sets are unordered.
    return digest({"target":scope["target"],"template":scope["template"],
                   "input_ids":scope["input_ids"],
                   **{k:sorted(scope[k]) for k in ("tools","destinations")},
                   "cost_tier":scope["cost_tier"]})
    # TIMESTAMP END 2026-12-24T11:39:44-05:00 | REVISION R000052

def owner_envelope_check(card, revision, scope, envelope, *, now, trusted_origin=False,
# TIMESTAMP START 2026-12-24T14:05:19-05:00 | REVISION R000074
                         used_or_revoked=False, same_identity=False, standing_origin=False):
# TIMESTAMP END 2026-12-24T14:05:19-05:00 | REVISION R000074
    """Pure gate for a verified out-of-band issuer or distinct owner principal.
    Signature/authenticated source verification and nonce consumption are NOT
    implemented here; a trusted coordinator must verify/consume them atomically.
    This function must never be exposed as an untrusted callable endpoint.
    """
    require(trusted_origin is True and not used_or_revoked,"missing trustworthy current authority")
    require(isinstance(envelope,dict),"missing envelope")
    required={"envelope_id","issuer_id","source","source_receipt","card","revision","scope_hash",
              "not_before","expires"}
    require(set(envelope)==required,"unrecognized authorization envelope")
    for k in ("envelope_id","issuer_id","source_receipt","card"): ident(envelope[k])
    # TIMESTAMP START 2026-12-24T14:05:19-05:00 | REVISION R000074
    require(envelope["source"] in ("verified_owner_chat","distinct_owner_principal") or (standing_origin is True and envelope["source"]=="verified_standing_grant"),"untrusted authority source")
    # TIMESTAMP END 2026-12-24T14:05:19-05:00 | REVISION R000074
    require(not (same_identity and envelope["source"]=="distinct_owner_principal"),
            "same Trello actor cannot establish human origin")
    # TIMESTAMP START 2026-12-24T11:39:44-05:00 | REVISION R000052
    require(type(revision) is int and revision>=1 and type(envelope["revision"]) is int and envelope["revision"]==revision and envelope["card"]==card,
            "card/revision authorization mismatch")
    require(envelope["scope_hash"]==scope_digest(scope),"material scope changed")
    require(type(now) in (int,float) and type(envelope["not_before"]) in (int,float)
            and type(envelope["expires"]) in (int,float)
            and all(math.isfinite(x) for x in (now,envelope["not_before"],envelope["expires"]))
            and envelope["not_before"]<=now<envelope["expires"],
            "authorization expired or not active")
    return envelope["envelope_id"]
    # TIMESTAMP END 2026-12-24T11:39:44-05:00 | REVISION R000052
# TIMESTAMP END 2026-12-24T11:21:07-05:00 | REVISION R000051
# TIMESTAMP END 2026-12-24T11:07:10-05:00 | REVISION R000050
# TIMESTAMP END 2026-12-24T15:35:20-05:00 | REVISION R000092
