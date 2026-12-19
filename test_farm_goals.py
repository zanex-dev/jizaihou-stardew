"""长线目标只读取本地模拟帧和已知文字，不连接游戏。"""

from copy import deepcopy
from unittest import TestCase
from unittest.mock import patch

import farm_goals as goals


class Goals(TestCase):
    def setUp(self):
        self.enterContext(patch.multiple(goals.crew, SAVE="test", HOST="Host", SEATS={"p4": "Helper"}))
        self.enterContext(patch.object(goals.actions, "SEATS", ("p1", "p4")))
        self.enterContext(patch.object(goals.crew, "log", side_effect=AssertionError("no log")))
        self.enterContext(patch.object(goals.crew, "call", side_effect=AssertionError("no logged commands")))
        self.enterContext(patch.object(goals.crew, "control_lock", side_effect=AssertionError("no lock files")))
        self.enterContext(patch.object(goals.actions, "submit", side_effect=AssertionError("no clicks")))
        self.view = dict(name="Helper", panels=dict(
            house=dict(owner="Helper", level=0, money=1600),
            build=dict(buildings=[dict(id="b", type="Coop", x=4, y=12, state="idle")], quotes=[])))
        self.frame = dict(save="test", control=dict(day=3, session="now",
                          players=dict(p1=dict(name="Host", panels={"house":dict(level=1, owner="Host", money=90)}),
                                       p4=self.view)),
                          bags=[dict(name="Helper",items=[
                              dict(id="(O)388",count=40,quality=0,safe=True),
                              dict(id="(O)334",count=2,quality=0,safe=True),
                              dict(id="(O)334",count=8,quality=0,safe=False)])])
        self.host = self.enterContext(patch.object(goals.actions, "_host", side_effect=lambda: deepcopy(self.frame)))
        self.game = dict(saveFolder="test", day=4, ready=True, players=[
            dict(id=s,active=True,state=dict(name=n,day=4)) for s,n in (("p1","Host"),("p4","Helper"))])
        self.messages = {
            "bundles": "The Community Center is not open yet: its door has not been unlocked (the Community Center scene), "
                       "and the Wizard teaches you to read the Junimo notes.",
            "inventory": "Money 1600g · inventory (5/12 slots used):\n  slot 0: Axe x1 [tool]\n"
                         "  slot 1: Steel Hoe x1 [tool]\n  slot 2: Watering Can x1 [tool]\n"
                         "  slot 3: Pickaxe x1 [tool]\n  slot 4: Scythe x1 [tool]",
            "status": "Farm day 4 — spring 4, year 1\nActive quests: private\n",
            "build": "Robin builds these (you have 1,600g). x,y is the top-left tile of the footprint on the Farm; "
                     "keep the tiles below it walkable so the door can be reached:\n"
                     "  Coop: 4,000g + 300 Wood + 100 Stone · 3 day(s) · 6x3 tiles · "
                     "you lack 2,400g more gold, 300 more Wood, 100 more Stone\n"
                     "  Well: 1,000g + 75 Stone · 2 day(s) · 3x3 tiles · you can afford it\n",
        }
        self.brief = dict(seat="p4", day=4, ready=True, sections=[
            dict(name="mail", text="private"), dict(name="farm", text="Tool upgrade: Copper Axe is being upgraded at Clint's, 2 day(s) left.")])
        self.sent = []
        self.errors = set()
        self.requests = self.enterContext(patch.object(goals.crew, "request", side_effect=self.reply))

    def reply(self, path, data=None, timeout=4):
        if path == "/api/state":
            return deepcopy(self.game)
        if path == "/api/briefing?seat=p4":
            return deepcopy(self.brief)
        self.assertEqual(path,"/mcp/p4")
        if data["method"] == "tools/list":
            return dict(result=dict(tools=[
                dict(name=k,inputSchema=dict(type="object", required=["building","reason"] if k=="build" else [],
                     properties=dict(building={"type":"string"},reason={"type":"string"})))
                for k in (*self.messages, "donate_bundle","upgrade_house","buy","interact")]))
        self.assertEqual(data["method"],"tools/call")
        op, args = data["params"]["name"], data["params"]["arguments"]
        self.assertIn(op, self.messages)
        if op == "build":
            self.assertEqual(set(args), {"building","reason"})
            self.assertEqual(args["building"], "list")
        else:
            self.assertEqual(args,{})
        self.sent.append(op)
        return dict(result=dict(isError=op in self.errors, content=[dict(type="text",text=self.messages[op])]))

    def test_read_only_locked_center_tools_and_clipped_materials(self):
        text = goals.report("p4")
        self.assertEqual(sorted(self.sent), sorted(self.messages))
        for word in ("P4", "未开放", "巫师", "铜斧", "钢锄", "铜锭", "2 天", "10,000 金",
                     "木材", "410", "鸡舍", "4,000 金", "水井", "只读"):
            self.assertIn(word,text)
        self.assertNotIn("private",text)
        self.assertNotIn("Helper",text)

    def test_mcp_locked_bundle_error_and_windows_newlines(self):
        self.errors.add("bundles")
        self.messages["build"] = self.messages["build"].replace("\n", "\r\r\n")
        self.messages["bundles"] += "\r\n[11:30 · Cabin] | private"
        text = goals.report("p4")
        self.assertIn("未开放", text)
        self.assertIn("水井", text)
        self.assertNotIn("private", text)
        self.assertNotIn("\r", text)
        self.errors.add("build")
        self.messages["bundles"] = "Community Center: 5/20 bundles complete."
        text = goals.report("p4")
        self.assertNotIn("5/20", text)
        self.assertNotIn("水井", text)

    def test_partial_bundles_and_ready_tool(self):
        self.messages["bundles"] = (
            "Community Center: 3/30 bundles complete. Donate with donate_bundle(item) while standing inside the Community Center.\n"
            "== Pantry: 1/6 bundles complete\n  [2] Spring Crops 1/4 → Reward | needs: Parsnip (you have it), "
            "5 x Green Bean (gold or better) (you hold 1 of 5) | done: Potato (by private)\n"
            "  [3] Quality Crops 1/3 → Reward | needs 2 more of: 5 x Pumpkin (gold or better), 5 x Corn (gold or better)\n")
        self.brief["sections"][1]["text"] = "Tool upgrade finished overnight: Iridium Axe is ready. Pick it up from Clint at the Blacksmith (travel_to Blacksmith, talk to him)."
        text = goals.report("p4")
        for word in ("3/30", "1/6", "Parsnip", "已带齐", "金星", "铱斧", "领取"):
            self.assertIn(word,text)
        for word in ("private","donate_bundle","travel_to"):
            self.assertNotIn(word,text)

    def test_build_and_house_progress_from_actual_seat(self):
        self.view["panels"]["build"].update(
            buildings=[dict(id="b",type="Coop",x=4,y=12,state="started",to="Big Coop",days=2)],
            quotes=[dict(id="b", to="Big Coop",cost=10000,days=2,materials={"(O)388":400},denied="budget")])
        self.messages["status"] += "House upgrade: 2 days left (level 0 to 1).\n"
        text=goals.report("p4")
        for word in ("(4,12)", "大鸡舍", "2 天", "0 → 1", "单笔上限", "400"):
            self.assertIn(word,text)

    def test_blueprint_uses_base_price_only_without_local_quote(self):
        preview = dict(type="Big Coop", skin=None, cost=10000, days=2,
                       materials=[dict(id="388", amount=400), dict(id="(O)390", amount=150)])
        self.frame["preview"] = dict(buildings=[
            dict(id="b", type="Coop", x=4, y=12, underConstruction=False, upgrades=[preview])])
        text = goals.report("p4")
        for phrase in ("大鸡舍", "还差 8,400 金、木材×360、石头×150", "2 天", "图纸"):
            self.assertIn(phrase, text)
        self.assertIn("大鸡舍", goals.report("p1"))
        self.view["panels"]["build"]["quotes"] = [
            dict(id="b", to="Big Coop", cost=11000, days=3, materials={"(O)388": 450})]
        text = goals.report("p4")
        self.assertIn("11,000 金", text)
        self.assertNotIn("木材×360", text)
        self.assertEqual(text.count("大鸡舍"), 1)
        preview["skin"] = "Host custom"
        self.view["panels"]["build"]["quotes"] = []
        self.assertNotIn("大鸡舍", goals.report("p4"))

    def test_construction_duration_kept_even_if_bridge_already_lists_site(self):
        self.view["panels"]["build"]["buildings"][0]["state"] = "constructing"
        self.messages["status"] += ("Under construction: Coop at (4,12), 3 days left "
                                    "(Robin builds overnight; it can't be used yet).\n"
                                    "Being upgraded: Barn at (1,5), 1 day left.")
        text = goals.report("p4")
        self.assertIn("(4,12) · 施工还需 3 天", text)
        self.assertEqual(text.count("(4,12)"), 1)
        self.assertIn("(1,5) · 升级还需 1 天", text)

    def test_incomplete_tool_schemas_only_issue_supported_queries(self):
        with patch.object(goals.crew, "list_tools", return_value={
                "bundles": {"type":"object"},
                "build": {"type":"object", "required":["building", "reason", "x", "y"]}}):
            text = goals.report("p4")
        self.assertEqual(self.sent, ["bundles"])
        self.assertIn("未开放", text)
        self.assertIn("未读到本席新建报价", text)

    def test_discard_unrelated_property_and_transition_frames(self):
        self.view["panels"]["house"]["owner"] = "Host"
        self.game["players"][1]["state"]["night"] = True
        text = goals.report("p4")
        self.assertNotIn("住宅 0", text)
        self.assertFalse(self.sent)

    def test_no_unverified_branch_or_cross_save_data(self):
        self.game["saveFolder"]="different"
        text = goals.report("p4")
        self.assertFalse(self.sent)
        self.assertNotIn("巫师",text)
        self.assertNotIn("铜斧",text)
        with self.assertRaises(ValueError):
            goals.report("p3")
        self.game["saveFolder"]="test"
        self.host.side_effect=[deepcopy(self.frame),dict(self.frame,control=dict(self.frame["control"],session="new"))]
        with self.assertRaises(RuntimeError):
            goals.report("p4")

    def test_p1_and_offline_fallback_never_pick_another_helper(self):
        self.assertIn("65,000 金",goals.report("p1"))
        self.requests.assert_not_called()
        self.requests.side_effect=ConnectionError("private")
        text=goals.report("p4")
        self.assertIn("10,000 金",text)
        self.assertNotIn("private",text)
        self.assertFalse(self.sent)

    def test_unknown_formats_are_not_guessed_and_legacy_joja_path(self):
        self.brief["seat"]="p2"
        self.messages.update(status="private",inventory="slot 0: Axe x1 [food]",build="private",
                             bundles="This farm took a Joja membership, so the Community Center bundles are closed for good.")
        text=goals.report("p4")
        self.assertIn("Joja",text)
        self.assertNotIn("铜斧",text)
        self.assertNotIn("private",text)
