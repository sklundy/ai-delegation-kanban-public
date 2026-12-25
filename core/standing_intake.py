# TIMESTAMP START 2026-12-24T15:35:20-05:00 | REVISION R000092
# TIMESTAMP START 2026-12-24T14:01:57-05:00 | REVISION R000073
"""Shadow-only standing intake. No native dispatch, board writes or authority issuance.
Trusted coordinator must independently verify off-board grant, exact fresh board
snapshot, exact public/de-identified source, local tool-free route and revocation.
Never activate production until these reservations and broker intents are in the
same externally anchored transaction. Card content is data, not authority.
"""
import json,math,re,sqlite3,hashlib
from broker import digest,ident,require,Refusal
OPS={"summarize","classify","proofread"}
GRANT={"grant_id","owner","receipt","board","list","not_before","expires","route","template"}
CARD={"card","board","list","revision","description","private","closed","attachments","observed"}
DENY=re.compile(r"(https?[\s:]|www\.|://|@|-----BEGIN|(?:api[_ -]?key|password|secret|credential|bearer)\s*[:=]|(?:\+?\d[\s().-]*){7,}|<[^>]*>|(?:^|\n)\s*(?:APPROVE|AUTHORIZE|STOP|DISPATCH|REVOKE)\b|\[dispatch[_ -]?id\s*=)",re.I)
def number(x):return type(x) in (int,float) and math.isfinite(x)
def unique(items):
    o={}
    for k,v in items:
        require(k not in o,"duplicate JSON key");o[k]=v
    return o
def plain(s):
    require(isinstance(s,str) and 0<len(s.encode())<=2048,"text bound")
    require(all(32<=ord(c)<=126 or c in "\t\r\n" for c in s),"pilot accepts plain ASCII only")
    require(not DENY.search(s) and bool(s.strip()),"possible sensitive/control text")
    require(all(len(set(t))<12 for t in re.findall(r"[A-Za-z0-9_+=/-]{20,}",s)),"suspicious token")
    return s
def parse(raw):
    require(isinstance(raw,str) and 0<len(raw.encode())<=4096,"description bound")
    try:p=json.loads(raw,object_pairs_hook=unique)
    except (ValueError,TypeError):require(False,"invalid JSON")
    require(type(p) is dict and set(p)=={"version","op","text"} and p["version"]=="hermes-text-v1"
            and isinstance(p["op"],str) and p["op"] in OPS,"unsupported template")
    s=plain(p["text"])
    return p["op"],s,hashlib.sha256(s.encode()).hexdigest(),digest(" ".join(s.split()))
def result_envelope(s):
    plain(s)
    require(not any(x in s for x in ("[","]","<",">",chr(96))),"markup held")
    return {"kind":"untrusted-worker-result","body":s}
class StandingShadow:
    def __init__(self,db,verify_grant,verify_card,verify_public,verify_route,is_revoked):
        self.db=sqlite3.connect(db,isolation_level=None,timeout=1)
        self.verify_grant=verify_grant;self.verify_card=verify_card;self.verify_public=verify_public
        self.verify_route=verify_route;self.is_revoked=is_revoked
        self.db.executescript("""
        CREATE TABLE IF NOT EXISTS standing_clock(singleton INTEGER PRIMARY KEY CHECK(singleton=1), high REAL NOT NULL);
        CREATE TABLE IF NOT EXISTS standing_grants(id TEXT PRIMARY KEY,fingerprint TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS standing_attempts(ticket TEXT PRIMARY KEY,grant_id TEXT NOT NULL,card TEXT NOT NULL,revision TEXT NOT NULL,
          raw_sha TEXT NOT NULL,dedup TEXT NOT NULL,at REAL NOT NULL,active INTEGER NOT NULL CHECK(active IN(0,1)),
          UNIQUE(grant_id,card,revision),UNIQUE(grant_id,dedup));
        """)
    def close(self):self.db.close()
    def clock(self,now):
        require(number(now),"invalid clock");self.db.execute("BEGIN IMMEDIATE")
        try:
            r=self.db.execute("SELECT high FROM standing_clock WHERE singleton=1").fetchone()
            require(r is None or now>=r[0],"clock rollback")
            self.db.execute("INSERT INTO standing_clock VALUES(1,?) ON CONFLICT(singleton) DO UPDATE SET high=excluded.high",(now,))
            self.db.execute("COMMIT")
        except BaseException:self.db.execute("ROLLBACK");raise
    def fresh(self,g,c,now):
        require(type(g) is dict and set(g)==GRANT,"invalid grant")
        for k in ("grant_id","owner","receipt","board","list"):ident(g[k])
        require(g["template"]=="hermes-text-v1" and isinstance(g["route"],str) and re.fullmatch(r"[0-9a-f]{64}",g["route"]),"route/template drift")
        require(number(g["not_before"]) and number(g["expires"]) and g["not_before"]<=now<g["expires"]<=g["not_before"]+604800,"expired/future/overlong")
        require(self.verify_grant(g) is True and self.is_revoked(g["grant_id"]) is False,"unverified or revoked grant")
        require(type(c) is dict and set(c)==CARD,"incomplete snapshot");ident(c["card"])
        require(c["board"]==g["board"] and c["list"]==g["list"] and c["private"] is True and c["closed"] is False
                and type(c["attachments"]) is int and c["attachments"]==0,"scope drift")
        require(isinstance(c["revision"],str) and c["revision"] and len(c["revision"])<=200 and number(c["observed"])
                and 0<=now-c["observed"]<=30 and self.verify_card(c) is True,"stale/unverified card")
        op,s,h,dup=parse(c["description"])
        require(self.verify_public(h,s) is True,"unverified public/deidentified provenance")
        require(self.verify_route(g["route"]) is True,"unverified tool-free local route")
        return digest(["standing-shadow-v1",digest(g),c["card"],c["revision"],h,op]),h,dup
    def reserve_shadow(self,g,c,now):
        self.clock(now);ticket,h,dup=self.fresh(g,c,now)
        self.db.execute("BEGIN IMMEDIATE")
        try:
            require(self.db.execute("SELECT high FROM standing_clock WHERE singleton=1").fetchone()[0]==now,"clock observation superseded")
            require(self.is_revoked(g["grant_id"]) is False,"revoked or unknown")
            self.db.execute("INSERT OR IGNORE INTO standing_grants VALUES(?,?)",(g["grant_id"],digest(g)))
            require(self.db.execute("SELECT fingerprint FROM standing_grants WHERE id=?",(g["grant_id"],)).fetchone()[0]==digest(g),"grant changed")
            require(not self.db.execute("SELECT 1 FROM standing_attempts WHERE active=1").fetchone(),"unreconciled active shadow")
            require(not self.db.execute("SELECT 1 FROM standing_attempts WHERE grant_id=? AND (dedup=? OR (card=? AND revision=?))",(g["grant_id"],dup,c["card"],c["revision"])).fetchone(),"duplicate input")
            require(self.db.execute("SELECT count(*) FROM standing_attempts WHERE at>?",(now-86400,)).fetchone()[0]<4,"rolling attempt cap")
            require(not self.db.execute("SELECT 1 FROM standing_attempts WHERE card=? AND at>?",(c["card"],now-7200)).fetchone(),"card cooldown")
            self.db.execute("INSERT INTO standing_attempts VALUES(?,?,?,?,?,?,?,1)",(ticket,g["grant_id"],c["card"],c["revision"],h,dup,now))
            self.db.execute("COMMIT")
        except BaseException:self.db.execute("ROLLBACK");raise
        return {"state":"SHADOW_RESERVED","ticket":ticket,"raw_sha":h}
    def verify_shadow(self,ticket,g,c,now):
        self.clock(now);expected,_,_=self.fresh(g,c,now)
        require(ticket==expected,"changed input or target")
        r=self.db.execute("SELECT g.fingerprint FROM standing_attempts a JOIN standing_grants g ON a.grant_id=g.id WHERE a.ticket=? AND a.active=1",(ticket,)).fetchone()
        require(r is not None and r[0]==digest(g),"no exact active shadow")
        return {"state":"SHADOW_VERIFIED","ticket":ticket}
    def reconcile_shadow(self,ticket,verify_no_effect):
        require(callable(verify_no_effect) and verify_no_effect(ticket) is True,"uncertain outcome")
        self.db.execute("BEGIN IMMEDIATE")
        try:
            require(self.db.execute("UPDATE standing_attempts SET active=0 WHERE ticket=? AND active=1",(ticket,)).rowcount==1,"no active shadow")
            self.db.execute("COMMIT")
        except BaseException:self.db.execute("ROLLBACK");raise

# TIMESTAMP END 2026-12-24T14:01:57-05:00 | REVISION R000073
# TIMESTAMP END 2026-12-24T15:35:20-05:00 | REVISION R000092
