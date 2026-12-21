"""T15 单席回路。保留真实投递与对账，模拟只读快照和游戏取件。"""
from contextlib import redirect_stdout
from copy import deepcopy
from io import StringIO
import json
import socket
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch

import farm_actions
import farm_crew as crew
from farm_gateway import Gateway
import farm_permissions as cli
import farm_tasks as tasks


SAMPLE = json.loads(Path(__file__).with_name("tests").joinpath("native", "receipts.json").read_text("utf8"))


class NativeCase(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(tempfile, "tempdir", str(self.root)))
        names = {"p2": "A", "p3": "B"}
        plots = {"p2": (3, 7, 38, 37), "p3": (3, 43, 38, 74)}
        self.enterContext(patch.multiple(crew, HOST="host", SAVE="trial", ROOT=self.root, STOP=self.root/"crew.stop",
                                         SEATS=names, PLOTS=plots))
        connect = socket.socket.connect

        def guarded(sock, address):
            if isinstance(address, tuple) and address[1] == 8770:
                self.fail("控制器试图连接旧服务")
            return connect(sock, address)

        self.enterContext(patch.object(socket.socket, "connect", guarded))
        self.host = self.enterContext(patch.object(farm_actions, "_host", side_effect=self.read))
        self.actions, self.replies = [], []
        self.seats = {
            seat: dict(name=names[seat], day=0, farmer=str(101 * i), screen=i-1, map="Farm", tile=[5, 5],
                       manual=0, phase="ready", menu=None, dialogue=False, sleep="awake", energy=40, plot=list(plots[seat]),
                       active=None, receipts=[], nextSeq=7, sample=41, updated=self.now(),
                       capabilities=["walk", "water", "harvest"],
                       grants=dict(walk="1"*32, water="2"*32, harvest="3"*32))
            for i, seat in enumerate(names, start=2)
        }
        self.farm = dict(crops=[dict(x=x, y=7, water=True, harvest=False) for x in range(3, 7)], empty=[])
        self.native = dict(v=1, seq=1, seats=self.seats, farmUpdated=self.now()-100,
                           night=dict(day=0, due=False, blocked=False, readyCheck=False, changingDay=False))
        self.frame = dict(save="trial", time=910, paused=False, routine=dict(id="1"*32, manual={}, farm=self.farm),
                          control=dict(session="a"*32, day=0, players={"p1": dict(name="host")}, native=self.native))

    @staticmethod
    def now():
        return int(time.time()*1000)

    def publish(self, job, reply):
        seat = self.seats[job["seat"]]
        row = deepcopy(reply)
        for k in ("seq", "op", "request", "save", "session", "day", "seat", "routine", "manual", "farmer"):
            row[k] = job[k]
        seat["nextSeq"] = job["seq"] + 1
        seat["sample"] += 2
        seat["receipts"].append(row)
        self.native["farmUpdated"] += 1

    def read(self):
        self.native["seq"] += 1
        for path in self.root.glob("*.action"):
            job = json.loads(path.read_text("utf8"))
            path.unlink()
            self.actions.append(job)
            self.assertEqual(job["kind"], "job")
            self.assertTrue(self.replies, f"意外投递 {job['seat']} {job['op']} {job['args']['tile']}")
            reply = self.replies.pop(0)
            if callable(reply):
                reply = reply(job)
            self.publish(job, reply)
        return deepcopy(self.frame)

    def cli(self, *args):
        with redirect_stdout(StringIO()) as output:
            code = cli.main(args)
        return code, json.loads(output.getvalue())


class NativeLoopTest(NativeCase):
    def relay(self, tiles):
        return tasks.relay("p2", "water", tiles)

    def test_relay_does_not_send_unknown_or_skipped_tiles_to_another_seat(self):
        for case, key in (("already_wet", "skipped"), ("water_interrupted", "unknown")):
            with self.subTest(case=case):
                self.actions.clear()
                self.replies = [SAMPLE["cases"][case]["receipt"]]
                result = self.relay([[3, 7]])
                self.assertEqual(len(result["attempts"]), 1)
                self.assertEqual(result["attempts"][0][key], [[3, 7]])
                self.assertEqual([job["seat"] for job in self.actions], ["p2"])
                self.assertFalse(result["done"] or result["remaining"])

    def test_relay_attempts_only_the_candidate_and_cannot_submit_foreign_work(self):
        # 队友在线但这次没有浇水许可。发布完整名单也不能借用原责任席的普通权限。
        self.seats["p3"]["grants"].pop("water")
        self.seats["p3"]["capabilities"].remove("water")
        interrupted = dict(SAMPLE["cases"]["water_interrupted"]["receipt"], unknown=[[4, 7]])
        self.replies = [SAMPLE["receipts"][0], interrupted]
        result = self.relay([[3, 7], [4, 7], [5, 7]])
        self.assertEqual(result["done"], [[3, 7]])
        self.assertEqual(result["unknown"], [[4, 7]])
        self.assertEqual(result["remaining"], [[5, 7]])
        first, second = result["attempts"]
        self.assertEqual((first["seat"], first["remaining"]), ("p2", [[5, 7]]))
        self.assertEqual((second["seat"], second["status"], second["requests"]), ("p3", "rejected", []))
        self.assertEqual([(job["seat"], job["args"]["tile"]) for job in self.actions],
                         [("p2", [3, 7]), ("p2", [4, 7])])
        self.assertFalse(list(self.root.glob("*.action")))

    def test_relay_stops_before_the_second_tile_on_day_change(self):
        def change_day():
            frame = self.read()
            if self.actions:
                self.frame["control"]["day"] = self.seats["p2"]["day"] = self.seats["p3"]["day"] = 1
            return frame

        self.host.side_effect = change_day
        self.replies = [SAMPLE["receipts"][0]]
        result = self.relay([[3, 7], [4, 7]])
        self.assertEqual(result["done"], [[3, 7]])
        self.assertEqual(result["unknown"], [[4, 7]])
        self.assertFalse(result["remaining"])
        self.assertEqual(len(result["attempts"]), 1)
        self.assertEqual([(job["seat"], job["args"]["tile"]) for job in self.actions], [("p2", [3, 7])])

    def test_next_tile_uses_the_new_grant_after_the_completion_frame(self):
        first, second = SAMPLE["receipts"][:2]
        self.replies = [first, second]
        seat = self.seats["p2"]
        reads = 0

        def refresh():
            nonlocal reads
            if len(self.actions) == 1:
                reads += 1
                if reads == 1:
                    seat.update(phase="unavailable", grants={}, capabilities=[])
                else:
                    seat.update(phase="ready", grants=dict(water="9"*32), capabilities=["water"])
                    seat["sample"] += 1
            return self.read()

        self.host.side_effect = refresh
        result = crew.work_tiles("p2", "water", [[3, 7], [4, 7]])
        self.assertEqual((result["done"], result["skipped"]), ([[3, 7]], [[4, 7]]))
        self.assertEqual([job["grant"] for job in self.actions], ["2"*32, "9"*32])

    def test_mixed_batch_stops_on_unknown_and_only_marks_proven_remaining(self):
        self.replies = SAMPLE["receipts"][:3]
        result = crew.work_tiles("p2", "water", [[x, 7] for x in range(3, 7)], day=0)
        self.assertEqual({key: result[key] for key in SAMPLE["expected"]}, SAMPLE["expected"])
        self.assertEqual(result["requests"], [job["request"] for job in self.actions])
        self.assertEqual([job["args"]["tile"] for job in self.actions], [[3, 7], [4, 7], [5, 7]])
        self.assertEqual(len(set(result["requests"])), 3)

    def test_handoff_never_borrows_a_regular_grant_or_guesses_from_a_missing_tile(self):
        handoff = dict(seat="p2", action="water", **SAMPLE["expected"])

        def check():
            return crew.work_tiles("p3", "water", [[6, 7]], handoff=handoff, day=0)

        denied = check()
        self.assertEqual(denied["status"], "rejected")
        self.assertEqual(denied["remaining"], [[6, 7]])
        self.farm["crops"].clear()
        self.assertEqual(check()["unknown"], [[6, 7]])
        self.farm["settled"] = [[6, 7]]
        self.assertEqual(check()["skipped"], [[6, 7]])
        del self.farm["settled"]
        self.farm["crops"].append(dict(x=6, y=7, water=False, harvest=True))
        wet = check()
        self.assertEqual(wet["skipped"], [[6, 7]])
        self.assertFalse(wet["remaining"] or wet["done"])
        self.native["farmUpdated"] -= 5000
        self.assertEqual(check()["unknown"], [[6, 7]])
        self.assertFalse(self.actions)
        self.assertFalse(list(self.root.glob("*.action")))

    def test_approved_relay_binds_original_request_and_team(self):
        team = {"p2": 0, "p3": 0}
        tile = [6, 7]
        success = deepcopy(SAMPLE["receipts"][0])
        success["done"] = [tile]
        success["evidence"]["tile"] = tile
        self.replies = [SAMPLE["receipts"][3], success]
        source = crew.work_tiles("p2", "water", [tile], day=0, team=team)
        self.assertEqual(source["remaining"], [tile])
        result = crew.work_tiles("p3", "water", [tile], day=0, handoff=source, team=team)
        self.assertEqual(result["done"], [tile])
        job = self.actions[-1]
        self.assertEqual(job["team"], team)
        self.assertEqual(job["args"]["previous"], self.actions[0]["request"])
        self.assertEqual(job["args"]["owner"], "p2")

    def test_relay_must_recheck_current_crop_owner_and_team(self):
        team = {"p2": 0, "p3": 0}
        tile = [6, 7]
        self.seats["p2"]["energy"] = 1
        source = crew.work_tiles("p2", "water", [tile], day=0, team=team)
        self.farm["crops"][-1].update(water=False)
        self.native["farmUpdated"] += 1
        def relay():
            return crew.work_tiles("p3", "water", [tile], day=0, team=team, handoff=source)
        self.assertEqual(relay()["skipped"], [tile])
        self.farm["crops"][-1].update(water=True)
        self.frame["routine"]["manual"]["p2"] = 1
        self.seats["p2"]["manual"] = 1
        self.assertEqual(relay()["unknown"], [tile])
        self.assertFalse(self.actions)

    def test_only_skipped_displays_zero_production(self):
        self.replies = [SAMPLE["cases"]["already_wet"]["receipt"]]
        code, result = self.cli("water", "p2", "3,7")
        self.assertEqual(code, 0)
        self.assertEqual(result["skipped"], [[3, 7]])
        self.assertFalse(result["done"] or result["remaining"])
        self.assertIn("无需处理", result["message"])
        self.assertIn("完成 0 格", result["message"])

    def test_occupied_tile_is_not_credited_or_reassigned(self):
        self.replies = [dict(status="blocked", reason="reserved", done=[], skipped=[], remaining=[],
                             unknown=[[3, 7]], evidence={})]
        result = crew.work_tiles("p2", "water", [[3, 7]])
        self.assertFalse(result["done"] or result["remaining"])
        self.assertEqual(result["unknown"], [[3, 7]])
        self.assertEqual([job["seat"] for job in self.actions], ["p2"])

    def test_walk_needs_position_and_supports_no_other_map(self):
        self.seats["p2"]["map"] = "Town"
        proof = dict(map="Town", tile=[4, 5], beforeSample=42, afterSample=43, actorConfirmed=True)
        reply = dict(status="completed", evidence=proof, done=[], remaining=[], skipped=[], unknown=[])
        self.replies = [reply, dict(reply, evidence=dict(proof, map="Farm"))]
        code, result = self.cli("walk", "p2", "4,5")
        self.assertEqual((code, result["status"]), (0, "completed"))
        self.assertEqual(result["request"], self.actions[0]["request"])
        self.assertEqual(self.actions[0]["args"], dict(map="Town", tile=[4, 5], owner="p2"))
        code, result = self.cli("walk", "p2", "4,5")
        self.assertEqual((code, result["status"]), (1, "unknown"))

    def test_old_bridge_never_falls_back(self):
        self.native["v"] = 0
        self.assertFalse(cli.capabilities("p2")["active"])
        result = crew.work_tiles("p2", "water", [[3, 7]])
        self.assertTrue(result["reason"])
        self.assertEqual(result["unknown"], [[3, 7]])
        self.assertFalse(self.actions)

    def test_reconnect_queries_original_unknown_and_does_not_post_again(self):
        self.replies = [dict(SAMPLE["cases"]["water_interrupted"]["receipt"], status="unknown")]
        first = crew.work_tiles("p2", "water", [[3, 7]])
        original = self.actions[0]
        self.assertEqual(first["unknown"], [[3, 7]])
        with patch.dict(self.native, seats={}):
            self.assertEqual(crew.work_tiles("p2", "water", [[3, 7]])["unknown"], [[3, 7]])
        self.assertEqual(crew.work_tiles("p2", "water", [[3, 7]])["unknown"], [[3, 7]])
        self.seats["p2"]["receipts"].clear()
        self.publish(original, SAMPLE["receipts"][0])
        client = Gateway()
        self.assertEqual(client.query(client.pending("p2"))["done"], [[3, 7]])
        self.assertIsNone(client.pending("p2"))
        self.assertEqual(len(self.actions), 1)


if __name__ == "__main__":
    unittest.main()
