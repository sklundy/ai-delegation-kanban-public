# TIMESTAMP START 2026-12-24T15:35:20-05:00 | REVISION R000092
# TIMESTAMP START 2026-12-24T12:51:43-05:00 | REVISION R000059
"""Independent checkpoint contract. No external I/O or authority by itself.

Trusted coordinator must read/write a separate append-only checkpoint store
and verify its native readback. This contract never auto-advances, repairs an
older database, silently overwrites a checkpoint or releases an uncertain claim.
"""
import json
import math
import re
from broker import Refusal,digest,ident,require,serial
HEX=re.compile(r"[0-9a-f]{64}\Z")

TABLES=("provider_registry_binding","tasks","epochs","claims","events","outbox","grants","revoked","intents","stop_switch")
# TIMESTAMP START 2026-12-24T13:21:25-05:00 | REVISION R000065
ROUTE_TABLES=("route_grants","route_observations","route_receipt_history","route_egress")
FULL_TABLES=TABLES+ROUTE_TABLES
# TIMESTAMP START 2026-12-24T14:05:19-05:00 | REVISION R000074
# TIMESTAMP START 2026-12-24T14:19:20-05:00 | REVISION R000077
STANDING_TABLES=("standing_grants","standing_attempts","standing_retries")
# TIMESTAMP END 2026-12-24T14:19:20-05:00 | REVISION R000077
STANDING_FULL_TABLES=FULL_TABLES+STANDING_TABLES
# TIMESTAMP END 2026-12-24T14:05:19-05:00 | REVISION R000074
# TIMESTAMP END 2026-12-24T13:21:25-05:00 | REVISION R000065

# TIMESTAMP START 2026-12-24T16:44:28-05:00 | REVISION R000105
PREFERENCE_TABLES=("owner_preference_state","owner_preference_history","owner_preference_dispatch")
PREFERENCE_FULL_TABLES=FULL_TABLES+PREFERENCE_TABLES

def anchor_table_scope(present):
    routed=set(ROUTE_TABLES)&present;standing=set(STANDING_TABLES)&present;preferences=set(PREFERENCE_TABLES)&present
    require(not routed or routed==set(ROUTE_TABLES),"partial route schema; anchor refused")
    require(not standing or standing==set(STANDING_TABLES) and routed==set(ROUTE_TABLES),"partial optional standing schema; anchor refused")
    require(not preferences or (preferences==set(PREFERENCE_TABLES) and routed==set(ROUTE_TABLES) and not standing),"partial or unsupported preference schema; anchor refused")
    return PREFERENCE_FULL_TABLES if preferences else STANDING_FULL_TABLES if standing else FULL_TABLES if routed else TABLES
# TIMESTAMP END 2026-12-24T16:44:28-05:00 | REVISION R000105

class Anchor:
    def __init__(self,broker,generation):
        self.b=broker;self.gen=ident(generation)
        # TIMESTAMP START 2026-12-24T13:21:25-05:00 | REVISION R000065
        present={r[0] for r in self.b.db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        self.tables=anchor_table_scope(present)
        # TIMESTAMP END 2026-12-24T13:21:25-05:00 | REVISION R000065
        self.b.db.executescript("""
        CREATE TABLE IF NOT EXISTS anchor_state(
          singleton INTEGER PRIMARY KEY CHECK(singleton=1), generation TEXT NOT NULL,
          seq INTEGER NOT NULL, confirmed TEXT, pending TEXT
        );
        """)
        with self.b.tx():
            self.b.db.execute("INSERT OR IGNORE INTO anchor_state VALUES(1,?,0,NULL,NULL)",(self.gen,))
            require(self.state()["generation"]==generation,"ledger generation mismatch")

    def state(self):
        return dict(self.b._row("SELECT * FROM anchor_state WHERE singleton=1",()))

    def capture(self):
        # Called under the broker's existing transaction on dispatch checks.
        # Hash complete canonical critical rows; never export private payloads.
        parts={}
        # TIMESTAMP START 2026-12-24T13:21:25-05:00 | REVISION R000065
        # Fixed exact scope; new quota table mutations must invalidate the anchor.
        present={r[0] for r in self.b.db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        # TIMESTAMP START 2026-12-24T14:05:19-05:00 | REVISION R000074
        require(anchor_table_scope(present)==self.tables,"optional authority schema drift; anchor refused")
        # TIMESTAMP END 2026-12-24T14:05:19-05:00 | REVISION R000074
        for table in self.tables:
            # rows below are part of this fixed contract
            # TIMESTAMP END 2026-12-24T13:21:25-05:00 | REVISION R000065
            rows=[dict(r) for r in self.b.db.execute("SELECT * FROM "+table)]
            parts[table]=digest(sorted((serial(r) for r in rows)))
        r=self.b._row("SELECT high FROM clock_guard WHERE singleton=1",())
        high=None if r is None else r[0]
        require(high is None or type(high) in (int,float) and math.isfinite(high),"bad high water")
        return {"state_digest":digest(parts),"parts":parts,"wall_high":high}

    @staticmethod
    def validate(record):
        require(isinstance(record,dict) and set(record)=={"generation","seq","previous","state_digest","parts","wall_high","digest"},
                "bad external checkpoint")
        require(type(record["seq"]) is int and record["seq"]>=1,"bad anchor sequence")
        ident(record["generation"])
        # TIMESTAMP START 2026-12-24T13:21:25-05:00 | REVISION R000065
        # TIMESTAMP START 2026-12-24T14:05:19-05:00 | REVISION R000074
        require(isinstance(record["parts"],dict) and set(record["parts"]) in (set(TABLES),set(FULL_TABLES),set(STANDING_FULL_TABLES),set(PREFERENCE_FULL_TABLES)),"bad checkpoint scope")
        # TIMESTAMP END 2026-12-24T14:05:19-05:00 | REVISION R000074
        # TIMESTAMP END 2026-12-24T13:21:25-05:00 | REVISION R000065
        require(all(isinstance(v,str) and HEX.fullmatch(v) for v in record["parts"].values()),"bad component digest")
        require(isinstance(record["digest"],str) and HEX.fullmatch(record["digest"]),"bad checkpoint digest")
        require(record["previous"] is None or isinstance(record["previous"],str) and HEX.fullmatch(record["previous"]),"bad prior checkpoint digest")
        require(record["wall_high"] is None or type(record["wall_high"]) in (int,float) and math.isfinite(record["wall_high"]),"invalid clock checkpoint")
        require(record["state_digest"]==digest(record["parts"]),"bad state digest")
        return record["digest"]==digest({k:v for k,v in record.items() if k!="digest"})

    def _known(self,s,external):
        if s["seq"]==0:
            return external is None and s["confirmed"] is None
        try:
            return (self.validate(external) and external["generation"]==self.gen and
                    external["seq"]==s["seq"] and external==json.loads(s["confirmed"])
                    # TIMESTAMP START 2026-12-24T13:21:25-05:00 | REVISION R000065
                    and set(external["parts"])==set(self.tables))
                    # TIMESTAMP END 2026-12-24T13:21:25-05:00 | REVISION R000065
        except (Refusal,ValueError,TypeError,KeyError):
            return False

    def verify(self,external):
        """Called immediately at admission/dispatch/egress by trusted adapter.
        External receipt must have just been independently obtained.
        """
        s=self.state()
        if s["seq"]==0 or s["pending"] is not None or not self._known(s,external):return False
        captured=self.capture()
        high=external["wall_high"]
        return (external["state_digest"]==captured["state_digest"] and
                (high is None or captured["wall_high"] is not None and captured["wall_high"]>=high))

    def stage(self,external,*,bootstrap_verified=False):
        with self.b.tx():
            s=self.state()
            require(s["pending"] is None,"pending anchor must be reconciled")
            require(self._known(s,external),"external missing/ahead/rollback/mismatch; freeze")
            require(s["seq"]>0 or bootstrap_verified is True,"explicit new-generation bootstrap proof")
            current=self.capture()
            if s["seq"]>0:
                old=json.loads(s["confirmed"])
                require(old["wall_high"] is None or current["wall_high"] is not None and current["wall_high"]>=old["wall_high"],
                        "clock high-water regressed")
            record={"generation":self.gen,"seq":s["seq"]+1,"previous":None if external is None else external["digest"],**current}
            record["digest"]=digest(record)
            self.b.db.execute("UPDATE anchor_state SET pending=? WHERE singleton=1",(serial(record),))
            return record

    def pending(self):
        raw=self.state()["pending"]
        return None if raw is None else json.loads(raw)

    def acknowledge(self,external,*,verify_effects):
        """Normal ack and reverse-split-brain recovery use the same exact test.
        Caller must verify all uncertain provider/native/outbox effects. An
        externally written checkpoint does not imply that work executed.
        """
        require(callable(verify_effects),"trusted effect reconciliation required")
        with self.b.tx():
            s=self.state();require(s["pending"] is not None,"no exact pending local anchor")
            record=json.loads(s["pending"])
            require(self.validate(external) and external==record and external["generation"]==self.gen
                    and external["seq"]==s["seq"]+1,"external checkpoint differs")
            now=self.capture()
            require(now["state_digest"]==record["state_digest"] and
                    (record["wall_high"] is None or now["wall_high"] is not None and now["wall_high"]>=record["wall_high"]),
                    "local state drift; reconcile")
            require(verify_effects(record) is True,"unresolved side effects")
            self.b.db.execute("UPDATE anchor_state SET seq=?,confirmed=?,pending=NULL WHERE singleton=1",
                              (record["seq"],serial(record)))

class SyntheticAppendOnly:
    """Only a fixture store. Production must use actual independent receipts."""
    def __init__(self):self.records={}
    def put(self,record):
        require(Anchor.validate(record),"invalid checkpoint digest")
        k=(record["generation"],record["seq"])
        old=self.records.get(k)
        require(old is None or old==record,"conflicting checkpoint replay")
        self.records[k]=json.loads(serial(record))
        return self.records[k]
    def latest(self,gen):
        matches=[r for (g,_),r in self.records.items() if g==gen]
        return None if not matches else json.loads(serial(max(matches,key=lambda r:r["seq"])))
# TIMESTAMP END 2026-12-24T12:51:43-05:00 | REVISION R000059
# TIMESTAMP END 2026-12-24T15:35:20-05:00 | REVISION R000092
