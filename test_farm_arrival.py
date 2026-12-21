"""用虚拟坐标验证接单人的移动和到场回执。"""
import unittest
from copy import deepcopy
import json
from pathlib import Path
import tempfile
import time
from unittest.mock import patch

import farm_gateway as gateway

import farm_crew as crew
from farm_arrival import arrive, respond
from stardew_plugin import Stardew


class NearbyTest(unittest.TestCase):
    def test_reserved_teammates_and_host_are_never_selected(self):
        from farm_arrival import nearby_tile
        at = dict(map="Farm", x=10, y=5)
        seats = dict(p2=dict(map="Farm", tile=[5,4]), p3=dict(map="Farm", tile=[9,5]))
        frame = dict(host=at, control=dict(native=dict(seats=seats)))
        self.assertEqual(nearby_tile(frame, at, "p2", reserved={(10,4)}), [10,6])
        self.assertEqual(nearby_tile(frame, at, "p3"), [9,5])
        self.assertIsNone(nearby_tile(frame, at, "p4"))
        self.assertIsNone(nearby_tile(frame, dict(at,x=-1), "p2"))
        frame["host"] = dict(at,x=6)
        self.assertEqual(nearby_tile(frame, at, "p2"), [10,5])


class HelpGame:
    """临时目录读真实投递文件，在 JRP 样本中回填本席事实。"""
    def __init__(self, case, ticket):
        root = Path(case.enterContext(tempfile.TemporaryDirectory()))
        case.enterContext(patch.object(tempfile, "tempdir", str(root)))
        case.enterContext(patch.multiple(crew, ROOT=root, STOP=root/"stop", HOST=crew.HOST or "host",
                                         SAVE=crew.SAVE or "demo"))
        case.enterContext(patch("http.client.HTTPConnection.request", side_effect=AssertionError("旧服务禁用")))
        self.now = int(time.time()*1000)
        self.seats = {}
        self.host = dict(map="Farm", x=22, y=8)
        self.night = dict(day=0, blocked=False, changingDay=False, due=False, waiting=False, readyCheck=False)
        self.native = dict(v=1, seq=8, seats=self.seats, host=dict(name=crew.HOST), hostUpdated=self.now, night=self.night)
        self.players = {"p1":dict(name=crew.HOST, focused=True, menu=None)}
        self.frame = dict(save=crew.SAVE, time=930, paused=False, host=self.host, help=ticket,
                          control=dict(players=self.players, day=0, session="a"*32, native=self.native),
                          routine=dict(id="r", manual={}))
        self.populate()
        self.actions = []
        self.after = lambda job, row: None
        self.running = False
        self.reply = "completed"
        self.send = gateway._send
        case.enterContext(patch.object(gateway, "_send", side_effect=self.post))
        case.enterContext(patch("farm_actions._host", side_effect=self.read))

    def populate(self):
        self.seats.clear()
        for index, (key, name) in enumerate(crew.SEATS.items(), 1):
            grants = {op:"d"*32 for op in ("say","emote","walk","travel","bedtime")}
            self.seats[key] = dict(name=name, screen=index, farmer=str(-index), day=0, sample=5, updated=self.now,
                                   worldUpdated=self.now, map="Farm", tile=[2+index,3], manual=0, phase="ready",
                                   nextSeq=1, grants=grants, capabilities=list(grants), active=None, receipts=[],
                                   menu=None, dialogue=False, options=dict(social=dict(emotes=["hi","heart"])),
                                   sleep="awake", world=dict(name=name, home="Cabin"+key, bed=[4,9]))
            self.players[key] = dict(name=name, focused=True)

    def read(self):
        return deepcopy(self.frame)

    def post(self, message):
        self.send(message)
        path = gateway._slot(message)
        job = json.loads(path.read_text("utf8"))
        path.unlink()
        seat, op, args = job["seat"], job["op"], job["args"]
        row = self.seats[seat]
        self.native["seq"] += 1
        row["sample"] += 2
        row["nextSeq"] = job["seq"]+1
        if job["kind"] == "cancel":
            assert job["target"] == row["active"]["request"]
            self.actions.append((seat, "cancel", args))
            row.update(phase="ready", receipts=[dict(row["active"], status="cancelled")], active=None)
            return
        self.actions.append((seat, op, args))
        facts = dict(map=args["map"], tile=args["tile"], beforeSample=row["sample"]-2, afterSample=row["sample"],
                     attempted=True, ready=True, actorConfirmed=True)
        if op == "emote":
            facts["emote"] = args["data"]["text"]
        if op == "bedtime":
            facts.update(answerSample=row["sample"]-1, inBed=True, phase="waiting")
        result = dict(job, status=self.reply, outcome="done", reason="测试回执", evidence=facts,
                      done=[], skipped=[], remaining=[], unknown=[])
        if self.running and op in ("walk","travel"):
            row.update(phase="busy", active=dict(result,status="running"))
        else:
            row.update(receipts=[result])
            if self.reply == "completed" and op in ("walk","travel"):
                row.update(map=args["map"], tile=args["tile"].copy())
        self.after(job, row)


class ArrivalTest(unittest.TestCase):
    def setUp(self):
        self.ticket = {"id":"af"*16, "at":{"map":"Farm","x":20,"y":8}}
        self.game = HelpGame(self, self.ticket)
        self.player = self.game.seats["p2"]

    def go(self, current=lambda: True):
        return arrive("p2", self.ticket, current)

    def ops(self):
        return [op for _,op,_ in self.game.actions]

    def test_cross_map_in_one_job_then_greet_with_the_original_ticket(self):
        self.player.update(map="Town")
        self.assertEqual(self.go()["status"], "arrived")
        self.assertEqual(self.ops(), ["travel","emote"])
        travel, greet = self.game.actions
        self.assertEqual(travel[2]["map"], "Farm")
        self.assertEqual(travel[2]["tile"], [20,8])
        self.assertEqual(greet[2]["data"], dict(text="hi", ticket=self.ticket["id"]))

    def test_help_id_tracks_only_the_outbound_walk_and_travel(self):
        jobs = []
        self.game.after = lambda job, row: jobs.append(job)
        self.ticket["at"] = dict(map="BusStop", x=17, y=12)
        self.player["world"]["farmGate"] = [12, 10]
        result = respond("p2", self.ticket, lambda:True, self.game.read, self.game.frame, return_to_farm=True)
        self.assertEqual(result["status"], "arrived")
        self.assertEqual(self.ops(), ["travel", "emote", "travel"])
        self.assertEqual([j.get("helpId") for j in jobs], [self.ticket["id"], None, None])
        self.assertEqual(jobs[1]["args"]["data"]["ticket"], self.ticket["id"])
        jobs.clear()
        self.ticket["at"] = dict(map="Farm", x=20, y=8)
        self.assertEqual(self.go()["status"], "arrived")
        self.assertEqual(jobs[0]["op"], "walk")
        self.assertEqual(jobs[0]["helpId"], self.ticket["id"])

    def test_pot_walk_and_greeting_are_not_ordinary_help(self):
        jobs = []
        self.game.after = lambda job, row: jobs.append(job)
        self.ticket.update(to="p2", pot={"x":21, "y":8})
        self.assertEqual(self.go()["status"], "arrived")
        self.assertEqual(self.ops(), ["walk", "emote"])
        self.assertFalse(any("helpId" in job for job in jobs))

    def test_same_map_and_already_nearby(self):
        self.assertEqual(self.go()["status"], "arrived")
        self.assertEqual(self.ops(), ["walk","emote"])
        self.player.update(tile=[21,7])
        self.assertEqual(self.go()["status"], "arrived")
        self.assertEqual(self.ops(), ["walk","emote","emote"])

    def test_no_path_after_warp_rechecks_the_call_and_walks_to_a_new_neighbor(self):
        self.ticket["at"] = dict(map="BusStop", x=17, y=12)
        self.game.frame["host"] = self.ticket["at"]
        def blocked(job, row):
            if job["op"] == "travel":
                row.update(map="BusStop",tile=[11,23])
                row["receipts"][-1].update(status="blocked",reason="no_path",outcome="unknown",evidence={})
        self.game.after = blocked
        self.assertEqual(self.go()["status"],"arrived")
        self.assertEqual(self.ops(),["travel","walk","emote"])
        self.assertEqual(self.game.actions[0][2]["tile"],[16,12])
        self.assertNotIn(self.game.actions[1][2]["tile"], [[16,12],[17,12]])

    def test_ordinary_help_with_no_reachable_neighbor_returns_without_greeting(self):
        self.ticket["at"] = dict(map="BusStop", x=17, y=12)
        self.game.frame["host"] = self.ticket["at"]
        self.player["world"]["farmGate"] = [12,10]
        def blocked(job, row):
            if job["args"]["map"] == "BusStop":
                row.update(map="BusStop",tile=[11,23])
                row["receipts"][-1].update(status="blocked",reason="no_path",outcome="unknown",evidence={})
        self.game.after = blocked
        result = respond("p2",self.ticket,lambda:True,self.game.read,self.game.frame,return_to_farm=True)
        self.assertEqual(result["status"],"blocked")
        self.assertNotIn("emote",self.ops())
        self.assertEqual(self.player["map"],"Farm")
        attempts = [tuple(a["tile"]) for _,_,a in self.game.actions if a["map"]=="BusStop"]
        self.assertEqual(len(attempts),len(set(attempts)))
        self.assertEqual(len(attempts),8)

    def test_no_path_does_not_change_a_pot_bank_or_reuse_a_revoked_call(self):
        for pot in (True,False):
            self.game.actions.clear()
            self.ticket.update(to="p2")
            self.game.frame.update(help=self.ticket)
            if pot:
                self.ticket["pot"] = {"x":21,"y":8}
            else:
                self.ticket.pop("pot")
            def blocked(job, row):
                row.update(tile=[3,3])
                row["receipts"][-1].update(status="blocked",reason="no_path",outcome="unknown",evidence={})
                if not pot:
                    self.game.frame.update(help=None)
            self.game.after = blocked
            self.assertNotEqual(self.go()["status"],"arrived")
            self.assertEqual(self.ops(),["walk"])

    def test_only_specific_bank_works_even_when_beside_pot(self):
        self.ticket.update(to="p2", pot={"x":21,"y":8})
        for p in ([19,8],[22,9],[21,8]):
            self.game.actions.clear()
            self.player.update(tile=p)
            self.assertEqual(self.go()["status"], "arrived")
            self.assertEqual(self.ops(), ["walk","emote"])
            self.assertEqual(self.game.actions[0][2]["tile"], [20,8])

    def test_bad_bank_wrong_map_and_stale_read_after_claimed_success(self):
        self.ticket.update(to="p2", pot={"x":21,"y":8})
        for change in (dict(tile=[21,8]),dict(tile=[22,9]),dict(tile=[19,8]),dict(map="Town"),dict(sample=5)):
            with self.subTest(change=change):
                self.game.after = lambda job,row: row.update(change)
                self.game.actions.clear()
                self.player.update(map="Farm", tile=[2,1], sample=5)
                self.assertNotEqual(self.go()["status"], "arrived")
                self.assertEqual(self.ops(), ["walk"])

    def test_bad_target_never_issues_travel_or_greeting(self):
        self.player.update(map="Town")
        for change in (dict(to="p3"),dict(pot={"x":20,"y":8}),dict(pot={"x":50,"y":1}),
                       dict(at=dict(map="Farm",x=-1,y=8)), dict(at=dict(map="Unknown",x=2,y=5)),
                       dict(at=dict(map="Farm",x=True,y=8))):
            with self.subTest(change=change), patch.dict(self.ticket, change):
                self.assertNotEqual(self.go()["status"], "arrived")
                self.assertFalse(self.ops())

    def test_sighting_needs_no_reissue_during_the_same_walk(self):
        self.game.running = True
        def tick(_):
            self.game.seats["p3"]["tile"] = [18,8]
            row = self.player["active"]
            row.update(status="completed",reason="队友出现，原始文字变化")
            self.player.update(active=None,phase="ready",receipts=[row],tile=[20,8])
        with patch("farm_gateway.time.sleep",side_effect=tick):
            self.assertEqual(self.go()["status"],"arrived")
        self.assertEqual(self.ops(),["walk","emote"])

    def test_noncompletion_cannot_greet(self):
        for status in ("blocked","interrupted","cancelled","unknown"):
            with self.subTest(status=status):
                self.game.reply=status
                self.game.actions.clear()
                self.frame_reset()
                self.assertNotEqual(self.go()["status"], "arrived")
                self.assertEqual(self.ops(), ["walk"])

    def frame_reset(self):
        self.game.frame["control"]["session"] = str(self.game.native["seq"]%10)*32

    def test_cancelled_before_and_while_moving(self):
        self.assertEqual(self.go(lambda:False)["status"],"cancelled")
        self.assertFalse(self.ops())
        self.game.running = True
        self.player["map"] = "Town"
        self.assertEqual(self.go(lambda: not self.ops())["status"],"cancelled")
        self.assertEqual(self.ops(),["travel","cancel"])

    def test_target_replaced_while_moving_cancels_the_exact_job(self):
        self.game.running = True
        self.game.after = lambda job,row: self.game.frame.update(help=dict(self.ticket,at=dict(map="Town",x=2,y=3)))
        self.assertEqual(self.go()["status"], "cancelled")
        self.assertEqual(self.ops(), ["walk","cancel"])

    def test_next_grant_may_arrive_one_sample_after_completion(self):
        def delay(job,row):
            if job["op"] == "walk":
                row.update(phase="unavailable")
        self.game.after = delay
        def grant(_):
            self.player.update(phase="ready",sample=self.player["sample"]+1)
        with patch("farm_arrival.time.sleep",side_effect=grant) as tick:
            self.assertEqual(self.go()["status"],"arrived")
        tick.assert_called_once()
        self.assertEqual(self.ops(),["walk","emote"])

    def test_cancel_while_waiting_for_next_grant(self):
        self.game.after = lambda job,row:row.update(phase="unavailable")
        with patch("farm_arrival.time.sleep") as tick:
            self.assertEqual(self.go(lambda:not tick.called)["status"],"cancelled")
        self.assertEqual(self.ops(),["walk"])

    def test_unavailable_position_or_human_takeover_blocks_actions(self):
        for bad in (dict(updated=0),dict(tile=[True,1]),dict(menu="ShopMenu"),dict(name="Other"),dict(manual=1)):
            with self.subTest(bad=bad), patch.dict(self.player,bad):
                self.assertNotEqual(self.go()["status"],"arrived")
                self.assertFalse(self.ops())
        with patch("farm_actions._host",side_effect=TimeoutError):
            self.assertEqual(self.go()["status"],"blocked")

    def test_handoff_and_receipt_keep_selected_pot(self):
        plugin = Stardew()
        self.ticket.update(to="auto",pot=dict(x=21,y=8))
        plugin.send("p2",self.ticket,"帮忙收一下？")
        message = plugin.receive("p3")
        self.assertEqual(message["pot"],self.ticket["pot"])
        plugin.send("p3",message,"我来。")
        self.assertEqual(plugin.receive("p2")["pot"],self.ticket["pot"])
