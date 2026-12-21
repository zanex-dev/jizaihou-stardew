"""原生菜单选择只允许使用当前游戏端发给该席位的按钮。"""
import json
from io import StringIO
from pathlib import Path
from subprocess import TimeoutExpired
from tempfile import TemporaryDirectory
from threading import Barrier
import unittest
from unittest.mock import Mock, patch

import farm_actions as a
import farm_models


class TestActions(unittest.TestCase):
    def setUp(self):
        helpers = {"p2":"Codex", "p3":"Gemini"}
        self.enterContext(patch.multiple(a.crew, SAVE="trial", HOST="host", SEATS=helpers))
        self.enterContext(patch.object(a, "SEATS", ("p1", *helpers)))
        self.dir = TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        p = patch.object(a.tempfile, "gettempdir", return_value=self.dir.name)
        p.start()
        self.addCleanup(p.stop)
        self.path = Path(self.dir.name)/("stardew-trio-" + "f"*32 + "-p2.action")
        self.screen = dict(name="Codex", map="FarmHouse", menu="TailoringMenu", focused=True, busy=False,
                           activeRequest=None, receipt=None, minigame=None,
                           buttons=[dict(id="a", label="做一件衬衫", op="craft.start", confirm=True)])
        self.view = dict(save=a.crew.SAVE, paused=False, time=940, control=dict(session="f"*32, day=0,
                         players={"p2":self.screen, "p1":dict(name=a.crew.HOST, menu=None, receipt=None)}))

    def read(self):
        return self.view

    def test_panel_identity(self):
        current = a.list_actions("p2", read=self.read)
        self.assertEqual((current["name"], current["seat"], current["menu"]), ("Codex", "p2", "TailoringMenu"))
        self.assertIsNone(current["activeRequest"])
        self.assertRaises(RuntimeError, a.list_actions,"p3", read=self.read)
        self.view["control"]["players"]["p1"]["name"]="unrelated"
        self.assertRaises(RuntimeError, a.list_actions,"p2", read=self.read)
        self.view["control"]["players"]["p1"]["name"]=a.crew.HOST
        self.screen["name"] = "Gemini"
        self.assertRaises(RuntimeError, a.list_actions,"p2", read=self.read)

    def test_old_button_and_pause(self):
        self.assertRaises(RuntimeError, a.submit, "p2", "b", True, read=self.read)
        self.view["paused"] = True
        self.assertRaises(RuntimeError, a.submit, "p2", "a", True, read=self.read)
        self.view["save"] = "other"
        self.assertRaises(RuntimeError, a.list_actions,"p2", read=self.read)
        self.assertFalse(self.path.exists())

    def test_confirmation_required(self):
        self.assertRaises(ValueError, a.submit,"p2","a", read=self.read)
        self.assertRaises(ValueError, a.submit,"p2","a","true",read=self.read)
        self.assertFalse(self.path.exists())

    def test_do_not_overwrite_pending(self):
        self.path.write_text("existing",encoding="utf8")
        with self.assertRaises(RuntimeError):
            a.submit("p2","a",True,read=self.read)
        self.assertEqual(self.path.read_text("utf8"),"existing")
        self.assertEqual(list(self.path.parent.iterdir()),[self.path])

    def test_ambiguous_choice_never_sent(self):
        self.screen["buttons"].append(dict(self.screen["buttons"][0], op="craft.other"))
        with self.assertRaises(RuntimeError):
            a.submit("p2", "a", True, read=self.read)
        self.assertFalse(self.path.exists())

    def test_only_matching_receipt_from_selected_seat(self):
        host = self.view["control"]["players"]["p1"]
        self.screen["receipt"] = dict(request="previous", op="craft.start", phase="submitted",
                                      reason="dispatched", result="上次请求", quantity=0, target=None)
        def tick(_):
            if self.path.exists():
                self.assertIsNone(host["receipt"])
                request = json.loads(self.path.read_text("utf8"))["request"]
                self.path.unlink()
                host["receipt"] = dict(self.screen["receipt"], request=request, result="来自另一席")
            else:
                self.screen["receipt"] = dict(host["receipt"], phase="rejected", reason="paused", result="完成")
        with patch.object(a.time, "sleep", side_effect=tick) as wait:
            reply = a.submit("p2", "a", True, read=self.read)
        self.assertEqual(wait.call_count, 2)
        self.assertEqual(reply, self.screen["receipt"])
        self.assertEqual(reply["phase"], "rejected")

    def test_plain_text_ack_does_not_confirm_the_button(self):
        def tick(_):
            request = json.loads(self.path.read_text("utf8"))["request"]
            self.path.unlink()
            self.screen["receipt"] = dict(request=request, result="ok")
        with patch.object(a.time, "sleep", side_effect=tick) as wait, self.assertRaises(RuntimeError):
            a.submit("p2", "a", True, read=self.read)
        wait.assert_called_once()
        self.assertFalse(self.path.exists())

    def test_reply_matches_request(self):
        def tick(seconds):
            data=json.loads(self.path.read_text("utf8"))
            self.path.unlink()
            self.assertEqual(set(data), {"request","expires","id","confirmed"})
            self.assertRegex(data["request"], "^[0-9a-f]{32}$")
            self.assertIs(data["confirmed"],True)
            self.screen["receipt"]=dict(request=data["request"],result="ok",op="craft.start",
                                        phase="submitted",reason="dispatched",quantity=0,target=None)
        self.screen["receipt"] = dict(request="old",result="last")
        with patch.object(a.time, "sleep",side_effect=tick) as delay:
            self.assertEqual(a.submit("p2","a",True,read=self.read)["result"],"ok")
            delay.assert_called_once()

    def test_structured_receipt_preserved_for_own_work(self):
        for op,phase,reason,quantity in (("ship.walk","started","walking",0), ("ship.send","completed","shipped",2),
                                         ("trip.bus","started","ticket_open",0), ("festival.enterdelve","started","entering",0)):
            with self.subTest(op=op):
                self.screen["buttons"][0].update(op=op)
                def tick(_):
                    sent=json.loads(self.path.read_text("utf8"))
                    self.path.unlink()
                    self.screen["receipt"]=dict(request=sent["request"],op=op,result="翻译任意变化",
                                                phase=phase,reason=reason,quantity=quantity,target=None)
                with patch.object(a.time,"sleep",side_effect=tick) as delay:
                    reply=a.submit("p2","a",True,read=self.read)
                self.assertEqual(reply,self.screen["receipt"])
                delay.assert_called_once()

    def test_stop_must_match_active_request_and_receipt(self):
        owner="b"*32
        self.screen.update(busy=True,activeRequest=owner)
        button=self.screen["buttons"][0]
        button.update(op="play.stop",target="c"*32,confirm=False)
        with self.assertRaises(RuntimeError):
            a.submit("p2","a",read=self.read)
        self.assertFalse(self.path.exists())
        button["target"]=owner
        for op,target in (("ship.walk",owner),("play.stop","c"*32),("play.stop",owner)):
            def tick(_):
                sent=json.loads(self.path.read_text("utf8"))
                self.path.unlink()
                self.screen["receipt"]=dict(request=sent["request"],op=op,phase="cancelled",target=target,
                                            reason="stopped",quantity=0,result="任意语言")
            with patch.object(a.time,"sleep",side_effect=tick):
                if op=="play.stop" and target==owner:
                    self.assertEqual(a.submit("p2","a",read=self.read)["target"],owner)
                else:
                    with self.assertRaises(RuntimeError):
                        a.submit("p2","a",read=self.read)

    def test_team_buttons_carry_only_current_scope(self):
        row = dict(name="Codex", day=0, screen=5, farmer="-22", manual=2, sample=1, nextSeq=1,
                   updated=int(a.time.time()*1000), phase="ready", active=None, receipts=[], menu=None,
                   sleep="awake", dialogue=False, map="Farm", tile=[7,8], capabilities=[], grants={})
        self.screen.update(map="Farm",menu=None)
        self.view["control"].update(day=0, native=dict(v=1, seq=1, seats=dict(p2=row)))
        self.view.update(routine=dict(id="round-7", manual={"p2":2,"p3":0}))
        team = {"p2":2,"p3":0}
        for op in ("ship.walk","ship.send","trip.bus","trip.pick","trip.in","trip.out","trip.return",
                   "festival.enterguard","festival.enterdelve","festival.enterexpedition"):
            self.screen["buttons"][0]["op"] = op
            def tick(_):
                sent = json.loads(self.path.read_text("utf8"))
                self.path.unlink()
                self.assertEqual((sent["routine"], sent["team"]), ("round-7", team))
                self.screen["receipt"] = dict(request=sent["request"], op=op, phase="started",
                                              reason="fixture", result="正在执行", quantity=0, target=None)
            with patch.object(a.time, "sleep", side_effect=tick):
                a.submit("p2", "a", True, read=self.read, team=team)
        for wrong in ({"p3":0}, {"p1":0,"p2":2}, {}, dict(team, p2=True), dict(team, p3=1)):
            with self.assertRaises((RuntimeError,ValueError)):
                a.submit("p2", "a", True, read=self.read, team=wrong)
        for op in ("craft.start","festival.eggs","play.stop"):
            self.screen["buttons"][0]["op"] = op
            with self.assertRaises((RuntimeError,ValueError)):
                a.submit("p2", "a", True, read=self.read, team=team)
        self.assertFalse(self.path.exists())

    def test_day_changed_no_retry(self):
        def tick(seconds):
            self.view["control"]["session"]="b"*32
        with patch.object(a.time,"sleep",side_effect=tick), self.assertRaisesRegex(RuntimeError, "未收到"):
            a.submit("p2","a",True,read=self.read)
        self.assertTrue(self.path.is_file())


class FestivalPlanTest(unittest.TestCase):
    def setUp(self):
        helpers = {s: "私密角色" + s for s in ("p2", "p3", "p4")}
        self.enterContext(patch.multiple(a.crew, SAVE="私密存档", HOST="私密房主", SEATS=helpers))
        self.enterContext(patch.object(a, "SEATS", ("p1", *helpers)))
        self.players = {}
        self.frame = dict(save=a.crew.SAVE, paused=False,
                          control=dict(session="私密会话", players=self.players))
        self.read = Mock(return_value=self.frame)
        self.ask = self.enterContext(patch.object(farm_models, "ask", side_effect=AssertionError("unexpected model")))
        self.enterContext(patch("http.client.HTTPConnection.request", side_effect=AssertionError("离线建议禁止 HTTP 回退")))
        for name in ("_host", "submit", "festival"):
            self.enterContext(patch.object(a, name, side_effect=AssertionError(name)))
        self.at("p1")

    def at(self, s, *ops, **metrics):
        buttons = [dict(id="私密按钮", op="festival."+op, label="现场文案"+op, confirm=True) for op in ops]
        panel = dict(phase="DesertFestival", status="私密对白", **metrics)
        self.players[s] = dict(name=a.crew.HOST if s=="p1" else a.crew.SEATS[s], map="私密地图", buttons=buttons,
                               panels=dict(festival=panel), focused=False, busy=False, activeRequest=None,
                               receipt=None, menu=None, minigame=None)
        return self.players[s]

    def plan(self, models=False, seat="p1"):
        return a.plan_festival(seat, use_models=models, read=self.read)["plans"]

    def test_one_snapshot_unique_team_job_and_local_alternative(self):
        self.at("p2","challenge","cast")
        self.at("p3","challenge","booth")
        self.at("p4","cast")["map"]="Elsewhere"
        result=a.plan_festival(read=self.read)
        self.read.assert_called_once_with()
        self.assertEqual((result["session"],result["map"],result["phase"]),("私密会话","私密地图","DesertFestival"))
        rows=result["plans"]
        self.assertEqual([p["seat"] for p in rows], ["p2","p3","p4"])
        self.assertEqual([p["op"] for p in rows], ["festival.challenge","festival.booth",None])
        self.assertEqual(rows[1]["label"],self.players["p3"]["buttons"][1]["label"])
        self.assertEqual(rows[2]["label"],"留守")
        self.assertNotIn("私密按钮",json.dumps(result,ensure_ascii=False))
        self.assertTrue(all(set(p)=={"op","seat","label","source","reason"} and p["reason"] for p in rows))
        self.ask.assert_not_called()

    def test_assistant_reference_and_parallel_personal_tasks(self):
        self.at("p2","cast")["map"]="Beach"
        self.at("p3","cast")["map"]="Beach"
        self.at("p4","cast")["map"]="Beach"
        for s in ("p2","p3","p4"):
            self.players[s]["festival"]=dict(id="festival_winter8",control="iceFishing",free=True)
            self.players[s]["panels"]["festival"]["phase"]="iceFishing"
        self.players["p4"]["festival"]["control"]="iceFestival"
        self.assertEqual([r["op"] for r in self.plan(seat="p2")],["festival.cast","festival.cast",None])
        self.players["p2"]["busy"]=True
        self.players["p3"]["minigame"]="Darts"
        self.assertFalse(any(r["op"] for r in self.plan(True,"p2")))

    def test_no_automatic_spending_exit_or_unverified_buttons(self):
        self.at("p2","leave","buy","buyTokens","fortune","私密伪造")
        self.at("p3","cast")["buttons"][0]["confirm"]=False
        self.at("p4","cast")["name"]="wrong"
        self.assertEqual([r["op"] for r in self.plan(True)], [None,None])
        self.frame["paused"]=True
        self.at("p2","quest")
        self.assertFalse(any(r["op"] for r in self.plan(True)))
        self.assertRaises(ValueError,self.plan,1)
        self.frame["save"]="wrong"
        self.assertRaises(RuntimeError,self.plan,True)
        self.ask.assert_not_called()

    def test_same_layer_cover_and_urgent_survival_never_wait_for_models(self):
        self.at("p1",level=5,health=100,maxHealth=100)
        self.at("p2","expedition","guard","heal","retreat",level=5,health=39,maxHealth=100,threat=True)
        for s in ("p3","p4"):
            row=self.at(s,"cover","guard","delve",level=5,health=100,maxHealth=100)
            row["buttons"][0]["coverSeat"]="p2"
            row["panels"]["festival"]["actions"]=[dict(op="festival.cover", label="现场文案cover",
                                                        args=dict(coverSeat="p2", key="私密操作"))]
        plans=self.plan(True)
        self.assertEqual([r["op"] for r in plans],["festival.retreat","festival.cover","festival.guard"])
        self.players["p2"]["panels"]["festival"]["health"]=90
        self.players["p3"]["busy"]=True
        self.players["p3"]["panels"]["festival"]["run"]=dict(op="cover",coverSeat="p2")
        self.assertEqual([r["op"] for r in self.plan(True)],["festival.guard",None,"festival.guard"])
        self.players["p4"]["panels"]["festival"]["level"]=4
        self.assertIsNone(self.plan(True)[-1]["op"])
        self.players["p2"]["panels"]["festival"].update(threat=False,health=48)
        self.assertEqual(self.plan(True)[0]["op"],"festival.heal")
        self.players["p2"]["buttons"]=[b for b in self.players["p2"]["buttons"] if b["op"]!="festival.heal"]
        self.assertEqual(self.plan(True)[0]["op"],"festival.retreat")
        self.ask.assert_not_called()

    def test_matching_cover_for_two_teammates_and_no_cycles(self):
        for s in ("p1","p2","p3","p4"):
            self.at(s,"delve","expedition",level=7,health=100,maxHealth=100)
        for s in ("p3","p4"):
            view=self.players[s]
            panel=view["panels"]["festival"]
            panel["actions"]=[]
            for target in ("p1","p2"):
                button=dict(op="festival.cover",label=f"掩护 {target}",coverSeat=target,confirm=True)
                view["buttons"].append(dict(button,id="私密按钮"))
                panel["actions"].append(dict(button,args={"coverSeat":target}))
        rows=self.plan()
        self.assertEqual([p["op"] for p in rows],["festival.delve","festival.cover",None])
        self.assertEqual(rows[1]["label"],"掩护 p2")
        self.players["p3"]["panels"]["festival"]["allies"]=[
            dict(seat="p1",health=36,maxHealth=100),dict(seat="p2",threat=True)]
        self.players["p2"]["buttons"].append(dict(op="festival.guard",label="迎战",confirm=True))
        rows=self.plan(True)
        self.assertEqual([p["label"] for p in rows],["迎战","掩护 p1","掩护 p2"])
        self.ask.assert_not_called()

    def test_one_lead_one_guard_and_no_assumed_entry(self):
        for s in ("p1","p2","p3","p4"):
            self.at(s,"enterguard","enterdelve","enterexpedition")["panels"]["festival"]["phase"]="SkullCave"
        plans=self.plan()
        self.assertEqual([p["op"] for p in plans],["festival.enterdelve","festival.enterguard",None])
        self.assertIn("先行",plans[0]["reason"])
        self.assertIn("警戒",plans[1]["reason"])
        self.ask.side_effect=None
        self.ask.return_value=({"choice":"festival.enterexpedition","text":""},"")
        self.assertEqual([p["op"] for p in self.plan(True)],["festival.enterexpedition","festival.enterguard",None])
        for s in ("p3","p4"):
            self.players[s]["buttons"]=[self.players[s]["buttons"][1]]
        self.assertEqual([p["op"] for p in self.plan()],["festival.enterdelve",None,None])

    def test_supporter_before_miner_and_unavailable_support(self):
        self.at("p1",level=3)
        helper=self.at("p2","cover","guard",level=3)
        self.at("p3","delve","guard",level=3)
        panel=helper["panels"]["festival"]
        panel["actions"]=[dict(op="festival.cover",label="另一种语言",args={"coverSeat":"p3"})]
        helper["buttons"][0]["coverSeat"]="p3"
        self.assertEqual([p["op"] for p in self.plan()],["festival.cover","festival.delve"])
        panel["actions"][0]["args"]["coverSeat"]="p4"
        helper["buttons"][0]["coverSeat"]="p4"
        self.assertEqual([p["op"] for p in self.plan()],["festival.guard","festival.delve"])
        self.players["p3"]["busy"]=True
        self.players["p3"]["panels"]["festival"]["run"]=dict(op="guard")
        self.assertEqual(self.plan(True)[0]["op"],"festival.guard")
        self.ask.assert_not_called()

    def test_model_may_choose_long_trip_but_not_its_cost_variant(self):
        for s in ("p1","p2"):
            self.at(s,"enterdelve","enterexpedition")["panels"]["festival"]["phase"]="SkullCave"
        self.players["p2"]["buttons"].append(dict(op="festival.enterexpedition",label="用楼梯",confirm=True))
        self.ask.side_effect=None
        self.ask.return_value=({"choice":"festival.enterexpedition","text":"用楼梯"},"")
        self.assertEqual(self.plan(True)[0]["label"],"现场文案enterexpedition")
        self.players["p2"]["panels"]["festival"]["health"]=50
        self.players["p2"]["panels"]["festival"]["maxHealth"]=100
        self.assertIsNone(self.plan(True)[0]["op"])
        self.ask.assert_called_once()

    def test_models_parallel_enum_only_no_foreign_text_and_conflict(self):
        self.at("p2","cast","challenge","私密伪造",score=2)
        self.at("p3","quest","challenge",score="私密伪造")
        gate=Barrier(2,timeout=3)
        def request(seat,prompt,schema):
            gate.wait()
            self.assertNotIn("私密",prompt+json.dumps(schema,ensure_ascii=False))
            self.assertNotIn("现场文案",prompt)
            self.assertIn("festival.challenge",schema["properties"]["choice"]["enum"])
            return {"choice":"festival.challenge","text":"私密模型回复"},"私密会话"
        self.ask.side_effect=request
        rows=self.plan(True)
        self.assertEqual(self.ask.call_count,2)
        self.assertEqual([p["op"] for p in rows],["festival.challenge","festival.quest"])
        self.assertEqual(rows[0]["source"],"model")
        self.assertNotIn("私密",json.dumps(rows,ensure_ascii=False))

    def test_backend_error_invalid_op_and_voluntary_wait(self):
        for s in ("p2","p3","p4"):
            self.at(s,"cast")
        def response(seat,*_):
            if seat=="p2":
                raise TimeoutExpired("私密命令",85)
            return {"choice":"festival.buy" if seat=="p3" else "stay","text":"私密内容"},""
        self.ask.side_effect=response
        result=a.plan_festival(use_models=True,read=self.read)
        self.assertEqual([(p["source"],p["op"]) for p in result["plans"]],
                         [("fallback","festival.cast"),("fallback","festival.cast"),("model",None)])
        self.assertNotIn("私密",json.dumps(result["plans"],ensure_ascii=False))
        self.assertIn("本地",result["status"])

    def test_read_only_cli(self):
        with patch.object(a,"plan_festival",return_value={"plans":[]}) as plan, patch("sys.stdout",new=StringIO()):
            with patch("sys.argv",["farm_actions.py","p2","--plan","--models"]):
                a.main()
            plan.assert_called_once_with("p2",use_models=True)
            plan.reset_mock()
            for flags in (["--models"],["--plan","--confirm"],["p2","id","--plan"],
                          ["--plan","--festival","start"],["--plan","--eggs","3"],["--plan","--mod"]):
                with patch("sys.argv",["farm_actions.py",*flags]),patch("sys.stderr",new=StringIO()),self.assertRaises(SystemExit):
                    a.main()
            plan.assert_not_called()
