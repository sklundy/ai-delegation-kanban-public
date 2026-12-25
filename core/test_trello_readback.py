# TIMESTAMP START 2026-12-24T17:06:17-05:00 | REVISION R000109
import copy,json,unittest
from trello_readback import ReadReceipt,verify_projection,require_live_projection
W="a"*24; C="ari:cloud:trello::card/workspace/"+W+"/"+"b"*24
B="ari:cloud:trello::board/workspace/"+W+"/"+"c"*24
L="ari:cloud:trello::list/workspace/"+W+"/"+"d"*24
U="ari:cloud:trello::user/"+"e"*24
A="ari:cloud:trello::action/"+"f"*24
M="TASK_EVENT_ID="+"0"*64
T="2030-01-01T00:00:00Z"
NOW=1893456000
TXT=M+"\nRevision 1\nState Done"
CARD={"cards":{"totalCount":1,"nodes":[{"id":C,"board":{"id":B},"list":{"id":L},
      "closed":False,"complete":True,"lastActivityAt":T,"name":"TEST ONLY — synthetic","desc":"Synthetic fixture"}]}}
COMMENT={"id":A,"text":TXT,"createdAt":T,"lastEditedAt":None,"creator":{"id":U}}
PLAN={"card":C,"marker":M,"target_list_id":L,"state":"Done","actions":[{"text":TXT}]}

def receipt(data,action="get",id="1",cursor=None,klass="LIVE_OPEN",at=NOW):
    return ReadReceipt(id,action,C,cursor,json.dumps(data).encode(),at,at,klass)
def page(comments,more=False,next_cursor=None,id="2",cursor=None,klass="LIVE_OPEN"):
    return receipt({"comments":comments,"pageInfo":{"hasNextPage":more,"endCursor":next_cursor}},
                   "list_comments",id,cursor,klass)
def check(**overrides):
    args=dict(before=receipt(CARD),pages=[page([COMMENT])],after=receipt(CARD,id="3"),
              card=C,board=B,expected_actor=U,expected_action_id=A,plan=PLAN,now=NOW,verify_receipt=lambda _:True)
    args.update(overrides)
    if "head_recheck" not in args:
        first=args["pages"][0]
        from dataclasses import replace
        args["head_recheck"]=replace(first,request_id="head")
    return verify_projection(**args)

class TrelloReadbackTests(unittest.TestCase):
    def test_actual_connector_shape(self):
        x=check();self.assertEqual(x.action_id,A);self.assertFalse(x.archived)
    def test_full_pagination(self):
        other=copy.deepcopy(COMMENT);other["text"]="Other";other["id"]="ari:cloud:trello::action/"+"1"*24
        x=check(pages=[page([other],True,"cursor"),page([COMMENT],id="4",cursor="cursor")])
        self.assertEqual(x.action_id,A)
    def test_incomplete_or_wrong_cursor(self):
        for pages in ([page([COMMENT],True,"x")],
                      [page([COMMENT],True,"x"),page([],id="4",cursor="wrong")],
                      [page([COMMENT]),page([],id="4")]):
            with self.assertRaises(ValueError):check(pages=pages)
    def test_duplicate_or_edited_marker(self):
        d=copy.deepcopy(COMMENT);d["id"]="ari:cloud:trello::action/"+"1"*24
        for items in ([COMMENT,COMMENT],[COMMENT,d],[{**COMMENT,"lastEditedAt":T}],
                      [{**COMMENT,"creator":{"id":"ari:cloud:trello::user/"+"1"*24}}]):
            with self.assertRaises(ValueError):check(pages=[page(items)])
    def test_wrong_session_or_card_drift(self):
        with self.assertRaises(ValueError):check(verify_receipt=lambda _:False)
        d=copy.deepcopy(CARD);d["cards"]["nodes"][0]["lastActivityAt"]="2030-01-01T00:00:01Z"
        with self.assertRaises(ValueError):check(after=receipt(d,id="3"))
        with self.assertRaises(ValueError):check(after=receipt(CARD,id="1"))
    def test_historical_archived_not_live(self):
        d=copy.deepcopy(CARD);d["cards"]["nodes"][0]["closed"]=True
        klass="ARCHIVED_HISTORICAL"
        args=dict(before=receipt(d,klass=klass),after=receipt(d,id="3",klass=klass),
                  pages=[page([COMMENT],klass=klass)])
        with self.assertRaises(ValueError):check(**args)
        r=check(**args,historical=True)
        self.assertTrue(r.archived)
        with self.assertRaises(ValueError): require_live_projection(r)
    def test_tracking_only_not_work(self):
        d=copy.deepcopy(CARD);d["cards"]["nodes"][0]["desc"]="tracking only"
        with self.assertRaises(ValueError):check(before=receipt(d),after=receipt(d,id="3"))
    def test_head_changed_or_marker_reposted(self):
        other=copy.deepcopy(COMMENT);other["text"]="new";other["id"]="ari:cloud:trello::action/"+"1"*24
        with self.assertRaises(ValueError): check(head_recheck=page([other,COMMENT],id="head"))
        other["text"]=TXT
        with self.assertRaises(ValueError): check(pages=[page([other])])
        self.assertEqual(require_live_projection(check()), A)
    def test_freshness_future_and_order(self):
        with self.assertRaises(ValueError): check(now=NOW+31)
        with self.assertRaises(ValueError): check(after=receipt(CARD,id="3",at=NOW-1))
        future=copy.deepcopy(COMMENT);future["createdAt"]="2030-01-01T00:00:06Z"
        with self.assertRaises(ValueError): check(pages=[page([future])])
        old=copy.deepcopy(COMMENT);old["createdAt"]="2029-12-31T23:59:59Z";old["id"]="ari:cloud:trello::action/"+"1"*24;old["text"]="earlier"
        with self.assertRaises(ValueError): check(pages=[page([old,COMMENT])])
    def test_disallowed_inline_author_shape(self):
        d=copy.deepcopy(COMMENT);d["author"]=d.pop("creator")
        with self.assertRaises(ValueError):check(pages=[page([d])])
# TIMESTAMP END 2026-12-24T17:06:17-05:00 | REVISION R000109
