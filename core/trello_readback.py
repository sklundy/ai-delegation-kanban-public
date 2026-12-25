# TIMESTAMP START 2026-12-24T17:06:17-05:00 | REVISION R000109
"""Actual Trello MCP response-shape adapter. Read-only, never a board writer."""
from dataclasses import dataclass
from datetime import datetime
import hashlib
import json
import math
import re

_CARD = re.compile(r"ari:cloud:trello::card/workspace/([a-f0-9]{24})/[a-f0-9]{24}\Z")
_BOARD = re.compile(r"ari:cloud:trello::board/workspace/([a-f0-9]{24})/[a-f0-9]{24}\Z")
_LIST = re.compile(r"ari:cloud:trello::list/workspace/([a-f0-9]{24})/[a-f0-9]{24}\Z")
_ACTOR = re.compile(r"ari:cloud:trello::user/[a-f0-9]{24}\Z")
_ACTION = re.compile(r"ari:cloud:trello::action/[a-f0-9]{24}\Z")
_MARKER = re.compile(r"TASK_EVENT_ID=[a-f0-9]{64}\Z")


def _need(ok):
    if not ok:
        raise ValueError("Trello receipt not independently verified")


def _pairs(pairs):
    out = {}
    for key, value in pairs:
        _need(key not in out)
        out[key] = value
    return out


def _decode(raw):
    _need(type(raw) is bytes and 0 < len(raw) <= 262144)
    try:
        obj = json.loads(raw.decode("utf-8", "strict"), object_pairs_hook=_pairs,
                         parse_constant=lambda _: _need(False))
    except (UnicodeError, json.JSONDecodeError, RecursionError) as exc:
        raise ValueError("invalid Trello connector receipt") from exc
    _need(type(obj) is dict)
    return obj


def _match(pattern, value):
    return type(value) is str and pattern.fullmatch(value)


def _timestamp(value):
    _need(type(value) is str and len(value) <= 40 and value.endswith("Z"))
    try:
        return datetime.fromisoformat(value[:-1] + "+00:00")
    except ValueError as exc:
        raise ValueError("invalid Trello UTC timestamp") from exc


@dataclass(frozen=True)
class ReadReceipt:
    """Receipt identity and raw bytes acquired via trusted host, not model text."""
    request_id: str
    action: str
    card: str
    cursor: str | None
    raw: bytes
    started_at: float
    received_at: float
    evidence_class: str

    @property
    def digest(self):
        return hashlib.sha256(self.raw).hexdigest()


def _read(receipt, action, card, cursor, verify_receipt, seen, timing, evidence_class):
    _need(type(receipt) is ReadReceipt and type(receipt.request_id) is str
          and 0 < len(receipt.request_id) <= 128 and receipt.request_id not in seen
          and receipt.action == action and receipt.card == card and receipt.cursor == cursor
          and receipt.evidence_class == evidence_class)
    _need(all(type(t) in (int,float) and math.isfinite(t) for t in
              (receipt.started_at,receipt.received_at))
          and 0 <= receipt.received_at-receipt.started_at <= 30
          and (not timing or timing[-1] <= receipt.started_at))
    timing.extend((receipt.started_at,receipt.received_at))
    _need(type(receipt.raw) is bytes and 0 < len(receipt.raw) <= 262144)
    # Callback must bind actual authenticated connector request, response digest,
    # current account and sequence; a shared actor never authenticates an owner.
    _need(verify_receipt(receipt) is True)
    seen.add(receipt.request_id)
    return _decode(receipt.raw)


def _snapshot(receipt, card, board, verify_receipt, seen, timing, evidence_class):
    obj = _read(receipt, "get", card, None, verify_receipt, seen,timing,evidence_class)
    cards = obj.get("cards")
    _need(type(cards) is dict and type(cards.get("totalCount")) is int and cards["totalCount"] == 1
          and type(cards.get("nodes")) is list and len(cards["nodes"]) == 1)
    c = cards["nodes"][0]
    _need(type(c) is dict and c.get("id") == card and type(c.get("board")) is dict
          and c["board"].get("id") == board and type(c.get("list")) is dict)
    li = c["list"].get("id")
    match = _match(_LIST, li)
    _need(match and match.group(1) == _CARD.fullmatch(card).group(1))
    _need(type(c.get("closed")) is bool and type(c.get("complete")) is bool
          and type(c.get("name")) is str and type(c.get("desc")) is str)
    _need(_timestamp(c.get("lastActivityAt")).timestamp()<=receipt.received_at+5)
    return {"id": card, "board":{"id":board}, "list":{"id":li}, "closed":c["closed"],
            "complete":c["complete"], "lastActivityAt":c["lastActivityAt"],
            "name":c["name"], "desc":c["desc"]}


@dataclass(frozen=True)
class ProjectedReceipt:
    card: str
    marker: str
    action_id: str
    evidence_class: str
    snapshot_digest: str

    @property
    def archived(self): return self.evidence_class == "ARCHIVED_HISTORICAL"
    # Never by itself grants authorization, executes a task or confirms a merger.


def verify_projection(*, before, pages, head_recheck, after, card, board, expected_actor,
                      expected_action_id, plan, verify_receipt, now, historical=False):
    """Verify exact marker from full native comment pagination, bracketed by stable card reads.
    Historical archived receipts are for audit only; never use them for live ack.
    No mutations are made. The caller owns authority, checkpoint and outbox reconciliation.
    """
    ca, bo = _match(_CARD,card), _match(_BOARD,board)
    _need(ca and bo and ca.group(1)==bo.group(1) and _match(_ACTOR,expected_actor) and _match(_ACTION,expected_action_id))
    _need(type(historical) is bool and type(pages) in (list,tuple) and 0 < len(pages) <= 40)
    _need(type(now) in (int,float) and math.isfinite(now))
    evidence_class="ARCHIVED_HISTORICAL" if historical else "LIVE_OPEN"
    seen=set();timing=[]
    start=_snapshot(before,card,board,verify_receipt,seen,timing,evidence_class)
    _need(start["closed"] is historical)
    if historical:
        _need(start["complete"] is True)
    else:
        _need(not start["name"].upper().startswith(("BOARD GUIDE","PROTOCOL","HERMES TASK TEMPLATE"))
              and "TRACKING ONLY" not in start["desc"].upper())
    _need(type(plan) is dict and plan.get("card")==card and _match(_MARKER,plan.get("marker"))
          and type(plan.get("actions")) is list and len(plan["actions"])>=1
          and type(plan["actions"][0]) is dict)
    target=plan.get("target_list_id")
    _need(target is None or target==start["list"]["id"])
    if plan.get("state")=="Done": _need(start["complete"] is True)
    text=plan["actions"][0].get("text")
    _need(type(text) is str and len(text.encode())<=16384)
    expect=[line.strip() for line in text.splitlines() if line.strip()]
    marker=plan["marker"]
    _need(len(expect)==len(set(expect)) and marker in expect)
    cursor=None
    cursors=set()
    ids=set()
    matches=[]
    prev_time=None
    first_page=None
    for i,page in enumerate(pages):
        obj=_read(page,"list_comments",card,cursor,verify_receipt,seen,timing,evidence_class)
        comments=obj.get("comments"); info=obj.get("pageInfo")
        if i==0: first_page=obj
        _need(type(comments) is list and len(comments)<=50 and type(info) is dict
              and type(info.get("hasNextPage")) is bool)
        for comment in comments:
            _need(type(comment) is dict and _match(_ACTION,comment.get("id"))
                  and comment["id"] not in ids and type(comment.get("creator")) is dict
                  and _match(_ACTOR,comment["creator"].get("id")) and type(comment.get("text")) is str
                  and len(comment["text"].encode())<=16384 and "lastEditedAt" in comment)
            ids.add(comment["id"])
            created=_timestamp(comment.get("createdAt")).timestamp()
            _need(created<=page.received_at+5 and (prev_time is None or created<=prev_time))
            prev_time=created
            if comment["lastEditedAt"] is not None:
                edited=_timestamp(comment["lastEditedAt"]).timestamp()
                _need(created<=edited<=page.received_at+5)
            lines=[line.strip() for line in comment["text"].splitlines() if line.strip()]
            if marker in lines:
                matches.append((comment,lines))
        more=info["hasNextPage"]
        _need(more == (i < len(pages)-1))
        if more:
            cursor=info.get("endCursor")
            _need(type(cursor) is str and 0 < len(cursor)<=1024 and cursor not in cursors
                  and bool(comments))
            cursors.add(cursor)
    repeated=_read(head_recheck,"list_comments",card,None,verify_receipt,seen,timing,evidence_class)
    # Compare the entire first page, not merely the newest marker. A
    # concurrent change can still be invisible to a non-snapshot API.
    _need(repeated==first_page)
    end=_snapshot(after,card,board,verify_receipt,seen,timing,evidence_class)
    _need(0<=now-after.received_at<=30 and timing[-1]-timing[0]<=120
          and start==end and len(matches)==1)
    item,lines=matches[0]
    _need(lines==expect and item["creator"]["id"]==expected_actor and item["id"]==expected_action_id and item["lastEditedAt"] is None)
    h=hashlib.sha256(json.dumps(end,sort_keys=True,ensure_ascii=False).encode()).hexdigest()
    return ProjectedReceipt(card,marker,item["id"],evidence_class,h)


def require_live_projection(receipt):
    _need(type(receipt) is ProjectedReceipt and receipt.evidence_class=="LIVE_OPEN")
    return receipt.action_id
# TIMESTAMP END 2026-12-24T17:06:17-05:00 | REVISION R000109
