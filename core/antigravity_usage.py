# TIMESTAMP START 2026-12-24T17:00:01-05:00 | REVISION R000108
"""Read-only interpretation of AG's native usage JSON; never execution authority."""
from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
import hashlib
import json
import math
import re
from quota_pacing import Pool

_UID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,79}\Z")
_SHA = re.compile(r"[a-f0-9]{64}\Z")
_USAGE = {"input_tokens", "output_tokens", "thinking_tokens", "cache_read_tokens", "total_tokens"}


def _need(condition):
    if not condition:
        raise ValueError("unverified Antigravity quota response")


def _unique(pairs):
    out = {}
    for k, v in pairs:
        _need(k not in out)
        out[k] = v
    return out


def _finite(t):
    return type(t) in (int, float) and math.isfinite(t)


@dataclass(frozen=True)
class AdvisoryBucket:
    bucket_id: str
    window: str
    remaining_basis_points: int
    reset_at: float
    started_at: float
    received_at: float
    invocation_id: str
    executable_digest: str
    response_digest: str

    def pool(self, *, account_binding, config_digest, window_binding, now, verify_binding):
        """A readback is advisory even after independent account binding.
        Never produces an exact unit count, billing verification or a grant.
        """
        _need(type(account_binding) is str and _SHA.fullmatch(account_binding)
              and type(config_digest) is str and _SHA.fullmatch(config_digest)
              and type(window_binding) is str and _SHA.fullmatch(window_binding))
        _need(_finite(now) and 0 <= now - self.received_at <= 30 and now < self.reset_at)
        _need(verify_binding(self, account_binding, config_digest, window_binding) is True)
        # Account + native bucket ID, never per-model aliases or human labels.
        pool_id = hashlib.sha256((account_binding + ":" + self.bucket_id).encode()).hexdigest()
        # The trusted host reconciles a stable logical window and any raw
        # reset-time drift. Never mint a rollover from a shifted timestamp.
        window_id = hashlib.sha256((pool_id + ":" + window_binding).encode()).hexdigest()
        return Pool(pool_id, window_id, "basis-points", "percent", 10000,
                    self.remaining_basis_points, self.received_at, None, self.reset_at,
                    config_digest, True, False)  # no evidence of included-only hard stop


def parse_usage(raw, *, started_at, received_at, invocation_id, executable_digest, exit_code):
    """Parse a bounded native 'agy usage --json' stdout receipt.
    The caller must independently authenticate executable/session and transport.
    No provider calls, raw descriptions, credentials, or model outputs retained.
    Unknown structure or an inferred/reset-expired window fails closed.
    """
    _need(type(raw) is bytes and 0 < len(raw) <= 65536 and type(exit_code) is int
          and exit_code == 0 and _finite(received_at) and _finite(started_at)
          and 0 <= received_at - started_at <= 30
          and type(invocation_id) is str and _SHA.fullmatch(invocation_id)
          and type(executable_digest) is str and _SHA.fullmatch(executable_digest))
    try:
        data = json.loads(raw.decode("utf-8", "strict"), object_pairs_hook=_unique,
                          parse_float=Decimal, parse_constant=lambda _: _need(False))
    except (UnicodeError, json.JSONDecodeError, RecursionError, InvalidOperation) as exc:
        raise ValueError("invalid bounded native quota JSON") from exc
    _need(type(data) is dict and data.get("status") == "SUCCESS"
          and data.get("conversation_id") == "" and type(data.get("num_turns")) is int
          and data["num_turns"] == 0)
    usage = data.get("usage")
    _need(type(usage) is dict and set(usage) == _USAGE
          and all(type(v) is int and v == 0 for v in usage.values()))
    cmd = data.get("command")
    _need(type(cmd) is dict and cmd.get("name") == "usage" and type(cmd.get("data")) is dict)
    groups = cmd["data"].get("groups")
    _need(type(groups) is list and 0 < len(groups) <= 16)
    seen = set()
    buckets = []
    h = hashlib.sha256(raw).hexdigest()
    for group in groups:
        _need(type(group) is dict and type(group.get("buckets")) is list
              and 0 < len(group["buckets"]) <= 16)
        for bucket in group["buckets"]:
            _need(type(bucket) is dict)
            bid, win, fraction, reset = (bucket.get(k) for k in
                                        ("id", "window", "remaining_fraction", "reset_time"))
            _need(type(bid) is str and _UID.fullmatch(bid) and bid not in seen and win == "weekly")
            _need(type(fraction) in (int, Decimal) and Decimal(fraction).is_finite()
                  and 0 <= fraction <= 1)
            _need(type(reset) is str and re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z", reset))
            try:
                end = datetime.strptime(reset, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc).timestamp()
            except (ValueError, OverflowError) as exc:
                raise ValueError("invalid native reset timestamp") from exc
            _need(0 < end - received_at <= 8 * 86400)
            # Integer basis points are not credits. Always round down.
            d = Decimal(fraction)
            _, digits, exponent = d.as_tuple()
            places = len(digits) + exponent + 4
            # Avoid finite Decimal context rounding near a whole basis point.
            bps = 0 if not d or places <= 0 else int(
                "".join(str(x) for x in digits[:places]) + "0" * max(0, places-len(digits)))
            seen.add(bid)
            buckets.append(AdvisoryBucket(bid, win, bps, end, started_at, received_at, invocation_id, executable_digest, h))
    return tuple(sorted(buckets, key=lambda b: b.bucket_id))
# TIMESTAMP END 2026-12-24T17:00:01-05:00 | REVISION R000108
