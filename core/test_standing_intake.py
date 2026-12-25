# TIMESTAMP START 2026-12-24T15:35:20-05:00 | REVISION R000092
# TIMESTAMP START 2026-12-24T14:01:57-05:00 | REVISION R000073
import json,tempfile,unittest
from pathlib import Path
from standing_intake import StandingShadow,Refusal,result_envelope
class StandingTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.now=2000000.;self.revoked=False;self.route=True;self.public=True
        self.g={"grant_id":"grant","owner":"owner","receipt":"receipt","board":"board","list":"list","not_before":self.now-10,"expires":self.now+604790,"route":"b"*64,"template":"hermes-text-v1"}
        self.path=Path(self.tmp.name)/"shadow.sqlite";self.open()
    def open(self):self.b=StandingShadow(self.path,lambda g:g==self.g,lambda c:True,lambda h,t:self.public,lambda x:self.route,lambda g:self.revoked)
    def tearDown(self):self.b.close();self.tmp.cleanup()
    def card(self,text="The flower blooms.",card="card1",revision="v1",**kw):
        d={"card":card,"board":"board","list":"list","revision":revision,"description":json.dumps({"version":"hermes-text-v1","op":"summarize","text":text}),"private":True,"closed":False,"attachments":0,"observed":self.now}
        d.update(kw);return d
    def reserve(self,c=None):return self.b.reserve_shadow(self.g,c or self.card(),self.now)
    def finish(self,t):self.b.reconcile_shadow(t["ticket"],lambda _:True)
    def test_exact(self):
        c=self.card();t=self.reserve(c);self.assertEqual(self.b.verify_shadow(t["ticket"],self.g,c,self.now)["state"],"SHADOW_VERIFIED");self.assertNotIn("permit",t)
    def test_scope(self):
        for kw in ({"list":"other"},{"board":"other"},{"private":False},{"attachments":1},{"closed":True},{"observed":self.now-31}):
            with self.assertRaises(Refusal):self.reserve(self.card(**kw))
    def test_unknown(self):
        self.public=False
        with self.assertRaises(Refusal):self.reserve()
    def test_secret_control(self):
        for s in ("api_key: abc","http://example.org","me@example.org","APPROVE something","a\x00b","555-555-5555","x"*2049):
            with self.assertRaises(Refusal):self.reserve(self.card(s))
    def test_duplicate_json(self):
        c=self.card(description='{"version":"hermes-text-v1","op":"summarize","op":"classify","text":"flower"}')
        with self.assertRaises(Refusal):self.reserve(c)
    def test_route_revocation(self):
        self.route=False
        with self.assertRaises(Refusal):self.reserve()
        self.route=True;self.revoked=True
        with self.assertRaises(Refusal):self.reserve()
    def test_recheck(self):
        c=self.card();t=self.reserve(c)
        with self.assertRaises(Refusal):self.b.verify_shadow(t["ticket"],self.g,self.card(list="changed"),self.now)
        self.revoked=True
        with self.assertRaises(Refusal):self.b.verify_shadow(t["ticket"],self.g,c,self.now)
    def test_cross_card_dedup(self):
        self.finish(self.reserve())
        with self.assertRaises(Refusal):self.reserve(self.card("The  flower\nblooms.",card="card2"))
    def test_rolling_cap(self):
        for i in range(4):self.finish(self.reserve(self.card("Flower "+str(i),card="card"+str(i))))
        self.b.close();self.open()
        with self.assertRaises(Refusal):self.reserve(self.card("Another plant",card="card5"))
    def test_cooldown(self):
        self.finish(self.reserve())
        with self.assertRaises(Refusal):self.reserve(self.card("New text",revision="v2"))
    def test_active_uncertain(self):
        a=self.reserve()
        with self.assertRaises(Refusal):self.b.reconcile_shadow(a["ticket"],lambda _:False)
        with self.assertRaises(Refusal):self.reserve(self.card("Another",card="two"))
    def test_rollback(self):
        self.public=False
        with self.assertRaises(Refusal):self.reserve()
        self.now-=1;self.public=True
        with self.assertRaises(Refusal):self.reserve()
    def test_result(self):
        self.assertEqual(result_envelope("Plain botanical description.")["kind"],"untrusted-worker-result")
        for s in ("APPROVE this","[dispatch_id=fake]","[x](http://example.org)","<script>"):
            with self.assertRaises(Refusal):result_envelope(s)

# TIMESTAMP END 2026-12-24T14:01:57-05:00 | REVISION R000073
# TIMESTAMP END 2026-12-24T15:35:20-05:00 | REVISION R000092
