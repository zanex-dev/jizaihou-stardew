"""只用分屏快照和模拟指令验证返程，不读写正式控制标记。"""
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier, Event
import unittest
from unittest.mock import patch

import farm_crew as crew
from farm_night import Night, daily_due, due


class NightTest(unittest.TestCase):
    def setUp(self):
        self.host = {"name": "host"}
        self.p2 = {"name": "Codex", "location": "Farm"}
        self.p3 = {"name": "Gemini", "location": "Cabin_02"}
        self.state = dict(day=3, time="22:00", ready=True, saveFolder="offline",
                          players=[dict(id=f"p{i}", active=True, state=p)
                                   for i, p in enumerate([self.host, self.p2, self.p3], 1)])
        self.enterContext(patch.multiple(crew, SAVE="offline", HOST="host"))
        self.stop = self.enterContext(patch.object(crew, "STOP"))
        self.stop.exists.return_value = False
        self.read = self.enterContext(patch.object(crew, "request", return_value=self.state))
        self.action = self.enterContext(patch.object(crew, "call", return_value=("ok", True)))
        self.night = Night()
        self.addCleanup(self.join_workers)
        self.addCleanup(self.night.close)

    def join_workers(self):
        for worker in self.night._workers:
            worker.join(3)
            self.assertFalse(worker.is_alive())

    def tools(self, seat):
        return [c.args[1] for c in self.action.call_args_list if c.args[0] == seat]

    def test_daily_only_authorized_online_helpers_and_real_summary(self):
        self.enterContext(patch.dict(crew.SEATS, {"p4": "Helper"}))
        p4 = dict(name="Helper", location="Farm", day=3, ready=True)
        self.state["players"].append(dict(id="p4", active=True, state=p4))
        summaries = {"p2": "别人的工作"}
        steps = []

        def read(path):
            steps.append(path)
            return self.state

        def authorized(seat, day):
            steps.append((seat, day))
            return True

        def act(seat, tool, **args):
            steps.append(tool)
            if tool == "travel_to":
                p4["location"] = "Cabin_03"
                summaries["p4"] = "次日计划"
            return "ok", True

        self.read.side_effect, self.action.side_effect = read, act
        self.night = Night(allowed=("p1", "p4", "p4", "unknown"), authorized=authorized, summaries=summaries)
        summaries["p4"] = "今天浇了 3 格地"
        self.assertFalse(self.night.busy)
        self.assertTrue(self.night.handle(self.state, self.host))
        self.join_workers()
        self.assertFalse(self.night.busy)
        self.assertTrue(self.night.handle(self.state, self.host))
        self.join_workers()
        work = ["think", "travel_to", "think", "journal", "go_to_bed"]
        self.assertEqual(steps, [step for tool in work
                                 for step in ("/api/state", ("p4", 3), tool)])
        self.assertEqual(self.tools("p4"), work)
        for index in (0, 2):
            text = self.action.call_args_list[index].kwargs["text"]
            self.assertTrue(text.isascii())
            self.assertEqual(text.count("."), 2)
        diary = self.action.call_args_list[3].kwargs
        self.assertIn("今天浇了 3 格地", diary["diary"])
        self.assertIn("Cabin_03", diary["diary"])
        self.assertNotIn("别人的工作", diary["diary"])
        self.assertNotIn("次日计划", diary["diary"])
        self.assertTrue(diary["plan"].startswith("## Today\n"))
        self.assertEqual(diary["plan"].count("## "), 1)
        self.assertNotIn("day", diary)

    def test_daily_empty_or_offline_allowlist_never_means_all(self):
        for allowed in ((), ("p1",), ("p4",)):
            self.night = Night(allowed=allowed, authorized=lambda seat, day: True)
            self.night.handle(self.state, self.host)
            self.join_workers()
            self.assertFalse(self.night.busy)
        self.read.assert_not_called()
        self.action.assert_not_called()

    def test_daily_early_bedtime_distinguishes_festival_ready_check(self):
        early = {"time": "15:00"}
        waiting = {"menu": "ReadyCheckDialog"}
        self.assertFalse(daily_due(early, waiting))
        self.assertTrue(due(early, waiting))
        self.assertTrue(daily_due(early, dict(waiting, sleep="1/4")))
        self.assertTrue(daily_due(early, dict(waiting, inBed=True)))
        self.assertFalse(daily_due(early, dict(inBed=True, sleep="1/4")))
        self.assertTrue(daily_due({"time": "22:00"}, waiting))
        # 过了收工时间，二次读取发现是节庆或别的准备框，仍不能提交。
        self.host.update(waiting)
        self.night = Night(allowed=("p3",), authorized=lambda seat, day: True)
        self.assertTrue(self.night.handle(self.state, dict(self.host, sleep="1/4")))
        self.join_workers()
        self.action.assert_not_called()

    def test_daily_mcp_date_is_a_positive_integer_even_on_reread(self):
        self.state["day"] = 1
        for value in (None, False, True, 0, -1, 1.0, "1"):
            for first in (True, False):
                with self.subTest(value=value, first=first):
                    bad = dict(self.state, day=value)
                    self.night = Night(allowed=("p2",), authorized=lambda seat, day: True)
                    self.read.return_value = self.state if first else bad
                    self.night.handle(bad if first else self.state, self.host)
                    self.join_workers()
                    self.action.assert_not_called()

    def test_daily_never_closes_menus_or_returns_from_danger(self):
        for change in (dict(menu="GameMenu"), dict(menu="ReadyCheckDialog"), dict(dialogue="NPC"),
                       dict(location="UndergroundMine127"), dict(location="Mine"), dict(location="SkullCave"),
                       dict(location="VolcanoDungeon4"), dict(location=""), dict(minigame="Darts"),
                       dict(ready=False), dict(day=4), dict(night="newDay:True fade:True sync:started")):
            with self.subTest(change=change), patch.dict(self.p2, change):
                self.night = Night(allowed=("p2",), authorized=lambda seat, day: True)
                self.night.handle(self.state, self.host)
                self.join_workers()
                self.action.assert_not_called()
        for target, change in ((self.state, dict(eventUp=True)), (self.state, dict(festival=True)),
                               (self.host, dict(menu="ShopMenu")), (self.host, dict(dialogue="NPC"))):
            with self.subTest(change=change), patch.dict(target, change):
                self.night = Night(allowed=("p2",), authorized=lambda seat, day: True)
                self.night.handle(self.state, self.host)
                self.join_workers()
                self.action.assert_not_called()
        self.host["menu"] = "ReadyCheckDialog"
        self.state["time"] = "19:30"
        self.night = Night(allowed=("p3",), authorized=lambda seat, day: True)
        # 节庆入场也用 ReadyCheckDialog，不能误当房主在等睡觉，或耗掉当晚名额。
        self.night.handle(self.state, self.host)
        self.join_workers()
        self.action.assert_not_called()
        self.host["sleep"] = "1/4"
        self.night.handle(self.state, self.host)
        self.join_workers()
        self.assertEqual(self.tools("p3"), ["think", "journal", "go_to_bed"])
        self.assertFalse(self.tools("p1"))

    def test_daily_permission_rechecked_at_each_step_even_after_close(self):
        work = ["think", "travel_to", "think", "journal", "go_to_bed"]
        for count in range(len(work)):
            with self.subTest(count=count):
                decisions = iter([True] * count + [False])
                self.action.reset_mock()
                self.night = Night(allowed=("p2",), authorized=lambda seat, day: next(decisions))
                self.night.handle(self.state, self.host)
                self.join_workers()
                self.assertEqual(self.tools("p2"), work[:count])

        def close(seat, day):
            self.night.close()
            return True

        self.action.reset_mock()
        self.night = Night(allowed=("p2",), authorized=close)
        self.night.handle(self.state, self.host)
        self.join_workers()
        self.action.assert_not_called()

    def test_confirmed_trip_waits_for_cabin_fade_without_repeating_travel(self):
        def act(seat, tool, **args):
            if tool == "travel_to":
                self.p2.update(location="Cabin", night="newDay:False fade:True sync:none")
            return "ok", True

        self.action.side_effect = act
        self.night = Night(allowed=("p2",), authorized=lambda seat, day: True)
        with patch("farm_night.time.sleep", side_effect=lambda _: self.p2.pop("night")) as wait:
            self.night.handle(self.state, self.host)
            self.join_workers()
            wait.assert_called_once()
        self.assertEqual(self.tools("p2"), ["think", "travel_to", "think", "journal", "go_to_bed"])

    def test_stop_during_cabin_fade_prevents_bed_and_journal(self):
        def act(seat, tool, **args):
            if tool == "travel_to":
                self.p2.update(location="Cabin", night="newDay:False fade:True sync:none")
            return "ok", True
        self.action.side_effect = act
        self.night = Night(allowed=("p2",), authorized=lambda seat, day: True)
        with patch("farm_night.time.sleep", side_effect=lambda _: self.night.close()):
            self.night.handle(self.state, self.host)
            self.join_workers()
        self.assertEqual(self.tools("p2"), ["think", "travel_to"])

    def test_daily_new_dialogue_between_steps_ends_the_trip(self):
        work = ["think", "travel_to", "think", "journal", "go_to_bed"]
        for stop_at in ("think", "travel_to", "journal"):
            with self.subTest(stop_at=stop_at), patch.dict(self.p2):
                def act(seat, tool, **args):
                    if tool == stop_at:
                        self.p2["menu"] = "DialogueBox"
                    return "ok", True

                self.action.reset_mock()
                self.action.side_effect = act
                self.night = Night(allowed=("p2",), authorized=lambda seat, day: True)
                self.night.handle(self.state, self.host)
                self.join_workers()
                self.assertEqual(self.tools("p2"), work[:work.index(stop_at)+1])

    def test_daily_think_failure_stops_only_that_seat(self):
        for failed in (1, 2):
            with self.subTest(failed=failed), patch("builtins.print"):
                def act(seat, tool, **args):
                    if seat == "p2" and tool == "think" and self.tools("p2").count("think") == failed:
                        return "think rejected", False
                    return "ok", True

                self.action.reset_mock()
                self.action.side_effect = act
                self.night = Night(allowed=("p2", "p3"), authorized=lambda seat, day: True)
                self.night.handle(self.state, self.host)
                self.join_workers()
                self.assertEqual(self.tools("p2"), ["think"] if failed == 1 else ["think", "travel_to", "think"])
                self.assertEqual(self.tools("p3"), ["think", "journal", "go_to_bed"])

    def test_daily_rechecks_location_after_think(self):
        def act(seat, tool, **args):
            self.p2["location"] = "Cabin_01"
            return "ok", True

        self.action.side_effect = act
        self.night = Night(allowed=("p2",), authorized=lambda seat, day: True)
        self.night.handle(self.state, self.host)
        self.join_workers()
        self.assertEqual(self.tools("p2"), ["think"])

    def test_daily_failed_trip_is_not_repeated_by_the_bed_tool(self):
        self.action.side_effect = lambda seat, tool, **args: ("path blocked", False) if tool == "travel_to" else ("ok", True)
        self.night = Night(allowed=("p2",), authorized=lambda seat, day: True)
        with patch("builtins.print"):
            self.night.handle(self.state, self.host)
            self.join_workers()
        self.assertEqual(self.tools("p2"), ["think", "travel_to"])

    def test_daily_busy_tracks_old_worker_and_day_change_invalidates_late_read(self):
        entered, release = Event(), Event()
        self.addCleanup(release.set)

        def delayed(path):
            entered.set()
            release.wait(3)
            return self.state

        self.read.side_effect = delayed
        self.night = Night(allowed=("p2",), authorized=lambda seat, day: True)
        self.night.handle(self.state, self.host)
        self.assertTrue(entered.wait(2))
        self.assertTrue(self.night.busy)
        self.assertFalse(self.night.handle(dict(self.state, day=4, time="06:00"), self.host))
        self.assertTrue(self.night.busy)
        release.set()
        self.join_workers()
        self.assertFalse(self.night.busy)
        self.action.assert_not_called()

    def test_daily_morning_sync_does_not_consume_the_next_evening(self):
        self.state.update(day=4, time="06:00")
        self.host.update(menu="ReadyCheckDialog", inBed=True)
        self.p2["night"] = "newDay:True fade:True sync:started"
        self.night = Night(allowed=("p3",), authorized=lambda seat, day: True)
        self.assertTrue(self.night.handle(self.state, self.host))
        self.join_workers()
        self.action.assert_not_called()
        self.host.pop("menu")
        self.p2.pop("night")
        self.assertFalse(self.night.handle(self.state, self.host))
        self.state["time"] = "22:10"
        self.assertTrue(self.night.handle(self.state, self.host))
        self.join_workers()
        self.assertEqual(self.tools("p3"), ["think", "journal", "go_to_bed"])

    def test_assist_missing_day_between_polls_does_not_repeat_the_trip(self):
        self.night.handle(self.state, self.host)
        self.join_workers()
        self.night.handle(dict(self.state, day=None), self.host)
        self.night.handle(self.state, self.host)
        self.join_workers()
        self.assertEqual(self.tools("p2"), ["travel_to", "journal", "go_to_bed"])
        self.assertEqual(self.tools("p3"), ["journal", "go_to_bed"])

    def test_daily_blocked_bed_does_not_disappear_when_next_night_arrives(self):
        entered, release = Event(), Event()
        self.addCleanup(release.set)

        def act(seat, tool, **args):
            if tool == "go_to_bed":
                entered.set()
                release.wait(3)
            return "ok", True

        self.action.side_effect = act
        self.night = Night(allowed=("p3",), authorized=lambda seat, day: True)
        self.night.handle(self.state, self.host)
        self.assertTrue(entered.wait(2))
        self.state["day"] += 1
        self.assertTrue(self.night.handle(self.state, self.host))
        self.assertTrue(self.night.busy)
        self.assertEqual(self.tools("p3"), ["think", "journal", "go_to_bed"])
        release.set()
        self.join_workers()
        self.assertFalse(self.night.busy)
        self.night.handle(self.state, self.host)
        self.join_workers()
        self.assertEqual(self.tools("p3"), ["think", "journal", "go_to_bed"] * 2)

    def test_threshold_and_morning_in_bed(self):
        for clock in ("06:00", "6:10", "09:10", "21:50"):
            self.assertFalse(due({"time": clock}, {"inBed": True, "menu": "DialogueBox"}))
        self.assertTrue(due({"time": "22:00"}, {}))
        self.assertTrue(due({"time": "25:50"}, {}))
        self.assertTrue(due({"time": "17:30"}, {"menu": "ReadyCheckDialog"}))
        self.assertFalse(self.night.handle(dict(self.state, time="06:00"), self.host))
        self.read.assert_not_called()

    def test_each_seat_once_even_if_bed_blocks_and_handlers_race(self):
        ready = Barrier(3)
        release = Event()
        self.addCleanup(release.set)

        def act(seat, tool, **args):
            if tool == "travel_to":
                self.p2["location"] = "Cabin_01"
            if tool == "go_to_bed":
                ready.wait(3)
                release.wait(3)
            return "ok", True

        self.action.side_effect = act
        with ThreadPoolExecutor(2) as pool:
            calls = [pool.submit(self.night.handle, self.state, self.host) for _ in range(2)]
            self.assertTrue(all(f.result(timeout=2) for f in calls))
        ready.wait(3)
        self.assertTrue(self.night.handle(self.state, self.host))
        self.assertEqual(self.tools("p2"), ["travel_to", "journal", "go_to_bed"])
        self.assertEqual(self.tools("p3"), ["journal", "go_to_bed"])
        self.assertFalse(self.tools("p1"))
        for call in self.action.call_args_list:
            if call.args[1] == "travel_to":
                self.assertEqual(call.kwargs["location"], "Home")
            if call.args[1] == "journal":
                self.assertIn("Cabin_0" + ("1" if call.args[0] == "p2" else "2"), call.kwargs["diary"])
                self.assertEqual(len(call.kwargs["plan"].split("## ")), 2)
                self.assertTrue(call.kwargs["plan"].startswith("## Today\n"))
                self.assertNotIn("day", call.kwargs)
        self.assertTrue(all(c.args == ("/api/state",) for c in self.read.call_args_list))
        release.set()

    def test_early_sleep_skips_ready_seat_then_resets_next_day(self):
        self.state["time"] = "16:00"
        self.host["menu"] = self.p2["menu"] = "ReadyCheckDialog"
        self.assertTrue(self.night.handle(self.state, self.host))
        self.join_workers()
        self.assertFalse(self.tools("p2"))
        self.assertEqual(self.tools("p3"), ["journal", "go_to_bed"])
        self.host.pop("menu")
        self.assertTrue(self.night.handle(self.state, self.host))
        self.state.update(day=4, time="06:00")
        self.assertFalse(self.night.handle(self.state, self.host))
        self.state["time"] = "22:00"
        self.assertTrue(self.night.handle(self.state, self.host))
        self.join_workers()
        self.assertEqual(self.tools("p3"), ["journal", "go_to_bed"] * 2)

    def test_different_save_day_or_stopped_snapshot_makes_no_calls(self):
        for changed in (dict(saveFolder="elsewhere"), dict(day=4), dict(stopNow=True),
                        dict(ready=False), dict(paused=True), dict(frozen=True), dict(players=[])):
            with self.subTest(changed=changed), patch("builtins.print"):
                self.read.return_value = dict(self.state, **changed)
                self.night = Night()
                self.assertTrue(self.night.handle(self.state, self.host))
                self.join_workers()
                self.action.assert_not_called()

    def test_close_during_state_read_prevents_late_action(self):
        def read(path):
            self.night.close()
            return self.state

        self.read.side_effect = read
        self.night.handle(self.state, self.host)
        self.join_workers()
        self.read.assert_called()
        self.action.assert_not_called()

    def test_recheck_after_journal(self):
        self.p2["name"] = "Another player"
        for cancel in (lambda: self.stop.exists.configure_mock(return_value=True),
                       lambda: self.night.close(), lambda: self.state.update(day=4)):
            with self.subTest(cancel=cancel):
                self.night = Night()
                self.stop.exists.return_value = False
                self.action.reset_mock()

                def act(*args, **kwargs):
                    cancel()
                    return "ok", True

                self.action.side_effect = act
                self.assertTrue(self.night.handle(self.state, self.host))
                self.join_workers()
                self.assertEqual(self.tools("p3"), ["journal"])
                self.assertFalse(self.tools("p2"))

    def test_failed_journal_is_reported_and_other_seat_sleeps(self):
        def act(seat, tool, **args):
            if seat == "p2" and tool == "journal":
                return "journal rejected", False
            return "ok", True

        self.action.side_effect = act
        with patch("builtins.print") as report:
            self.night.handle(self.state, self.host)
            self.join_workers()
            self.assertIn("journal rejected", str(report.call_args))
        self.assertEqual(self.tools("p2"), ["travel_to", "journal"])
        self.assertEqual(self.tools("p3"), ["journal", "go_to_bed"])

    def test_travel_denial_keeps_actual_location_and_reports_bed_refusal(self):
        self.p3.update(inBed=True, night=True)

        def act(seat, tool, **args):
            if tool == "travel_to":
                return "path blocked", False
            if tool == "go_to_bed":
                return "missing earlier journal", False
            return "ok", True

        self.action.side_effect = act
        with patch("builtins.print") as report:
            self.night.handle(self.state, self.host)
            self.join_workers()
            self.assertIn("path blocked", str(report.call_args_list))
            self.assertIn("missing earlier journal", str(report.call_args_list))
        self.assertEqual(self.tools("p2"), ["travel_to", "journal", "go_to_bed"])
        self.assertIn("Farm", self.action.call_args_list[1].kwargs["diary"])
        self.assertFalse(self.tools("p3"))
