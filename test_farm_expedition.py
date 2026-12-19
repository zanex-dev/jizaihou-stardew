"""单席出行的内存场景。禁止触达本机游戏和模型。"""
from contextlib import nullcontext
from copy import deepcopy
from threading import Event
import time
import unittest
from unittest.mock import patch

import farm_expedition as trip


class ExpeditionTest(unittest.TestCase):
    def setUp(self):
        names = dict(p1="Host", p2="A", p3="B", p4="C")
        self.enterContext(patch.multiple(trip.crew, SAVE="farm", HOST="Host", SEATS={s: n for s, n in names.items() if s != "p1"}))
        self.enterContext(patch.object(trip.crew, "control_lock", return_value=nullcontext()))
        self.enterContext(patch.object(trip.crew, "STOP")).exists.return_value = False
        self.enterContext(patch.object(trip, "POLL", .002))
        self.enterContext(patch.object(trip.crew, "list_tools", return_value={}))
        self.enterContext(patch.object(trip.crew, "call", side_effect=self.call))
        self.enterContext(patch.object(trip.crew, "request", side_effect=lambda path: deepcopy(self.game)))
        self.enterContext(patch.object(trip.farm_actions, "_host", side_effect=lambda: deepcopy(self.frame)))
        self.enterContext(patch.object(trip.farm_actions, "submit", side_effect=self.submit))
        self.views = {s: dict(name=n, focused=True, busy=False, buttons=[], panels={}, map="Farm") for s, n in names.items()}
        self.frame = dict(save="farm", time=1000, control=dict(session="a", day=6, players=self.views),
                          routine=dict(id="grant", manual={}, updated=int(time.time()*1000), farm=dict(crops=[])))
        self.players = {s: dict(name=n, location="Farm", day=7, ready=True) for s, n in names.items()}
        self.game = dict(ready=True, day=7, time="10:00", saveFolder="farm",
                         players=[dict(id=s, active=True, state=p) for s,p in self.players.items()])
        self.view = self.views["p4"]
        self.route = self.view["route"] = dict(fare=500, limit=500, gold=500, unlocked=True, driver=True, ready=True,
                                               key=True, desert="DesertFestival", hasPick=True, pick=False, sword=True,
                                               hp=80, maxHp=100, stamina=40, space=1)
        self.actions, self.notes = [], []
        self.stop = Event()
        self.place("Cabin_4")

    def place(self, where):
        self.players["p4"]["location"] = self.view["map"] = where
        self.view["buttons"] = []
        self.route.update(x=1, y=2, step=None, target=None, back=None, backStep=None)
        if where == "BusStop":
            self.route.update(step="trip.bus", target=[5, 2])
        elif where == self.route["desert"]:
            self.route.update(step="trip.in", target=[6, 2], backStep="trip.return", back=[7, 2])
        elif where == "SkullCave":
            self.route.update(step="trip.door", target=[8, 2], backStep="trip.out", back=[9, 2])

    def offer(self, op, **fields):
        self.view["buttons"].append(dict(id=op, op=op, confirm=True, **fields))

    def call(self, seat, tool, **kw):
        self.assertEqual(seat, "p4")
        self.actions.append(tool)
        if tool == "travel_to":
            target = kw["location"]
            self.assertIn(target, ("BusStop", "Home"))
            self.actions[-1] = target
            self.place("Cabin_4" if target == "Home" else target)
            if target == "Home":
                self.frame["time"], self.game["time"] = 2200, "22:00"
        elif tool == "walk_to":
            self.route.update(x=kw["x"], y=kw["y"])
            point = [kw["x"], kw["y"]]
            self.assertIn(point, (self.route["target"], self.route["back"]))
            op = self.route["step"] if point == self.route["target"] else self.route["backStep"]
            self.view["buttons"] = []
            if op == "trip.door":
                self.offer("trip.pick")
                self.offer("festival.enterguard", noSupplies=True)
            else:
                self.offer(op)
        elif tool == "go_to_bed":
            self.players["p4"].update(menu="ReadyCheckDialog", inBed=True, sleep=True)
        else:
            self.assertIn(tool, ("think", "journal"))
        return "ok", True

    def submit(self, seat, ident, confirmed=False, *, read=None):
        self.assertEqual((seat, confirmed), ("p4", True))
        if read:
            read()
        self.actions.append(ident)
        if ident == "trip.pick":
            self.route["pick"] = True
            self.view["buttons"] = [dict(id="eat", op="festival.enterdelve", confirm=True, noSupplies=False)]
            self.offer("festival.enterdelve", noSupplies=True)
        elif ident.startswith("festival.enter"):
            self.view["panels"]["festival"] = dict(phase="SkullCave", status="已回到骷髅洞穴入口 · 挥镐 6 次")
            self.place("SkullCave")
        else:
            self.place({"trip.bus": self.route["desert"], "trip.in": "SkullCave",
                        "trip.out": self.route["desert"], "trip.return": "BusStop"}[ident])
        self.view["receipt"] = dict(request=ident, result="已开始本次操作")
        if read:
            read()
        return deepcopy(self.view["receipt"])

    def start(self, grant=None, mode="delve", fare=500):
        if grant is None:
            grant = trip.preview("p4", fare=fare, mode=mode)
        return trip.run("p4", fare=fare, mode=mode, expected=grant, stop=self.stop, report=self.notes.append)

    def test_cabin_to_festival_and_home(self):
        grant = trip.preview("p4", fare=500)
        self.assertEqual(self.actions, [])
        for text in ("P4", "500", "120 秒", "不放楼梯", "22:00", "日记"):
            self.assertIn(text, grant["text"])
        self.assertIn("就寝", self.start(grant))
        self.assertEqual([a for a in self.actions if a != "think"],
                         ["BusStop", "walk_to", "trip.bus", "walk_to", "trip.in", "walk_to",
                          "trip.pick", "festival.enterdelve", "walk_to", "trip.out", "walk_to",
                          "trip.return", "Home", "journal", "go_to_bed"])

    def test_locked_round_does_not_reacquire_or_sleep(self):
        grant = trip.preview("p4", fare=500)
        trip.crew.control_lock.side_effect = AssertionError("already locked")
        note = trip.run_locked(expected=grant, stop=self.stop, report=self.notes.append)
        self.assertIn("已回到小屋", note)
        self.assertNotIn("journal", self.actions)
        self.assertNotIn("go_to_bed", self.actions)
        self.assertEqual(self.actions[-1], "Home")

    def test_locked_stop_or_stale_raises(self):
        grant = trip.preview("p4", fare=500)
        self.stop.set()
        with self.assertRaisesRegex(RuntimeError, "停止"):
            trip.run_locked(expected=grant, stop=self.stop)
        with self.assertRaises(RuntimeError):
            trip.run_locked(expected={**grant, "day": 8})
        self.assertFalse(self.actions)

    def test_full_pack_visits_depot_twice_and_skips_bed_in_team(self):
        self.route.update(space=0)
        self.frame["depot"] = self.depot()
        stone = dict(id="(O)390", slot=7, count=2, quality=0, stamp="s", safe=True, name="Stone", displayName="Stone")
        self.frame["bags"] = [dict(name="C", items=[stone])]
        grant = trip.preview("p4", fare=500, store=True)
        self.assertIn("石头×2", grant["text"])

        def travel(seat, tool, **args):
            if tool == "travel_to" and args["location"] == "Farm":
                self.assertEqual(seat, "p4")
                self.actions.append("Farm")
                self.place("Farm")
                return "ok", True
            return self.call(seat, tool, **args)

        def visit(controller, *, returning=False):
            self.assertEqual(controller.seat, "p4")
            self.assertEqual(self.view["map"], "Farm")
            self.actions.append("unload" if returning else "prepare")
            self.route["space"] = 1

        trip.crew.call.side_effect = travel
        with patch.object(trip.outfit, "visit", side_effect=visit):
            trip.run_locked(expected=grant, report=self.notes.append)
        self.assertEqual([op for op in self.actions if op not in ("walk_to","think")],
                         ["Farm","prepare","BusStop","trip.bus","trip.in","trip.pick","festival.enterdelve",
                          "trip.out","trip.return","Farm","unload","Home"])

    def depot(self):
        self.frame["bags"] = [dict(name="C", items=[])]
        return dict(map="Farm", x=3, y=5, stamp="authorized", locked=False, items=[], space=12)

    def test_revoked_depot_blocks_paid_departure_even_without_cargo(self):
        self.frame["depot"] = self.depot()
        grant = trip.preview("p4", store=True, fare=500)

        def cancel(*args, **kwargs):
            result = self.call(*args, **kwargs)
            if args[1] == "walk_to":
                self.frame["depot"]["stamp"] = "replaced"
            return result

        trip.crew.call.side_effect = cancel
        with self.assertRaisesRegex(RuntimeError, "箱"):
            trip.run_locked(expected=grant, report=self.notes.append)
        self.assertNotIn("trip.bus", self.actions)

    def test_skip_depot_when_already_late_at_return(self):
        self.frame["depot"] = self.depot()
        grant = trip.preview("p4", store=True, fare=500)

        def late(*args, **kwargs):
            result = self.submit(*args, **kwargs)
            if args[1] == "trip.return":
                self.frame["time"], self.game["time"] = 2200, "22:00"
            return result

        trip.farm_actions.submit.side_effect = late
        trip.run_locked(expected=grant, report=self.notes.append)
        self.assertEqual(self.actions[-1], "Home")
        self.assertTrue(any("跳过卸货" in note for note in self.notes))

    def test_long_plan_pins_stack_and_cannot_increase_supplies(self):
        meal = dict(id="(O)403", slot=2, count=7, stamp="snack")
        stairs = dict(id="(BC)71", slot=4, count=10, stamp="ladder")
        self.route.update(foods=[meal], canEat=True, stairs=stairs, stairLimit=3)
        grant = trip.preview("p4", fare=500, mode="expedition", meal=True, stairs=True)
        self.assertFalse(self.actions)
        for text in ("480 秒", "120 镐", "72 剑", "野外零食", "4 份", "3 座", "12:00"):
            self.assertIn(text, grant["text"])
        self.assertIsNone(grant["depot"])
        self.route["stairLimit"] = 4
        with self.assertRaises(RuntimeError):
            trip.run_locked(expected=grant, report=self.notes.append)
        self.route["stairLimit"] = 3

        def offer_both(*args, **kwargs):
            result = self.submit(*args, **kwargs)
            if args[1] == "trip.pick":
                fields = dict(op="festival.enterexpedition", confirm=True, noSupplies=False)
                self.view["buttons"] = [
                    dict(fields, id="wrong-meal", food=dict(meal, stamp="swapped", limit=4), stairs=dict(stairs, limit=3)),
                    dict(fields, id="wrong-limit", food=dict(meal, limit=4), stairs=dict(stairs, limit=4)),
                    dict(fields, id="festival.enterexpedition", food=dict(meal, limit=4), stairs=dict(stairs, limit=3)),
                ]
            return result

        trip.farm_actions.submit.side_effect = offer_both
        trip.run_locked(expected=grant, report=self.notes.append)
        self.assertIn("festival.enterexpedition", self.actions)
        self.assertNotIn("wrong-limit", self.actions)
        self.assertNotIn("wrong-meal", self.actions)

    def test_no_unapproved_food_or_stairs_and_late_departure(self):
        for opts in (dict(meal=1), dict(store="yes"), dict(stairs=True), dict(meal=True),
                     dict(stairs=True, mode="expedition"), dict(store=True), dict(mode="nonexistent")):
            with self.assertRaises((RuntimeError, ValueError)):
                trip.preview("p4", fare=500, **opts)
        self.frame["time"] = 1200
        with self.assertRaises(RuntimeError):
            trip.preview("p4", fare=500, mode="expedition")
        self.assertFalse(self.actions)

    def test_guard_does_not_require_a_pick_or_force_bed_early(self):
        self.route.update(desert="Desert", hasPick=False, fare=0, limit=0)
        self.place("Farm")

        def early(*args, **kw):
            result = self.call(*args, **kw)
            if kw.get("location") == "Home":
                self.game["time"], self.frame["time"] = "15:00", 1500
                self.players["p1"].update(menu="ReadyCheckDialog", sleep=True)
            return result

        trip.crew.call.side_effect = early
        self.start(mode="guard", fare=0)
        self.assertNotIn("trip.pick", self.actions)
        self.assertIn("festival.enterguard", self.actions)
        self.assertIn("go_to_bed", self.actions)

    def test_validate_limits_and_gate_before_any_paid_action(self):
        for seat, opts in (("p1", {}), ("p4", dict(mode="expedition")), ("p4", dict(fare=True)),
                           ("p4", dict(fare=501)), ("p4", dict(fare=-1)), ("p4", {})):
            with self.assertRaises((ValueError, RuntimeError)):
                trip.preview(seat, **opts)
        for change in (dict(limit=499), dict(gold=499), dict(unlocked=False), dict(key=False), dict(sword=False), dict(hasPick=False),
                       dict(hp=50), dict(stamina=22), dict(space=0), dict(desert="IslandSouth")):
            with patch.dict(self.route, change), self.assertRaises(RuntimeError):
                trip.preview("p4", fare=500)
        self.assertFalse(self.actions)

    def test_reject_reused_or_changed_preview(self):
        grant = trip.preview("p4", fare=500)
        for stale in (dict(id="F7"), dict(day=8), dict(manual=5), dict(session="other"), dict(options={})):
            with self.assertRaises(RuntimeError):
                self.start({**grant, **stale})
        with self.assertRaises(RuntimeError):
            self.start(grant, mode="guard")
        self.view["receipt"] = dict(request="another", result="已开始")
        with self.assertRaises(RuntimeError):
            self.start(grant)
        self.assertFalse(self.actions)

    def test_team_manual_input_on_another_screen_stops_before_ticket(self):
        grant = trip.preview("p4", fare=500)
        def alter(*args, **kw):
            result = self.call(*args, **kw)
            if args[1] == "walk_to":
                self.frame["routine"]["manual"]["p2"] = 10
            return result
        trip.crew.call.side_effect = alter
        with self.assertRaisesRegex(RuntimeError, "接管"):
            trip.run_locked(expected=grant, team_manual={"p2": self.frame["routine"]["manual"].get("p2")}, report=self.notes.append)
        self.assertNotIn("trip.bus", self.actions)
        self.assertNotIn("go_to_bed", self.actions)

    def test_unrelated_seat_input_does_not_take_over_this_trip(self):
        grant = trip.preview("p4", fare=500)
        self.frame["routine"]["manual"]["p2"] = 10
        self.start(grant)
        self.assertIn("go_to_bed", self.actions)

    def test_manual_f7_and_focus_checked_before_purchase(self):
        for change in ("manual", "f7", "focus", "stop", "price"):
            self.setUp_trip_at_start()

            def alter(*args, **kw):
                result = self.call(*args, **kw)
                if args[1] == "walk_to":
                    if change == "manual":
                        self.frame["routine"]["manual"]["p4"] = 1
                    elif change == "f7":
                        self.frame["routine"]["id"] = "cancel"
                    elif change == "focus":
                        self.view["focused"] = False
                    elif change == "price":
                        self.route["fare"] += 1
                    else:
                        self.stop.set()
                return result

            trip.crew.call.side_effect = alter
            self.start()
            self.assertNotIn("trip.bus", self.actions)

    def setUp_trip_at_start(self):
        self.place("Farm")
        self.frame["routine"].update(id="grant", manual={})
        self.view["focused"] = True
        self.actions.clear()
        self.stop.clear()

    def test_refused_receipt_will_not_retry_or_enter(self):
        def refuse(*args, **kw):
            self.actions.append(args[1])
            return dict(request="x", result="未能购票")

        trip.farm_actions.submit.side_effect = refuse
        self.assertIn("未能购票", self.start())
        self.assertEqual(self.actions.count("trip.bus"), 1)
        self.assertNotIn("trip.in", self.actions)

    def test_does_not_wait_for_driver(self):
        self.route["driver"] = False
        self.assertIn("司机", self.start())
        self.assertNotIn("trip.bus", self.actions)

    def test_stop_during_paid_transition_cancels_only_our_active_command(self):
        polls = 0

        def read_frame():
            nonlocal polls
            if self.stop.is_set() and self.view["busy"]:
                polls += 1
                if polls >= 4:
                    self.view["buttons"] = [dict(id="play.stop", op="play.stop", confirm=False)]
            return deepcopy(self.frame)

        def stop_on_boarding(seat, ident, confirmed=False, *, read=None):
            if ident == "play.stop":
                self.assertEqual(seat, "p4")
                self.actions.append(ident)
                self.view["busy"] = False
                return dict(request="cancel", result="已停止本席输入")
            self.assertEqual(ident, "trip.bus")
            read()
            self.actions.append(ident)
            receipt = self.view["receipt"] = dict(request="issued", result="已开始乘车")
            self.view.update(busy=True, buttons=[])  # 回执所在帧会先清空所有按钮。
            self.stop.set()
            read()
            return receipt

        trip.farm_actions.submit.side_effect = stop_on_boarding
        trip.farm_actions._host.side_effect = read_frame
        self.start()
        self.assertEqual(self.actions[-2:], ["trip.bus", "play.stop"])

    def test_interrupted_run_does_not_resend_or_stop_another_request(self):
        def another_receipt(text):
            if self.actions and self.actions[-1] == "festival.enterdelve":
                self.view.update(busy=True, receipt=dict(request="new", result="另一操作"),
                                 buttons=[dict(op="play.stop", id="not-ours", confirm=False)])
                self.stop.set()

        grant = trip.preview("p4", fare=500)
        trip.run(**grant["options"], expected=grant, stop=self.stop, report=another_receipt)
        self.assertEqual(self.actions[-1], "festival.enterdelve")

    def test_combat_stop_is_immediate_and_no_automatic_exit(self):
        def stopped_in_mine(*args, **kwargs):
            result = self.submit(*args, **kwargs)
            if args[1] == "festival.enterdelve":
                self.view.update(busy=False, map="UndergroundMine121", stopped="本席输入已停止")
                self.view["panels"]["festival"] = dict(status="多人停手后怪物仍会攻击")
                self.stop.set()
            return result

        trip.farm_actions.submit.side_effect = stopped_in_mine
        self.assertIn("分屏停手", self.start())
        self.assertNotIn("trip.out", self.actions)
        self.assertNotIn("Home", self.actions)

    def test_live_floor_report_and_local_input_stop(self):
        frames = 0

        def active_mine():
            nonlocal frames
            if self.actions and self.actions[-1] == "festival.enterdelve":
                frames += 1
                self.view.update(map="UndergroundMine122", busy=True)
                self.view["panels"]["festival"] = dict(run=dict(op="delve", level=2), health=78)
                if frames == 3:
                    self.view.update(busy=False, stopped="本席输入已停止")
                if frames > 4:
                    self.fail("未及时报告停手")
            return deepcopy(self.frame)

        trip.farm_actions._host.side_effect = active_mine
        self.assertIn("接管", self.start())
        self.assertTrue(any("第 2 层" in line and "78" in line for line in self.notes))
        self.assertNotIn("trip.out", self.actions)

    def test_wait_through_fade_and_verify_stop_before_sleep(self):
        def fading(*args, **kwargs):
            result = self.submit(*args, **kwargs)
            if args[1] == "trip.bus":
                self.route["ready"] = False
                self.players["p4"]["night"] = "newDay:False fade:True sync:none"
                self.game["ready"] = False
            return result

        def state(path):
            result = deepcopy(self.game)
            if not self.game["ready"]:
                self.game["ready"] = True
            elif not self.route["ready"]:
                self.route["ready"] = True
                self.players["p4"].pop("night")
            return result

        def cancel(text):
            if "等待 22:00" in text:
                self.stop.set()

        trip.crew.request.side_effect = state
        trip.farm_actions.submit.side_effect = fading
        grant = trip.preview("p4", fare=500)
        trip.run(**grant["options"], expected=grant, stop=self.stop, report=cancel)
        self.assertIn("Home", self.actions)
        self.assertNotIn("journal", self.actions)
        self.assertNotIn("go_to_bed", self.actions)

    def test_late_at_cave_takes_the_return_bus_without_entering_the_mine(self):
        def late(*args, **kwargs):
            result = self.submit(*args, **kwargs)
            if args[1] == "trip.in":
                self.frame["time"], self.game["time"] = 1700, "17:00"
            return result

        trip.farm_actions.submit.side_effect = late
        self.start()
        self.assertNotIn("festival.enterdelve", self.actions)
        self.assertEqual(self.actions.count("trip.bus"), 1)
        self.assertIn("trip.return", self.actions)

    def test_cutoff_crossed_on_final_entry_read_still_gets_home(self):
        def late(*args, **kwargs):
            if args[1] == "festival.enterdelve":
                self.frame["time"], self.game["time"] = 1700, "17:00"
            return self.submit(*args, **kwargs)

        trip.farm_actions.submit.side_effect = late
        self.start()
        self.assertNotIn("festival.enterdelve", self.actions)
        self.assertIn("trip.return", self.actions)
        self.assertIn("Home", self.actions)

    def test_return_after_the_bag_filled_on_floor_three(self):
        # 四人实机首测 P2 在第 3 层包满提前撤离，不能沿用出发检查把返程挡住。
        self.route.update(desert="Desert", gold=1600, stamina=270, space=3)

        def packed(*args, **kwargs):
            result = self.submit(*args, **kwargs)
            if args[1] == "trip.bus":
                self.route["gold"] = 1100
            if args[1] == "festival.enterdelve":
                self.route.update(space=0, stamina=240)
                self.view["panels"]["festival"]["status"] = "已回到骷髅洞穴入口 · 请先腾出一个背包格 · 第 3 层，挥镐 15 次"
            return result

        trip.farm_actions.submit.side_effect = packed
        self.start()
        self.assertIn("go_to_bed", self.actions)
        self.assertTrue(any("第 3 层" in line and "15 次" in line for line in self.notes))
        for op in ("trip.bus", "festival.enterdelve", "trip.out", "trip.return", "Home"):
            self.assertEqual(self.actions.count(op), 1)
