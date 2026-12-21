"""中文目标页只读一帧。禁止登录旧服务、发动作或写操作日志。"""
from copy import deepcopy
import time
from unittest import TestCase
from unittest.mock import patch

import farm_crew as crew
import farm_goals as goals
from farm_gateway import Gateway


class Goals(TestCase):
    def setUp(self):
        self.enterContext(patch.multiple(crew, SAVE="test", HOST="Host", SEATS={"p4": "Helper"}))
        self.enterContext(patch.object(goals.actions, "SEATS", ("p1", "p4")))
        for obj, name in ((crew, "log"), (crew, "control_lock"), (goals.actions, "submit"), (Gateway, "submit")):
            self.enterContext(patch.object(obj, name, side_effect=AssertionError(name)))
        self.enterContext(patch("http.client.HTTPConnection.request", side_effect=AssertionError("旧服务停用")))
        now = int(time.time()*1000)
        date = dict(year=1, season="spring", dayOfMonth=1, time=830)
        self.board = dict(state="closed", reason="door", needs=[], partial=False, currency=False)
        self.host_world = dict(date, name="Host", money=90, community=self.board, tools=[], builds=[],
                               house=dict(level=1, days=-1, estimate=dict(price=65000, material="(O)709", quantity=100)))
        self.plan = dict(id="Coop", source="estimate", unlocked=True, cost=4000, days=3,
                         materials=[dict(id="(O)388", amount=300), dict(id="(O)390", amount=100)])
        self.upgrade = dict(level=1, price=2100, unlocked=True, source="estimate", material="(O)334", quantity=5)
        self.world = dict(date, name="Helper", money=1600, community=None, builds=[self.plan],
                          tools=[dict(type="Axe", level=0, upgrades=[self.upgrade], displayName="斧"),
                                 dict(type="Hoe", level=2, upgrades=[], displayName="鋼のクワ")],
                          toolUpgrade=dict(type="Axe", level=1, days=2, ready=False),
                          house=dict(level=0, days=-1, estimate=dict(price=10000, material="(O)388", quantity=450)),
                          construction=[dict(type="Coop", x=4, y=12, state="idle", days=0)], quests=["private"])
        items = [dict(id="(O)388", count=40, quality=0, safe=True), dict(id="(O)334", count=2, quality=0, safe=True),
                 dict(id="(O)334", count=8, quality=0, safe=False), dict(id="(O)334", count=9, quality=1, safe=True)]
        self.local = dict(name="Helper", map="Farm", farmer="-9223372036854775001", screen=3, updated=now, day=0,
                          worldUpdated=now, world=self.world, manual=0, sample=7, nextSeq=1, menu=None, items=items)
        self.build = dict(buildings=[dict(id="b", type="Coop", x=4, y=12, state="idle")], quotes=[], open=False)
        self.view = dict(name="Helper", map="Farm", panels=dict(build=self.build), menu=None)
        self.native = dict(v=1, seq=9, host=self.host_world, hostUpdated=now, seats=dict(p4=self.local),
                           night=dict(changingDay=False, day=0))
        self.frame = dict(save="test", time=830, control=dict(day=0, session="ac"*16, native=self.native,
                          players=dict(p1=dict(name="Host"), p4=self.view)), routine=dict(id="r", manual={}),
                          bags=[dict(name="Host", items=[]), dict(name="Helper", items=[
                              dict(id="(O)388", count=999, quality=0, safe=True)])])
        self.read = self.enterContext(patch.object(goals.actions, "_host", return_value=self.frame))

    def test_one_read_no_mutation_and_only_own_plain_materials(self):
        before = deepcopy(self.frame)
        text = goals.report("p4")
        self.read.assert_called_once_with()
        self.assertEqual(self.frame, before)
        for word in ("P4", "未开放", "巫师", "铜斧", "钢锄", "铜锭×3", "2 天", "10,000 金",
                     "木材×410", "鸡舍", "4,000 金", "2,100 金", "只读", "估算"):
            self.assertIn(word, text)
        for word in ("private", "Helper", "65,000", "StardewMCP"):
            self.assertNotIn(word, text)

    def test_board_states_and_partial_needs_in_local_language(self):
        for state, reason, label in (("closed","unread","祝尼魔"), ("joja",None,"Joja"),
                                    ("complete",None,"已完成"), ("unknown",None,"未知")):
            self.board.update(state=state, reason=reason)
            self.assertIn(label, goals.report("p4"))
        self.local["items"].append(dict(id="(O)24", quality=0, safe=True, count=1, displayName="防风草"))
        self.board.update(state="ready", partial=True, currency=True,
                          needs=[dict(bundle=2, id="(O)24", count=1, quality=0, choose=1),
                                 dict(bundle=3, id="(O)188", count=5, quality=2, choose=2)])
        self.world.update(toolUpgrade=dict(type="Axe", level=4, days=0, ready=True))
        text = goals.report("p4")
        for word in ("防风草", "已带齐", "金星", "选 2 项", "金库", "未知", "铱斧", "领取"):
            self.assertIn(word, text)
        self.assertNotIn("全部完成", text)

    def test_incomplete_board_cannot_prove_zero_or_open_progress(self):
        self.board.update(state="ready")
        self.assertIn("物品缺口为 0", goals.report("p4"))
        self.board.pop("partial")
        text = goals.report("p4")
        self.assertNotIn("物品缺口为 0", text)
        self.assertIn("未知", text)
        self.board.update(state="closed", reason=None)
        self.assertNotIn("巫师", goals.report("p4"))

    def test_zero_is_known_missing_data_is_not_free_or_locked(self):
        self.world.update(money=0, tools=None, house=None, construction=None)
        self.plan.update(cost=0, days=0, materials=[])
        text = goals.report("p4")
        self.assertIn("0 金", text)
        self.assertIn("0 天", text)
        self.plan.update(cost=None, days=None)
        self.world.update(toolUpgrade=None)
        text = goals.report("p4")
        self.assertIn("未知", text)
        self.assertNotIn("0 金", text)
        self.assertNotIn("0 天", text)
        self.assertNotIn("未解锁", text)
        self.plan.update(cost=1900, unlocked=False)
        self.upgrade.update(unlocked=False)
        self.world["tools"] = [dict(type="Axe", level=0, upgrades=[self.upgrade])]
        text = goals.report("p4")
        self.assertIn("未解锁", text)
        self.assertNotIn("1,900", text)
        self.assertNotIn("2,100", text)

    def test_current_seat_menu_and_estimate_can_change_independently(self):
        self.local["menu"] = self.view["menu"] = "CarpenterMenu"
        self.build.update(open=True)
        self.plan.update(source="menu", cost=4521)
        self.world["builds"].append(dict(id="Well", cost=1123, days=1, source="estimate", unlocked=True, materials=[]))
        text = goals.report("p4")
        rows = text.splitlines()
        self.assertTrue(any("菜单" in s and "4,521 金" in s for s in rows))
        self.assertTrue(any("估算" in s and "1,123 金" in s and "水井" in s for s in rows))
        with patch.dict(self.view, map="Town"):
            self.assertNotIn("4,521", goals.report("p4"))
        self.local["menu"] = None
        self.assertNotIn("4,521", goals.report("p4"))

    def test_unknown_or_wrong_merchant_data_never_implies_live_price(self):
        for bad in ("任意展示文字", None):
            self.plan.update(source=bad)
            self.assertNotIn("4,000", goals.report("p4"))
        self.plan.update(source="estimate", materials=None)
        self.assertNotIn("4,000", goals.report("p4"))

    def test_upgrade_menu_replaces_default_blueprint_without_host_skin(self):
        preview = dict(type="Big Coop", skin=None, cost=10000, days=2,
                       materials=[dict(id="388", amount=400), dict(id="(O)390", amount=150)])
        self.frame["preview"] = dict(buildings=[
            dict(id="b", type="Coop", x=4, y=12, underConstruction=False, upgrades=[preview])])
        text = goals.report("p4")
        for phrase in ("大鸡舍", "还差 8,400 金、木材×360、石头×150", "2 天", "图纸"):
            self.assertIn(phrase, text)
        self.assertIn("大鸡舍", goals.report("p1"))
        self.view["menu"] = self.local["menu"] = "CarpenterMenu"
        self.build.update(open=True, quotes=[dict(id="b", to="Big Coop", cost=11000, days=3,
                                               materials={"(O)388":450}, denied="budget")])
        text = goals.report("p4")
        for word in ("11,000 金", "单笔上限", "(4,12)"):
            self.assertIn(word, text)
        self.assertNotIn("木材×360", text)
        self.assertEqual(text.count("大鸡舍"), 1)
        preview["skin"] = "Host custom"
        self.local["menu"] = None
        self.assertNotIn("大鸡舍", goals.report("p4"))

    def test_construction_and_own_home_in_progress(self):
        self.world["construction"] = [dict(type="Coop", x=4, y=12, state="building", days=3),
                                      dict(type="Barn", x=1, y=5, state="upgrading", days=1, to="Big Barn")]
        self.world["house"].update(days=2, estimate=None)
        self.build["busy"] = True
        text = goals.report("p4")
        for word in ("(4,12) · 施工还需 3 天", "(1,5) · 升级还需 1 天", "大畜棚", "0 → 1", "2 天", "不能开工"):
            self.assertIn(word, text)
        self.assertEqual(text.count("(4,12)"), 1)
        self.assertNotIn("10,000 金", text)

    def test_expired_wrong_seat_or_day_never_borrows_data(self):
        for row, key, bad in ((self.local, "updated", 0), (self.local, "worldUpdated", 0),
                              (self.local, "day", 1), (self.world, "name", "Host"),
                              (self.world, "dayOfMonth", 2), (self.local, "sleep", "day_sync"),
                              (self.local, "farmer", 123), (self.native, "hostUpdated", 0),
                              (self.native["night"], "changingDay", True)):
            with self.subTest(key=key), patch.dict(row, {key: bad}):
                text = goals.report("p4")
                self.assertIn("未知", text)
                self.assertNotIn("铜斧", text)
                self.assertNotIn("65,000", text)
                self.assertNotIn("4,000", text)

    def test_check_session_and_farm_before_showing_personal_goals(self):
        with self.assertRaises(ValueError):
            goals.report("p3")
        for row, key in ((self.frame,"save"), (self.view,"name"), (self.frame["control"]["players"]["p1"],"name")):
            with patch.dict(row, {key: "other"}), self.assertRaises(RuntimeError):
                goals.report("p4")
        self.frame["control"]["session"] = "invalid"
        self.assertNotIn("铜斧", goals.report("p4"))

    def test_host_and_paused_helper_never_share_bags_or_prices(self):
        self.frame.update(paused=True)
        self.view.update(busy=True)
        text = goals.report("p1")
        self.assertIn("65,000 金", text)
        self.assertNotIn("铜斧", text)
        text = goals.report("p4")
        self.assertIn("铜斧", text)
        self.assertNotIn("65,000 金", text)
        self.local.pop("items")
        self.assertNotIn("木材×410", goals.report("p4"))
