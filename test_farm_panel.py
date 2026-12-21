"""Hidden Tk tests with a local stand-in. Never imports or starts the live bridge."""
import copy
import threading
import time
import tkinter as tk
import unittest
from unittest.mock import patch

from farm_panel import FarmPanel, order_lines, summary


def snapshot(seat="p1"):
    return {
        "name": {"p1": "场主", "p2": "Codex", "p3": "Gemini", "p4": "阿四"}[seat],
        "seat": seat, "session": "initial", "busy": False, "activeRequest": None,
        "save": "Sample", "map": "Beach", "time": 955, "menu": "ForgeMenu",
        "buttons": [{"id": seat + "-x", "op": "craft.start", "label": "锻造 · 火山晶石 ×10", "confirm": True}],
        "paused": False, "receipt": None, "orders": [],
        "panels": {"craft": {"slots": [{"name": "剑", "count": 1}, None], "shards": 10},
                   "delivery": {"phase": "waiting", "status": "等待收件人"}, "house": {"level": 2, "money": 9000}},
        "baitChest": {"map": "Farm", "x": 2, "y": 3, "stock": 9, "keep": 2, "available": 7}}


class FakeBridge:
    def __init__(self):
        self.data = {s: snapshot(s) for s in ("p1", "p2", "p3", "p4")}
        self.wait = threading.Event()
        self.wait.set()
        self.sending = threading.Event()
        self.sending.set()
        self.stopped = False
        self.calls = []
        self.workers = set()
        self.advice_calls = []
        self.advice_ready = threading.Event()
        self.advice_ready.set()
        self.advice_done = threading.Event()

    def list_actions(self, seat):
        self.workers.add(threading.get_ident())
        if seat == "p1":
            self.wait.wait(3)
        if self.stopped:
            raise RuntimeError("本地连接已断开")
        return copy.deepcopy(self.data[seat])

    def plan_festival(self, seat="p1", *, use_models=False, read=None):
        self.workers.add(threading.get_ident())
        view = copy.deepcopy(self.data[seat])
        self.advice_calls.append((seat, use_models))
        if use_models:
            self.advice_ready.wait(3)
            self.advice_done.set()
        return dict(session=view["session"], map=view["map"], festival=None, phase="TroutDerby", status="三席建议",
                    plans=[dict(seat="p2", op="festival.cast", label="抛竿", reason="靠近水面",
                                source="model" if use_models else "local"),
                           dict(seat="p3", op=None, label="留守", reason="本席忙碌", source="local"),
                           dict(seat="p4", op="festival.cast", label="抛竿", reason="面朝水面",
                                source="fallback" if use_models else "local")])

    def submit(self, seat, ident, confirmed=False):
        self.workers.add(threading.get_ident())
        choice = next(row for row in self.data[seat]["buttons"] if row["id"] == ident)
        self.calls.append((seat, ident, confirmed))
        self.sending.wait(3)
        if self.stopped:
            raise RuntimeError("工单已过期")
        if choice["op"] == "play.stop":
            return dict(request="stop-request", result="Input stopped", op="play.stop", phase="cancelled",
                        reason="stopped", target=choice["target"], quantity=0)
        return dict(request="abc", result="已受理一次", op=choice["op"], phase="submitted",
                    reason="dispatched", target=None, quantity=0)


class FakeDaily:
    def __init__(self):
        self.previewed, self.started, self.workers = [], [], set()
        self.supplies = []
        self.models = []
        self.ready = threading.Event()
        self.ready.set()
        self.result = dict(id="save-a", session="today", day=0, text="首轮预计采收 2 格")

    def preview(self, seats, *, limit, relay, pets, refill, sow, gold, autonomy=None, life=None, till=False,
                pots=False, free=0, explore=False, together=False, fish_along=False, reserve_walk=False, recall=False):
        self.recall_preview = recall
        self.reserve_preview = reserve_walk
        self.companion_preview = together, fish_along
        self.explore_preview = explore
        self.team_preview = (pots, free)
        self.workers.add(threading.get_ident())
        self.supplies.append(("preview", refill, sow, gold))
        self.previewed.append((tuple(seats), limit, relay, pets))
        self.ready.wait(2)
        return self.result

    def run(self, seats, *, days, limit, relay, pets, expected, stop, report, refill, sow, gold, models=False,
            autonomy=None, life=None, till=False, report_event=None, pots=False, free=0, explore=False, recall=False,
            together=False, fish_along=False, reserve_walk=False):
        self.reserve_confirm = reserve_walk
        self.companion_confirm = together, fish_along
        self.explore_confirm = explore
        self.recall_confirm = recall
        self.team_confirm = (pots, free)
        self.report_event = report_event
        self.report = report
        self.supplies.append(("run", refill, sow, gold))
        self.models.append(models)
        self.workers.add(threading.get_ident())
        self.started.append((tuple(seats), days, limit, relay, pets, expected, stop))
        report("正在照料第 2 格")
        return "本轮已停止" if stop.wait(2) else "本轮结束"


class FakeTrip:
    def __init__(self):
        self.previewed, self.started, self.workers = [], [], set()
        self.ready = threading.Event()
        self.ready.set()

    def preview(self, seat, *, fare, mode):
        self.workers.add(threading.get_ident())
        self.previewed.append((seat, fare, mode))
        self.ready.wait(2)
        self.result = dict(id="board", session="today", day=1, manual=0, origin="Farm", price=0,
                           desert="Desert", options=dict(seat=seat, fare=fare, mode=mode), text="车票已核对")
        return self.result

    def run(self, seat, *, fare, mode, expected, stop, report):
        self.workers.add(threading.get_ident())
        self.started.append((seat, fare, mode, expected, stop))
        report("前往巴士站")
        return "已取消行程" if stop.wait(2) else "行程已结束"


class PanelCases(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.dict("farm_panel.SEATS", {"p1": "房主", "p2": "Codex", "p3": "Gemini", "p4": "阿四"}))
        self.root = tk.Tk()
        self.root.withdraw()
        self.api = FakeBridge()
        self.panel = FarmPanel(self.root, self.api)
        self.spin(lambda: self.panel.view is not None)
        self.assertEqual(self.root.state(), "withdrawn")

    def tearDown(self):
        self.api.wait.set()
        self.api.sending.set()
        self.api.advice_ready.set()
        self.panel.close()

    def spin(self, condition):
        end = time.monotonic() + 3
        while time.monotonic() < end:
            self.root.update()
            if condition():
                return
            time.sleep(.01)
        self.fail("no UI update in time")

    def test_passage_confirm_is_separate_from_shipping(self):
        p = self.panel
        actions = [
            dict(op="passage.inspect", id="preview", label="查看出货路线", confirm=False),
            dict(op="passage.clear", id="clear", label="清理杂草(30,13)、小石(29,13)", confirm=True),
            dict(op="ship.send", id="auto", label="出货 1", confirm=True),
        ]
        field = self.api.data["p4"]
        field.update(map="Farm", buttons=actions)
        field["panels"]["passage"] = {"status":"开路需确认，开路后仍需另行出货"}
        p.switch("p4", group="passage")
        self.spin(lambda: p.view and p.view["buttons"] == actions)
        p.choose(actions[2])
        self.assertIsNone(p.choice)
        p.choose(actions[1])
        self.assertIn("(30,13)", p.message.get())
        self.assertEqual(self.api.calls, [])
        p.confirm()
        p.confirm()
        self.spin(lambda: bool(self.api.calls))
        self.assertEqual(self.api.calls, [("p4","clear",True)])

    def test_receipt_and_single_submission(self):
        self.api.sending.clear()
        p = self.panel
        p.choose(p.view["buttons"][0])
        self.assertEqual(self.api.calls, [])
        self.assertIn("火山晶石 ×10", p.message.get())
        p.confirm()
        p.confirm()
        self.spin(lambda: bool(self.api.calls))
        self.assertEqual(self.api.calls, [("p1", "p1-x", True)])
        self.assertNotIn(threading.get_ident(), self.api.workers)
        self.api.sending.set()
        self.spin(lambda: "已受理一次" in p.message.get())
        self.assertIn("已受理", p.caption.cget("text"))
        self.assertNotIn("完成", p.caption.cget("text"))

    def test_button_phase_and_request_stay_together(self):
        p = self.panel
        frame = snapshot()
        r = dict(request="first", op="festival.eggs", phase="started", reason="hunting", result="On it")
        frame.update(buttons=[], receipt=r, activeRequest="first", busy=True)
        p._incoming(copy.deepcopy(frame))
        self.assertIn("进行中", p.caption.cget("text"))
        frame.update(activeRequest=None, busy=False)
        r.update(phase="completed", reason="egg_limit", quantity=2, result="Collected")
        p._incoming(copy.deepcopy(frame))
        self.assertIn("已完成", p.caption.cget("text"))
        self.assertIn("Collected", p.message.get())
        r.update(phase="started", result="Old response")
        p._incoming(copy.deepcopy(frame))
        self.assertIn("Collected", p.message.get())
        r.update(request="second", phase="started", result="New hunt")
        frame.update(activeRequest="second", busy=True)
        p._incoming(copy.deepcopy(frame))
        frame.update(activeRequest=None, busy=False)
        r.update(op="trip.bus", phase="completed", result="Wrong action")
        p._incoming(copy.deepcopy(frame))
        self.assertNotIn("已完成", p.caption.cget("text"))
        self.assertNotIn("Wrong action", p.message.get())
        r.update(op="festival.eggs", phase="unknown", reason="unverified_egg", result="已完成")
        p._incoming(copy.deepcopy(frame))
        self.assertIn("未确认", p.caption.cget("text"))
        self.assertNotIn("已完成", p.message.get())
        r.update(request="first", phase="completed", result="Old response")
        p._incoming(copy.deepcopy(frame))
        self.assertNotIn("Old response", p.message.get())
        self.assertFalse(self.api.calls)

    def test_delayed_button_belongs_to_one_seat_and_session(self):
        p = self.panel
        self.api.sending.clear()
        p.choose(p.view["buttons"][0])
        p.confirm()
        self.spin(lambda: bool(self.api.calls))
        p.switch("p2")
        self.spin(lambda: bool(p.view))
        self.api.sending.set()
        self.spin(lambda: not p.sending)
        self.assertNotIn("已受理一次", p.message.get())
        p.switch("p1")
        self.spin(lambda: "已受理一次" in p.message.get())
        self.api.data["p2"]["session"] = self.api.data["p1"]["session"] = "new"
        p.switch("p2")
        self.spin(lambda: bool(p.view))
        p.switch("p1")
        self.spin(lambda: bool(p.view))
        self.assertNotIn("已受理一次", p.message.get())
        self.assertEqual(len(self.api.calls), 1)

    def test_stale_snapshot_alone_never_confirms(self):
        p = self.panel
        p.choose(p.view["buttons"][0])
        p.updated -= 5
        p.confirm()
        self.assertIsNone(p.choice)
        self.assertFalse(self.api.calls or p.sending)

    def test_stale_stop_and_late_receipt_cannot_cross_sessions(self):
        p = self.panel
        self.api.sending.clear()
        p.choose(p.view["buttons"][0])
        p.confirm()
        self.spin(lambda: bool(self.api.calls))
        self.api.data["p2"]["session"] = self.api.data["p1"]["session"] = "other"
        p.switch("p2")
        self.spin(lambda: p.view and p.view["session"] == "other")
        self.api.sending.set()
        self.spin(lambda: not p.sending)
        self.assertNotIn("p1", p.last_receipt)
        stale = dict(id="stop", op="play.stop", label="Stop", confirm=False, target="old")
        self.api.data["p1"].update(activeRequest="another", buttons=[stale])
        p.switch("p1")
        self.spin(lambda: bool(p.view))
        p.choose(stale)
        self.assertNotIn("已受理一次", p.message.get())
        self.assertFalse(p.sending)
        self.assertEqual(len(self.api.calls), 1)

    def test_delivery_display_uses_phase_in_any_language(self):
        p = self.panel
        frame = snapshot()
        frame.update(buttons=[], panels={})
        for phase, label in (("waiting", "等待答复"), ("accepted", "已收下"),
                             ("declined", "拒收"), ("unknown", "未确认")):
            with self.subTest(phase=phase):
                frame["panels"]["delivery"] = dict(phase=phase, status="Delivery note")
                p._incoming(copy.deepcopy(frame))
                self.assertIn(label, self.status_text())
                self.assertFalse(p.rows)
        for phase in ("idle", "unavailable", None):
            frame["panels"]["delivery"] = dict(phase=phase, status="递物已完成")
            p._incoming(copy.deepcopy(frame))
            self.assertNotIn("递物已完成", self.status_text())
        self.assertFalse(self.api.calls)

    def test_old_seat_ignored_when_slow(self):
        p = self.panel
        self.api.wait.clear()
        p.refresh()
        p.switch("p3")
        self.spin(lambda: p.view and p.view["name"] == "Gemini")
        self.api.wait.set()
        self.spin(lambda: not p.reading)
        self.assertEqual(p.view["name"], "Gemini")
        p.choose(p.view["buttons"][0])
        p.switch("p2")
        p.confirm()
        self.assertFalse(self.api.calls)
        self.spin(lambda: p.view and p.view["name"] == "Codex")

    def test_expired_option_and_pause(self):
        p = self.panel
        old = p.view["buttons"][0]
        p.choose(old)
        self.api.data["p1"]["buttons"][0]["label"] = "新价格"
        p.refresh()
        self.spin(lambda: p.view and p.view["buttons"][0]["label"] == "新价格")
        p.confirm()
        p.choose(old)
        p.confirm()
        p.choose(p.view["buttons"][0])
        self.api.data["p1"]["paused"] = True
        p.refresh()
        self.spin(lambda: p.view and p.view["paused"])
        p.confirm()
        self.assertFalse(self.api.calls)

    def test_disconnect_and_recovery(self):
        p = self.panel
        self.api.data["p1"]["receipt"] = dict(request="recover", result="角色已到场", op="ship.walk",
                                               phase="completed", reason="arrived", quantity=0, target=None)
        p.refresh()
        self.spin(lambda: "角色已到场" in p.message.get())
        p.choose(p.view["buttons"][0])
        self.api.stopped = True
        p.refresh()
        self.spin(lambda: "断开" in p.message.get())
        p.confirm()
        self.assertFalse(self.api.calls)
        self.api.stopped = False
        p.refresh()
        self.spin(lambda: "角色已到场" in p.message.get())

    def test_cancel_and_submit_error(self):
        p = self.panel
        p.choose(p.view["buttons"][0])
        p.cancel()
        p.confirm()
        self.assertFalse(self.api.calls)
        p.choose(p.view["buttons"][0])
        self.api.stopped = True
        p.confirm()
        self.spin(lambda: "过期" in p.message.get())
        self.assertEqual(len(self.api.calls), 1)

    def test_scroll_and_context(self):
        p = self.panel
        data = self.api.data["p1"]
        data["buttons"] = [dict(data["buttons"][0], id=str(i), label="物品 " + str(i)) for i in range(40)]
        p.refresh()
        self.spin(lambda: p.view and len(p.view["buttons"]) == 40)
        p.actions.canvas.yview_moveto(.42)
        self.root.update_idletasks()
        before = p.actions.canvas.canvasy(0)
        self.assertGreater(before, 100)
        data["time"] = 1010
        p.refresh()
        self.spin(lambda: p.view and p.view["time"] == 1010)
        self.assertAlmostEqual(p.actions.canvas.canvasy(0), before, delta=2)
        self.assertIn("剑", summary("craft", data["panels"]["craft"]))
        self.assertIn("等待收件人", summary("delivery", data["panels"]["delivery"]))
        a, b = order_lines({"ticket": {"to": "p2", "at": {"map": "Beach"}, "pot": {"x": 12, "y": 4}},
                            "daily": True, "receipt": {"text": "已补饵", "seat": "p2"}})
        self.assertIn("Codex", a)
        self.assertIn("12", a)
        self.assertIn("已补饵", b)

    def test_changes_during_confirmation(self):
        p = self.panel
        self.api.data["p1"]["session"] = "new-day"
        p.choose(p.view["buttons"][0])
        p.refresh()
        self.spin(lambda: p.view and p.view.get("session") == "new-day")
        p.confirm()
        self.assertFalse(self.api.calls)

    def test_finished_workshop_and_colors_without_buttons(self):
        data = self.api.data["p1"]
        red, blue = "{R:215 G:84 B:70 A:255}", "{R:45 G:102 B:217 A:255}"
        data.update(menu=None, buttons=[])
        data["panels"]["craft"] = {
            "lastResult": {"name": "组合戒指", "count": 1, "slot": 0},
            "shardStock": 0, "materialStock": [{"id": "(O)852", "count": 2}],
            "clothes": {"shirt": {"color": blue}, "pants": None},
            "lastDye": {"shirt": {"color": red}, "returned": {"name": "短裙", "color": red}},
        }
        self.panel.refresh()
        self.spin(lambda: self.panel.view and self.panel.view["menu"] is None)
        text = self.status_text()
        for fragment in ("组合戒指 ×1", "背包第 1 格", "火山晶石 ×0", "龙牙 ×2",
                         "当前穿戴", "上次染色", red, blue, "短裙"):
            self.assertIn(fragment, text)
        self.assertFalse(self.panel.rows)
        self.assertFalse(self.api.calls)
        status = next(w for w in self.panel.actions.body.winfo_children()
                      if isinstance(w, tk.Label) and "上次染色" in w.cget("text"))
        status.pack_configure(padx=max(0, (self.panel.actions.body.winfo_width()-260)//2))
        self.root.update_idletasks()
        self.assertIn(status.winfo_width(), (260, 261))
        self.assertLessEqual(int(status.cget("wraplength")), status.winfo_width())
        self.assertIn(red, status.cget("text"))

    def test_live_workshop_distinguishes_preview_and_inventory(self):
        text = summary("craft", {
            "shards": 10, "shardStock": 12, "shirt": "预选色", "pants": None,
            "clothes": {"shirt": {"color": "实色"}}, "lastDye": None,
            "materialStock": [{"id": "gem", "count": 2}, {"id": "gem", "count": 2}],
            "inventory": [{"id": "gem", "name": "石英", "count": 2}, {"id": "x", "name": "无关物品"}],
        })
        for fragment in ("需要火山晶石 ×10", "背包剩余 ×12", "预选色", "实色"):
            self.assertIn(fragment, text)
        self.assertEqual(text.count("石英 ×2"), 1)
        self.assertNotIn("无关物品", text)

    def status_text(self):
        return "\n".join(str(w.cget("text")) for w in self.panel.actions.body.winfo_children()
                         if isinstance(w, tk.Label))

    def festival_page(self):
        p = self.panel
        for seat, data in self.api.data.items():
            data.update(menu=None, session="current", map="Forest", panels={"festival": {"phase": "TroutDerby"}},
                        buttons=[dict(id=seat+"-cast", op="festival.cast", label="抛竿", confirm=True)])
        p.filter("festival")
        p.refresh()
        self.spin(lambda: p.view.get("session") == "current")
        self.assertEqual(self.api.advice_calls, [])
        return p

    def sidebar(self):
        return "\n".join(str(w.cget("text")) for w in self.panel.orders.body.winfo_children()
                         if isinstance(w, (tk.Label, tk.Button)))

    def sidebar_button(self, title):
        return next(w for w in self.panel.orders.body.winfo_children()
                    if isinstance(w, tk.Button) and title in w.cget("text"))

    def daily_page(self):
        self.daily = FakeDaily()
        self.enterContext(patch.dict("sys.modules", {"farm_daily": self.daily}))
        p = self.panel
        self.api.data["p1"]["session"] = "today"
        p.refresh()
        self.spin(lambda: p.view.get("session") == "today")
        p.filters["daily"].invoke()
        self.assertEqual(set(p.daily_seats), {"p2", "p3", "p4"})
        self.assertFalse(any(x.get() for x in p.daily_seats.values()))
        self.assertEqual(p.accept.cget("state"), "disabled")
        self.sidebar_button("预览农活").invoke()
        self.assertFalse(self.daily.previewed)
        p.daily_seats["p2"].set(True)
        return p

    def daily_preview(self):
        self.sidebar_button("预览农活").invoke()
        self.spin(lambda: "首轮预计采收" in self.status_text())
        self.assertEqual(self.panel.accept.cget("state"), "normal")
        self.assertIn("7 秒", self.panel.message.get())
        self.assertIn("失焦", self.panel.message.get())

    def test_ledger_needs_no_selected_seat_and_never_dispatches(self):
        panel = self.daily_page()
        panel.daily_seats["p2"].set(False)
        record = dict(status="stopped", day=4, gold=0, left={"p2":2}, recent=[], uncertain=[])
        with patch("farm_ledger.latest",return_value=record):
            self.sidebar_button("查看日程账本").invoke()
            self.spin(lambda: "P2 当天剩余 2 项" in self.status_text())
        self.assertIsNone(panel.daily)
        self.assertFalse(self.daily.previewed)
        self.assertEqual(panel.accept.cget("state"), "disabled")

    def test_resume_has_a_separate_preview_and_requires_fresh_confirmation(self):
        panel = self.daily_page()
        panel.daily_seats["p2"].set(False)
        record = dict(self.daily.result, text="继续上次日程 · P2 今日剩 2 项", resume=("run", 3))
        self.daily.resume_preview = lambda: record
        called = []
        def resume(grant, **options):
            called.append((grant, options["models"]))
            return "恢复测试完成"
        self.daily.resume = resume
        self.sidebar_button("预览续作").invoke()
        self.spin(lambda: "P2 今日剩 2 项" in self.status_text())
        self.assertFalse(called)
        panel.daily_limit.set("6")
        self.assertEqual(panel.accept.cget("state"), "disabled")
        self.sidebar_button("预览续作").invoke()
        self.spin(lambda: "P2 今日剩 2 项" in self.status_text())
        panel.accept.invoke()
        self.spin(lambda: bool(called))
        self.assertEqual(called, [(record, False)])
        self.assertFalse(self.daily.started)

    def test_daily_offers_only_configured_helpers_and_day_presets(self):
        with patch.dict("farm_panel.SEATS", {"p1": "房主", "p3": "Gemini"}, clear=True):
            win = tk.Toplevel(self.root)
            win.withdraw()
            p = FarmPanel(win, self.api)
            try:
                p.filter("daily")
                self.assertEqual(set(p.daily_seats), {"p3"})
                controls = p.orders.body.winfo_children()
                boxes = [w for w in controls if isinstance(w, tk.Checkbutton)]
                self.assertEqual(len(boxes), 7)
                self.assertIn("F5", boxes[-2].cget("text"))
                self.assertFalse(p.daily_pots.get())
                self.assertEqual(p.daily_free.get(), "0")
                self.assertTrue(any("补水" in b.cget("text") for b in boxes))
                self.assertTrue(any("播种" in b.cget("text") for b in boxes))
                self.assertIn("可能计费", boxes[-1].cget("text"))
                self.assertFalse(p.daily_models.get())
                self.assertIn("Gemini", boxes[0].cget("text"))
                boxes[0].invoke()
                self.assertTrue(p.daily_seats["p3"].get())
                presets = [b for w in controls for b in w.winfo_children() if isinstance(b, tk.Button)]
                self.assertEqual([w.cget("text") for w in presets], ["1 天", "3 天", "7 天"])
                presets[-1].invoke()
                self.assertEqual(p.daily_days.get(), "7")
            finally:
                p.close()

    def test_daily_intro_only_precedes_a_new_schedule(self):
        p = self.daily_page()
        p.daily_seats["p2"].set(False)
        self.assertIn("预览农活", self.status_text())
        self.assertIn("确认农活", self.status_text())
        self.assertEqual(p.preview_button.cget("state"), "disabled")
        p.daily_seats["p2"].set(True)
        p.daily_seats["p3"].set(True)
        self.assertIn("2 位助手", self.status_text())
        self.assertNotIn("预览农活", self.status_text())
        p.daily_together.set(True)
        self.assertIn("Shift+F4  找 P2", self.status_text())
        self.assertIn("Ctrl+F4  找 P3", self.status_text())
        self.assertNotIn("找 P4", self.status_text())
        p.daily_limit.set("0")
        self.assertNotIn("先选", self.status_text())
        self.assertFalse(self.daily.started)

    def test_daily_sections_keep_preview_and_show_hidden_permissions(self):
        p = self.daily_page()
        self.assertEqual(self.root.state(), "withdrawn")
        self.assertIn("不问模型", p.daily_status.cget("text"))
        self.assertFalse(p.daily_open)
        self.assertFalse(p.seed_budget.master.winfo_manager())
        self.assertLess(p.preview_button.winfo_y(), p.daily_groups["plant"][0].winfo_y())
        self.daily_preview()
        job = p.daily
        plant = p.daily_groups["plant"][0]
        plant.invoke()
        self.assertTrue(p.seed_budget.master.winfo_manager())
        plant.invoke()
        self.assertFalse(p.seed_budget.master.winfo_manager())
        self.assertIs(p.daily, job)
        self.assertEqual(p.accept.cget("state"), "normal")
        p.daily_sow.set(True)
        p.daily_gold.set("350")
        self.assertIn("350 金", plant.cget("text"))
        self.assertIsNone(p.daily)
        self.assertEqual(p.accept.cget("state"), "disabled")
        p.daily_reserve_walk.set(True)
        self.assertIn("预留", p.daily_groups["company"][0].cget("text"))
        p.allowances["visits"].set("2")
        self.assertIn("走访 2", p.daily_groups["life"][0].cget("text"))
        p.project.set("社区中心")
        self.assertIn("社区中心", p.daily_groups["roles"][0].cget("text"))
        self.assertFalse(self.daily.started)

    def test_collapsed_model_cost_is_visible_across_edits_run_and_stop(self):
        p = self.daily_page()
        p.daily_groups["models"][0].invoke()
        p.daily_models.set(True)
        p.daily_free.set("3")
        p.daily_groups["models"][0].invoke()
        self.assertIn("可能计费", p.daily_groups["models"][0].cget("text"))
        self.assertIn("可能计费", p.daily_status.cget("text"))
        self.assertIn("空闲 3 次", p.daily_status.cget("text"))
        self.assertIn("优先项", p.daily_status.cget("text"))
        p.orders.canvas.yview_moveto(1)
        self.assertTrue(p.daily_status.winfo_manager())
        self.assertIsNot(p.daily_status.master, p.orders.body)
        self.daily_preview()
        self.assertTrue(self.status_text().startswith("首轮预计采收"))
        p.accept.invoke()
        self.spin(lambda: bool(self.daily.started))
        self.assertTrue(all(header.cget("state") == "disabled" for header,_ in p.daily_groups.values()))
        self.assertIn("可能计费", p.daily_status.cget("text"))
        p.stop_daily.invoke()
        self.spin(lambda: p.daily is None)
        self.assertIn("不问模型", p.daily_status.cget("text"))
        self.assertNotIn("可能计费", p.daily_groups["models"][0].cget("text"))
        p.filter("craft")
        self.assertFalse(p.daily_status.winfo_manager())
        self.assertEqual(self.root.state(), "withdrawn")

    def test_daily_groups_fit_sidebar_and_survive_filter_switch(self):
        # 隐藏的 Tk 顶层只在首次布局时取窗口尺寸。
        win = tk.Toplevel(self.root)
        win.withdraw()
        geometry = win.geometry
        with patch.object(win, "geometry", side_effect=lambda *_: geometry("840x530")):
            p = FarmPanel(win, self.api)
        try:
            p.filter("daily")
            win.update_idletasks()
            self.assertEqual((win.winfo_width(), win.winfo_height()), (840,530))
            self.assertLessEqual(p.preview_button.winfo_y() + p.preview_button.winfo_height(),
                                 p.orders.canvas.winfo_height())
            self.assertEqual(p.daily_groups["roles"][0].cget("bg"), p.daily_groups["company"][0].cget("bg"))
            for header, rows in p.daily_groups.values():
                header.invoke()
                self.assertTrue(all(row.winfo_manager() for row in rows))
            win.update_idletasks()
            self.assertLessEqual(p.orders.body.winfo_reqwidth(), int(p.orders.canvas.cget("width")))
            p.filter("trip")
            p.filter("daily")
            self.assertTrue(p.seed_budget.master.winfo_manager())
            self.assertFalse(p.daily_models.get())
            self.assertEqual(win.state(), "withdrawn")
        finally:
            p.close()

    def test_daily_compact_labels_match_guide_and_resume_costs_use_own_options(self):
        p = self.daily_page()
        names = {w.cget("text") for w in p.orders.body.winfo_children()
                 if isinstance(w, (tk.Checkbutton, tk.Button))}
        for text in ("查看当前席长期目标", "允许在所选责任田间接力", "摸室外畜禽", "按需去水边补水"):
            self.assertIn(text, names)
        p.daily_free.set("4")
        self.daily.resume_preview = lambda: dict(self.daily.result, text="继续上次日程", resume=("run",3))
        p.resume_button.invoke()
        self.spin(lambda: p.daily and p.daily.expected)
        self.assertIn("不问模型", p.daily_status.cget("text"))
        self.assertNotIn("可能计费", p.daily_groups["models"][0].cget("text"))
        p.cancel()
        self.assertIn("空闲 4 次", p.daily_status.cget("text"))
        self.assertFalse(self.daily.started)

    def test_daily_requires_explicit_confirmation_and_stops_from_other_seats(self):
        p = self.daily_page()
        self.assertEqual(p.daily_days.get(), "1")
        self.daily_preview()
        self.assertEqual(self.daily.previewed, [(("p2",), 8, False, False)])
        self.assertFalse(self.daily.started)
        p.daily_seats["p4"].set(True)
        p.daily_days.set("3")
        p.daily_limit.set("64")
        p.daily_relay.set(True)
        p.daily_pets.set(True)
        p.confirm()
        self.assertFalse(self.daily.started)
        self.daily_preview()
        for part in ("P2", "P4", "3 天", "64", "接力 开", "室外畜禽 开", "22:00", "写日记", "本轮记录", "房主决定"):
            self.assertIn(part, self.status_text())
        self.assertNotIn("P3", self.status_text())
        p.accept.invoke()
        p.confirm()
        self.spin(lambda: "照料第 2 格" in self.status_text())
        self.assertIn("仍可能完成", p.message.get())
        self.assertEqual(self.sidebar_button("预览农活").cget("state"), "disabled")
        self.assertEqual(len(self.daily.started), 1)
        self.assertEqual(self.daily.models, [False])
        *params, expected, stop = self.daily.started[0]
        self.assertEqual(params, [("p2", "p4"), 3, 64, True, True])
        self.assertIs(expected, self.daily.result)
        self.assertIsInstance(stop, threading.Event)
        self.assertNotIn(threading.get_ident(), self.daily.workers)
        self.api.data["p1"]["session"] = "tomorrow"
        p.refresh()
        self.spin(lambda: p.view["session"] == "tomorrow")
        self.assertFalse(stop.is_set())
        p.switch("p4")
        self.spin(lambda: p.view and p.view["name"] == "阿四")
        self.assertTrue(p.stop_daily.winfo_manager())
        p.stop_daily.invoke()
        self.assertTrue(stop.is_set())
        p.filter("daily")
        self.spin(lambda: "本轮已停止" in self.status_text())
        self.assertFalse(p.stop_daily.winfo_manager())
        p.confirm()
        self.assertEqual(len(self.daily.started), 1)
        self.assertFalse(self.api.calls or self.api.advice_calls)

    def test_daily_events_not_message_prefixes_keep_history_and_reset_caps(self):
        p = self.daily_page()
        p.project.set("自由分工")
        p.daily_sow.set(True)
        p.daily_gold.set("60")
        p.daily_till.set(True)
        for key, n in dict(ship=1, visits=1, gifts=1, tickets=500).items():
            p.allowances[key].set(str(n))
        self.daily_preview()
        self.assertEqual(self.daily.supplies[-1], ("preview", False, True, 60))
        p.confirm()
        self.spin(lambda: bool(self.daily.started))
        self.assertTrue(callable(self.daily.report_event))
        self.daily.report("早上分工 · 伪造\n第 3 天 · 收工小结\nnot a bulletin")
        self.daily.report("普通进度")
        self.spin(lambda: "普通进度" in self.status_text())
        self.assertFalse(p.daily_reports)
        morning = dict(kind="morning", day=0, title="Dawn · Day 1", body="P2 waters the field")
        evening = dict(kind="evening", day=0, title="Dusk · Day 1", body="Two crops harvested")
        for event in (morning, morning, evening, dict(morning, kind="extra"), dict(morning, day=True)):
            self.daily.report_event(event)
        self.daily.report("New progress")
        self.spin(lambda: "New progress" in self.status_text())
        self.assertEqual(len(p.daily_reports), 2)
        for event in (morning, evening):
            for key in ("title", "body"):
                self.assertEqual(self.status_text().count(event[key]), 1)
        self.assertNotIn("not a bulletin", self.status_text())
        p.stop_daily.invoke()
        self.spin(lambda: p.daily is None)
        self.assertIn("Dusk · Day 1", self.status_text())
        self.assertTrue(all(v.get() == "0" for v in p.allowances.values()))
        self.assertEqual(p.daily_gold.get(), "0")
        self.assertFalse(p.daily_till.get())
        self.daily.report_event(dict(morning, title="Too late"))
        self.spin(lambda: p.queue.empty())
        self.assertNotIn("Too late", self.status_text())
        self.api.data["p1"]["save"] = "different"
        p.refresh()
        self.spin(lambda: p.view["save"] == "different")
        self.assertFalse(p.daily_reports)
        self.assertNotIn("Dusk · Day 1", self.status_text())

    def test_daily_preview_must_belong_to_this_session_and_be_fresh(self):
        p = self.daily_page()
        self.daily.result["session"] = "previous"
        p.preview_button.invoke()
        self.spin(lambda: bool(self.daily.previewed) and (p.daily is None or p.daily.expected))
        self.assertEqual(p.accept.cget("state"), "disabled")
        self.daily.result["session"] = "today"
        self.daily_preview()
        p.updated -= 5
        p.confirm()
        self.assertIsNone(p.daily)
        self.assertFalse(self.daily.started)

    def test_autonomy_disabled_until_chosen_and_project_change_releases_permissions(self):
        p = self.daily_page()
        self.assertNotIn("autonomy",p._daily_settings()[2])
        self.daily_preview()
        p.project.set("自由分工")
        self.assertIsNone(p.daily)
        p.daily_roles["p2"].set("矿工")
        self.assertEqual(p._daily_settings()[2]["autonomy"],dict(project="team",roles=dict(p2="miner")))
        p.daily_sow.set(True)
        p.daily_gold.set("60")
        p.strategy.set("补种收集包")
        self.assertEqual(p._daily_settings()[2]["autonomy"]["project"],"community")
        self.assertIn("收集包",self.status_text())
        p.project.set("关闭")
        self.assertFalse(p.daily_sow.get())
        self.assertEqual(p.daily_gold.get(),"0")
        self.assertNotIn("autonomy",p._daily_settings()[2])
        self.assertFalse(self.daily.started)

    def test_team_options_need_preview_and_reset_after_stop(self):
        p = self.daily_page()
        self.daily_preview()
        self.assertEqual(self.daily.team_preview, (False,0))
        p.daily_pots.set(True)
        self.assertIsNone(p.daily)
        p.daily_free.set("65")
        self.assertIsNone(p._daily_settings())
        p.daily_free.set("2")
        self.daily_preview()
        self.assertEqual(self.daily.team_preview, (True,2))
        self.assertIn("可能计费", self.status_text())
        self.assertIn("F5", self.status_text())
        p.accept.invoke()
        self.spin(lambda: bool(self.daily.started))
        self.assertEqual(self.daily.team_confirm, (True,2))
        self.assertEqual(self.daily.models,[False])
        p.stop_daily.invoke()
        self.spin(lambda: p.daily is None)
        self.assertEqual(p.daily_free.get(),"0")
        self.assertFalse(p.daily_pots.get())

    def test_reserve_walk_is_an_explicit_part_of_the_preview(self):
        p = self.daily_page()
        self.assertFalse(p.daily_reserve_walk.get())
        self.daily_preview()
        p.daily_reserve_walk.set(True)
        self.assertTrue(p.daily_together.get())
        self.assertIsNone(p.daily)
        self.daily_preview()
        self.assertTrue(self.daily.reserve_preview)
        self.assertIn("预留", self.status_text())
        p.accept.invoke()
        self.spin(lambda: bool(self.daily.started))
        self.assertTrue(self.daily.reserve_confirm)
        p.stop_daily.invoke()
        self.spin(lambda: p.daily is None)
        self.assertFalse(p.daily_reserve_walk.get())

    def test_companion_choices_are_local_optional_and_reset_on_stop(self):
        p = self.daily_page()
        self.daily_preview()
        p.daily_together.set(True)
        self.assertIsNone(p.daily)
        p.daily_fish_along.set(True)
        self.daily_preview()
        self.assertEqual(self.daily.companion_preview, (True,True))
        self.assertIn("F4", self.status_text())
        self.assertEqual(self.daily.team_preview, (False,0))
        p.accept.invoke()
        self.spin(lambda: bool(self.daily.started))
        self.assertEqual(self.daily.companion_confirm, (True,True))
        p.stop_daily.invoke()
        self.spin(lambda: p.daily is None)
        self.assertFalse(p.daily_together.get())
        self.assertFalse(p.daily_fish_along.get())

    def test_recall_requires_idle_budget_own_preview_and_resets(self):
        p = self.daily_page()
        self.daily_preview()
        self.assertFalse(self.daily.recall_preview)
        p.daily_recall.set(True)
        self.assertIsNone(p.daily)
        self.assertIsNone(p._daily_settings())
        self.assertIn("空闲问模型",p.message.get())
        p.daily_free.set("1")
        self.daily_preview()
        self.assertTrue(self.daily.recall_preview)
        self.assertIn("共同回忆",self.status_text())
        p.accept.invoke()
        self.spin(lambda: bool(self.daily.started))
        self.assertTrue(self.daily.recall_confirm)
        p.stop_daily.invoke()
        self.spin(lambda:p.daily is None)
        self.assertFalse(p.daily_recall.get())

    def test_outing_requires_new_preview_and_retains_only_latest_stage(self):
        p = self.daily_page()
        self.daily_preview()
        p.daily_explore.set(True)
        self.assertIsNone(p.daily)
        p.daily_free.set("1")
        self.assertIsNone(p._daily_settings())
        self.assertIn("两位助手", p.message.get())
        p.daily_seats["p3"].set(True)
        p.daily_free.set("0")
        self.assertIn("空闲问模型", p.message.get())
        p.daily_free.set("1")
        self.daily_preview()
        self.assertTrue(self.daily.explore_preview)
        self.assertIn("结伴", self.status_text())
        p.accept.invoke()
        self.spin(lambda: bool(self.daily.started))
        self.assertTrue(self.daily.explore_confirm)
        for text in ("等着答复", "两人回到农场"):
            self.daily.report_event(dict(kind="outing", day=0, title="结伴出游", body=text))
        self.daily.report("新进度")
        self.spin(lambda: "新进度" in self.status_text())
        self.assertNotIn("等着答复", self.status_text())
        self.assertEqual(self.status_text().count("两人回到农场"), 1)
        p.stop_daily.invoke()
        self.spin(lambda: p.daily is None)
        self.assertFalse(p.daily_explore.get())
        self.assertIn("两人回到农场", self.status_text())

    def test_cooperation_local_schedule_keeps_result_once_and_rejects_stale_updates(self):
        p = self.daily_page()
        self.daily_preview()
        p.accept.invoke()
        self.spin(lambda: bool(self.daily.started))
        job = p.daily
        event = dict(kind="cooperation", day=0, title="第 1 天 · 队友动态", body="P2 接下了求助")
        p.filter("craft")
        self.daily.report_event(event)
        final = dict(event, body="P2 接下了求助\nP2 已抵达")
        self.daily.report(final["title"] + "\n" + final["body"])
        self.daily.report_event(final)
        self.spin(lambda: p.queue.empty())
        p.filter("daily")
        self.assertEqual(len(p.daily_reports), 1)
        text = self.status_text()
        for part in (final["title"], *final["body"].splitlines()):
            self.assertEqual(text.count(part), 1)
        self.assertLess(text.index("P2 已抵达"), text.index("日常农活"))
        for invalid in (dict(event, kind=[]), dict(event, kind="outing"), dict(event, day=True),
                        dict(event, day=-1), dict(event, day=1), dict(event, body=" ")):
            p._daily_result("event", job, invalid, None)
        self.assertEqual(p.daily_reports, (((0,"cooperation"), final["title"], final["body"]),))
        self.api.data["p1"]["save"] = "new"
        p._incoming(copy.deepcopy(self.api.data["p1"]))
        p._daily_result("event", job, event, None)
        self.assertFalse(p.daily_reports)
        self.assertNotIn("P2 已抵达", self.status_text())
        self.assertTrue(job.stop.is_set())

    def test_daily_history_pages_keep_four_reports_per_day_and_scroll_position(self):
        p = self.daily_page()
        p.daily_days.set("28")
        p.project.set("自由分工")
        p.daily_explore.set(True)
        p.daily_seats["p3"].set(True)
        p.daily_free.set("1")
        self.daily.result["day"] = 5
        self.daily_preview()
        p.confirm()
        self.spin(lambda: bool(self.daily.started))
        with patch.object(p, "_display"):
            for day in range(5, 33):
                for kind in ("morning", "outing", "cooperation", "evening"):
                    event = dict(kind=kind, day=day, title=f"Day {day+1} {kind}", body="Details")
                    p._daily_result("event", p.daily, event, None)
        p._display()
        self.assertEqual(len(p.daily_reports), 112)
        self.assertIn("Day 33 cooperation", self.status_text())
        self.assertNotIn("Day 32 cooperation", self.status_text())
        def press(title):
            next(w for bar in p.actions.body.winfo_children() for w in bar.winfo_children()
                 if isinstance(w,tk.Button) and w.cget("text") == title).invoke()
        press("前一天")
        self.assertIn("Day 32 cooperation", self.status_text())
        p.actions.canvas.yview_moveto(.2)
        self.root.update_idletasks()
        before = p.actions.canvas.canvasy(0)
        self.assertGreater(before, 20)
        p._daily_result("event", p.daily, dict(event, body="New result"), None)
        p._incoming(dict(p.view, map="Town"))
        self.assertIn("Day 32 cooperation", self.status_text())
        self.assertNotIn("New result", self.status_text())
        self.assertAlmostEqual(p.actions.canvas.canvasy(0), before, delta=2)
        press("看最新")
        self.assertIn("New result", self.status_text())
        p.stop_daily.invoke()
        self.spin(lambda: p.daily is None)
        self.assertIn("本轮已停止", self.status_text())
        self.assertIn("Day 33 cooperation", self.status_text())

    def test_daily_model_opt_in_needs_own_preview_and_resets_after_stop(self):
        p = self.daily_page()
        self.daily_preview()
        p.daily_models.set(True)
        self.assertIsNone(p.daily)
        p.confirm()
        self.assertFalse(self.daily.models)
        self.daily_preview()
        self.assertIn("可能计费", self.status_text())
        self.assertFalse(self.daily.models)
        p.accept.invoke()
        self.spin(lambda: bool(self.daily.started))
        self.assertEqual(self.daily.models, [True])
        p.stop_daily.invoke()
        self.spin(lambda: p.daily is None)
        self.assertFalse(p.daily_models.get())

    def test_daily_supplies_only_by_opt_in_and_budget_covers_all_seats(self):
        p = self.daily_page()
        self.daily_preview()
        self.assertEqual(self.daily.supplies, [("preview", False, False, 0)])
        self.assertIn("disabled", p.seed_budget.state())
        p.daily_gold.set("1")
        p.confirm()
        self.assertFalse(self.daily.started)
        self.assertEqual(p.preview_button.cget("state"), "disabled")
        p.daily_sow.set(True)
        self.assertNotIn("disabled", p.seed_budget.state())
        for bad in ("", "-1", "1.5", "10000", "0x1"):
            p.daily_gold.set(bad)
            p.preview_button.invoke()
        self.assertEqual(len(self.daily.supplies), 1)
        p.daily_gold.set("9999")
        p.daily_sow.set(False)
        self.assertEqual(p.daily_gold.get(), "0")
        p.daily_sow.set(True)
        p.daily_gold.set("9999")
        p.daily_seats["p4"].set(True)
        self.daily_preview()
        self.assertEqual(self.daily.supplies[-1], ("preview", False, True, 9999))
        for part in ("整轮", "合计", "9999", "单笔", "防风草", "萝卜", "小白菜"):
            self.assertIn(part, self.status_text())
        p.daily_refill.set(True)
        self.assertIsNone(p.daily)
        self.daily_preview()
        p.accept.invoke()
        self.spin(lambda: bool(self.daily.started))
        self.assertEqual(self.daily.supplies[-2:], [("preview", True, True, 9999), ("run", True, True, 9999)])
        self.api.data["p4"].update(menu=None, session="today", map="Farm", route=dict(ready=True, fare=0))
        p.switch("p4", group="trip")
        self.spin(lambda: p.view and p.view["route"])
        self.assertEqual(p.preview_trip.cget("state"), "disabled")
        p.stop_daily.invoke()
        self.spin(lambda: p.daily is None)
        self.assertEqual(p.daily_gold.get(), "0")
        self.assertEqual(p.preview_trip.cget("state"), "normal")

    def trip_page(self, seat="p4"):
        self.trip = FakeTrip()
        self.enterContext(patch.dict("sys.modules", {"farm_expedition": self.trip}))
        p = self.panel
        for key, view in self.api.data.items():
            view.update(session="today", map="Farm", menu=None,
                        route=dict(ready=True, fare=0, limit=500, desert="Desert", unlocked=True, note="已核对原版巴士",
                                   key=True, sword=True, hasPick=True, hp=92, maxHp=100, space=4, stamina=151),
                        buttons=[dict(op="trip.bus", id="internal", label="内部车票", confirm=True),
                                 dict(op="festival.enterdelve", id="keep", label="原有下矿", confirm=True)])
        p.refresh()
        self.spin(lambda: p.view.get("session") == "today")
        self.assertEqual([row["id"] for row, _ in p.rows], ["keep"])
        p.choose(p.view["buttons"][0])
        self.assertIsNone(p.choice)
        p.filters["trip"].invoke()
        self.assertEqual(p.preview_trip.cget("state"), "disabled")
        self.assertNotIn("房主", self.sidebar())
        self.sidebar_button(seat.upper()).invoke()
        self.spin(lambda: p.view and p.seat == seat)
        self.assertEqual(p.group, "trip")
        return p

    def trip_preview(self):
        p = self.panel
        p.preview_trip.invoke()
        self.spin(lambda: "车票已核对" in self.status_text())
        self.assertEqual(p.accept.cget("state"), "normal")

    def test_trip_grant_stop_across_tabs_and_mutual_exclusion(self):
        p = self.trip_page()
        self.assertEqual(p.trip_fare.get(), "0")
        self.assertEqual(p.trip_mode.get(), "delve")
        self.trip_preview()
        self.assertEqual(self.trip.previewed, [("p4", 0, "delve")])
        self.assertFalse(self.trip.started)
        for part in ("第 4 层", "120 秒", "36 镐", "24 剑", "分屏", "22:00", "已核对原版巴士"):
            self.assertIn(part, self.status_text())
        p.trip_mode.set("guard")
        p.confirm()
        self.assertIsNone(p.trip)
        p.trip_fare.set("500")
        self.trip_preview()
        self.assertIn("30 秒", self.status_text())
        self.assertIn("500", self.status_text())
        self.assertIn("分屏", p.message.get())
        p.accept.invoke()
        p.confirm()
        self.spin(lambda: "前往巴士站" in self.status_text())
        self.assertEqual(len(self.trip.started), 1)
        seat, fare, mode, expected, stop = self.trip.started[0]
        self.assertEqual((seat, fare, mode), ("p4", 500, "guard"))
        self.assertIs(expected, self.trip.result)
        self.assertIsInstance(stop, threading.Event)
        self.assertNotIn(threading.get_ident(), self.trip.workers)
        p.filter("daily")
        p.daily_seats["p2"].set(True)
        self.assertEqual(p.preview_button.cget("state"), "disabled")
        p.switch("p3")
        self.spin(lambda: p.view and p.view["name"] == "Gemini")
        self.assertTrue(p.stop_trip.winfo_manager())
        p.stop_trip.invoke()
        self.assertTrue(stop.is_set())
        self.spin(lambda: p.trip is None)
        self.assertEqual(p.trip_fare.get(), "0")
        self.assertFalse(p.stop_trip.winfo_manager())
        self.assertFalse(self.api.calls or self.api.advice_calls)

    def test_trip_long_supplies_require_a_fresh_preview_and_exact_options(self):
        p = self.trip_page()
        self.assertEqual(p.stair_box.cget("state"), "disabled")
        self.trip_preview()
        p.trip_mode.set("expedition")
        self.assertIsNone(p.trip)
        self.assertEqual(p.stair_box.cget("state"), "normal")
        p.trip_stairs.set(True)
        p.trip_store.set(True)
        p.trip_meal.set(True)
        self.assertEqual(p._trip_settings(), dict(fare=0, mode="expedition", store=True, meal=True, stairs=True))
        self.assertIn("480 秒", self.status_text())
        from farm_panel import Trip
        job = Trip("p4", p._trip_settings(), p.view["save"], "today")
        result = dict(self.trip.result, options=dict(seat="p4", **job.options))
        self.assertTrue(job.matches(result, p.view))
        result["options"]["meal"] = False
        self.assertFalse(job.matches(result, p.view))
        p.trip_mode.set("guard")
        self.assertFalse(p.trip_stairs.get())

    def test_daily_life_parameters_require_explicit_caps(self):
        p = self.daily_page()
        self.assertNotIn("life", p._daily_settings()[2])
        self.daily_preview()
        p.allowances["gifts"].set("1")
        self.assertIsNone(p.daily)
        self.assertIsNone(p._daily_settings())
        p.allowances["visits"].set("1")
        p.daily_till.set(True)
        p.daily_sow.set(True)
        p.strategy.set("先用库存")
        p.priority.set("下矿优先")
        p.allowances["tickets"].set("500")
        p.daily_store.set(True)
        p.miner.set("P4")
        self.assertIsNone(p._daily_settings())
        p.miner.set("P2")
        opts = p._daily_settings()[2]
        self.assertTrue(opts["till"])
        self.assertEqual(opts["strategy"], "stock")
        self.assertEqual(opts["life"], dict(goal="mining", miner="p2", store=True, meal=False,
                          tickets=500, visits=1, gifts=1, ship=0))
        p.allowances["tickets"].set("0")
        self.assertFalse(p.daily_store.get())
        self.assertFalse(self.daily.started)

    def test_trip_invalid_settings_stale_preview_and_changed_route(self):
        p = self.trip_page("p2")
        for bad in ("", "-1", "501", "1.2", "5 0", "10000"):
            p.trip_fare.set(bad)
            p.preview_trip.invoke()
        p.trip_mode.set("invalid-mode")
        p.trip_fare.set("0")
        p.preview_trip.invoke()
        self.assertFalse(self.trip.previewed)
        p.trip_mode.set("guard")
        self.trip.ready.clear()
        p.preview_trip.invoke()
        self.spin(lambda: bool(self.trip.previewed))
        p.filter("festival")
        p.filter("trip")
        self.trip.ready.set()
        self.spin(lambda: hasattr(self.trip, "result"))
        p.confirm()
        self.assertIsNone(p.trip)
        self.trip_preview()
        p.reject.invoke()
        self.assertIsNone(p.trip)
        self.trip_preview()
        p.switch("p4", group="trip")
        self.spin(lambda: p.view is not None)
        self.assertIsNone(p.trip)
        self.trip_preview()
        self.api.data["p4"]["receipt"] = {"request":"manual", "result":"已手动操作"}
        p.refresh()
        self.spin(lambda: p.view["receipt"] is not None)
        p.confirm()
        self.assertIsNone(p.trip)
        self.api.data["p4"]["receipt"] = None
        p.refresh()
        self.spin(lambda: p.view["receipt"] is None)
        self.trip_preview()
        self.api.data["p4"]["route"]["fare"] = 500
        p.refresh()
        self.spin(lambda: p.view["route"]["fare"] == 500)
        p.confirm()
        self.assertIsNone(p.trip)
        self.assertFalse(self.trip.started)

    def test_trip_only_allows_ordinary_single_seat_stop_while_running(self):
        p = self.trip_page()
        self.trip_preview()
        p.confirm()
        self.spin(lambda: bool(self.trip.started))
        self.api.data["p4"]["activeRequest"] = "trip"
        self.api.data["p4"]["buttons"].append(dict(op="play.stop", id="stop", label="停止本席输入", confirm=False, target="trip"))
        p.filter("")
        p.refresh()
        self.spin(lambda: len(p.rows) == 2)
        for row, control in p.rows:
            self.assertEqual(control.cget("state"), "normal" if row["op"] == "play.stop" else "disabled")
            p.choose(row)
        self.spin(lambda: bool(self.api.calls))
        self.assertEqual(self.api.calls, [("p4", "stop", True)])
        p.stop_trip.invoke()
        self.spin(lambda: p.trip is None)

    def test_trip_untrusted_preview_and_stop_on_close(self):
        p = self.trip_page()
        with patch.object(self.trip, "preview", return_value={"id":"stale", "day":1, "text":"不可信"}):
            p.preview_trip.invoke()
            self.spin(lambda: "不完整" in self.status_text())
            self.assertEqual(p.accept.cget("state"), "disabled")
        self.trip_preview()
        p.confirm()
        self.spin(lambda: bool(self.trip.started))
        with patch.object(self.root, "destroy"):
            p.close()
        self.assertTrue(self.trip.started[0][-1].is_set())

    def test_daily_rejects_invalid_values_and_discards_old_previews(self):
        p = self.daily_page()
        for var, bad in ((p.daily_days, "0"), (p.daily_days, "29"), (p.daily_limit, "0"),
                         (p.daily_limit, "65"), (p.daily_limit, "2.5"), (p.daily_days, "")):
            var.set(bad)
            self.sidebar_button("预览农活").invoke()
            var.set("1")
        self.assertFalse(self.daily.previewed)
        p.daily_days.set("28")
        self.daily.ready.clear()
        self.sidebar_button("预览农活").invoke()
        self.spin(lambda: bool(self.daily.previewed))
        self.assertEqual(p.accept.cget("state"), "disabled")
        p.daily_relay.set(True)
        p.daily_relay.set(False)
        with patch.object(p, "_daily_result", wraps=p._daily_result) as receive:
            self.daily.ready.set()
            self.spin(lambda: receive.called)
        self.assertEqual(p.accept.cget("state"), "disabled")
        self.assertNotIn("首轮预计采收", self.status_text())
        self.daily_preview()
        p.filter("festival")
        self.assertEqual(p.accept.cget("text"), "确认执行")
        p.filter("daily")
        self.assertNotIn("首轮预计采收", self.status_text())
        self.daily_preview()
        p.reject.invoke()
        p.confirm()
        self.assertNotIn("首轮预计采收", self.status_text())
        for change in (dict(save="other"), dict(session="new"), dict(paused=True)):
            self.daily.result["session"] = p.view["session"]
            self.daily_preview()
            self.api.data["p1"].update(change)
            p.refresh()
            self.spin(lambda: not p.reading and all(p.view.get(k) == v for k,v in change.items()))
            p.confirm()
            self.assertNotIn("首轮预计采收", self.status_text())
        self.assertFalse(self.daily.started)

    def test_daily_retry_after_failure_and_stop_on_close(self):
        p = self.daily_page()
        with patch.object(self.daily, "preview", return_value={"text": "不可信"}):
            self.sidebar_button("预览农活").invoke()
            self.spin(lambda: "不完整" in self.status_text())
            self.assertEqual(p.accept.cget("state"), "disabled")
        with patch.object(self.daily, "preview", side_effect=RuntimeError("席位离线")):
            self.sidebar_button("预览农活").invoke()
            self.spin(lambda: "席位离线" in self.status_text())
            self.assertEqual(p.accept.cget("state"), "disabled")
        self.daily_preview()
        with patch.object(self.daily, "run", side_effect=RuntimeError("预览已过期")):
            p.confirm()
            self.spin(lambda: "预览已过期" in self.status_text())
            self.assertEqual(p.accept.cget("state"), "disabled")
        self.daily_preview()
        p.confirm()
        self.spin(lambda: bool(self.daily.started))
        with patch.object(self.root, "destroy"):
            p.close()
        self.assertTrue(self.daily.started[0][-1].is_set())

    def test_local_festival_advice_only_opens_the_live_seat(self):
        p = self.festival_page()
        self.assertIn("分工建议", p.orders_heading.cget("text"))
        self.sidebar_button("本地建议").invoke()
        self.spin(lambda: "三席建议" in self.sidebar())
        for part in ("Codex", "阿四", "留守", "本席忙碌", "面朝水面", "本地规则"):
            self.assertIn(part, self.sidebar())
        self.assertEqual(self.api.advice_calls, [("p1", False)])
        self.assertNotIn(threading.get_ident(), self.api.workers)
        new = dict(id="fresh", op="festival.reel", label="跟随当前鱼条", confirm=True)
        self.api.data["p4"].update(buttons=[new], map="Beach")
        self.sidebar_button("查看 P4").invoke()
        self.spin(lambda: p.view and p.seat == "p4")
        self.assertEqual(p.group, "festival")
        self.assertEqual([row for row, _ in p.rows], [new])
        self.assertIsNone(p.choice)
        p.confirm()
        self.assertFalse(self.api.calls)
        p.rows[0][1].invoke()
        self.assertIn("阿四", p.message.get())
        self.assertIn(new["label"], p.message.get())
        self.assertFalse(self.api.calls)
        p.confirm()
        self.spin(lambda: bool(self.api.calls))
        self.assertEqual(self.api.calls, [("p4", "fresh", True)])
        p.filter("craft")
        self.assertIn("蟹笼工单", p.orders_heading.cget("text"))

    def test_ask_models_needs_one_explicit_request_every_time(self):
        p = self.festival_page()
        p.rows[0][1].invoke()
        self.assertIsNotNone(p.choice)
        self.sidebar_button("询问模型").invoke()
        for part in ("各席", "配置", "精简", "同场助手人数", "计费", "确认询问一次"):
            self.assertIn(part, self.sidebar())
        self.assertEqual(p.accept.cget("state"), "disabled")
        self.assertIsNone(p.choice)
        p.reject.invoke()
        self.assertNotIn("确认询问一次", self.sidebar())
        self.assertFalse(self.api.advice_calls)
        self.sidebar_button("询问模型").invoke()
        self.sidebar_button("确认询问一次").invoke()
        self.spin(lambda: "三席建议" in self.sidebar())
        self.assertIn("模型建议", self.sidebar())
        self.assertIn("本地备选", self.sidebar())
        p.refresh()
        self.spin(lambda: not p.reading)
        self.assertEqual(self.api.advice_calls, [("p1", True)])
        self.assertFalse(self.api.calls)
        p.filter("")
        p.filter("festival")
        self.assertNotIn("三席建议", self.sidebar())
        self.assertNotIn("确认询问一次", self.sidebar())

    def test_model_consent_expires_even_if_the_live_snapshot_keeps_updating(self):
        p = self.festival_page()
        self.sidebar_button("询问模型").invoke()
        with patch("farm_panel.time.monotonic", return_value=p.updated+60):
            p._incoming(copy.deepcopy(self.api.data["p1"]))
            self.sidebar_button("确认询问一次").invoke()
            self.assertFalse(self.api.advice_calls)
            self.assertNotIn("正在询问模型", self.sidebar())
        self.assertFalse(self.api.calls)

    def test_cancelled_model_cannot_replace_a_new_local_result(self):
        p = self.festival_page()
        self.api.advice_ready.clear()
        self.sidebar_button("询问模型").invoke()
        self.sidebar_button("确认询问一次").invoke()
        self.spin(lambda: bool(self.api.advice_calls))
        self.assertIn("无法撤回", self.sidebar())
        self.sidebar_button("取消").invoke()
        self.assertNotIn("正在询问模型", self.sidebar())
        self.assertNotIn("三席建议", self.sidebar())
        self.sidebar_button("本地建议").invoke()
        self.spin(lambda: "三席建议" in self.sidebar())
        self.api.advice_ready.set()
        self.spin(lambda: self.api.advice_done.is_set() and p.queue.empty())
        self.assertIn("三席建议", self.sidebar())
        self.assertNotIn("模型建议", self.sidebar())
        self.assertEqual(self.api.advice_calls, [("p1", True), ("p1", False)])
        self.assertFalse(self.api.calls)

    def test_failed_and_wrong_scene_plans_do_not_offer_stale_seats(self):
        p = self.festival_page()
        stale = dict(session="old", map="Forest", phase="TroutDerby", plans=[], status="过期内容")
        with patch.object(self.api, "plan_festival", side_effect=[RuntimeError("内部异常信息"), stale]):
            self.sidebar_button("本地建议").invoke()
            self.spin(lambda: "未能取得" in self.sidebar())
            self.assertNotIn("内部异常信息", self.sidebar())
            self.sidebar_button("本地建议").invoke()
            self.spin(lambda: "场景已变化" in self.sidebar())
            self.assertNotIn("过期内容", self.sidebar())
        self.assertIsNone(p.choice)
        self.assertFalse(self.api.calls)

    def test_switching_back_drops_late_advice_and_rereads_the_same_seat(self):
        p = self.festival_page()
        p.switch("p4")
        self.spin(lambda: p.view and p.view["name"] == "阿四")
        p.filter("festival")
        self.api.advice_ready.clear()
        self.sidebar_button("询问模型").invoke()
        self.sidebar_button("确认询问一次").invoke()
        self.spin(lambda: bool(self.api.advice_calls))
        p.switch("p2")
        p.switch("p4")
        self.spin(lambda: p.view and p.view["name"] == "阿四")
        p.filter("festival")
        self.api.advice_ready.set()
        self.spin(lambda: self.api.advice_done.is_set() and p.queue.empty())
        self.assertNotIn("三席建议", self.sidebar())
        self.sidebar_button("本地建议").invoke()
        self.spin(lambda: "三席建议" in self.sidebar())
        self.api.data["p4"]["buttons"] = []
        self.sidebar_button("查看 P4").invoke()
        self.assertIsNone(p.view)
        self.spin(lambda: p.view and not p.rows)
        self.assertEqual(self.api.advice_calls, [("p4", True), ("p4", False)])
        self.assertIsNone(p.choice)
        self.assertNotIn("三席建议", self.sidebar())
        self.assertFalse(self.api.calls)

    def test_pending_model_does_not_block_single_seat_stop(self):
        p = self.festival_page()
        self.api.advice_ready.clear()
        stop = dict(id="now", op="play.stop", label="停止本席输入", confirm=False, target="hunt")
        self.api.data["p1"].update(busy=True, buttons=[stop], activeRequest="hunt")
        p.refresh()
        self.spin(lambda: p.view.get("busy"))
        self.sidebar_button("询问模型").invoke()
        self.sidebar_button("确认询问一次").invoke()
        self.spin(lambda: bool(self.api.advice_calls))
        p.rows[0][1].invoke()
        self.spin(lambda: bool(self.api.calls))
        self.assertEqual(self.api.calls, [("p1", "now", True)])
        self.assertNotIn(threading.get_ident(), self.api.workers)
        self.api.advice_ready.set()
        self.spin(lambda: self.api.advice_done.is_set() and not p.sending and p.queue.empty())
        self.assertNotIn("三席建议", self.sidebar())
        self.assertIn("已停止", p.caption.cget("text"))
        self.assertIn("Input stopped", p.message.get())

    def test_expired_advice_and_scene_changes_do_not_select_actions(self):
        p = self.festival_page()
        self.sidebar_button("本地建议").invoke()
        self.spin(lambda: "三席建议" in self.sidebar())
        with patch("farm_panel.time.monotonic", return_value=p.updated+60):
            self.sidebar_button("查看 P2").invoke()
        self.assertEqual(p.seat, "p1")
        for change in (dict(session="other"), dict(map="Beach"), dict(stopped="F7"), dict(paused=True)):
            self.sidebar_button("本地建议").invoke()
            self.spin(lambda: "三席建议" in self.sidebar())
            self.api.data["p1"].update(change)
            p.refresh()
            self.spin(lambda: "三席建议" not in self.sidebar())
        self.assertIsNone(p.choice)
        self.assertFalse(self.api.calls)

    def test_expedition_confirms_the_selected_stair_and_meal_limits(self):
        data = self.api.data["p2"]
        title = "长程至第 30 层后撤离 · 480 秒，最多 120 镐，第 6 格 Galaxy Sword 最多 72 剑，"
        opts = [dict(id="walk", op="festival.expedition", label=title+"不放楼梯，不吃东西", confirm=True),
                dict(id="stairs", op="festival.expedition", label=title+"消耗第 9 格最多 5 座楼梯，第 7 格普通 Salad 最多 4 份", confirm=True)]
        data.update(menu=None, map="UndergroundMine121", busy=False, buttons=opts,
                    panels={"festival": {"phase": "DesertFestival", "status": "骷髅洞穴第 1 层"}})
        p = self.panel
        p.filter("festival")
        p.switch("p2")
        self.spin(lambda: p.view and p.view.get("map") == "UndergroundMine121")
        self.assertEqual([row[0]["id"] for row in p.rows], ["walk", "stairs"])
        p.choose(p.rows[1][0])
        self.assertIn(opts[1]["label"], p.message.get())
        self.assertIn("Codex", p.message.get())
        self.assertEqual(self.api.calls, [])
        p.confirm()
        self.spin(lambda: "已受理一次" in p.message.get())
        self.assertEqual(self.api.calls, [("p2", "stairs", True)])

    def test_cavern_meal_consent_and_stop_are_local_to_the_selected_seat(self):
        data = self.api.data["p2"]
        opts = [dict(id="dry", op="festival.delve", label="连续下矿至第 4 层，不吃东西", confirm=True),
                dict(id="meal", op="festival.delve", label="连续下矿至第 4 层，第 7 格普通沙拉最多 2 份", confirm=True)]
        data.update(menu=None, map="UndergroundMine121", busy=False, buttons=opts,
                    panels={"festival": {"phase": "DesertFestival", "status": "骷髅洞穴第 1 层"}})
        p = self.panel
        p.filter("festival")
        p.switch("p2")
        self.spin(lambda: p.view and p.view.get("map") == "UndergroundMine121")
        self.assertEqual([row[0]["id"] for row in p.rows], ["dry", "meal"])
        p.choose(p.rows[1][0])
        self.assertIn("第 7 格普通沙拉最多 2 份", p.message.get())
        self.assertIn("Codex", p.message.get())
        self.assertEqual(self.api.calls, [])
        p.confirm()
        self.spin(lambda: "已受理一次" in p.message.get())
        self.assertEqual(self.api.calls, [("p2", "meal", True)])
        data.update(map="UndergroundMine122", busy=True, activeRequest="abc", buttons=[
            dict(id="stop", op="play.stop", label="停止本席输入", confirm=False, target="abc")])
        data["panels"]["festival"]["status"] = "迎战 · 挥剑 1/24，进食 0/2"
        p.refresh()
        self.spin(lambda: p.view.get("busy"))
        self.assertIn("挥剑 1/24", self.status_text())
        self.assertEqual(len(p.rows), 1)
        p.choose(p.rows[0][0])
        self.spin(lambda: len(self.api.calls) == 2)
        self.assertEqual(self.api.calls[1][:2], ("p2", "stop"))

    def test_festival_fishing_stop_visible_while_rod_remains_in_water(self):
        data = self.api.data["p1"]
        data.update(menu=None, map="Forest", busy=True, activeRequest="fish",
                    buttons=[dict(id="one", op="play.stop", label="停止本席输入", confirm=False, target="fish")],
                    panels={"festival": {"phase": "TroutDerby", "status": "鳟鱼大赛 · 等鱼"},
                            "play": {"status": "正在协助本竿"}})
        self.panel.filter("festival")
        self.panel.refresh()
        self.spin(lambda: self.panel.view.get("busy"))
        self.assertIn("正在协助本竿", self.status_text())
        self.assertEqual(self.panel.rows[0][0]["op"], "play.stop")
        data.update(busy=False, activeRequest=None, stopped="已停止本席输入", buttons=[])
        data["panels"]["play"] = None
        self.panel.refresh()
        self.spin(lambda: self.panel.view.get("stopped"))
        self.assertIn("已停止本席输入", self.status_text())
        self.assertIn("等鱼", self.status_text())
        self.assertNotIn("正在协助本竿", self.status_text())
        self.assertFalse(self.panel.rows)

    def test_casino_reports_unknown_stake_without_missing_balance(self):
        notice = "无法核对本局赌注，请本人操作"
        self.assertEqual(summary("casino", {"status": notice}), notice)
        text = summary("casino", {"coins": 140, "spent": 100, "remaining": 200, "last": "本局已结算"})
        for part in ("齐币余额 140", "已授权 100", "今日额度还剩 200", "本局已结算"):
            self.assertIn(part, text)

    def test_budget_warning_visible_when_all_actions_removed(self):
        data = self.api.data["p1"]
        denial = "本席单笔上限 0 金，超限项目不可操作"
        data.update(menu="Placement", buttons=[], panels={
            "house": {"status": denial, "options": [{"name": "增设房间", "cost": 5000, "denied": denial}]},
            "build": {"status": denial, "buildings": [{"id": "a", "type": "Coop", "x": 2, "y": 5, "state": "ready"}],
                      "quotes": [{"id": "a", "cost": 10000, "to": "Big Coop", "affordable": True, "denied": denial}]},
        })
        self.panel.refresh()
        self.spin(lambda: self.panel.view and self.panel.view["menu"] == "Placement")
        for fragment in (denial, "增设房间", "大鸡舍", "5000 金", "10000 金"):
            self.assertIn(fragment, self.status_text())
        self.assertFalse(self.panel.rows)
        self.panel.filter("house")
        self.assertIn(denial, self.status_text())
        self.assertNotIn("大鸡舍", self.status_text())
        self.assertFalse(self.api.calls)

    def test_scroll_while_submitting(self):
        p = self.panel
        self.api.sending.clear()
        data = self.api.data["p1"]
        data["buttons"] = [dict(data["buttons"][0], id=str(i), label="物品 " + str(i)) for i in range(40)]
        p.refresh()
        self.spin(lambda: p.view and len(p.view["buttons"]) == 40)
        p.actions.canvas.yview_moveto(.42)
        self.root.update_idletasks()
        top = p.actions.canvas.canvasy(0)
        p.choose(p.view["buttons"][17])
        p.confirm()
        self.spin(lambda: len(self.api.calls) == 1)
        self.assertAlmostEqual(p.actions.canvas.canvasy(0), top, delta=2)
        # Actions.Update clears all tokens for the receipt frame, then issues new ones.
        buttons = data["buttons"]
        data["buttons"] = []
        self.api.sending.set()
        self.spin(lambda: p.view and not p.view["buttons"] and "已受理一次" in p.message.get())
        self.assertAlmostEqual(p.actions.canvas.canvasy(0), top, delta=2)
        data["buttons"] = [dict(row, id="new-" + row["id"]) for row in buttons]
        p.refresh()
        self.spin(lambda: p.view and len(p.view["buttons"]) == 40)
        self.assertAlmostEqual(p.actions.canvas.canvasy(0), top, delta=2)


if __name__ == "__main__":
    unittest.main()
