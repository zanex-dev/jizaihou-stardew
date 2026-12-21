"""合成 JRP 快照与临时目录里的真实原子投递。"""
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
import json
from pathlib import Path
import subprocess
import sys
import tempfile
from threading import Event
import unittest
from unittest.mock import patch

import farm_gateway as gateway


class GatewayTest(unittest.TestCase):
    def test_registered_capabilities_have_both_endpoints(self):
        import re
        root = Path(__file__).parent / "StardewBridge"
        def strings(chunk):
            return set(re.findall(r'"([a-z_]+)"', chunk))
        inbox = (root / "JobInbox.cs").read_text("utf8")
        entry = (root / "ModEntry.cs").read_text("utf8")
        allowed = set().union(*(strings(s) for s in re.findall(r'Allow\(([^)]*)\);', inbox)))
        self.assertEqual(allowed, gateway._OPS)
        dispatch = entry.split("switch (cmd.op)", 1)[1].split("default:", 1)[0]
        self.assertEqual(set(re.findall(r'case "([a-z_]+)"', dispatch)), allowed)

    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(tempfile, "tempdir", str(self.root)))
        self.enterContext(patch.multiple(gateway.crew, SAVE="farm", HOST="host", STOP=self.root / "stop",
                                         SEATS={"p2": "helper"}, PLOTS={"p2": (3, 7, 38, 37)}))
        self.seconds = 0
        self.enterContext(patch.object(gateway.time, "time", side_effect=lambda: 1000 + self.seconds))
        self.enterContext(patch.object(gateway.time, "monotonic", side_effect=lambda: self.seconds))
        self.sleep = self.enterContext(patch.object(gateway.time, "sleep", side_effect=self.tick))
        self.seat = dict(name="helper", farmer="-9100200300400500600", screen=5, day=0, manual=0, map="Farm",
                         tile=[3, 8], sample=41, updated=1000000, phase="ready", nextSeq=7, plot=[3, 7, 38, 37],
                         capabilities=["walk", "water", "harvest"], active=None, receipts=[],
                         grants={"walk": "d"*32, "water": "e"*32, "harvest": "f"*32})
        self.native = dict(v=1, seq=30, seats={"p2": self.seat})
        self.frame = dict(save="farm", paused=False, routine=dict(id="a"*32, manual={}),
                          control=dict(session="b"*32, day=0, players={"p1": {"name": "host"}}, native=self.native))
        self.path = self.root / ("stardew-trio-" + "b"*32 + "-p2.action")
        self.client = gateway.Gateway(read=self.read)

    def read(self):
        return deepcopy(self.frame)

    def tick(self, delay):
        self.seconds += delay
        self.native["seq"] += 1
        self.seat["updated"] = int((1000 + self.seconds) * 1000)

    def submit(self):
        return self.client.submit("p2", "water", [3, 7])

    def test_typed_jobs_keep_original_destination_plan_and_actor(self):
        self.seat["grants"].update(travel="1"*32, sow="3"*32)
        self.seat["capabilities"].extend(["travel", "sow"])
        with self.assertRaises(ValueError):
            self.client.submit("p2", "sow", [3, 7], data={}, destination="Town")
        with self.assertRaises(ValueError):
            self.client.submit("p2", "travel", [3, 7], destination="Town", team={"p3": 1})
        with self.assertRaises(ValueError):
            self.client.submit("p2", "water", [3, 7], owner="p3")
        job = self.client.submit("p2", "travel", [24, 27], destination="Town", team={"p2": 0})
        self.assertEqual(job, self.take())
        self.assertEqual(job["args"]["map"], "Town")
        self.assertEqual(job["team"], {"p2": 0})

    def test_sow_attribution_requires_consumption_and_plant(self):
        self.seat["grants"]["sow"] = "1"*32
        self.seat["capabilities"].append("sow")
        seed = dict(slot=1, stamp="seed", seedId="472")
        job = self.client.submit("p2", "sow", [3, 7], data=seed)
        seed["slot"] = 3
        self.assertEqual(job, self.take())
        self.publish(job, "completed")
        row = self.seat["receipts"][0]
        row["outcome"] = "done"
        row["evidence"].update(job["args"]["data"], itemId="(O)472", tile=[3, 7], attempted=True, itemDelta=-1, stackBefore=3,
                               stackAfter=2, cropBefore=None, cropAfter="wrong")
        self.assertEqual(self.client.query(job)["status"], "unknown")
        row["evidence"]["cropAfter"] = "472"
        self.assertEqual(self.client.query(job)["done"], [[3, 7]])

    def test_help_tag_only_for_a_specific_walk_or_travel(self):
        for op, tag, extra in (("water", "a"*32, {}), ("walk", "", {}), ("walk", True, {}),
                               ("travel", "a"*32, {"enter_only":True, "destination":"Town"})):
            with self.subTest(op=op, tag=tag), self.assertRaises(ValueError):
                self.client.submit("p2", op, [3,8], help_id=tag, **extra)
        self.assertFalse(self.path.exists())
        job = self.client.submit("p2", "walk", [3,8], help_id="a"*32)
        self.assertEqual(self.take()["helpId"], "a"*32)
        self.assertEqual(job["args"], dict(owner="p2", map="Farm", tile=[3,8]))

    def test_follow_note_needs_the_live_request_and_must_match_the_actual_operation(self):
        note = dict(id="e"*32, step="seek")
        self.frame["company"] = dict(follow=dict(id=note["id"], to="p2"))
        team = dict(p2=0)
        for tag in (dict(note, id="f"*32), dict(note, step="fish"), dict(note, text="fake"),
                    dict(note, id=12), dict(note, step="other"), []):
            with self.subTest(tag=tag), self.assertRaises(ValueError):
                self.client.submit("p2", "walk", [4,8], team=team, follow=tag)
        for kwargs in (dict(), dict(team=team, help_id="a"*32), dict(team=team, data={})):
            with self.assertRaises(ValueError):
                self.client.submit("p2", "walk", [4,8], follow=note, **kwargs)
        with self.assertRaises(ValueError):
            self.client.submit("p2", "water", [3,7], team=team, follow=note)
        self.frame["company"]["follow"]["to"] = "p3"
        with self.assertRaises(ValueError):
            self.client.submit("p2", "walk", [4,8], team=team, follow=note)
        self.assertFalse(self.path.exists())
        self.frame["company"]["follow"]["to"] = "auto"
        job = self.client.submit("p2", "walk", [4,8], team=team, follow=note)
        self.assertEqual(self.take()["follow"], note)
        self.assertEqual(job["args"], dict(owner="p2", map="Farm", tile=[4,8]))

    def test_follow_return_after_release_may_only_go_back_to_the_farm(self):
        self.seat["map"] = "Forest"
        self.seat["grants"]["travel"] = "1"*32
        self.seat["capabilities"].append("travel")
        note = dict(id="e"*32, step="return")
        for target in ("Forest", "Town", "Mine"):
            with self.assertRaises(ValueError):
                self.client.submit("p2", "travel", [3,8], destination=target, team={"p2":0}, follow=note)
        self.client.submit("p2", "travel", [3,8], destination="Farm", team={"p2":0}, follow=note)
        self.assertEqual(self.take()["follow"], note)

    def test_outing_display_tag_is_limited_to_the_pair_and_real_step(self):
        self.seat["grants"]["travel"] = "1"*32
        self.seat["capabilities"].append("travel")
        gateway.crew.SEATS["p3"] = "guest"
        team = {"p2":0,"p3":0}
        note = dict(id="e"*32, leader="p2", guest="p3", destination="Forest", step="lead")
        options = dict(destination="Forest", enter_only=True, team=team, outing=note)
        for invalid in (dict(note, step="join"), dict(note, guest="p2"), dict(note, text="hello"),
                        dict(note, id=""), dict(note, destination="Town"), dict(note, step="return")):
            with self.assertRaises(ValueError):
                self.client.submit("p2", "travel", [3,8], **dict(options, outing=invalid))
        with self.assertRaises(ValueError):
            self.client.submit("p2", "travel", [3,8], **dict(options, team={"p2":0}))
        self.assertFalse(self.path.exists())
        job = self.client.submit("p2", "travel", [3,8], **options)
        self.assertEqual(job["outing"], note)
        self.assertEqual(job["args"]["data"], {"enterOnly": True})

    def test_enter_public_map_keeps_start_and_checks_actual_landing(self):
        self.seat["grants"]["travel"] = "1"*32
        self.seat["capabilities"].append("travel")
        view = self.client.view("p2")
        job = self.client.submit("p2", "travel", [3, 8], expected=view, destination="Town", enter_only=True)
        self.assertEqual(job, self.take())
        self.assertEqual(job["args"], dict(owner="p2", map="Town", tile=[3, 8], data={"enterOnly": True}))
        self.publish(job, "completed")
        row = self.seat["receipts"][-1]
        row.update(done=[], outcome="done", evidence=dict(map="Town", tile=[3,8], enterOnly=True, actualTile=[1,5],
                   beforeSample=41, afterSample=42, actorConfirmed=True, ready=True))
        for patch_row in (dict(map="Town", tile=[1,5], sample=41), dict(map="Farm", tile=[1,5], sample=42),
                          dict(map="Town", tile=[3,8], sample=42)):
            with patch.dict(self.seat, patch_row):
                self.assertEqual(self.client.query(job)["status"], "unknown")
                self.assertEqual(self.client.pending("p2"), job)
        self.seat.update(map="Town", tile=[1,5], sample=42)
        result = self.client.wait(job)
        self.assertEqual(result["status"], "completed")
        self.assertEqual(result["evidence"]["actualTile"], [1,5])
        self.assertIsNone(self.client.pending("p2"))

    def test_enter_only_rejects_custom_payload_or_non_public_destination(self):
        self.seat["grants"]["travel"] = "1"*32
        self.seat["capabilities"].append("travel")
        stale = dict(self.client.view("p2"), tile=[3,7])
        for extra in (dict(previous="1"*32), dict(expected=stale)):
            with self.assertRaises(ValueError):
                self.client.submit("p2", "travel", [3,8], destination="Town", enter_only=True, **extra)
            self.assertFalse(self.path.exists())
        for change in ({"entry": 1}, {"op": "walk", "destination": None}, {"destination": None},
                       {"destination": "Cabin_a"}, {"destination": "Home"}, {"destination": "Desert"},
                       {"tile": [9,2]}, {"data": {}}, {"data": {"enterOnly": True, "money":1}},
                       {"entry": False, "data": {"enterOnly": True}}, {"entry": False, "data": {"wrong":1}},
                       {"entry": False, "op":"walk", "destination":None, "data":{"enterOnly":True}}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.client.submit("p2", change.get("op", "travel"), change.get("tile", [3,8]), data=change.get("data"),
                                   destination=change.get("destination", "Town"), enter_only=change.get("entry", True))
            self.assertFalse(self.path.exists())

    def test_recover_previous_day_without_reissuing_it(self):
        old = self.submit()
        self.take()
        self.frame["control"]["day"] = self.seat["day"] = 1
        self.assertIsNone(self.client.pending("p2"))
        job = self.submit()
        self.assertNotEqual(job["request"], old["request"])
        self.assertEqual(job, self.take())

    def test_rebind_reconciles_cancelled_job_before_next_dispatch(self):
        for reason in ("f7", "released"):
            with self.subTest(reason=reason):
                old = self.client.submit("p2", "walk", [4, 8])
                self.take()
                self.publish(old, "running")
                if reason == "f7":
                    self.frame["routine"]["id"] = "c"*32
                else:
                    self.frame["routine"]["manual"]["p2"] = self.seat["manual"] = 1
                with patch.dict(self.native, seats={}):
                    self.assertEqual(self.client.wait(old)["reason"], "scope_changed")
                self.publish(old, "cancelled")
                self.seat["receipts"][0].update(reason=reason, unknown=[], outcome="unknown")
                self.seat["grants"]["walk"] = "2"*32
                client = gateway.Gateway(read=self.read)
                job = client.submit("p2", "water", [3, 7])
                self.assertEqual(job, self.take())
                self.assertEqual(job["seq"], old["seq"] + 1)
                self.assertEqual(client.pending("p2"), job)
                self.publish(job, "completed")
                self.assertEqual(client.wait(job)["status"], "completed")

    def test_rebind_keeps_unknown_or_unmatched_original(self):
        old = self.submit()
        self.take()
        self.frame["routine"]["id"] = "c"*32
        self.publish(old, "cancelled")
        receipt = self.seat["receipts"][0]
        for change in (dict(status="unknown"), dict(request="c"*32), dict(seq=99),
                       dict(routine="c"*32), dict(farmer="111"), dict(status="completed")):
            with self.subTest(change=change), patch.dict(receipt, change):
                with self.assertRaises(RuntimeError):
                    self.client.submit("p2", "walk", [4, 8])
                self.assertEqual(self.client.pending("p2"), old)
                self.assertFalse(self.path.exists())
        with patch.dict(self.seat, farmer="222"), self.assertRaises(RuntimeError):
            self.client.submit("p2", "walk", [4, 8])
        self.assertEqual(self.client.pending("p2"), old)

    def take(self):
        data = json.loads(self.path.read_text("utf8"))
        self.path.unlink()
        return data

    def publish(self, job, status):
        row = {k: job[k] for k in ("session", "save", "day", "routine", "seat", "manual",
                                    "farmer", "seq", "request", "op")}
        row.update(status=status, reason="fixture", done=[], skipped=[], remaining=[], unknown=[[3, 7]], evidence={})
        self.seat["nextSeq"] = job["seq"] + 1
        self.tick(0)
        if status in ("accepted", "running"):
            self.seat["active"] = row
            return
        if status == "completed":
            row.update(done=[[3, 7]], unknown=[], evidence=dict(map="Farm", beforeSample=41, afterSample=42,
                       dryBefore=True, wetAfter=True, actorConfirmed=True))
        self.seat.update(active=None, receipts=[row])

    def test_occupied_button_slot_is_never_overwritten(self):
        self.path.write_text("existing button", encoding="utf8")
        with self.assertRaises(RuntimeError):
            self.submit()
        self.assertEqual(self.path.read_text("utf8"), "existing button")
        self.assertEqual(list(self.root.iterdir()), [self.path])

    def test_preflight_checks_host_binding_plot_and_freshness(self):
        for target, key, bad in (
            (self.frame, "save", "other"), (self.frame, "paused", True),
            (self.frame["control"]["players"]["p1"], "name", "other"),
            (self.frame["control"], "session", "../bad"), (self.frame["control"], "day", 1),
            (self.frame["routine"], "manual", {"p2": 1}), (self.frame["routine"], "manual", {"p2": False}),
            (self.native, "v", 0), (self.native, "seq", False),
            (self.seat, "farmer", -202), (self.seat, "farmer", "9223372036854775808"),
            (self.seat, "farmer", "0"), (self.seat, "screen", 0), (self.seat, "name", "other"),
            (self.seat, "phase", "menu"), (self.seat, "active", {"request": "other"}),
            (self.seat, "updated", 996999), (self.seat, "updated", 1000001),
            (self.seat, "capabilities", ["walk"]), (self.seat, "capabilities", "water"),
            (self.seat, "grants", {"water": "broken"}), (self.seat, "grants", ["water"]),
            (self.seat, "nextSeq", 0), (self.seat, "nextSeq", True),
            (self.seat, "map", "Town"), (self.seat, "plot", [3, 7, 100, 100]),
        ):
            with self.subTest(key=key, bad=bad), patch.dict(target, {key: bad}):
                with self.assertRaises((ValueError, RuntimeError)):
                    self.submit()
                self.assertEqual(list(self.root.iterdir()), [])
        for seat, op, tile in (("p1", "water", [3, 7]), ("p2", "water", [2, 7]), ("p2", "shop", [3, 7]),
                               ("p2", "walk", [False, 7]), ("p2", "harvest", [39, 37])):
            with self.subTest(seat=seat, op=op, tile=tile), self.assertRaises(ValueError):
                self.client.submit(seat, op, tile)

    def test_new_publication_is_not_a_new_sample_or_a_new_authorization(self):
        expected = self.client.view("p2")
        self.native["seq"] += 1
        self.assertEqual(self.client.view("p2")["sample"], expected["sample"])
        for target, key, bad in ((self.native, "seq", 30), (self.seat, "sample", 40),
                                 (self.seat, "nextSeq", 6), (self.seat, "nextSeq", 8),
                                 (self.seat, "screen", 1), (self.seat, "farmer", "123"),
                                 (self.seat["grants"], "water", "1"*32)):
            client = gateway.Gateway(read=self.read)
            client.view("p2")
            with self.subTest(key=key, bad=bad), patch.dict(target, {key: bad}):
                with self.assertRaises(RuntimeError):
                    client.submit("p2", "water", [3, 7], expected=expected)
                self.assertFalse(self.path.exists())

    def test_walk_uses_current_map_and_own_grant(self):
        self.seat.update(map="Town", plot=None)
        view = self.client.view("p2")
        job = self.client.submit("p2", "walk", [1, 2], expected=view)
        self.assertEqual(job, self.take())
        self.assertEqual(job["grant"], "d"*32)
        self.assertEqual(job["args"], dict(map="Town", tile=[1, 2], owner="p2"))

    def test_host_ready_check_stops_new_work_but_can_still_query_and_cancel(self):
        before = self.client.view("p2")
        host = self.frame["control"]["players"]["p1"]
        host["menu"] = "ReadyCheckDialog"
        with self.assertRaises(RuntimeError):
            self.client.submit("p2", "water", [3, 7], expected=before)
        self.assertEqual(self.client.view("p2")["hostMenu"], host["menu"])
        self.assertFalse(self.path.exists())
        host["menu"] = None
        job = self.submit()
        self.take()
        self.publish(job, "running")
        host["menu"] = "ReadyCheckDialog"
        self.assertEqual(self.client.query(job)["status"], "running")
        self.assertTrue(self.client.cancel(job))
        self.assertEqual(self.take()["target"], job["request"])

    def test_other_published_seat_conflicts_prevent_dispatch_but_not_stop(self):
        seats = self.native["seats"]
        with patch.dict(gateway.crew.SEATS, p3="other"):
            for change in ({"name": "wrong"}, {"screen": self.seat["screen"]}, {"farmer": self.seat["farmer"]}):
                seats["p3"] = dict(name="other", screen=2, farmer="303")
                seats["p3"].update(change)
                with self.subTest(change=change), self.assertRaises(RuntimeError):
                    self.submit()
            del seats["p3"]
            job = self.submit()
            self.take()
            self.publish(job, "running")
            seats["p3"] = dict(name="wrong", screen=2, farmer="303")
            self.assertEqual(self.client.query(job)["status"], "running")
            self.assertTrue(self.client.cancel(job))
            self.assertEqual(self.take()["target"], job["request"])

    def test_submit_once_restart_query_and_retire_only_the_matching_receipt(self):
        job = self.submit()
        self.assertEqual(self.take(), job)
        self.assertEqual((job["seq"], job["day"], job["farmer"]), (7, 0, "-9100200300400500600"))
        self.assertEqual(job["expires"], 1007000)
        self.assertEqual(job["args"], {"map": "Farm", "owner": "p2", "tile": [3, 7]})
        self.assertEqual(job["grant"], "e" * 32)
        self.assertRegex(job["request"], r"^[0-9a-f]{32}$")
        # 另起 Python 进程，保证恢复没有借用当前实例或全局变量里的请求。
        recovered = subprocess.run([sys.executable, "-B", "-X", "utf8", "-c", """
import json, sys, tempfile, time
from farm_gateway import Gateway, crew
tempfile.tempdir, frame = json.load(sys.stdin)
crew.SAVE, crew.HOST, crew.SEATS = 'farm', 'host', {'p2': 'helper'}
frame['control']['native']['seats']['p2']['updated'] = int(time.time()*1000)
print(json.dumps(Gateway(read=lambda: frame).pending('p2')))
"""], cwd=Path(__file__).resolve().parent, input=json.dumps([str(self.root), self.frame]),
            capture_output=True, encoding="utf8", timeout=15)
        self.assertEqual(recovered.returncode, 0, recovered.stderr)
        self.assertEqual(json.loads(recovered.stdout), job)
        restarted = gateway.Gateway(read=self.read)
        self.assertEqual(restarted.pending("p2"), job)
        with self.assertRaises(RuntimeError):
            restarted.submit("p2", "water", [3, 7])
        self.publish(dict(job, request="c" * 32), "completed")
        for _ in range(3):
            self.assertEqual(restarted.query(job)["status"], "unknown")
            self.assertEqual(restarted.pending("p2"), job)
            self.assertFalse(self.path.exists())
        self.publish(job, "completed")
        self.assertEqual(restarted.wait(job, timeout=0)["done"], [[3, 7]])
        self.assertIsNone(restarted.pending("p2"))
        self.assertEqual(list(self.root.iterdir()), [])

    def test_lost_receipt_only_sends_targeted_cancel_then_reconciles(self):
        job = self.submit()
        self.take()
        result = self.client.wait(job, timeout=.2)
        self.assertEqual(result["status"], "unknown")
        self.assertEqual(result["unknown"], [[3, 7]])
        cancel = self.take()
        self.assertEqual(cancel["kind"], "cancel")
        self.assertEqual(cancel["target"], job["request"])
        self.assertNotEqual(cancel["request"], job["request"])
        self.assertGreater(cancel["expires"], job["expires"])
        self.assertEqual(cancel["seq"], job["seq"])
        self.assertEqual(self.client.pending("p2"), job)
        with self.assertRaises(RuntimeError):
            self.submit()
        self.publish(job, "completed")
        self.assertEqual(self.client.query(job)["done"], [[3, 7]])
        self.assertIsNone(self.client.pending("p2"))

    def test_terminal_unknown_awaits_late_proof_without_retry(self):
        job = self.submit()
        self.take()
        self.publish(job, "unknown")
        self.assertEqual(self.client.wait(job)["status"], "unknown")
        self.assertEqual(self.client.pending("p2"), job)
        self.assertFalse(self.path.exists())
        self.publish(job, "completed")
        self.assertEqual(self.client.query(job)["done"], [[3, 7]])
        self.assertIsNone(self.client.pending("p2"))

    def test_no_old_receipt_or_cancellation_after_switching_worlds(self):
        job = self.submit()
        self.take()
        self.publish(job, "completed")
        for target, key, value in ((self.frame, "save", "other"), (self.seat, "farmer", "203"),
                                   (self.frame["control"], "day", 1), (self.frame["control"], "session", "9"*32)):
            with self.subTest(key=key), patch.dict(target, {key: value}):
                result = self.client.wait(job, timeout=0)
                self.assertEqual(result["status"], "unknown")
                self.assertFalse(self.path.exists())
        self.frame["control"]["session"] = "9"*32
        self.assertIsNone(self.client.pending("p2"))

    def test_no_second_job_on_stale_grant_rejection(self):
        job = self.submit()
        self.take()
        self.seat["grants"]["water"] = "1"*32
        self.publish(job, "rejected")
        self.seat["receipts"][0]["reason"] = "grant_changed"
        result = self.client.wait(job)
        self.assertEqual((result["status"], result["reason"]), ("rejected", "grant_changed"))
        self.assertFalse(self.path.exists())

    def test_take_deadline_is_separate_from_execution_and_reconciliation(self):
        job = self.submit()
        self.take()
        self.publish(job, "accepted")
        self.assertEqual(self.client.query(job)["status"], "accepted")
        self.tick(8)
        self.publish(job, "running")
        self.assertEqual(self.client.query(job)["status"], "running")

        def finish_at_deadline(delay):
            self.tick(delay)
            self.publish(job, "completed")

        self.sleep.side_effect = finish_at_deadline
        self.assertEqual(self.client.wait(job, timeout=.1)["done"], [[3, 7]])
        self.assertFalse(self.path.exists())

    def test_user_stop_never_overwrites_an_uncollected_job(self):
        job = self.submit()
        self.assertFalse(self.client.cancel(job))
        messages = []

        def game(delay):
            self.tick(delay)
            if self.seconds < 1.5:
                self.assertEqual(json.loads(self.path.read_text("utf8")), job)
                return
            message = self.take()
            messages.append(message)
            self.publish(job, "running" if message["kind"] == "job" else "cancelled")

        self.sleep.side_effect = game
        self.assertEqual(self.client.wait(job, stop=lambda: True)["status"], "cancelled")
        self.assertEqual(messages[0], job)
        self.assertEqual(messages[1]["target"], job["request"])
        self.assertEqual(len(messages), 2)
        next_job = self.submit()
        self.take()
        self.assertFalse(self.client.cancel(job))
        self.assertEqual(self.client.pending("p2"), next_job)
        self.assertFalse(self.path.exists())

    def test_connection_loss_during_poll_only_queries_on_reconnect(self):
        job = self.submit()
        self.take()
        self.publish(job, "running")
        with patch.object(self.client, "read", side_effect=ConnectionError("offline")):
            self.assertEqual(self.client.query(job)["status"], "unknown")
        self.assertEqual(self.client.pending("p2"), job)
        self.publish(job, "completed")
        self.assertEqual(self.client.wait(job)["done"], [[3, 7]])
        self.assertFalse(self.path.exists())

    def test_cancel_can_lose_to_completion_without_losing_credit(self):
        job = self.submit()
        self.take()
        self.publish(job, "running")
        gateway.crew.STOP.touch()

        def finish(delay):
            self.tick(delay)
            self.assertEqual(self.take()["target"], job["request"])
            self.publish(job, "completed")

        self.sleep.side_effect = finish
        self.assertEqual(self.client.wait(job)["done"], [[3, 7]])
        self.assertFalse(self.client.cancel(job))
        self.assertFalse(self.path.exists())

    def test_cancel_does_not_wait_on_read_or_control_lock(self):
        job = self.submit()
        self.take()
        self.publish(job, "running")
        self.seat.update(phase="busy", grants={})
        entered, release = Event(), Event()

        def blocked_read():
            entered.set()
            self.assertTrue(release.wait(5))
            return self.read()

        self.client.read = blocked_read
        with patch.object(gateway.crew, "ROOT", self.root), gateway.crew.control_lock(), ThreadPoolExecutor(2) as pool:
            waiting = pool.submit(self.client.wait, job)
            try:
                self.assertTrue(entered.wait(2))
                self.assertTrue(pool.submit(self.client.cancel, job).result(2))
                self.assertEqual(self.take()["target"], job["request"])
                self.publish(job, "cancelled")
            finally:
                release.set()
            self.assertEqual(waiting.result(2)["status"], "cancelled")


if __name__ == "__main__":
    unittest.main()
