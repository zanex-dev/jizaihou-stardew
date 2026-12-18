"""Hidden Tk tests with a local stand-in. Never imports or starts the live bridge."""
import copy
import threading
import time
import tkinter as tk
import unittest

from farm_panel import FarmPanel, order_lines, summary


def snapshot(seat="p1"):
    return {
        "name": {"p1": "场主", "p2": "Codex", "p3": "Gemini"}[seat],
        "save": "Sample", "map": "Beach", "time": 955, "menu": "ForgeMenu",
        "buttons": [{"id": seat + "-x", "op": "craft.start", "label": "锻造 · 火山晶石 ×10", "confirm": True}],
        "paused": False, "receipt": None, "orders": [],
        "panels": {"craft": {"slots": [{"name": "剑", "count": 1}, None], "shards": 10},
                   "delivery": {"status": "等待收件人"}, "house": {"level": 2, "money": 9000}},
        "baitChest": {"map": "Farm", "x": 2, "y": 3, "stock": 9, "keep": 2, "available": 7}}


class FakeBridge:
    def __init__(self):
        self.data = {s: snapshot(s) for s in ("p1", "p2", "p3")}
        self.wait = threading.Event()
        self.wait.set()
        self.sending = threading.Event()
        self.sending.set()
        self.stopped = False
        self.calls = []
        self.workers = set()

    def list_actions(self, seat):
        self.workers.add(threading.get_ident())
        if seat == "p1":
            self.wait.wait(3)
        if self.stopped:
            raise RuntimeError("本地连接已断开")
        return copy.deepcopy(self.data[seat])

    def submit(self, seat, ident, confirmed=False):
        self.workers.add(threading.get_ident())
        self.calls.append((seat, ident, confirmed))
        self.sending.wait(3)
        if self.stopped:
            raise RuntimeError("工单已过期")
        return {"request": "abc", "result": "已受理一次"}


class PanelCases(unittest.TestCase):
    def setUp(self):
        self.root = tk.Tk()
        self.root.withdraw()
        self.api = FakeBridge()
        self.panel = FarmPanel(self.root, self.api)
        self.spin(lambda: self.panel.view is not None)
        self.assertEqual(self.root.state(), "withdrawn")

    def tearDown(self):
        self.api.wait.set()
        self.api.sending.set()
        self.panel.close()

    def spin(self, condition):
        end = time.monotonic() + 3
        while time.monotonic() < end:
            self.root.update()
            if condition():
                return
            time.sleep(.01)
        self.fail("no UI update in time")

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
        self.api.data["p1"]["receipt"] = {"request": "recover", "result": "角色已到场"}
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
