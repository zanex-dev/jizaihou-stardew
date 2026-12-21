"""单席和团队远征。临时目录投递原生作业，内存分屏模拟原版售票、过门和矿内事件。"""
from copy import deepcopy
import itertools
from unittest.mock import patch

import farm_expedition as trip
from test_farm_outfit import NativeFarm, item, stack


class ExpeditionTest(NativeFarm):
    def setUp(self):
        super().setUp()
        self.button_submit = trip.farm_actions.submit
        self.enterContext(patch.object(trip.farm_actions, "submit", side_effect=self.submit))
        self.place("Cabin_4")
        self.after_button = lambda op: None
        self.before_button = lambda op: None

    def place(self, where, tile=None):
        self.row["map"] = self.view["map"] = where
        self.view["buttons"] = []
        self.row["tile"] = tile or [1, 2]
        x, y = self.row["tile"]
        self.route.update(x=x, y=y, step=None, target=None, back=None, backStep=None)
        if where == "BusStop":
            self.route.update(step="trip.bus", target=[17,12])
        elif where == self.route["desert"]:
            self.route.update(step="trip.in", target=[6,2], backStep="trip.return", back=[18,28])
        elif where == "SkullCave":
            self.route.update(step="trip.door", target=[3,4], backStep="trip.out", back=[9,2])
        if tile and tile in (self.route["target"], self.route["back"]):
            op = self.route["step"] if tile == self.route["target"] else self.route["backStep"]
            if op == "trip.door":
                self.offer("trip.pick")
                self.offer("festival.enterguard", noSupplies=True)
            else:
                self.offer(op)

    def offer(self, op, **fields):
        self.view["buttons"].append(dict(id=op, op=op, confirm=True, **fields))

    def receive(self, job):
        op, args = job["op"], job["args"]
        if op in ("depot_take", "depot_store"):
            return super().receive(job)
        if op == "bedtime":
            self.assertTrue(self.night["due"])
            self.assertEqual((args["map"], args["tile"]), ("Cabin_4", self.row["world"]["bed"]))
            self.actions.append("bedtime")
            self.place(args["map"], args["tile"])
            self.row.update(menu="ReadyCheckDialog", sleep="waiting")
            self.publish(job, inBed=True, phase="waiting", answerSample=self.row["sample"]+1)
        else:
            self.assertIn(op, ("travel", "walk"))
            if op == "travel":
                target = args["map"]
                self.assertIn(target, ("BusStop", "Cabin_4", "Farm"))
                self.actions.append(target)
                if target == "Cabin_4":
                    self.assertEqual(args["tile"], self.row["world"]["entry"])
                    self.clock(2200)
            else:
                self.assertEqual(args["map"], self.row["map"])
                self.assertIn(args["tile"], (self.route["target"], self.route["back"]))
                self.actions.append("walk")
            self.place(args["map"], args["tile"])
            self.publish(job, ready=True)

    def submit(self, seat, ident, confirmed=False, *, read=None, team=None):
        self.assertEqual((seat, confirmed), ("p4", True))
        self.assertEqual(team, self.jobs[-1].get("team"))
        self.before_button(ident)
        if read:
            read()
        self.actions.append(ident)
        request = "request-"+str(len(self.actions))
        self.row["sample"] += 1
        if ident == "trip.pick":
            self.route["pick"] = True
            self.view["buttons"] = [dict(id="eat", op="festival.enterdelve", confirm=True, noSupplies=False)]
            self.offer("festival.enterdelve", noSupplies=True)
            phase, reason = "completed", "pick_selected"
        elif ident.startswith("festival.enter"):
            self.view["panels"]["festival"] = dict(phase="SkullCave", status="入口", returned=True,
                 exit=dict(op=ident.removeprefix("festival.enter"), level=3, strikes=6, eaten=0, placed=0))
            self.place("SkullCave")
            phase, reason = "started", "entering"
        else:
            self.place({"trip.bus": self.route["desert"], "trip.in": "SkullCave",
                        "trip.out": self.route["desert"], "trip.return": "BusStop"}[ident])
            if ident == "trip.bus":
                self.route["gold"] -= self.route["fare"]
            phase, reason = "submitted", "answer_sent" if ident in ("trip.bus", "trip.return") else "transition"
        self.view["receipt"] = dict(request=request, result="表示用の文言", op=ident, phase=phase, reason=reason)
        self.after_button(ident)
        result = deepcopy(self.view["receipt"])
        if read:
            read()
        return result

    def start(self, grant=None, mode="delve", fare=500):
        if grant is None:
            grant = trip.preview("p4", fare=fare, mode=mode)
        return trip.run("p4", fare=fare, mode=mode, expected=grant, stop=self.stop, report=self.notes.append)

    def test_cabin_to_festival_and_home(self):
        grant = trip.preview("p4", fare=500)
        self.assertEqual(self.actions, [])
        self.assertEqual(grant["day"], 0)
        for text in ("第 1 天", "P4", "500", "120 秒", "不放楼梯", "22:00", "日记"):
            self.assertIn(text, grant["text"])
        self.assertIn("就寝", self.start(grant))
        self.assertEqual(self.actions,
                         ["BusStop", "trip.bus", "walk", "trip.in", "walk", "trip.pick", "festival.enterdelve",
                          "walk", "trip.out", "walk", "trip.return", "Cabin_4", "bedtime"])
        self.assertTrue(any("完成了本次沙漠往返" in note for note in self.notes))
        self.assertTrue(all("team" not in j for j in self.jobs if j["op"] != "bedtime"))

    def test_locked_round_does_not_reacquire_or_sleep(self):
        grant = trip.preview("p4", fare=500)
        trip.crew.control_lock.side_effect = AssertionError("already locked")
        team = {"p2": 0, "p4": 0}
        note = trip.run_locked(expected=grant, stop=self.stop, report=self.notes.append, team_manual=team)
        self.assertIn("已回到小屋", note)
        self.assertNotIn("bedtime", self.actions)
        self.assertFalse(any("日记" in note for note in self.notes))
        self.assertEqual(self.actions[-1], "Cabin_4")
        self.assertTrue(all(j["team"] == team for j in self.jobs))

    def test_locked_stop_or_stale_raises(self):
        grant = trip.preview("p4", fare=500)
        self.stop.set()
        with self.assertRaisesRegex(RuntimeError, "停止"):
            trip.run_locked(expected=grant, stop=self.stop)
        with self.assertRaises(RuntimeError):
            trip.run_locked(expected={**grant, "day": 8})
        self.assertFalse(self.actions)

    def test_full_pack_visits_depot_twice_and_skips_bed_in_team(self):
        self.depot()
        self.bag.extend(item(s, "(T)1", "Tool", 1, safe=False, plain=False) for s in range(11))
        self.bag.append(item(11, "(O)390", "Stone", 2))
        self.pack()
        grant = trip.preview("p4", fare=500, store=True)
        self.assertIn("石头×2", grant["text"])
        def mined(op):
            if op == "festival.enterdelve":
                self.bag.append(item(11, "(O)380", "Iron", 6, stamp="iron"))
                self.pack()
        self.after_button = mined
        trip.run_locked(expected=grant, report=self.notes.append, team_manual={"p2": 0, "p4": 0})
        self.assertEqual([op for op in self.actions if op != "walk"],
                         ["Farm", ("depot_store", "(O)390", 2), "BusStop", "trip.bus", "trip.in", "trip.pick",
                          "festival.enterdelve", "trip.out", "trip.return", "Farm", ("depot_store", "(O)380", 6), "Cabin_4"])
        self.assertTrue(all(j["team"] == {"p2": 0, "p4": 0} for j in self.jobs))

    def test_revoked_depot_blocks_paid_departure_even_without_cargo(self):
        self.depot()
        grant = trip.preview("p4", store=True, fare=500)
        self.after = lambda job: self.chest.update(stamp="replaced")
        with self.assertRaisesRegex(RuntimeError, "箱"):
            trip.run_locked(expected=grant, report=self.notes.append)
        self.assertNotIn("trip.bus", self.actions)

    def test_skip_depot_when_already_late_at_return(self):
        self.depot()
        grant = trip.preview("p4", store=True, fare=500)
        self.after_button = lambda op: self.clock(2200) if op == "trip.return" else None
        result = trip.run_locked(expected=grant, report=self.notes.append)
        self.assertEqual(self.actions[-1], "trip.return")
        self.assertNotIn("bedtime", self.actions)
        self.assertIn("团队", result)
        self.assertTrue(any("跳过卸货" in note for note in self.notes))

    def test_single_late_return_bedtime_goes_from_busstop_without_any_unloading(self):
        self.depot()
        grant = trip.preview("p4", store=True, fare=500)
        self.after_button = lambda op: self.clock(2200) if op == "trip.return" else None
        note = trip.run(**grant["options"], expected=grant, stop=self.stop, report=self.notes.append)
        self.assertIn("就寝", note)
        self.assertEqual(self.actions[-2:], ["trip.return", "bedtime"])

    def test_long_plan_pins_stack_and_cannot_increase_supplies(self):
        meal = dict(id="(O)403", slot=2, count=7, stamp="snack")
        stairs = dict(id="(BC)71", slot=4, count=10, stamp="ladder")
        self.bag.extend([item(2, "(O)403", "Snack", 7, stamp="snack"), item(4, "(BC)71", "Stairs", 10, stamp="ladder")])
        self.pack()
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
        def early(job):
            if job["op"] == "travel" and job["args"]["map"] == "Cabin_4":
                self.clock(1500, waiting=True)
        self.after = early
        self.start(mode="guard", fare=0)
        self.assertNotIn("trip.pick", self.actions)
        self.assertIn("festival.enterguard", self.actions)
        self.assertIn("bedtime", self.actions)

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
        self.before_button = lambda op: self.frame["routine"]["manual"].update(p2=10)
        with self.assertRaisesRegex(RuntimeError, "接管"):
            trip.run_locked(expected=grant, team_manual={"p2": 0, "p4": 0}, report=self.notes.append)
        self.assertNotIn("trip.bus", self.actions)
        self.assertNotIn("bedtime", self.actions)

    def test_unrelated_seat_input_does_not_take_over_this_trip(self):
        grant = trip.preview("p4", fare=500)
        self.frame["routine"]["manual"]["p2"] = 10
        self.start(grant)
        self.assertIn("bedtime", self.actions)

    def test_manual_f7_and_focus_checked_before_purchase(self):
        for change in ("manual", "f7", "focus", "stop", "price", "identity", "driver", "gold"):
            with self.subTest(change):
                self.place("Farm")
                self.frame["routine"].update(id="grant", manual={"p2":0, "p4":0})
                self.view["focused"] = True
                self.row.update(manual=0, farmer="-20")
                self.route.update(fare=500, driver=True, gold=500)
                self.actions.clear()
                self.stop.clear()

                def alter(op):
                    self.assertEqual(op, "trip.bus")
                    if change == "manual":
                        self.frame["routine"]["manual"]["p4"] = self.row["manual"] = 1
                    elif change == "f7":
                        self.frame["routine"]["id"] = "cancel"
                    elif change == "focus":
                        self.view["focused"] = False
                    elif change == "price":
                        self.route["fare"] += 1
                    elif change == "driver":
                        self.route["driver"] = False
                    elif change == "identity":
                        self.row["farmer"] = "10"
                    elif change == "gold":
                        self.route["gold"] = 499
                    else:
                        self.stop.set()

                self.before_button = alter
                self.start()
                self.assertEqual(self.actions, ["BusStop"])

    def test_refused_receipt_will_not_retry_or_enter(self):
        def refuse(*args, **kw):
            self.actions.append(args[1])
            return dict(request="x", op="trip.bus", phase="rejected", reason="denied", result="已开始购票")
        trip.farm_actions.submit.side_effect = refuse
        self.assertIn("出行停止", self.start())
        self.assertEqual(self.actions.count("trip.bus"), 1)
        self.assertNotIn("trip.in", self.actions)

    def test_does_not_wait_for_driver(self):
        self.route["driver"] = False
        self.assertIn("司机", self.start())
        self.assertNotIn("trip.bus", self.actions)

    def test_stop_during_paid_transition_cancels_only_our_active_command(self):
        polls = 0
        def delayed():
            nonlocal polls
            if self.stop.is_set() and self.view["busy"]:
                polls += 1
                if polls >= 4:
                    self.view["buttons"] = [dict(id="play.stop", op="play.stop", confirm=False, target="issued")]

        def stop_on_boarding(seat, ident, confirmed=False, *, read=None, team=None):
            if ident == "play.stop":
                self.assertIsNone(team)
                self.assertEqual(seat, "p4")
                self.actions.append(ident)
                self.view.update(busy=False, activeRequest=None)
                return dict(request="cancel", op=ident, phase="cancelled", reason="stopped", target="issued")
            self.assertEqual(ident, "trip.bus")
            read()
            self.actions.append(ident)
            receipt = self.view["receipt"] = dict(request="issued", op=ident, phase="started", reason="ticket_open")
            self.view.update(busy=True, buttons=[], activeRequest="issued")
            self.stop.set()
            read()
            return receipt

        trip.farm_actions.submit.side_effect = stop_on_boarding
        self.observe = delayed
        self.start()
        self.assertEqual(self.actions[-2:], ["trip.bus", "play.stop"])

    def test_cancel_in_flight_travel_targets_only_original_job(self):
        def delayed(job):
            if job["kind"] == "job":
                self.assertEqual(job["op"], "travel")
                self.row.update(active=dict(job, status="running"), phase="busy", grants={})
                self.stop.set()
            else:
                self.assertEqual(job["kind"], "cancel")
                self.assertEqual(job["target"], self.jobs[0]["request"])
                self.assertNotEqual(job["request"], job["target"])
                self.row.update(active=None)
                self.publish(self.jobs[0], "cancelled")
        self.receive = delayed
        self.assertIn("停止", self.start())
        self.assertEqual([j["kind"] for j in self.jobs], ["job", "cancel"])
        self.assertFalse(self.actions)

    def test_ticket_and_stop_share_real_atomic_slot_with_walk(self):
        receive = self.receive
        team = {"p2":0, "p4":0}

        def step(job):
            if "kind" in job:
                return receive(job)
            self.assertTrue(job["confirmed"])
            if job["id"] == "trip.bus":
                target = job["request"]
                self.assertEqual((job["team"], job["routine"]), (team, "grant"))
                self.view.update(busy=True, activeRequest=target,
                                 buttons=[dict(id="cancel-token", op="play.stop", target=target, confirm=False)],
                                 receipt=dict(request=target, op="trip.bus", phase="started", reason="ticket_open"))
                self.stop.set()
            else:
                self.assertEqual(job["id"], "cancel-token")
                self.assertNotIn("team", job)
                self.assertEqual(self.view["activeRequest"], self.jobs[1]["request"])
                self.view.update(busy=False, activeRequest=None, buttons=[],
                                 receipt=dict(request=job["request"], op="play.stop", phase="cancelled",
                                              reason="stopped", target=self.jobs[1]["request"]))

        self.receive = step
        with patch.object(trip.farm_actions, "submit", self.button_submit):
            with self.assertRaisesRegex(RuntimeError, "已请求停止"):
                trip.run_locked(expected=trip.preview("p4", fare=500), team_manual=team, stop=self.stop, report=self.notes.append)
        self.assertEqual([j.get("id", j.get("op")) for j in self.jobs], ["travel", "trip.bus", "cancel-token"])
        self.assertEqual(len({j["request"] for j in self.jobs}), 3)
        self.assertFalse(self.view["busy"])
        self.assertFalse(self.slot.exists())

    def test_another_screen_takes_over_during_team_travel(self):
        def delayed(job):
            if job["kind"] == "job":
                self.row.update(active=dict(job, status="running"), phase="busy")
                self.frame["routine"]["manual"]["p2"] += 1
            else:
                self.assertEqual(job["target"], self.jobs[0]["request"])
                self.row.update(active=None)
                self.publish(self.jobs[0], "cancelled")
        self.receive = delayed
        with self.assertRaisesRegex(RuntimeError, "接管"):
            trip.run_locked(expected=trip.preview("p4", fare=500), team_manual={"p2":0, "p4":0},
                            stop=self.stop, report=self.notes.append)
        self.assertEqual([j["kind"] for j in self.jobs], ["job", "cancel"])
        self.assertFalse(self.actions)

    def test_interrupted_run_does_not_resend_or_stop_another_request(self):
        def another_receipt(text):
            if self.actions and self.actions[-1] == "festival.enterdelve":
                self.view.update(busy=True, activeRequest="new",
                                 buttons=[dict(op="play.stop", id="not-ours", confirm=False, target="new")])
                self.stop.set()

        grant = trip.preview("p4", fare=500)
        trip.run(**grant["options"], expected=grant, stop=self.stop, report=another_receipt)
        self.assertEqual(self.actions[-1], "festival.enterdelve")
        self.assertEqual(self.actions.count("festival.enterdelve"), 1)

    def test_combat_stop_is_immediate_and_no_automatic_exit(self):
        def stopped(op):
            if op == "festival.enterdelve":
                self.view.update(busy=False, map="UndergroundMine121", stopped="本席输入已停止")
                self.view["panels"]["festival"] = dict(status="多人停手后怪物仍会攻击")
                self.stop.set()
        self.after_button = stopped
        self.assertIn("分屏停手", self.start())
        self.assertNotIn("trip.out", self.actions)
        self.assertNotIn("Cabin_4", self.actions)

    def test_live_floor_report_and_local_input_stop(self):
        frames = 0
        def active_mine():
            nonlocal frames
            if self.actions and self.actions[-1] == "festival.enterdelve":
                frames += 1
                self.view.update(map="UndergroundMine122", busy=True, activeRequest=self.view["receipt"]["request"])
                self.view["panels"]["festival"] = dict(run=dict(op="delve", level=2), health=78)
                if frames >= 3:
                    self.view.update(busy=False, stopped="manual", activeRequest=None)
                if frames > 4:
                    self.fail("未及时报告停手")
        self.observe = active_mine
        self.assertIn("接管", self.start())
        self.assertTrue(any("第 2 层" in line and "78" in line for line in self.notes))
        self.assertNotIn("trip.out", self.actions)

    def test_wait_through_fade_and_verify_stop_before_sleep(self):
        n = 0
        def fading():
            nonlocal n
            if self.actions and self.actions[-1] == "trip.bus":
                n += 1
                self.route["ready"] = n > 4
        def cancel(text):
            if "等候 22:00" in text:
                self.stop.set()
        self.observe = fading
        grant = trip.preview("p4", fare=500)
        trip.run(**grant["options"], expected=grant, stop=self.stop, report=cancel)
        self.assertGreater(n, 4)
        self.assertIn("Cabin_4", self.actions)
        self.assertNotIn("bedtime", self.actions)
        self.assertNotIn("日记", self.notes)

    def test_late_at_cave_takes_the_return_bus_without_entering_the_mine(self):
        self.after_button = lambda op: self.clock(1700) if op == "trip.in" else None
        self.start()
        self.assertNotIn("festival.enterdelve", self.actions)
        self.assertEqual(self.actions.count("trip.bus"), 1)
        self.assertIn("trip.return", self.actions)

    def test_cutoff_crossed_on_final_entry_read_still_gets_home(self):
        self.before_button = lambda op: self.clock(1700) if op == "festival.enterdelve" else None
        self.start()
        self.assertNotIn("festival.enterdelve", self.actions)
        self.assertIn("trip.return", self.actions)
        self.assertIn("Cabin_4", self.actions)

    def test_return_after_the_bag_filled_on_floor_three(self):
        self.route.update(desert="Desert", gold=1600, stamina=270)
        def packed(op):
            if op == "festival.enterdelve":
                self.bag.extend(item(s, "(O)74", "Gem", 1) for s in range(12))
                self.pack()
                self.route.update(stamina=240)
                self.view["panels"]["festival"]["exit"]["strikes"] = 15
        self.after_button = packed
        self.start()
        self.assertIn("bedtime", self.actions)
        self.assertTrue(any("第 3 层" in line and "15 次" in line for line in self.notes))
        for op in ("trip.bus", "festival.enterdelve", "trip.out", "trip.return", "Cabin_4"):
            self.assertEqual(self.actions.count(op), 1)

    def test_door_text_alone_does_not_authorize_return(self):
        def missing_exit(op):
            if op == "festival.enterdelve":
                self.view["panels"]["festival"].update(status="已回到骷髅洞穴入口", returned=False, exit=None)
                self.view["stopped"] = "interrupted"
        self.after_button = missing_exit
        self.start()
        self.assertNotIn("trip.out", self.actions)
        self.assertNotIn("Cabin_4", self.actions)

    def test_other_operation_exit_does_not_authorize_return(self):
        def wrong_exit(op):
            if op == "festival.enterdelve":
                self.view["panels"]["festival"]["exit"]["op"] = "guard"
        self.after_button = wrong_exit
        self.assertIn("洞口记录", self.start())
        self.assertNotIn("trip.out", self.actions)

    def test_unconfirmed_food_use_does_not_unlock_return(self):
        self.bag.append(item(2, "(O)403", "Snack", 4))
        self.pack()
        def food(op):
            if op == "trip.pick":
                self.offer("festival.enterdelve", noSupplies=False, food=dict(stack(self.bag[0]), limit=2))
            if op == "festival.enterdelve":
                self.view["panels"]["festival"]["exit"]["eaten"] = 1
        self.after_button = food
        grant = trip.preview("p4", fare=500, meal=True)
        note = trip.run(**grant["options"], expected=grant, stop=self.stop, report=self.notes.append)
        self.assertIn("原堆余量", note)
        self.assertNotIn("trip.out", self.actions)

    def test_answer_sent_without_arrival_cannot_start_another_leg(self):
        self.after_button = lambda op: self.place("BusStop", [17,12]) if op == "trip.bus" else None
        with patch.object(trip.time, "monotonic", side_effect=itertools.count(step=50)):
            self.assertIn("未核实到达", self.start())
        self.assertEqual(self.actions, ["BusStop", "trip.bus"])

    def test_fare_delta_must_match_the_quote_even_after_arrival(self):
        self.after_button = lambda op: self.route.update(gold=499) if op == "trip.bus" else None
        self.assertIn("余额", self.start())
        self.assertEqual(self.actions, ["BusStop", "trip.bus"])

    def test_invalid_walk_evidence_is_not_retried(self):
        self.after = lambda job: self.row["receipts"][-1]["evidence"].update(ready=False)
        self.assertIn("未重试", self.start())
        self.assertEqual(self.actions, ["BusStop"])
        self.assertEqual(len(self.jobs), 1)
