# TIMESTAMP START 2026-12-24T17:00:01-05:00 | REVISION R000108
import copy
from datetime import datetime, timezone
import json
import unittest
from antigravity_usage import parse_usage
from quota_pacing import Job, decide

NOW = datetime(2030, 1, 1, tzinfo=timezone.utc).timestamp()
BASE = {"conversation_id":"", "status":"SUCCESS", "response":"ignored display text",
        "duration_seconds":0, "num_turns":0,
        "usage":{k:0 for k in ("input_tokens","output_tokens","thinking_tokens","cache_read_tokens","total_tokens")},
        "command":{"name":"usage","data":{"groups":[{"name":"untrusted display label",
        "description":"not identity or permission","buckets":[{"id":"fixture-weekly","window":"weekly",
        "remaining_fraction":0.1107599,"reset_time":"2030-01-07T00:00:00Z"}]}]}}}


def parse_raw(raw, **overrides):
    values=dict(started_at=NOW-1, received_at=NOW, invocation_id="d"*64,
                executable_digest="e"*64, exit_code=0)
    values.update(overrides)
    return parse_usage(raw, **values)

def parse(data=BASE, **kwargs):
    return parse_raw(json.dumps(data).encode(), **kwargs)


class NativeAdvisoryTests(unittest.TestCase):
    def test_exact_floored_percentage_no_credits(self):
        b, = parse()
        self.assertEqual(b.remaining_basis_points, 1107)
        p = b.pool(account_binding="a"*64, config_digest="b"*64, window_binding="f"*64, now=NOW,
                   verify_binding=lambda *_:True)
        self.assertEqual(p.kind, "percent")
        self.assertEqual(p.unit, "basis-points")
        self.assertFalse(p.included_only)
        self.assertIsNone(p.window_start)
        j = Job("test",1,"c"*64,"URGENT",True)
        self.assertEqual(decide(p,j,1,NOW).status, "HOLD_QUOTA_OR_COST_ROUTE")

    def test_alias_same_pool_not_double_counted(self):
        b, = parse()
        a = b.pool(account_binding="a"*64, config_digest="b"*64, window_binding="f"*64, now=NOW,verify_binding=lambda *_:True)
        c = b.pool(account_binding="a"*64, config_digest="c"*64, window_binding="f"*64, now=NOW,verify_binding=lambda *_:True)
        self.assertEqual(a.pool_id,c.pool_id)
        self.assertEqual(a.window_id,c.window_id)

    def test_unverified_or_stale_refused(self):
        b, = parse()
        for t, verified in [(NOW,False),(NOW-1,True),(NOW+31,True)]:
            with self.assertRaises(ValueError):
                b.pool(account_binding="a"*64,config_digest="b"*64,window_binding="f"*64,now=t,verify_binding=lambda *_:verified)

    def test_nonzero_inference_or_bad_command_refused(self):
        for k,v in [("num_turns",1),("conversation_id","forged"),("status","ERROR")]:
            d=copy.deepcopy(BASE);d[k]=v
            with self.assertRaises(ValueError): parse(d)
        d=copy.deepcopy(BASE);d["usage"]["output_tokens"]=1
        with self.assertRaises(ValueError): parse(d)
        d=copy.deepcopy(BASE);d["command"]["name"]="prompt"
        with self.assertRaises(ValueError): parse(d)

    def test_nonzero_exit_and_duplicate_json(self):
        with self.assertRaises(ValueError): parse(exit_code=1)
        with self.assertRaises(ValueError):
            parse_raw(b'{"status":"SUCCESS","status":"SUCCESS"}')
        with self.assertRaises(ValueError):
            parse_raw(b'x'*65537)

    def test_bounds_and_unknown_dates(self):
        for key,value in [("remaining_fraction",True),("remaining_fraction",float("nan")),
                          ("remaining_fraction",-1),("remaining_fraction",1.01),
                          ("reset_time","2029-12-31T00:00:00Z"),
                          ("reset_time","2030-02-01T00:00:00Z"),("window","unknown")]:
            d=copy.deepcopy(BASE);d["command"]["data"]["groups"][0]["buckets"][0][key]=value
            with self.assertRaises(ValueError): parse(d)

    def test_precision_at_basis_point_boundary(self):
        raw=json.dumps(BASE).encode().replace(b"0.1107599",b"0.2999999999999999999999999999999999999")
        self.assertEqual(parse_raw(raw)[0].remaining_basis_points,2999)
        raw=raw.replace(b"0.2999999999999999999999999999999999999",b"0.30001")
        self.assertEqual(parse_raw(raw)[0].remaining_basis_points,3000)
        raw=raw.replace(b"0.30001",b"0e999999")
        self.assertEqual(parse_raw(raw)[0].remaining_basis_points,0)

    def test_window_jitter_does_not_mint_rollover(self):
        a,=parse()
        d=copy.deepcopy(BASE);d["command"]["data"]["groups"][0]["buckets"][0]["reset_time"]="2030-01-07T00:00:15Z"
        b,=parse(d)
        args=dict(account_binding="a"*64,config_digest="b"*64,window_binding="f"*64,now=NOW,
                  verify_binding=lambda *_:True)
        self.assertNotEqual(a.reset_at,b.reset_at)
        self.assertEqual(a.pool(**args).window_id,b.pool(**args).window_id)
        with self.assertRaises(ValueError): b.pool(**{**args,"verify_binding":lambda *_:False})

    def test_readback_provenance_is_bounded(self):
        for changes in ({"started_at":NOW-31},{"started_at":NOW+1},{"invocation_id":"no"},
                        {"executable_digest":"not a digest"}):
            with self.assertRaises(ValueError): parse(**changes)

    def test_duplicate_native_bucket_refused(self):
        d=copy.deepcopy(BASE);d["command"]["data"]["groups"]*=2
        with self.assertRaises(ValueError): parse(d)
# TIMESTAMP END 2026-12-24T17:00:01-05:00 | REVISION R000108
