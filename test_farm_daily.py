"""日常运行的授权、调度与换日。所有模型和游戏调用均在内存中替代。"""

import time
import unittest
from contextlib import nullcontext
from copy import deepcopy
from threading import Event
from unittest.mock import patch

import farm_daily as d


class DailyTest(unittest.TestCase):
    def setUp(self):
        names = dict(p2="A", p3="B")
        self.enterContext(
            patch.multiple(d.crew, SAVE="farm", HOST="H", SEATS=names, PLOTS=dict(p2=(1, 1, 5, 5), p3=(6, 1, 9, 5)))
        )
        people = {"p1": "H", **names}
        self.game = dict(
            day=5,
            ready=True,
            paused=False,
            frozen=False,
            saveFolder="farm",
            time="08:00",
            players=[
                dict(id=s, active=True, state=dict(name=n, day=5, location="Farm", energy=32, ready=True))
                for s, n in people.items()
            ],
        )
        self.views = {
            s: dict(name=n, map="Farm", focused=True, busy=False, worker=dict(x=1, y=1, space=3, water=12))
            for s, n in people.items()
        }
        self.crops = [dict(x=i, y=1, water=True, harvest=False) for i in (1, 2, 7)]
        self.frame = dict(
            save="farm",
            time=800,
            paused=False,
            control=dict(day=4, session="day1", players=self.views),
            routine=dict(
                id="link", manual={}, updated=int(time.time() * 1000), farm=dict(crops=self.crops, pets=0)
            ),
        )
        self.enterContext(patch.object(d.farm_actions, "_host", side_effect=lambda: deepcopy(self.frame)))
        self.enterContext(patch.object(d.crew, "request", side_effect=lambda path: deepcopy(self.game)))
        self.enterContext(patch.object(d.crew, "control_lock", return_value=nullcontext()))
        self.stop = Event()
        self.enterContext(patch.object(d.crew, "STOP")).exists.side_effect = self.stop.is_set
        self.enterContext(patch.object(d.crew, "list_tools", return_value={}))
        self.ask = self.enterContext(patch.object(d.farm_schedule, "prefer", return_value={}))
        self.call = self.enterContext(patch.object(d.crew, "call", return_value=("ok", True)))
        self.work = self.enterContext(patch.object(d.crew, "work_tiles", side_effect=self.do))
        self.done = []
        self.report = []
        self.enterContext(patch.object(d, "POLL", 0.001))

    def do(self, seat, action, tiles, **kw):
        self.done.append((seat, action, tiles[0]))
        if len(self.done) >= 3:
            self.stop.set()
        return dict(done=tiles, remaining=[], unknown=[], reason="")

    def season(self):
        self.crops.clear()
        self.frame["time"] = 1100
        self.frame["routine"]["farm"].update(
            day=5,
            season="spring",
            seed=dict(id="472", name="Parsnip Seeds", days=4, price=20),
            empty=[dict(x=i, y=1, wet=False) for i in (1, 7)],
        )
        for view in self.views.values():
            view["worker"].update(capacity=40, limit=100, gold=400, seeds=[])

    def test_growing_authorization_and_crew_budget(self):
        self.season()
        for opts in (
            dict(sow=1),
            dict(refill=1),
            dict(gold=1),
            dict(sow=True, gold=10000),
            dict(sow=True, gold=True),
        ):
            with self.assertRaises(ValueError):
                d.preview(["p2"], **opts)
        p = d.preview(["p2", "p3"], sow=True, gold=20)
        self.assertFalse(p["plans"]["p3"])
        self.assertEqual(p["plans"]["p2"][0]["qty"], 1)
        for kw in (dict(sow=True, gold=40), dict(sow=True, gold=20, refill=True), dict()):
            with self.assertRaises(RuntimeError):
                d.run(["p2", "p3"], expected=p, **kw)
        r = d._Round(p, self.stop, self.report.append)
        from concurrent.futures import ThreadPoolExecutor

        with (
            patch.object(d._Round, "perform", return_value="done") as submit,
            ThreadPoolExecutor(2) as pool,
            patch.object(self.stop, "wait"),
        ):
            players = d._load()[1]
            for i in range(2):
                r.begin_day(self.frame)
                r.work(pool, self.frame, players, False)
                self.assertEqual(r.budget, 0)
            submit.assert_called_once()
        self.call.assert_not_called()

    def test_recheck_interrupted_plant(self):
        self.season()
        worker = self.views["p2"]["worker"]
        worker.update(seeds=[dict(id="472", name="Parsnip Seeds", quality=0, slot=3, stack=2)])
        p = d.preview(["p2"], sow=True)
        r = d._Round(p, self.stop, self.report.append)
        r.begin_day(self.frame)
        task = p["plans"]["p2"][0]
        r.left["p2"] -= 1
        r.seen.add(d._key(task))
        self.call.return_value = (
            "Interrupted: your plant was stopped at Farm (1,2) before it finished, because B came into view.",
            True,
        )
        self.assertEqual(r.perform("p2", task), "sighting")
        self.call.return_value = ("Planted 0/1 tiles.", True)
        self.assertEqual(r.perform("p2", task), "unknown")
        worker["seeds"][0]["stack"] -= 1
        self.assertFalse(r.valid("p2", task))
        worker["seeds"][0]["stack"] += 1
        self.frame["routine"]["farm"]["empty"].clear()
        self.assertFalse(r.valid("p2", task))

    def test_crossing_two_helpers_while_planting(self):
        self.season()
        self.views["p2"]["worker"]["seeds"] = [dict(id="472", name="Parsnip Seeds", quality=0, slot=3, stack=2)]
        p = d.preview(["p2"], sow=True)
        r = d._Round(p, self.stop, self.report.append)
        r.begin_day(self.frame)
        from concurrent.futures import ThreadPoolExecutor

        with (
            patch.object(r, "perform", side_effect=["sighting", "sighting", "done"]) as submit,
            ThreadPoolExecutor(1) as pool,
            patch.object(self.stop, "wait"),
            patch.object(r, "fresh_after_interrupt", return_value=True) as fresh,
        ):
            r.work(pool, self.frame, d._load()[1], False)
            self.assertEqual(submit.call_count, 3)
            self.assertEqual(fresh.call_count, 2)
            self.assertEqual(r.counts["p2"]["sow"], 1)
            self.assertEqual(r.left["p2"], 5)

    def test_read_only(self):
        p = d.preview(["p2"])
        self.assertIn("P2", p["text"])
        self.assertEqual((p["day"], p["id"]), (5, "link"))
        self.call.assert_not_called()
        self.ask.assert_not_called()
        self.work.assert_not_called()

    def test_disallow_changes(self):
        for change in [dict(id="new"), dict(updated=10), dict(manual={"p2": 1})]:
            original = deepcopy(self.frame["routine"])
            p = d.preview(["p2"])
            self.frame["routine"].update(change)
            with self.assertRaises(RuntimeError):
                d.run(["p2"], expected=p)
            self.frame["routine"] = original
        self.call.assert_not_called()

    def test_control_changes(self):
        p = d.preview(["p2"])
        for opt in [dict(limit=9), dict(relay=True), dict(pets=True)]:
            with self.assertRaises(RuntimeError):
                d.run(["p2"], expected=p, **opt)
        with self.assertRaises(RuntimeError):
            d.run(["p2", "p3"], expected=p)
        self.call.assert_not_called()

    def test_reject_incorrect_settings(self):
        for seats, opts in [
            ([], {}),
            (["p1"], {}),
            (["p2", "p2"], {}),
            (["p2"], dict(days=29)),
            (["p2"], dict(days=True)),
            (["p2"], dict(limit=0)),
            (["p2"], dict(relay=1)),
        ]:
            with self.assertRaises(ValueError):
                d.run(seats, **opts)

    def test_day_mismatch_and_stale_frame(self):
        self.frame["control"]["day"] = 5
        with self.assertRaises(RuntimeError):
            d.preview(["p2"])
        self.frame["control"]["day"] = 4
        self.views["p2"]["name"] = "X"
        with self.assertRaises(RuntimeError):
            d.preview(["p2"])

    def test_model_cannot_outlive_f7(self):
        def revoked(*a, **kw):
            self.frame["routine"]["id"] = "f7"
            return {"p2": "water"}

        self.ask.side_effect = revoked
        d.run(["p2"], models=True, report=self.report.append)
        self.ask.assert_called_once()
        self.call.assert_not_called()
        self.work.assert_not_called()

    def test_one_action_per_tile(self):
        d.run(["p2", "p3"], report=self.report.append)
        self.assertCountEqual(
            self.done, [("p2", "water", [1, 1]), ("p2", "water", [2, 1]), ("p3", "water", [7, 1])]
        )
        self.ask.assert_not_called()

    def test_stop_after_think(self):
        def cancel(*args, **kw):
            self.stop.set()
            return "ok", True

        self.call.side_effect = cancel
        d.run(["p2"], report=self.report.append)
        self.work.assert_not_called()

    def test_manual_input_during_think_stops_all_assignments(self):
        def takeover(*args, **kw):
            self.frame["routine"]["manual"]["p2"] = 1
            return "ok", True

        self.call.side_effect = takeover
        message = d.run(["p2"], report=self.report.append)
        self.assertIn("接管", message)
        self.work.assert_not_called()

    def test_unknown_result_not_reassigned_or_replayed(self):
        self.crops[:] = self.crops[:1]
        self.work.side_effect = None
        self.work.return_value = dict(done=[], unknown=[[1, 1]], reason="no response")

        def log(message):
            self.report.append(message)
            if "当下无可派任务" in message:
                self.stop.set()

        d.run(["p2", "p3"], relay=True, report=log)
        self.work.assert_called_once()
        self.assertEqual(self.work.call_args.args[0], "p2")
        self.assertIn("未核实 1 项", self.report[-1])

    def test_specific_sighting_needs_fresh_tile_and_spare_budget(self):
        self.crops[:] = self.crops[:1]

        def log(message):
            if "当下无可派任务" in message:
                self.stop.set()

        for limit, still_dry, n in [(1, True, 1), (2, False, 1), (3, True, 2)]:
            with self.subTest(limit=limit, dry=still_dry):
                self.stop.clear()
                self.work.reset_mock()
                self.crops[0]["water"] = True

                def interrupted(*args, **kw):
                    self.crops[0]["water"] = still_dry
                    self.frame["routine"]["updated"] = int(time.time() * 1000) + 800
                    return dict(
                        done=[],
                        unknown=[[1, 1]],
                        reason="Interrupted: your use_tool was stopped at Farm (1,2) before it finished, because B came into view.",
                    )

                self.work.side_effect = interrupted
                d.run(["p2"], limit=limit, report=log)
                self.assertEqual(self.work.call_count, n)

    def test_team_limits_across_28_days_rotation_and_confirmation(self):
        import farm_expedition

        self.season()
        for s in ("p2", "p3"):
            self.views[s]["route"] = dict(
                ready=True,
                driver=True,
                key=True,
                sword=True,
                hasPick=True,
                hp=100,
                maxHp=100,
                stamina=240,
                space=6,
                fare=500,
                unlocked=True,
                desert="Desert",
                limit=500,
                gold=2000,
            )
            self.views[s]["neighbors"] = dict(
                people=[
                    dict(
                        name="Pierre",
                        label="Pierre",
                        map="SeedShop",
                        points=0,
                        talked=False,
                        given=0,
                        birthday=False,
                        gift=None,
                    )
                ]
            )
        life = dict(tickets=1000, visits=4, goal="mining")
        grant = d.preview(["p2", "p3"], life=life)
        with self.assertRaises(RuntimeError):
            d.run(["p2", "p3"], life=dict(life, tickets=1500), expected=grant)
        sent = []

        def preview(seat, **args):
            return dict(
                id="link",
                day=self.game["day"],
                manual=None,
                session=self.frame["control"]["session"],
                depot=None,
                price=500,
                seat=seat,
            )

        def go(*, expected, team_manual, **kw):
            self.assertEqual(team_manual, dict(p2=None, p3=None))
            sent.append((expected["day"], expected["seat"]))
            return "home"

        def close(text):
            if "当下无可派任务" in text:
                self.game["time"] = "22:00"

        def wake(g, h):
            day = self.game["day"] + 1
            self.game.update(day=day, time="11:00")
            for p in self.game["players"]:
                p["state"]["day"] = day
            self.frame["control"].update(day=day - 1, session=f"d{day}")

        with (
            patch.object(d.Night, "handle", side_effect=wake),
            patch.object(farm_expedition, "preview", side_effect=preview),
            patch.object(farm_expedition, "run_locked", side_effect=go),
            patch.object(d.farm_life, "visit", return_value="visit") as visits,
        ):
            summary = d.run(["p2", "p3"], life=life, days=28, expected=grant, report=close)
        self.assertEqual(sent, [(5, "p2"), (6, "p3")])
        self.assertEqual(visits.call_count, 4)
        self.assertEqual(self.game["day"], 33)
        self.assertIn("矿洞往返 2", summary)
        self.assertIn("走访 4", summary)
        self.assertFalse(self.call.called)

    def test_harvest_credit_and_farm_priority(self):
        from concurrent.futures import ThreadPoolExecutor

        self.season()
        self.views["p2"]["worker"]["hoe"] = True
        self.frame["routine"]["farm"]["tillable"] = [[1, 1, 1]]
        self.views["p2"]["neighbors"] = dict(
            people=[
                dict(
                    name="Pierre",
                    label="Pierre",
                    map="SeedShop",
                    points=0,
                    talked=False,
                    given=0,
                    birthday=False,
                    gift=None,
                )
            ]
        )
        grant = d.preview(["p2"], limit=1, till=True, life=dict(visits=1))
        r = d._Round(grant, self.stop, self.report.append)
        r.begin_day(self.frame)
        with (
            ThreadPoolExecutor(1) as pool,
            patch.object(r, "perform", return_value="done") as work,
            patch.object(d.farm_life, "visit") as visit,
            patch.object(self.stop, "wait"),
        ):
            r.work(pool, self.frame, d._load()[1], False)
            visit.assert_not_called()
            self.assertEqual(work.call_args.args[1]["action"], "till")
            self.assertEqual(r.remaining["visits"], 1)

    def test_own_fade_and_cross_day_block_but_not_teammate_walking_through_door(self):
        g, players = d._load()
        players["p2"]["night"] = "newDay:False fade:True sync:none"
        self.assertTrue(d._sync(self.frame, g, players, "p3"))
        self.assertFalse(d._sync(self.frame, g, players, "p2"))
        self.assertFalse(d._sync(self.frame, g, players))
        players["p2"]["day"] += 1
        self.assertFalse(d._sync(self.frame, g, players, "p3"))

    def test_new_day_waits_for_players_to_handle_system_notices(self):
        self.crops.clear()
        self.game["time"] = "22:00"

        def wake(g, h):
            self.game.update(day=6, time="06:00")
            for p in self.game["players"]:
                p["state"].update(day=6, menu="DialogueBox", night="newDay:False fade:False sync:started")
            self.frame["control"].update(day=5, session="day2")

        def log(msg):
            self.report.append(msg)
            if "换日等待" in msg:
                for p in self.game["players"]:
                    p["state"].update(menu=None, night=None)

        with patch.object(d.Night, "handle", side_effect=wake):
            result = d.run(["p2", "p3"], days=1, report=log)
        self.assertIn("已完成 1 天", result)
        self.assertEqual(sum("换日等待 P1、P2、P3" in x for x in self.report), 1)
        self.call.assert_not_called()

    def test_three_days_wait_for_fresh_read_and_end_before_fourth(self):
        self.crops[:] = self.crops[:1]
        self.work.side_effect = None
        self.work.return_value = dict(done=[[1, 1]], unknown=[])
        days = []

        def log(text):
            if "当下无可派任务" in text:
                self.game.update(time="22:00")

        def next_day(game, host):
            day = game["day"] + 1
            days.append(day)
            self.game.update(day=day, time="06:00")
            for p in self.game["players"]:
                p["state"]["day"] = day
            self.frame["control"].update(day=day - 1, session=f"d{day}")
            self.frame["routine"]["updated"] = 1

        def host():
            frame = deepcopy(self.frame)
            self.frame["routine"]["updated"] = int(time.time() * 1000)
            return frame

        d.farm_actions._host.side_effect = host
        with patch.object(d.Night, "handle", side_effect=next_day):
            result = d.run(["p2"], days=3, limit=1, report=log)
        self.assertIn("完成 3 天", result)
        self.assertEqual(days, [6, 7, 8])
        self.assertEqual([c.kwargs["day"] for c in self.work.call_args_list], [5, 6, 7])

    def test_verified_no_path_is_skipped_across_days(self):
        self.crops[:] = self.crops[:1]
        self.work.side_effect = None
        self.work.return_value = dict(
            done=[], unknown=[[1, 1]], reason="[partial · no_path] (1,1) skipped: No reachable tile next to (1,1)."
        )

        def log(text):
            if "当下无可派任务" in text:
                self.game["time"] = "22:00"

        def wake(game, host):
            day = game["day"] + 1
            self.game.update(day=day, time="06:00")
            self.frame["control"].update(day=day - 1, session=f"d{day}")
            for p in self.game["players"]:
                p["state"]["day"] = day

        with patch.object(d.Night, "handle", side_effect=wake):
            result = d.run(["p2"], days=2, report=log)
        self.work.assert_called_once()
        self.assertIn("无路可走", result)
        self.assertIn("[1, 1]", result)

    def test_pet_requires_ownership_and_nonzero_complete_receipt(self):
        self.crops.clear()
        self.frame["routine"]["farm"]["pets"] = 2
        me = self.views["p2"]["worker"]
        self.assertFalse(d.preview(["p2"], pets=True)["plans"]["p2"])
        me["canPet"] = True
        self.assertFalse(d.preview(["p2"])["plans"]["p2"])
        p = d.preview(["p2"], pets=True)
        r = d._Round(p, self.stop, self.report.append)
        r.begin_day(self.frame)
        task = p["plans"]["p2"][0]
        for count, expected in [("0 of 1", "unknown"), ("1 of 2", "unknown"), ("1 of 1", "done")]:
            self.call.return_value = (f"Pet {count} animal(s) in Farm.", True)
            self.assertEqual(r.perform("p2", task), expected)
        me["canPet"] = False
        self.call.reset_mock()
        self.assertEqual(r.perform("p2", task), "skipped")
        self.call.assert_not_called()

    def test_cli_preview_never_contacts_a_model_or_starts_a_round(self):
        with patch("builtins.print") as out, patch.object(d, "run") as run:
            d.main(["p2", "--days", "7", "--models", "--limit", "1"])
            self.assertIn("7 天", str(out.call_args_list))
            self.assertIn("可能计费", str(out.call_args_list))
            run.assert_not_called()
        self.ask.assert_not_called()
        self.call.assert_not_called()

    def test_parallel_log_preserves_all_seat_records(self):
        from concurrent.futures import ThreadPoolExecutor
        from pathlib import Path
        from tempfile import TemporaryDirectory

        with TemporaryDirectory() as folder, patch.object(d.crew, "ROOT", Path(folder)):
            with ThreadPoolExecutor(3) as pool:
                list(pool.map(lambda i: d.crew.log(f"p{2 + i % 3}", str(i)), range(150)))
            records = (Path(folder) / "crew.log").read_text("utf8").splitlines()
            self.assertCountEqual([s.split()[-1] for s in records], map(str, range(150)))

    def test_no_focus_after_start(self):
        def log(text):
            self.views["p1"]["focused"] = False

        self.crops.clear()
        result = d.run(["p2"], report=log)
        self.assertIn("失去焦点", result)
        self.call.assert_not_called()
