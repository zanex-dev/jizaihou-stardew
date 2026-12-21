"""日常授权、派工和换日。临时目录接收原生作业，游戏帧和模型均离线模拟。"""

from concurrent.futures import Future, ThreadPoolExecutor, wait
from contextlib import nullcontext
from copy import deepcopy
import json
from pathlib import Path
import tempfile
from threading import Event, Lock
import time
import unittest
from unittest.mock import patch

import farm_daily as d
import farm_expedition
import farm_gateway as gateway
from farm_panel import Daily
from farm_schedule import prefer
import farm_tasks


def item(slot, ident, count, stamp):
    return dict(slot=slot, id=ident, count=count, stamp=stamp, name="同名", displayName="同名",
                quality=0, safe=True, plain=True, maxStack=999)


class DailyTest(unittest.TestCase):
    def setUp(self):
        names = dict(p2="A", p3="B")
        plots = dict(p2=(1, 1, 5, 5), p3=(6, 1, 9, 5))
        self.enterContext(patch.multiple(d.crew, SAVE="farm", HOST="H", SEATS=names, PLOTS=plots))
        self.enterContext(patch.object(d.farm_actions, "SEATS", ("p1", *names)))
        self.enterContext(patch.object(d.crew, "control_lock", return_value=nullcontext()))
        self.enterContext(patch("http.client.HTTPConnection.request", side_effect=AssertionError("旧服务")))
        self.enterContext(patch.object(d, "POLL", .001))
        self.stop = Event()
        self.enterContext(patch.object(d.crew, "STOP")).exists.side_effect = self.stop.is_set
        self.ask = self.enterContext(patch.object(d.farm_schedule, "prefer", return_value={}))
        self.work = self.enterContext(patch.object(d.crew, "work_tiles", wraps=d.crew.work_tiles))
        self.report, self.jobs = [], []
        self.result = lambda job: "done"
        self.after = lambda job, receipt: None
        self.lock = Lock()
        self.enterContext(patch.object(time, "time", return_value=1000))
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(d.crew, "ROOT", self.root))
        self.enterContext(patch.object(tempfile, "tempdir", str(self.root)))
        self.send = gateway._send
        self.call = self.enterContext(patch.object(gateway, "_send", side_effect=self.do))
        self.views = {"p1": dict(name="H", map="Farm", focused=True, menu=None, busy=False)}
        self.rows = {}
        ops = ("water", "harvest", "pet", "sow", "till", "refill", "travel", "buy", "seed_quote", "visit", "bedtime")
        for i, (seat, name) in enumerate(names.items(), 1):
            x = plots[seat][0]
            worker = dict(x=x, y=1, space=6, water=12, capacity=40, canSlot=0, canStamp="can",
                          hoe=False, canPet=False, limit=100, gold=400, seeds=[], blockedSeeds=[])
            self.views[seat] = dict(name=name, map="Farm", focused=True, busy=False, worker=worker,
                                    minigame=None, menu=None, festival=None, activeRequest=None, buttons=[], panels={})
            self.rows[seat] = dict(
                day=4, farmer=str(-200-i), screen=i, name=name, manual=0, map="Farm", tile=[x, 1],
                phase="ready", active=None, receipts=[], sleep="awake", sample=21, nextSeq=1, updated=999500,
                menu=None, dialogue=False, energy=32, plot=list(plots[seat]), capacity=6, space=6,
                items=[], emptySlots=list(range(6)), chests=[], worldUpdated=999500, options=dict(animals=[], visits=[]),
                world=dict(name=name, home=f"Cabin_{i}", entry=[3, 11], bed=[8, 6]),
                capabilities=list(ops), grants={op:f"{n+100*i:032x}" for n, op in enumerate(ops)},
            )
        self.crops = [dict(x=i, y=1, water=True, harvest=False) for i in (1, 2, 7)]
        self.farm = dict(crops=self.crops, pets=0, day=5, season="spring", year=1,
                         empty=[], planted={}, settled=[], tillable=[])
        self.night = dict(day=4, due=False, waiting=False, readyCheck=False, blocked=False, changingDay=False)
        self.native = dict(v=1, seq=50, seats=self.rows, farmUpdated=999500, night=self.night,
                           hostUpdated=999500, host=dict(name="H", community=dict(state="closed", partial=False, needs=[])))
        self.control = dict(day=4, session="b"*32, players=self.views, native=self.native)
        self.frame = dict(save="farm", time=800, paused=False, control=self.control,
                          routine=dict(id="a"*32, manual={}, updated=999500, farm=self.farm))

        def host():
            with self.lock:
                if self.read.call_count > 1500:
                    self.fail("未推进至下一阶段")
                return deepcopy(self.frame)
        self.read = self.enterContext(patch.object(d.farm_actions, "_host", side_effect=host))

    def do(self, message):
        # Gateway.submit、wait 和回执分类都走真实实现，游戏侧只回写本单的模拟结果。
        self.send(message)
        path = gateway._slot(message)
        job = json.loads(path.read_text("utf8"))
        path.unlink()
        with self.lock:
            self.jobs.append(job)
            self.assertEqual(job["kind"], "job")
            seat, op, args = job["seat"], job["op"], job["args"]
            row, tile = self.rows[seat], args["tile"]
            self.assertEqual((job["farmer"], job["day"], job["seq"]), (row["farmer"], row["day"], row["nextSeq"]))
            outcome = self.result(job)
            status = "blocked" if outcome == "remaining" else "completed"
            proof = dict(map=args["map"], tile=tile, beforeSample=row["sample"], attempted=outcome == "done")
            row["sample"] += 2
            row["nextSeq"] += 1
            self.native["seq"] += 1
            self.native["farmUpdated"] += 1
            if outcome == "done":
                proof.update(actorConfirmed=True, afterSample=row["sample"])
            receipt = dict(job, status=status, reason="通りかかった仲間", text="B came into view.", outcome=outcome,
                           evidence=proof, done=[], skipped=[], remaining=[], unknown=[])
            if op in ("water", "harvest", "sow", "refill", "till"):
                receipt[outcome].append(tile)
            if op == "water":
                proof.update(dryBefore=outcome != "skipped")
                if outcome == "done":
                    proof.update(wetAfter=True)
            elif op == "harvest":
                proof.update(readyBefore=outcome != "skipped")
                if outcome == "done":
                    proof.update(readyAfter=False, itemId="(O)24", itemDelta=1)
            elif op in ("sow", "refill", "till"):
                data = args["data"]
                proof.update(slot=data["slot"], stamp=data["stamp"])
                if op == "sow":
                    proof.update(seedId=data["seedId"], itemId="(O)"+data["seedId"], cropBefore=None, stackBefore=2)
                    if outcome == "done":
                        proof.update(cropAfter=data["seedId"], itemDelta=-1, stackAfter=1)
                elif op == "refill":
                    proof.update(waterBefore=0, bottomless=False, capacity=40, waterAfter=40)
                else:
                    proof.update(tilledBefore=False, tilledAfter=True, hoedDelta=1)
            elif op == "pet":
                proof.update(target=args["data"], petBefore=outcome == "skipped")
                if outcome == "done":
                    proof.update(petAfter=True)
            elif op == "seed_quote":
                proof.update(money=400, limit=100, separate=False, menuClosed=True,
                             offers=[dict(id="472", price=20, stock=8)])
            elif op == "buy":
                order = args["data"]
                proof.update(order=order, menuClosed=True, stockBefore=8, stockAfter=7, moneyBefore=400,
                             moneyAfter=380, bagBefore=0, bagAfter=1, remaining=0, slot=3, stamp="bought")
                self.pack(seat, item(3, "(O)472", 1, "bought"))
                self.views[seat]["worker"]["seeds"] = [
                    dict(id="472", name="防风草种子", quality=0, slot=3, stamp="bought", stack=1)]
                for other in self.rows:
                    self.rows[other]["options"]["shop"]["money"] = 380
                    self.views[other]["worker"]["gold"] = 380
            elif op in ("walk", "travel"):
                proof["ready"] = True
                row.update(map=args["map"], tile=tile)
                self.views[seat]["map"] = args["map"]
            elif op == "emote":
                proof["emote"] = args["data"]["text"]
                if "face" in args["data"]:
                    proof.update(faced=args["data"]["face"],facing=1)
            else:
                self.fail("意外派单 " + op)
            self.after(job, receipt)
            row["receipts"].append(receipt)

    def season(self):
        self.crops.clear()
        self.frame["time"] = 1100
        self.farm.update(seed=dict(id="472", name="Parsnip Seeds", days=4, price=20),
                         empty=[dict(x=i, y=1, wet=False) for i in (1, 7)])

    def pack(self, seat, *items):
        empty = [i for i in range(6) if all(x["slot"] != i for x in items)]
        self.rows[seat].update(items=list(items), emptySlots=empty, space=len(empty))
        self.views[seat]["worker"]["space"] = len(empty)

    def seeds(self):
        self.season()
        seed = dict(id="472", name="Parsnip Seeds", quality=0, slot=3, stack=2, stamp="seed")
        self.views["p2"]["worker"]["seeds"] = [seed]
        self.pack("p2", item(3, "(O)472", 2, "seed"))
        return seed

    def begin(self, team=("p2",), **options):
        grant = d.preview(team, **options)
        r = d._Round(grant, self.stop, self.report.append)
        r.begin_day(deepcopy(self.frame))
        return r

    def step(self, r, times=1):
        with ThreadPoolExecutor(2) as pool:
            for _ in range(times):
                r.work(pool, deepcopy(self.frame), False)
                wait([future for future, _ in r.active.values()])
                r.collect()

    def idle(self, text):
        self.report.append(text)
        if "当下无可派任务" in text:
            self.frame["time"] = 2200
            self.night["due"] = True

    def wake(self, frame):
        self.assertTrue(d.daily_due(frame))
        day = self.control["day"] + 1
        self.control.update(day=day, session=f"{day:032x}")
        self.farm.update(day=day%28+1, settled=[])
        self.night.update(day=day, due=False, waiting=False, readyCheck=False)
        self.frame["time"] = 1100
        self.native["farmUpdated"] += 1
        for row in self.rows.values():
            row.update(day=day, nextSeq=1, receipts=[], sample=1)

    def test_read_only(self):
        grant = d.preview(["p2"])
        self.assertIn("P2", grant["text"])
        self.assertIn("第 5 天", grant["text"])
        self.assertEqual((grant["day"], grant["id"], grant["session"]), (4, "a"*32, "b"*32))
        self.assertIn("p2", grant["actors"])
        self.assertFalse(self.jobs)
        self.ask.assert_not_called()
        self.work.assert_not_called()

    def background_panel(self):
        self.views["p1"]["focused"] = self.views["p2"]["focused"] = False
        self.night["blocked"] = True
        self.rows["p2"].update(phase="unavailable", grants={}, capabilities=[])
        panel = Daily(("p2",), 1, {}, "farm", self.control["session"], stop=self.stop)
        panel.expected = panel.preview()
        return panel

    def test_panel_previews_without_grants_and_uses_new_grant_after_focus(self):
        panel = self.background_panel()
        self.assertEqual(len(panel.expected["plans"]["p2"]), 2)
        wait_for_stop = self.stop.wait

        def refocus(seconds):
            if self.views["p2"]["focused"]:
                return wait_for_stop(seconds)
            self.call.assert_not_called()
            self.ask.assert_not_called()
            if not self.views["p1"]["focused"]:
                # 房主重新聚焦的快照先于助手的下一帧授权。
                self.views["p1"]["focused"] = True
                self.night["blocked"] = False
                return False
            self.views["p2"]["focused"] = True
            self.rows["p2"].update(phase="ready", grants={"water":"4"*32}, capabilities=["water"])
            self.crops.pop(0)
            self.native["farmUpdated"] += 1

        self.after = lambda job, receipt: self.stop.set()
        with patch.object(self.stop, "wait", side_effect=refocus):
            panel.run(self.report.append, None)
        self.assertEqual([(j["grant"], j["args"]["tile"]) for j in self.jobs], [("4"*32, [2,1])])

    def test_panel_wait_for_focus_expires_or_stops_without_dispatch(self):
        panel = self.background_panel()
        with patch.object(d.time, "monotonic", side_effect=[10, 17, 18, 19]):
            self.assertIn("焦点", panel.run(self.report.append, None))
        self.stop.set()
        self.assertIn("停止", panel.run(self.report.append, None))
        self.call.assert_not_called()
        self.ask.assert_not_called()

    def test_panel_cannot_carry_consent_past_takeover_while_refocusing(self):
        panel = self.background_panel()
        def takeover(seconds):
            self.frame["routine"]["manual"]["p2"] = self.rows["p2"]["manual"] = 1
            self.views["p1"]["focused"] = self.views["p2"]["focused"] = True
            self.night["blocked"] = False
            self.rows["p2"].update(phase="ready", grants={"water":"4"*32}, capabilities=["water"])
        with patch.object(self.stop, "wait", side_effect=takeover), self.assertRaises(RuntimeError):
            panel.run(self.report.append, None)
        self.call.assert_not_called()

    def test_background_preview_still_requires_idle_seats_and_live_farm(self):
        panel = self.background_panel()
        for target, change in ((self.views["p1"], dict(menu="GameMenu")), (self.night, dict(due=True)),
                               (self.night, dict(changingDay=True)), (self.rows["p2"], dict(active={"op":"water"})),
                               (self.rows["p2"], dict(menu="ShopMenu")), (self.frame, dict(paused=True))):
            with self.subTest(change=change), patch.dict(target, change), self.assertRaises(RuntimeError):
                panel.preview()
        self.call.assert_not_called()

    def test_disallow_changes(self):
        grant = d.preview(["p2"])
        for obj, change in (
            (self.frame["routine"], dict(id="c"*32)), (self.native, dict(farmUpdated=10)),
            (self.control, dict(session="f"*32)), (self.rows["p2"], dict(farmer="888")),
            (self.rows["p2"], dict(screen=3)), (self.native, dict(v=2)),
        ):
            with self.subTest(change=change), patch.dict(obj, change), self.assertRaises(RuntimeError):
                d.run(["p2"], expected=grant)
        self.rows["p2"]["manual"] = self.frame["routine"]["manual"]["p2"] = 1
        with self.assertRaises(RuntimeError):
            d.run(["p2"], expected=grant)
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
            ([], {}), (["p1"], {}), (["p2", "p2"], {}), (["p2"], dict(days=29)),
            (["p2"], dict(days=True)), (["p2"], dict(limit=0)), (["p2"], dict(relay=1)),
        ]:
            with self.assertRaises(ValueError):
                d.run(seats, **opts)

    def test_day_mismatch_and_stale_frame(self):
        for obj, change in (
            (self.control, dict(day=5)), (self.views["p2"], dict(name="X")),
            (self.rows["p2"], dict(updated=1)), (self.rows["p2"], dict(name="B")),
            (self.rows["p3"], dict(screen=1)), (self.night, dict(day=5)), (self.native, dict(farmUpdated=1)),
        ):
            with self.subTest(change=change), patch.dict(obj, change), self.assertRaises(RuntimeError):
                d.preview(["p2"])
        self.assertFalse(self.jobs)

    def test_slow_model_never_holds_other_seat_or_stop(self):
        waiting, release, dispatched = Event(), Event(), Event()

        def model(seat, prompt, schema):
            if seat == "p2":
                waiting.set()
                self.assertTrue(release.wait(5))
            return {"choice":"water", "text":""}, None

        self.ask.side_effect = lambda *a, **kw: prefer(*a, ask=model, **kw)
        self.after = lambda job, receipt: dispatched.set()
        with ThreadPoolExecutor(1) as controller:
            result = controller.submit(d.run, ["p2", "p3"], models=True, stop=self.stop, report=self.report.append)
            try:
                self.assertTrue(waiting.wait(2))
                self.assertTrue(dispatched.wait(1), "P3 应在 P2 模型返回前接到派单")
                self.stop.set()
                self.assertIn("停止", result.result(timeout=1))
            finally:
                self.stop.set()
                release.set()
        self.ask.assert_called_once()
        self.assertEqual([(j["seat"], j["op"]) for j in self.jobs], [("p3", "water")])

    def test_stop_while_all_models_are_still_thinking(self):
        waiting, release = Event(), Event()
        def model(*args):
            waiting.set()
            self.assertTrue(release.wait(5))
            return {"choice":"water", "text":""}, None

        self.ask.side_effect = lambda *a, **kw: prefer(*a, ask=model, **kw)
        with ThreadPoolExecutor(1) as controller:
            result = controller.submit(d.run, ["p2"], models=True, stop=self.stop, report=self.report.append)
            try:
                self.assertTrue(waiting.wait(2))
                self.stop.set()
                self.assertIn("停止", result.result(timeout=1))
            finally:
                release.set()
        self.call.assert_not_called()

    def test_yesterdays_model_cannot_overwrite_todays_choice(self):
        yesterday = Future()
        self.crops[1].update(harvest=True, water=False)

        def preferences(*args, pending, **kwargs):
            if self.control["day"] == 4:
                pending["p2"] = yesterday
                self.frame["time"] = 2200
                self.night["due"] = True
                return {"p2":"auto"}
            yesterday.set_result("water")
            return {"p2":"harvest"}

        self.ask.side_effect = preferences
        self.after = lambda job, receipt: self.stop.set()
        with patch.object(d.Night, "handle", side_effect=self.wake):
            d.run(["p2"], days=2, models=True, stop=self.stop, report=self.report.append)
        self.assertEqual(self.ask.call_count, 2)
        self.assertEqual([(j["day"], j["op"]) for j in self.jobs], [(5, "harvest")])

    def test_model_cannot_outlive_f7(self):
        def revoked(*a, **kw):
            self.frame["routine"]["id"] = "f"*32
            return {"p2": "water"}
        self.ask.side_effect = revoked
        d.run(["p2"], models=True, report=self.report.append)
        self.ask.assert_called_once()
        self.call.assert_not_called()
        self.work.assert_not_called()

    def test_model_reply_does_not_revive_a_settled_tile(self):
        def already_wet(*a, **kw):
            self.crops.clear()
            self.native["farmUpdated"] += 1
            return {"p2": "water"}
        self.ask.side_effect = already_wet
        with patch.object(d.Night, "handle", side_effect=self.wake):
            d.run(["p2"], models=True, report=self.idle)
        self.ask.assert_called_once()
        self.work.assert_not_called()
        self.assertFalse(self.jobs)

    def test_stop_before_dispatch(self):
        def stop(*args, **kw):
            self.stop.set()
            return {"p2": "water"}
        self.ask.side_effect = stop
        d.run(["p2"], models=True, stop=self.stop, report=self.report.append)
        self.ask.assert_called_once()
        self.work.assert_not_called()
        self.assertFalse(self.jobs)

    def test_teammate_manual_input_stops_all_assignments(self):
        def takeover(*args, **kw):
            self.rows["p3"]["manual"] = self.frame["routine"]["manual"]["p3"] = 1
            return {"p2": "water"}
        self.ask.side_effect = takeover
        message = d.run(["p2", "p3"], models=True, report=self.report.append)
        self.assertIn("接管", message)
        self.work.assert_not_called()
        self.assertFalse(self.jobs)

    def test_idle_helper_waits_for_the_owners_new_grant(self):
        self.crops[:] = self.crops[:2]
        self.views["p2"]["worker"]["water"] = 1
        r = self.begin(("p2", "p3"), relay=True)
        self.step(r)
        self.assertEqual([j["seat"] for j in self.jobs], ["p2"])
        self.assertEqual(r.left["p3"], 8)
        self.views["p2"]["worker"]["water"] = 0
        self.rows["p2"]["grants"]["water"] = "d"*32
        self.step(r)
        self.assertEqual([j["seat"] for j in self.jobs], ["p2","p3"])
        self.assertEqual(self.jobs[-1]["args"]["previous"], "d"*32)

    def test_one_action_per_tile(self):
        with patch.object(d.Night, "handle", side_effect=self.wake):
            summary = d.run(["p2", "p3"], report=self.idle)
        self.assertCountEqual(
            [(j["seat"], j["op"], j["args"]["tile"]) for j in self.jobs],
            [("p2", "water", [1, 1]), ("p2", "water", [2, 1]), ("p3", "water", [7, 1])],
        )
        self.assertIn("浇水 3", summary)
        self.assertTrue(all(j["team"] == dict(p2=0, p3=0) for j in self.jobs))
        self.ask.assert_not_called()

    def test_mixed_receipts_and_only_explicit_remainder_relays(self):
        # 原席四格依次为本席完成、已湿、未动工、效果不明。末格即使写着成功也不能重发。
        self.crops[:] = [dict(x=x, y=1, water=True, harvest=False) for x in range(1, 5)]
        self.result = lambda job: {2: "skipped", 3: "remaining"}.get(job["args"]["tile"][0], "done")

        def weaken(job, receipt):
            if job["args"]["tile"] == [4, 1]:
                receipt["text"] = "Watered 1/1"
                receipt["evidence"]["actorConfirmed"] = False
        self.after = weaken
        r = self.begin(("p2", "p3"), relay=True)
        self.step(r, 6)
        self.assertEqual(r.counts["p2"]["water"], 1)
        self.assertEqual(r.counts["p3"]["water"], 0)
        self.assertEqual(r.missed["p2"], 1)
        self.assertEqual(r.left["p3"], 7)
        self.assertCountEqual([(j["seat"], j["args"]["tile"][0]) for j in self.jobs],
                              [("p2", 1), ("p2", 2), ("p2", 3), ("p2", 4), ("p3", 3)])
        original, relay = [j for j in self.jobs if j["args"]["tile"] == [3, 1]]
        self.assertEqual((relay["args"]["owner"], relay["args"]["previous"]), ("p2", original["request"]))
        self.assertEqual(relay["team"], dict(p2=0, p3=0))

    def test_only_verified_relay_earns_credit_for_helper(self):
        self.crops[:] = self.crops[:1]
        self.result = lambda job: "remaining" if job["seat"] == "p2" else "done"
        r = self.begin(("p2", "p3"), relay=True)
        self.step(r, 3)
        self.assertEqual([j["seat"] for j in self.jobs], ["p2", "p3"])
        self.assertEqual([r.counts[s]["water"] for s in r.team], [0, 1])

    def test_relay_rechecks_demand_and_remaining_budget(self):
        self.crops[:] = self.crops[:1]
        self.result = lambda job: "remaining"
        for relay, dry, spare in ((False, True, 2), (True, False, 2), (True, True, 0)):
            with self.subTest(relay=relay, dry=dry, spare=spare):
                self.jobs.clear()
                self.crops[0]["water"] = True
                r = self.begin(("p2", "p3"), relay=relay)
                self.step(r)
                self.crops[0]["water"] = dry
                self.native["farmUpdated"] += 1
                r.left["p3"] = spare
                self.step(r, 2)
                self.assertEqual([j["seat"] for j in self.jobs], ["p2"])

    def test_takeover_after_remaining_prevents_relay(self):
        self.crops[:] = self.crops[:1]
        self.result = lambda job: "remaining"
        r = self.begin(("p2", "p3"), relay=True)
        self.step(r)
        self.rows["p2"]["manual"] = self.frame["routine"]["manual"]["p2"] = 1
        with self.assertRaises(d._Stopped):
            self.step(r)
        self.assertEqual([j["seat"] for j in self.jobs], ["p2"])

    def test_unknown_result_not_reassigned_or_replayed(self):
        self.crops[:] = self.crops[:1]

        def unverified(job, receipt):
            receipt["evidence"]["afterSample"] = receipt["evidence"]["beforeSample"]
            receipt["reason"] = "Interrupted: your use_tool was stopped because B came into view."
        self.after = unverified
        r = self.begin(("p2", "p3"), relay=True)
        self.step(r, 3)
        self.work.assert_called_once()
        self.assertEqual([j["seat"] for j in self.jobs], ["p2"])
        self.assertEqual(r.counts["p2"]["water"], 0)
        self.assertEqual(r.left["p2"], 0)
        self.assertIn("未核实 1 项", self.report[-1])

    def test_skipped_harvest_cannot_ship_or_replant_even_if_ground_is_now_empty(self):
        self.seeds()
        self.farm["empty"] = []
        self.crops.append(dict(x=1, y=1, water=False, harvest=True, produce="(O)24"))
        self.result = lambda j: "skipped" if j["op"] == "harvest" else "done"

        def cleared(job, receipt):
            if job["op"] == "harvest":
                self.crops.clear()
                self.farm["empty"] = [dict(x=x, y=1, wet=True) for x in (1, 2)]
                self.pack("p2", *self.rows["p2"]["items"], item(1, "(O)24", 1, "bonus"))
        self.after = cleared
        r = self.begin(sow=True, life=dict(ship=1))
        with patch.object(farm_tasks, "ship_locked") as ship:
            self.step(r, 3)
            ship.assert_not_called()
        self.assertEqual([(j["op"], j["args"]["tile"]) for j in self.jobs],
                         [("harvest", [1, 1]), ("sow", [2, 1])])
        self.assertFalse(r.earned["p2"])
        self.assertEqual((r.counts["p2"]["harvest"], r.counts["p2"]["sow"]), (0, 1))
        self.assertEqual(r.missed["p2"], 0)

    def test_harvest_credit_only_new_goods_in_same_local_stack(self):
        self.crops[:] = [dict(x=1, y=1, water=False, harvest=True, produce="(O)24")]
        crop = item(2, "(O)24", 5, "mine")
        self.pack("p2", crop)
        self.after = lambda job, receipt: crop.update(count=6)
        r = self.begin(life=dict(ship=5))
        self.step(r)
        self.assertEqual(r.earned["p2"]["(O)24"], (crop, 1))
        with patch.object(farm_tasks, "ship_locked", autospec=True, return_value=1) as ship:
            self.step(r)
            ship.assert_called_once()
            self.assertEqual(ship.call_args.args, ("p2", "(O)24", 1))
            self.assertEqual(ship.call_args.kwargs["local_stamp"], "mine")
            self.assertEqual(ship.call_args.kwargs["keep"], 5)
            self.assertEqual(ship.call_args.kwargs["day"], 4)
            self.assertTrue(ship.call_args.kwargs["authorized"]())
        self.assertEqual(r.counts["p2"]["ship"], 1)

    def test_mixed_quality_cannot_become_new_stock(self):
        self.crops[:] = [dict(x=1, y=1, water=False, harvest=True, produce="(O)24")]
        crop = item(2, "(O)24", 1, "mine")
        self.pack("p2", crop, dict(item(4, "(O)24", 1, "star"), quality=1))
        self.after = lambda job, receipt: self.pack("p2", dict(crop, count=2))
        r = self.begin(life=dict(ship=5))
        self.step(r)
        self.assertEqual(r.counts["p2"]["harvest"], 1)
        self.assertFalse(r.earned["p2"])

    def test_sow_rechecks_original_seed_stack_and_empty_soil(self):
        seed = self.seeds()
        r = self.begin(sow=True)
        task = r.grant["plans"]["p2"][0]
        self.assertEqual((task["slot"], task["stamp"], task["stock"]), (3, "seed", 2))
        r.left["p2"] -= 1
        r.seen.add(d._key(task))
        self.assertTrue(r.valid("p2", task))
        for change in (dict(slot=4), dict(stamp="replaced"), dict(stack=1), dict(quality=2)):
            with self.subTest(change=change), patch.dict(seed, change):
                self.assertFalse(r.valid("p2", task))
        self.farm["empty"].clear()
        self.assertFalse(r.valid("p2", task))
        self.assertFalse(self.jobs)

    def test_crossing_helpers_and_changed_language_do_not_repeat_plant(self):
        self.seeds()
        r = self.begin(("p2", "p3"), sow=True)
        self.rows["p3"]["phase"] = "unavailable"
        self.views["p3"]["busy"] = True
        with patch.object(self.stop, "wait", return_value=False) as pause:
            self.step(r, 3)
        self.assertEqual(len(self.jobs), 1)
        self.assertEqual(self.jobs[0]["args"]["data"], dict(seedId="472", slot=3, stamp="seed"))
        self.assertEqual((r.counts["p2"]["sow"], r.left["p2"]), (1, 7))
        self.assertNotIn(1.6, [c.args[0] for c in pause.call_args_list])

    def test_unverified_plant_cannot_count_or_repeat(self):
        self.seeds()
        self.after = lambda job, receipt: receipt["evidence"].update(itemDelta=0)
        r = self.begin(sow=True)
        self.step(r, 3)
        self.assertEqual([j["op"] for j in self.jobs], ["sow"])
        self.assertEqual(r.counts["p2"]["sow"], 0)
        self.assertEqual(r.missed["p2"], 1)

    def test_refill_verifies_tool_and_capacity(self):
        self.views["p2"]["worker"].update(water=0, refill=dict(x=5, y=7))
        self.after = lambda job, receipt: receipt["evidence"].update(waterAfter=5)
        r = self.begin(refill=True)
        self.step(r, 2)
        self.assertEqual(len(self.jobs), 1)
        self.assertEqual(self.jobs[0]["args"]["data"], dict(slot=0, stamp="can"))
        self.assertEqual(r.counts["p2"]["refill"], 0)
        self.assertEqual(r.missed["p2"], 1)

    def test_relay_waits_for_a_new_farm_read_not_just_a_new_sequence(self):
        self.crops[:] = self.crops[:1]
        self.result = lambda job: "remaining" if job["seat"] == "p2" else "done"
        r = self.begin(("p2", "p3"), relay=True)
        previous = self.native["farmUpdated"]
        self.after = lambda job, receipt: self.native.update(farmUpdated=previous)
        self.step(r, 2)
        self.assertEqual([j["seat"] for j in self.jobs], ["p2"])
        self.assertEqual(r.left["p3"], 8)
        self.native["farmUpdated"] += 1
        self.step(r)
        self.assertEqual([j["seat"] for j in self.jobs], ["p2", "p3"])

    def test_own_transition_menu_or_sleep_blocks_only_that_helper(self):
        for change in (dict(phase="unavailable"), dict(menu="DialogueBox"), dict(dialogue=True),
                       dict(sleep="waiting"), dict(active={"request": "pending"})):
            with self.subTest(change=change), patch.dict(self.rows["p2"], change):
                self.assertEqual(list(d._workers(self.frame, ["p2", "p3"])), ["p3"])
        self.rows["p2"]["day"] += 1
        with self.assertRaises(RuntimeError):
            d._workers(self.frame, ["p2", "p3"])

    def test_sleep_preparation_and_stale_farm_prevent_new_work(self):
        r = self.begin()
        task = r.grant["plans"]["p2"][0]
        for obj, change in ((self.night, dict(blocked=True)), (self.night, dict(readyCheck=True)),
                            (self.night, dict(due=True)), (self.native, dict(farmUpdated=1)),
                            (self.views["p1"], dict(menu="ReadyCheckDialog")), (self.frame, dict(time=2200))):
            with self.subTest(change=change), patch.dict(obj, change):
                self.assertFalse(r.valid("p2", task))
        with patch.dict(self.night, changingDay=True), self.assertRaises(RuntimeError):
            r.live("p2")
        self.assertFalse(self.jobs)

    def test_cancel_early_sleep_before_dispatch_resumes_work_and_counts_the_day_once(self):
        self.crops[:] = self.crops[:1]
        self.rows["p2"]["grants"].pop("bedtime")
        handle = d.Night.handle
        def log(text):
            self.report.append(text)
            if "当下无可派任务" in text:
                if len(self.jobs) == 1:
                    self.frame["time"] = 1430
                    self.night.update(due=True, waiting=True, readyCheck=True)
                else:
                    self.frame["time"] = 2200
                    self.night.update(due=True)
        def check(night, frame):
            self.assertLess(tick.call_count, 5, "房主已撤回提前就寝，日程仍停在收工")
            if frame["time"] == 2200:
                self.wake(frame)
                return True
            result = handle(night,frame)
            if d.daily_due(frame):
                self.night.update(due=False, waiting=False, readyCheck=False)
                self.crops.append(dict(x=2,y=1,water=True,harvest=False))
                self.native["farmUpdated"] += 1
            return result
        with patch.object(d.Night, "handle", autospec=True, side_effect=check) as tick:
            result = d.run(["p2"], limit=2, report=log)
        self.assertEqual([j["args"]["tile"] for j in self.jobs], [[1,1],[2,1]])
        self.assertIn("合计浇水 2", result)
        self.assertIn("取消提前就寝", " ".join(self.report))

    def test_cancel_early_sleep_after_dispatch_never_restarts_farm_work(self):
        self.crops.clear()
        def log(text):
            if "当下无可派任务" in text:
                self.frame["time"] = 1430
                self.night.update(due=True, waiting=True, readyCheck=True)
        def handle(frame):
            if d.daily_due(frame):
                self.night.update(due=False, waiting=False, readyCheck=False)
                self.crops.append(dict(x=1,y=1,water=True,harvest=False))
            else:
                self.stop.set()
            return True
        with patch.object(d.Night,"handle",side_effect=handle) as service:
            d.run(["p2"], report=log, stop=self.stop)
        self.assertGreaterEqual(service.call_count, 2)
        self.assertFalse(self.jobs)

    def test_new_day_waits_for_players_to_handle_system_notices(self):
        self.crops.clear()

        def wake(frame):
            self.wake(frame)
            for view in (*self.views.values(), *self.rows.values()):
                view.update(menu="DialogueBox")

        def log(text):
            self.idle(text)
            if "换日等待" in text:
                for view in (*self.views.values(), *self.rows.values()):
                    view.update(menu=None)
        with patch.object(d.Night, "handle", side_effect=wake):
            result = d.run(["p2", "p3"], days=1, report=log)
        self.assertIn("已完成 1 天", result)
        self.assertEqual(sum("换日等待 P1、P2、P3" in x for x in self.report), 1)
        self.call.assert_not_called()

    def test_overnight_reports_hidden_guest_dialogues_without_granting_work(self):
        self.crops.clear()
        saved = dict(self.views)

        def wake(frame):
            self.wake(frame)
            self.views.pop("p2")
            self.views.pop("p3")
            self.night.update(changingDay=True, prompts=["p2", "p3"])

        def log(text):
            self.idle(text)
            if "换日等待 P2、P3" in text:
                self.views.update(saved)
                self.night.update(changingDay=False, prompts=[])

        with patch.object(d.Night, "handle", side_effect=wake), patch.object(d, "POLL", 0):
            with patch.object(d.time, "monotonic", side_effect=range(200)):
                result = d.run(["p2", "p3"], days=1, report=log)
        self.assertIn("已完成 1 天", result)
        self.assertEqual(sum("换日等待 P2、P3" in line for line in self.report), 1)
        self.assertTrue(any("房主" in line and "换日等待 P2、P3" in line for line in self.report))
        self.assertFalse(self.jobs)

    def test_three_days_wait_for_fresh_read_and_end_before_fourth(self):
        self.crops[:] = self.crops[:1]
        days = []
        blocked_days = []

        def wake(frame):
            self.wake(frame)
            days.append(self.control["day"])
            self.native["farmUpdated"] = 1

        snapshot = self.read.side_effect

        def host():
            frame = snapshot()
            if frame["control"]["native"]["farmUpdated"] == 1:
                blocked_days.append(frame["control"]["day"])
                self.native["farmUpdated"] = 999500
            return frame
        self.read.side_effect = host
        with patch.object(d.Night, "handle", side_effect=wake):
            result = d.run(["p2"], days=3, limit=1, report=self.idle)
        self.assertIn("完成 3 天", result)
        self.assertEqual(days, [5, 6, 7])
        self.assertEqual(blocked_days, days)
        self.assertEqual([c.kwargs["day"] for c in self.work.call_args_list], [4, 5, 6])
        self.assertEqual([j["day"] for j in self.jobs], [4, 5, 6])

    def test_verified_no_path_is_skipped_across_days(self):
        self.crops[:] = self.crops[:1]
        self.result = lambda job: "remaining"
        self.after = lambda job, receipt: receipt.update(reason="no_path", text="任意语言")
        with patch.object(d.Night, "handle", side_effect=self.wake):
            result = d.run(["p2", "p3"], days=2, relay=True, report=self.idle)
        self.work.assert_called_once()
        self.assertIn("无路可走", result)
        self.assertIn("[1, 1]", result)

    def test_daily_events_are_separate_from_progress(self):
        events = []
        self.crops[:] = self.crops[:1]
        with patch.object(d.Night, "handle", side_effect=self.wake):
            d.run(["p2"], autonomy=dict(project="team"), report=self.idle, report_event=events.append)
        self.assertEqual([(e["kind"], e["day"]) for e in events], [("morning", 4), ("evening", 4)])
        for event in events:
            self.assertTrue(event["body"])
            self.assertIn("第 5 天", event["title"])
            self.assertTrue(any(event["title"]+"\n"+event["body"] in t for t in self.report))

    def test_day_zero_story_uses_calendar_day_one(self):
        self.control["day"] = self.night["day"] = 0
        for row in self.rows.values():
            row["day"] = 0
        self.crops[:] = self.crops[:1]
        r = self.begin(autonomy=dict(project="team"))
        self.step(r)
        self.assertEqual(self.jobs[0]["day"], 0)
        self.assertEqual(r.plan["day"], 0)
        self.assertIn("第 1 天", self.report[0])
        self.assertIn("浇水 1 格", r.bulletin(self.frame))

    def test_manual_input_overnight_cannot_resume_next_day(self):
        self.crops[:] = self.crops[:1]

        def takeover(frame):
            self.wake(frame)
            self.frame["routine"]["manual"]["p3"] = self.rows["p3"]["manual"] = 1

        with patch.object(d.Night, "handle", side_effect=takeover):
            result = d.run(["p2", "p3"], days=2, report=self.idle)
        self.assertIn("接管", result)
        self.assertEqual([j["day"] for j in self.jobs], [4])

    def test_home_entry_must_match_personal_gate_and_followed_by_fresh_farm(self):
        self.crops[:] = self.crops[:1]
        row = self.rows["p2"]
        row["world"]["farmGate"] = [12, 15]
        row["map"] = self.views["p2"]["map"] = row["world"]["home"]
        r = self.begin()
        self.step(r, 3)
        self.assertEqual([(j["op"], j["args"]["map"], j["args"]["tile"]) for j in self.jobs],
                         [("travel", "Farm", [12, 15]), ("water", "Farm", [1, 1])])
        self.assertEqual(r.left["p2"], 7)

    def shop(self):
        self.season()
        for row in self.rows.values():
            row["options"]["shop"] = dict(money=400, limit=100, separate=False,
                                           counters=[dict(tile=[4, 18], stand=[4, 19])])

    def test_growing_authorization_and_crew_budget(self):
        self.shop()
        for opts in (dict(sow=1), dict(refill=1), dict(gold=1), dict(sow=True, gold=10000),
                     dict(sow=True, gold=True)):
            with self.assertRaises(ValueError):
                d.preview(["p2"], **opts)
        grant = d.preview(["p2", "p3"], sow=True, gold=20)
        self.assertFalse(grant["plans"]["p3"])
        self.assertEqual(grant["plans"]["p2"][0]["qty"], 1)
        for kw in (dict(sow=True, gold=40), dict(sow=True, gold=20, refill=True), dict()):
            with self.assertRaises(RuntimeError):
                d.run(["p2", "p3"], expected=grant, **kw)
        self.assertFalse(self.jobs)
        r = d._Round(grant, self.stop, self.report.append, days=2)
        r.begin_day(self.frame)
        self.step(r)
        self.assertEqual([j["op"] for j in self.jobs], ["travel", "seed_quote", "buy", "travel"])
        buy = self.jobs[2]
        self.assertEqual((buy["seat"], buy["plan"]["gold"], buy["plan"]["days"]), ("p2", 20, 2))
        self.assertEqual((buy["team"], buy["args"]["data"]["remaining"]), (dict(p2=0, p3=0), 20))
        self.assertEqual(r.counts["p2"]["buy"], 1)
        self.assertEqual(r.budget, 0)
        self.night["due"] = True
        self.frame["time"] = 2200
        self.wake(self.frame)
        r.day = self.control["day"]
        r.begin_day(self.frame)
        self.farm["empty"] = [dict(x=7, y=1, wet=False)]
        self.step(r)
        self.assertEqual(r.budget, 0)
        self.assertEqual(sum(j["op"] == "buy" for j in self.jobs), 1)

    def test_unverified_payment_cannot_be_retried_by_teammate(self):
        self.shop()

        def ambiguous(job, receipt):
            if job["op"] == "buy":
                receipt["evidence"]["moneyAfter"] = 400

        self.after = ambiguous
        with self.assertRaisesRegex(RuntimeError, "余额|购买|核实|停"):
            self.step(self.begin(("p2", "p3"), sow=True, gold=20), 3)
        self.assertEqual([j["op"] for j in self.jobs], ["travel", "seed_quote", "buy"])

    def test_price_and_balance_rechecked_immediately_before_spending(self):
        self.shop()

        def changed(job, receipt):
            if job["op"] == "seed_quote":
                self.views["p2"]["worker"]["gold"] = 19

        self.after = changed
        r = self.begin(sow=True, gold=20)
        self.step(r)
        self.assertEqual([j["op"] for j in self.jobs], ["travel", "seed_quote", "travel"])
        self.assertEqual((r.counts["p2"]["buy"], r.budget), (0, 20))

    def test_pet_requires_ownership_and_nonzero_complete_receipt(self):
        self.crops.clear()
        self.farm["pets"] = 2
        me = self.views["p2"]["worker"]
        self.assertFalse(d.preview(["p2"], pets=True)["plans"]["p2"])
        me["canPet"] = True
        self.assertFalse(d.preview(["p2"])["plans"]["p2"])
        r = self.begin(pets=True)
        task = r.grant["plans"]["p2"][0]
        self.assertEqual(r.perform("p2", task), "blocked")
        self.assertFalse(self.jobs)
        self.rows["p2"]["options"]["animals"] = [
            dict(name="花花", op="pet", map="Farm", x=6, y=8,
                 target=dict(animalId="77", ownerId="-201", itemId=None, slot=-1, quality=0, count=1, stamp=None))
        ]
        me["canPet"] = False
        self.assertEqual(r.perform("p2", task), "blocked")
        self.assertFalse(self.jobs)
        me["canPet"] = True
        self.step(r, 2)
        self.assertEqual([j["op"] for j in self.jobs], ["pet"])
        self.assertEqual(self.jobs[0]["team"], dict(p2=0))
        self.assertEqual(r.counts["p2"]["pet"], 1)

    def test_pet_partial_or_wrong_owner_never_credit_a_batch(self):
        self.crops.clear()
        self.farm["pets"] = 2
        self.views["p2"]["worker"]["canPet"] = True
        animals = self.rows["p2"]["options"]["animals"]
        for i, owner in enumerate(("0", "-202")):
            animals.append(dict(name=str(i), op="pet", map="Farm", x=i+1, y=6,
                                target=dict(animalId=str(77+i), ownerId=owner, itemId=None,
                                            slot=-1, quality=0, count=1, stamp=None)))
        r = self.begin(pets=True)
        self.step(r, 2)
        self.assertEqual([j["op"] for j in self.jobs], ["pet", "pet"])
        self.assertEqual((r.counts["p2"]["pet"], r.missed["p2"]), (0, 1))

    def test_team_limits_across_28_days_rotation_and_confirmation(self):
        self.season()
        self.offer_visits()
        for seat, row in self.rows.items():
            x, y = row["tile"]
            self.views[seat]["route"] = dict(
                x=x, y=y, ready=True, driver=True, key=True, sword=True, hasPick=True, hp=100, maxHp=100,
                stamina=240, space=6, fare=500, unlocked=True, desert="Desert", limit=500, gold=2000,
            )
        life = dict(tickets=1000, visits=4, goal="mining")
        grant = d.preview(["p2", "p3"], life=life)
        with self.assertRaises(RuntimeError):
            d.run(["p2", "p3"], life=dict(life, tickets=1500), expected=grant)
        sent, visited = [], []

        def go(*, expected, team_manual, **kw):
            self.assertEqual(team_manual, dict(p2=0, p3=0))
            sent.append((expected["day"], expected["options"]["seat"]))
            return "home"

        def visit(seat, target, check, stop, report, *, plan, team):
            self.assertEqual((plan["day"], plan["days"], plan["visits"], plan["gifts"]), (4, 28, 4, 0))
            self.assertEqual(team, dict(p2=0, p3=0))
            self.assertEqual(target["name"], "Pierre")
            visited.append((check()["control"]["day"], plan["id"]))
            return "visit"

        with (
            patch.object(d.Night, "handle", side_effect=self.wake),
            patch.object(farm_expedition, "run_locked", side_effect=go),
            patch.object(d.farm_life, "visit", side_effect=visit),
        ):
            summary = d.run(["p2", "p3"], life=life, days=28, expected=grant, report=self.idle)
        self.assertEqual(sent, [(4, "p2"), (5, "p3")])
        self.assertEqual([day for day, _ in visited], [4, 5, 6, 7])
        self.assertEqual(len({ident for _, ident in visited}), 1)
        self.assertEqual(self.control["day"], 32)
        self.assertIn("矿洞往返 2", summary)
        self.assertIn("走访 4", summary)
        self.assertFalse(self.jobs)

    def offer_visits(self):
        for row in self.rows.values():
            row["options"]["visits"] = [
                dict(name="Pierre", label="皮埃尔", map="SeedShop", tile=[4, 17], points=0,
                     given=0, birthday=False, gift=None, loved=False)
            ]

    def test_harvest_credit_and_farm_priority(self):
        self.season()
        self.offer_visits()
        self.views["p2"]["worker"].update(hoe=True, hoeSlot=1, hoeStamp="hoe")
        self.farm["tillable"] = [[1, 1, 1]]
        r = self.begin(limit=1, till=True, life=dict(visits=1))
        with patch.object(d.farm_life, "visit") as visit:
            self.step(r)
            visit.assert_not_called()
        self.assertEqual([j["op"] for j in self.jobs], ["till"])
        self.assertEqual(self.jobs[0]["args"]["data"], dict(slot=1, stamp="hoe"))
        self.assertEqual(r.counts["p2"]["till"], 1)
        self.assertEqual(r.remaining["visits"], 1)

    def test_cli_preview_never_contacts_a_model_or_starts_a_round(self):
        with patch("builtins.print") as out, patch.object(d, "run") as run:
            d.main(["p2", "--days", "7", "--models", "--limit", "1"])
            self.assertIn("7 天", str(out.call_args_list))
            self.assertIn("可能计费", str(out.call_args_list))
            run.assert_not_called()
        self.ask.assert_not_called()
        self.call.assert_not_called()

    def test_parallel_log_preserves_all_seat_records(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(d.crew, "ROOT", Path(folder)):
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


if __name__ == "__main__":
    unittest.main()
