"""离线验收。smoke.ps1 额外使用真实 C# JRP 服务。"""
import json
import os
from concurrent.futures import ThreadPoolExecutor
from threading import Event
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from jizaihou.core.kernel import JizaiKernel

import farm_crew as crew
import farm_help as demo
from stardew_plugin import Stardew
from test_farm_arrival import HelpGame


class HelpTest(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(tempfile, "tempdir", str(self.root)))
        self.kernel = self.enterContext(JizaiKernel(home=self.root, auto_load_plugins=False))
        self.plugin = Stardew(os.getenv("STARDEW_TEST_JRP"))
        self.kernel.register_plugin(self.plugin)
        self.dispatch = self.kernel.commands.dispatch
        self.enterContext(patch.multiple(crew, HOST="host", ROOT=self.root, STOP=self.root / "crew.stop", SAVE="test-farm"))
        self.ticket = {"id": "offline-42", "at": {"map": "Farm", "x": 20, "y": 8}}
        if self.plugin.endpoint:
            hello = self.plugin.client.handshake(self.plugin.endpoint)
            self.assertTrue(hello["inspect_only"])
            self.assertEqual(hello["version"], "1.1")
            snapshot = self.dispatch("stardew.host")
            self.assertEqual(snapshot["host"], dict(map="Farm",x=22,y=8))
            self.assertEqual(snapshot["help"], self.ticket)
            self.assertEqual(snapshot["save"], crew.SAVE)
            self.assertEqual(snapshot["time"], 930)
            self.ticket = snapshot["help"]
        self.game = HelpGame(self, self.ticket)
        self.root = crew.ROOT
        self.host = self.game.frame
        self.enterContext(patch.object(self.plugin.client, "inspect", side_effect=lambda _: {"value":self.game.read()}))
        self.ask = self.enterContext(patch.object(demo, "ask"))
        self.lines = []

        def record(job,row):
            if job["op"] == "say":
                self.assertEqual(job["args"]["data"]["ticket"], self.ticket["id"])
                self.lines.append((job["seat"], job["args"]["data"]["text"]))
        self.game.after = record

    def test_delivery(self):
        self.ask.side_effect = [({"choice": "转交", "text": "Gemini，去农场搭把手？"}, ""),
                                ({"choice": "接手", "text": "收到，农场见。"}, "")]
        snapshot = self.dispatch("stardew.host")
        self.assertEqual(snapshot["host"]["x"], 22)
        self.assertEqual(snapshot["help"], self.ticket)
        demo.relay(self.dispatch, snapshot["help"])
        self.assertEqual([c.args[0] for c in self.ask.call_args_list], ["p2", "p3"])
        message = json.loads(self.ask.call_args_list[1].args[1].splitlines()[-1])
        self.assertEqual(message, {**self.ticket, "from": "p2", "text": "Gemini，去农场搭把手？"})
        self.assertEqual(self.lines, [("p2", "转交 · Gemini，去农场搭把手？"),
                                      ("p3", "接手 · 收到，农场见。")])
        self.assertFalse(self.plugin.mail)

    def test_no_transfer_no_gemini(self):
        self.ask.return_value = ({"choice": "婉拒", "text": "这会儿走不开。"}, "")
        demo.relay(self.dispatch, self.ticket)
        self.assertEqual(self.ask.call_count, 1)
        self.assertIsNone(self.dispatch("stardew.receive", "p3"))
        self.assertEqual(len(self.lines), 1)

    def test_disconnected_mailbox(self):
        self.ask.return_value = ({"choice": "转交", "text": "能接一下吗？"}, "")
        def disconnected(cmd, *args):
            if cmd != "stardew.send":
                return self.dispatch(cmd, *args)
        demo.relay(disconnected, self.ticket)
        self.assertEqual(self.ask.call_count, 1)
        self.assertFalse(self.lines)

    def test_listen_once(self):
        crew.STOP.write_text("previous stop", encoding="utf8")
        snapshots = [None, self.host, self.host]
        def run(cmd, *args):
            if cmd == "stardew.host":
                if len(snapshots) == 1:
                    crew.STOP.touch()
                return snapshots.pop(0)
            return self.dispatch(cmd, *args)
        with patch.object(demo.time, "sleep"), patch.object(demo, "relay") as relay:
            demo.listen(run)
            relay.assert_called_once()
            self.assertEqual(relay.call_args.args, (run,self.ticket))
        archived = next((self.root / "_versions").glob("crew.stop.*"))
        self.assertEqual(archived.read_text(encoding="utf8"), "previous stop")

    def test_farm_and_unload(self):
        with patch.object(crew, "SEATS", {"p2": "A", "p3": "B"}):
            self.game.populate()
            self.assertEqual(len(self.dispatch("stardew.farm")["players"]), 3)
        with patch.object(crew, "SEATS", {"p2": "A", "p3": "B", "p4": "C"}):
            self.game.populate()
            players = self.dispatch("stardew.farm")["players"]
            self.assertEqual(len(players), 4)
            self.assertEqual([(p["id"], p["state"]["name"]) for p in players],
                             [("p1","host"), ("p2","A"), ("p3","B"), ("p4","C")])
        self.assertTrue(self.kernel.unload_plugin("stardew"))
        self.assertFalse(self.kernel.commands.list_commands())

    def test_only_accepting_seat_moves(self):
        for target, choices, seats in (
            ("auto", ["接手"], ["p2"]),
            ("auto", ["转交", "接手"], ["p2", "p3"]),
            ("p2", ["接手"], ["p2"]),
            ("p3", ["接手"], ["p3"]),
        ):
            with self.subTest(target=target, choices=choices):
                self.lines.clear()
                ticket = dict(self.ticket, to=target)
                self.ask.reset_mock()
                self.ask.side_effect = [({"choice":x, "text":"农场见"}, "") for x in choices]
                routes = []
                def run(cmd, *args):
                    if cmd == "stardew.host":
                        return {**self.host, "help": ticket}
                    if cmd == "stardew.arrive":
                        routes.append(args[:2])
                        self.game.seats[args[0]].update(map="Farm",tile=[20,8])
                        return {"status": "arrived", "text": "我到了"}
                    return self.dispatch(cmd, *args)
                demo.relay(run, ticket, move=True)
                self.assertEqual(routes, [(seats[-1], ticket)])
                self.assertEqual([c.args[0] for c in self.ask.call_args_list], seats)
                self.assertEqual(self.lines[-1], (seats[-1], "我到了"))
                if target != "auto":
                    self.assertNotIn("转交", self.ask.call_args.args[2]["properties"]["choice"]["enum"])

    def test_cancel_or_replace_while_thinking(self):
        for changed in (None, dict(self.ticket, id="new")):
            with self.subTest(changed=changed):
                self.ask.reset_mock()
                self.ask.return_value = ({"choice": "接手", "text": "我来"}, "")
                def run(cmd, *args):
                    if cmd == "stardew.host":
                        return {**self.host, "help":changed if self.ask.called else self.ticket}
                    self.fail("旧单不应触发 " + cmd)
                demo.relay(run, self.ticket, move=True)
                self.ask.assert_called_once()
                self.assertFalse(self.lines)

    def test_turn_down_does_not_move(self):
        self.ask.side_effect = [({"choice":"转交", "text":"能帮忙吗"}, ""),
                                ({"choice":"婉拒", "text":"走不开"}, "")]
        demo.relay(self.dispatch, self.ticket, move=True)
        self.assertEqual(self.lines[-1], ("p3", "婉拒 · 走不开"))

    def test_reject_late_answer_after_takeover_new_role_or_no_longer_free(self):
        self.ask.return_value = ({"choice":"接手","text":"我去"}, "")
        local = self.game.seats["p2"]
        for row, change in ((self.host, dict(paused=True)),(self.host,dict(time=2200)),
                            (self.host["control"],dict(session="b"*32)),(self.host["routine"],dict(id="r2")),
                            (local,dict(farmer="-1000")),(local,dict(screen=4)),(local,dict(nextSeq=2)),
                            (local,dict(menu="ShopMenu")),(local,dict(phase="busy"))):
            with self.subTest(change=change), patch.dict(row):
                self.ask.reset_mock()
                def delayed(*args):
                    row.update(change)
                    return self.ask.return_value
                self.ask.side_effect = delayed
                demo.relay(self.dispatch,self.ticket,move=True)
                self.ask.assert_called_once()
                self.assertFalse(self.game.actions)

    def test_missing_or_wrong_delivery_never_posts_to_chat(self):
        self.ask.return_value = ({"choice":"转交","text":"帮我一下"}, "")
        def stale(cmd,*args):
            if cmd == "stardew.receive":
                return dict(self.ticket,text="旧信",**{"from":"p3"})
            return self.dispatch(cmd,*args)
        demo.relay(stale,self.ticket)
        self.assertFalse(self.game.actions)

    def test_duplicate_receipt_or_completed_order_not_accepted_again(self):
        ticket = dict(self.ticket, id="d"*32, pot=dict(x=20,y=9), to="p2")
        self.host.update(help=ticket, orders=[dict(ticket=ticket,receipt=dict(id=ticket["id"],seat="p2",text="旧回执"))])
        demo.relay(self.dispatch,ticket,move=True)
        self.assertFalse(self.game.actions)
        self.ask.assert_not_called()

    def test_night_dispatch_does_not_wait_for_a_model(self):
        waiting, release = Event(), Event()
        def delay(*args):
            waiting.set()
            release.wait(3)
            return {"choice":"接手","text":"我去"}, ""
        self.ask.side_effect = delay
        jobs = demo.Dispatcher(self.dispatch,True,{})
        night = demo.Night(read=self.game.read)
        with ThreadPoolExecutor(2) as pool:
            try:
                jobs.poll(pool,self.host,night)
                self.assertTrue(waiting.wait(2))
                self.host.update(time=2200)
                self.game.night.update(due=True)
                jobs.poll(pool,self.host,night)
                for worker in night._workers:
                    worker.join(2)
                    self.assertFalse(worker.is_alive())
                self.assertCountEqual([(s,op) for s,op,_ in self.game.actions],
                                      [("p2","bedtime"),("p3","bedtime")])
            finally:
                release.set()
                night.close()
        self.assertFalse(self.lines)

    def test_duplicate_active_or_completed_ticket_only_asks_once(self):
        self.ask.return_value = ({"choice":"婉拒","text":"这会儿走不开。"},"")
        jobs = demo.Dispatcher(self.dispatch,True,{})
        with ThreadPoolExecutor(2) as pool:
            jobs.poll(pool,self.host,None)
            jobs.poll(pool,self.host,None)
            for future in jobs.running:
                future.result()
            jobs.poll(pool,self.host,None)
        self.ask.assert_called_once()
        self.assertEqual(len(self.lines),1)
