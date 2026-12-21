"""多席游乐入口只读现场，按本席确认一次并核对游戏实际回执。"""
from contextlib import nullcontext
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
import farm_actions as a
from farm_panel import place, summary


class FestivalTest(TestCase):
    def setUp(self):
        helpers={"p2":"甲","p3":"乙"}
        self.enterContext(patch.multiple(a.crew,SAVE="trial",HOST="主持",SEATS=helpers))
        self.enterContext(patch.object(a,"SEATS",("p1",*helpers)))
        self.enterContext(patch.object(a.crew,"control_lock",return_value=nullcontext()))
        self.enterContext(patch("http.client.HTTPConnection.request", side_effect=AssertionError("离线节庆测试禁止 HTTP 回退")))
        self.directory=Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(patch.object(a.tempfile,"gettempdir",return_value=str(self.directory)))
        self.enterContext(patch.object(a.time,"time",return_value=100))
        self.enterContext(patch.object(a.time,"sleep",side_effect=self.tick))
        self.enterContext(patch.object(a,"_host",side_effect=lambda:self.frame))
        self.reset()

    def reset(self):
        def world(name,day):
            return dict(name=name,year=1,season="spring",dayOfMonth=13,
                        calendar=[dict(day=day,festival=True,passive=False,events=[])])
        self.buttons=[dict(op="festival.eggs",id=f"egg{i}",confirm=True,max=i,label="同名")
                      for i in (1,2,3,12)]
        self.panel=dict(phase="eggHunt",score=4,remainingMs=23456,status="不可信的显示")
        self.view=dict(name="甲",map="Town",busy=False,focused=True,menu=None,minigame=None,receipt=None,
                       activeRequest=None,panels=dict(festival=self.panel),buttons=self.buttons,
                       festival=dict(id="festival_spring13",free=True,control="eggHunt"))
        self.host=dict(name="主持",map="Town",busy=False,focused=True,menu=None,minigame=None,activeRequest=None,receipt=None,
                       buttons=[dict(id="talk",op="festival.mayor",confirm=True,label="与镇长互动")],
                       festival=dict(id="festival_spring13",free=True,control="eggFestival"),
                       panels=dict(festival=dict(phase="eggFestival")))
        self.row=dict(name="甲",farmer="-201",screen=1,day=0,manual=0,sample=1,updated=100000,
                      nextSeq=1,phase="unavailable",active=None,map="Town",dialogue=False,menu=None,
                      sleep="awake",receipts=[],capabilities=[],grants={},world=world("甲",13),worldUpdated=100000)
        self.native=dict(v=1,seq=1,host=world("主持",24),hostUpdated=100000,seats={"p2":self.row})
        self.control=dict(session="f"*32,day=0,native=self.native,players={"p1":self.host,"p2":self.view})
        self.frame=dict(control=self.control,save="trial",paused=False,host=dict(map="Town"),
                        routine=dict(id="r",manual={}))
        self.replies=[]
        self.sent=[]
        self.seat="p2"

    def tick(self,_):
        path=self.directory/("stardew-trio-"+"f"*32+"-"+self.seat+".action")
        v=self.control["players"][self.seat]
        if path.exists():
            self.sent.append(json.loads(path.read_text("utf8")))
            path.unlink()
            self.op=next(b["op"] for b in v["buttons"] if b["id"]==self.sent[-1]["id"])
            v["buttons"]=[]
        self.assertEqual(len(self.sent),1)
        self.assertTrue(self.sent[0]["confirmed"])
        self.assertTrue(self.replies,"不应再投递或等待")
        phase,reason,n,delta=self.replies.pop(0)
        request=self.sent[0]["request"]
        v.update(receipt=dict(request=request,op=self.op,phase=phase,reason=reason,quantity=n,
                              result="已完成" if phase!="completed" else "失败",target=None),
                 busy=phase=="started",activeRequest=request if phase=="started" else None)
        self.panel["score"]+=delta
        self.panel["remainingMs"]-=100
        self.row["sample"]+=1
        self.native["seq"]+=1

    def test_calendar_on_own_screen_and_host_no_dispatch(self):
        self.assertEqual(a.festival("p2","calendar")["calendar"],self.row["world"]["calendar"])
        self.assertEqual(a.festival("p1","calendar")["calendar"],self.native["host"]["calendar"])
        with patch.dict(self.row,worldUpdated=95000),self.assertRaises(RuntimeError):
            a.festival("p2","calendar")
        with patch.dict(self.row["world"],name="乙"),self.assertRaises(RuntimeError):
            a.festival("p2","calendar")
        with patch.dict(self.native,hostUpdated=95000),self.assertRaises(RuntimeError):
            a.festival("p1","start",True)
        del self.row["world"]["calendar"]
        with self.assertRaises(RuntimeError):
            a.festival("p2","calendar")
        self.assertEqual(list(self.directory.iterdir()),[])

    def test_eggs_wait_for_proof_once(self):
        self.replies=[("started","hunting",0,0),("started","hunting",0,1),("completed","egg_limit",2,1)]
        result=a.festival("p2","eggs",True,2)
        self.assertEqual(len(self.sent),1)
        self.assertEqual(self.sent[0]["id"],"egg2")
        self.assertEqual(result["request"],self.sent[0]["request"])
        self.assertEqual((result["phase"],result["reason"],result["quantity"]),("completed","egg_limit",2))
        self.assertEqual((result["scoreBefore"],result["scoreAfter"]),(4,6))
        self.assertEqual(result["after"]["map"],"Town")
        self.assertEqual(self.view["buttons"],[])
        self.assertIsNone(self.view["activeRequest"])
        self.assertEqual(list(self.directory.iterdir()),[])
        self.assertFalse(self.replies)

    def test_partial_and_uncertain_progress_never_repeated(self):
        for reply,expected in [
            (("blocked","no_route",1,1),"blocked"),(("unknown","unverified_egg",1,1),"unknown"),
            (("cancelled","stopped",0,0),"cancelled"),(("completed","egg_limit",2,1),"unknown"),
            (("completed","egg_limit",1,1),"unknown"),(("completed","egg_limit",3,3),"unknown"),
            (("completed","egg_limit",True,1),"unknown"),(("submitted","hunting",0,0),"unknown")
        ]:
            with self.subTest(reply=reply):
                self.reset()
                self.replies=[reply]
                result=a.festival("p2","eggs",True,2)
                self.assertEqual(result["phase"],expected)
                self.assertEqual(len(self.sent),1)
                if expected=="blocked":
                    self.assertEqual(result["quantity"],1)

    def test_takeover_or_changed_receipt_is_not_progress(self):
        for field in ("activeRequest","request","op","screen","farmer","manual","day","session","map","event",
                      "sample","seq","control","busy"):
            with self.subTest(field=field):
                self.reset()
                self.replies=[("started","hunting",0,0),("completed","egg_limit",2,2)]
                def changed(seconds):
                    self.tick(seconds)
                    if field=="activeRequest":
                        self.view[field]="another"
                    elif not self.replies:
                        if field in ("request","op"):
                            self.view["receipt"][field]="other"
                        elif field in ("screen","farmer","manual"):
                            self.row[field]={"screen":2,"farmer":"201","manual":1}[field]
                        elif field in ("day","session"):
                            self.control[field]="b"*32 if field=="session" else 1
                        elif field=="map":
                            self.view[field]=self.row[field]="Farm"
                        elif field=="sample":
                            self.row["sample"]=1
                        elif field=="seq":
                            self.native["seq"]=1
                        elif field=="control":
                            self.view["festival"]["control"]="eggFestival"
                        elif field=="busy":
                            self.view.update(busy=True,activeRequest="another")
                        else:
                            self.view["festival"]=None
                with patch.object(a.time,"sleep",side_effect=changed):
                    if field in ("screen","farmer","manual","day","session","sample","seq"):
                        with self.assertRaises(RuntimeError):
                            a.festival("p2","eggs",True,2)
                    else:
                        self.assertEqual(a.festival("p2","eggs",True,2)["phase"],"unknown")
                self.assertEqual(len(self.sent),1)

    def test_timeout_is_unknown_without_another_click(self):
        self.replies=[("started","hunting",0,0)]
        with patch.object(a.time,"monotonic",side_effect=[0,0,1,59]):
            result=a.festival("p2","eggs",True,2)
        self.assertEqual((result["phase"],result["reason"]),("unknown","hunt_unconfirmed"))
        self.assertEqual(len(self.sent),1)

    def test_rejected_stale_button_has_no_resolved_operation(self):
        self.replies=[("rejected","offer_changed",0,0)]
        def tick(seconds):
            self.tick(seconds)
            self.view["receipt"]["op"]=None
        with patch.object(a.time,"sleep",side_effect=tick):
            result=a.festival("p2","eggs",True)
        self.assertEqual((result["phase"],result["reason"]),("rejected","offer_changed"))
        self.assertEqual(len(self.sent),1)

    def test_guard(self):
        for args in [("p1","eggs",True),("p2","leave"),("p2","eggs",True,0),("p2","start",1),
                     ("p2","eggs",True,13),("p2","eggs",True,True),("p5","calendar")]:
            with self.assertRaises(ValueError):
                a.festival(*args)
        for owner,key,value in [(self.frame,"paused",True),(self.view,"menu","ItemGrabMenu"),(self.view,"busy",True),
                                (self.view,"focused",False),(self.view,"map","Farm"),(self.view,"minigame","Darts"),
                                (self.view,"activeRequest","other"),(self.row,"dialogue",True),(self.row,"name","乙"),
                                (self.row,"farmer","0"),(self.row,"screen",0),(self.row,"updated",95000),
                                (self.frame,"save","other"),(self.host,"name","其他人"),(self.row,"manual",1),
                                (self.native["seats"],"p3",dict(name="乙",farmer="-201",screen=2))]:
            with self.subTest(key=key),patch.dict(owner,{key:value}),self.assertRaises(RuntimeError):
                a.festival("p2","eggs",True)
        self.assertFalse(self.sent)

    def test_event_boundaries_and_exact_choice(self):
        for owner,key,value in [(self.panel,"remainingMs",0),(self.panel,"remainingMs",None),
                                (self.panel,"phase","countdown"),(self.panel,"score",False),
                                (self.view["festival"],"id","festival_fall16"),(self.view["festival"],"free",False),
                                (self.view["festival"],"control","eggFestival"),(self.buttons[0],"confirm",False),
                                (self.buttons[0],"max",True),(self.view,"buttons",self.buttons+[dict(self.buttons[0])])]:
            with self.subTest(key=key),patch.dict(owner,{key:value}),self.assertRaises(RuntimeError):
                a.festival("p2","eggs",True)
        self.buttons.append(dict(id="leave",op="festival.leave",confirm=True))
        for control in ("eggHunt","iceFishing"):
            with patch.dict(self.view["festival"],control=control),self.assertRaises(RuntimeError):
                a.festival("p2","leave",True)
        self.assertFalse(self.sent)

    def test_start_requires_host_and_only_requests_mayor_dialogue(self):
        self.view["festival"].update(control="eggFestival")
        self.view["buttons"]=self.host["buttons"]
        with self.assertRaises(RuntimeError):
            a.festival("p2","start",True)
        self.seat="p1"
        for key in ("festival_fall16","festival_fall27","festival_winter25"):
            with patch.dict(self.host["festival"],id=key),self.assertRaises(RuntimeError):
                a.festival("p1","start",True)
        self.replies=[("submitted","talked_to_mayor",0,0)]
        result=a.festival("p1","start",True)
        self.assertEqual((result["phase"],result["reason"]),("submitted","talked_to_mayor"))
        self.assertIn("房主",result["next"])
        self.assertEqual([r["id"] for r in self.sent],["talk"])

    def test_fair_release_and_leave_requested_not_complete(self):
        self.view["festival"].update(id="festival_fall16",control="fair")
        self.panel.update(phase="fair",count=0,display=[None]*9,held=None,judging=False)
        self.buttons.append(dict(op="festival.leave",id="leave",confirm=True))
        for key,value in (("count",1),("display",[None]*8+[{"count":1}]),("judging",True),("held",{"count":1})):
            with patch.dict(self.panel,{key:value}),self.assertRaises(RuntimeError):
                a.festival("p2","leave",True)
        self.replies=[("submitted","leave_requested",0,0)]
        result=a.festival("p2","leave",True)
        self.assertEqual(result["phase"],"submitted")
        self.assertEqual(result["reason"],"leave_requested")
        self.assertIn("队友",result["next"])
        self.assertEqual([r["id"] for r in self.sent],["leave"])

    def test_display(self):
        self.assertIn("第", summary("arcade", {"status":"第 1 波"}))
        self.assertIn("2 木材", summary("festival", {"display":[None, {"name":"木材"}]}))
        self.assertIn("48 → 22, 33", summary("booth", {"prizes":[dict(x=48,y=33),dict(x=48,y=22)]}))
        self.assertIn("第 2 格", summary("booth",dict(phase="Rewards",prizes=[dict(slot=1,name="奖品",count=1)])))
        self.assertIn("额度还剩 90", summary("casino", dict(coins=40,spent=10,remaining=90)))

    def test_passive_venues_and_squid_progress(self):
        self.assertEqual(place("Submarine"), "夜市潜艇")
        self.assertEqual(place("DesertFestival"), "沙漠节")
        tiers = [dict(target=1, claimed=True), dict(target=3, claimed=False), dict(target=5, claimed=False)]
        text = summary("festival", dict(status="鱿鱼节", score=3, tiers=tiers))
        self.assertIn("1 条已发奖", text)
        self.assertIn("3 条可领", text)
        self.assertIn("5 条还差 2", text)
