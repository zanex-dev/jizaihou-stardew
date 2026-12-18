"""只用三席快照和模拟指令验证返程，不读写正式控制标记。"""
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier, Event
import unittest
from unittest.mock import patch

import farm_crew as crew
from farm_night import Night, due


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
