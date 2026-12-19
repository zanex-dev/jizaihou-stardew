"""离线验收。smoke.ps1 额外使用真实 C# JRP 服务。"""
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from jizaihou.core.kernel import JizaiKernel

import farm_crew as crew
import farm_help as demo
from stardew_plugin import Stardew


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
        self.host = {"save": crew.SAVE, "host": {"map": "Farm", "x": 22, "y": 8}, "help": self.ticket}
        if self.plugin.endpoint:
            hello = self.plugin.client.handshake(self.plugin.endpoint)
            self.assertTrue(hello["inspect_only"])
            self.assertEqual(hello["version"], "1.1")
        else:
            self.enterContext(patch.object(self.plugin.client, "inspect", return_value={"value": self.host}))
        self.enterContext(patch.object(crew, "request", side_effect=self.request))
        self.ask = self.enterContext(patch.object(demo, "ask"))
        self.lines = []

    def request(self, path, data=None, timeout=4):
        if path == "/api/state":
            names = {"p1": "host", **crew.SEATS}
            return {"ready": True, "paused": False, "frozen": False, "saveFolder": crew.SAVE,
                    "players": [{"id": s, "active": True, "state": {"name": n}} for s, n in names.items()]}
        self.assertIn(path, ["/mcp/p2", "/mcp/p3"])
        self.assertEqual(data["params"]["name"], "say")
        self.lines.append((path, data["params"]["arguments"]["text"]))
        return {"result": {"content": [{"type": "text", "text": "You said it."}]}}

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
        self.assertEqual(self.lines, [("/mcp/p2", "转交 · Gemini，去农场搭把手？"),
                                      ("/mcp/p3", "接手 · 收到，农场见。")])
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
            relay.assert_called_once_with(run, self.ticket)
        archived = next((self.root / "_versions").glob("crew.stop.*"))
        self.assertEqual(archived.read_text(encoding="utf8"), "previous stop")

    def test_farm_and_unload(self):
        with patch.object(crew, "SEATS", {"p2": "A", "p3": "B"}):
            self.assertEqual(len(self.dispatch("stardew.farm")["players"]), 3)
        with patch.object(crew, "SEATS", {"p2": "A", "p3": "B", "p4": "C"}):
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
                        return {"status": "arrived", "text": "我到了"}
                    return self.dispatch(cmd, *args)
                demo.relay(run, ticket, move=True)
                self.assertEqual(routes, [(seats[-1], ticket)])
                self.assertEqual([c.args[0] for c in self.ask.call_args_list], seats)
                self.assertEqual(self.lines[-1], ("/mcp/"+seats[-1], "我到了"))
                if target != "auto":
                    self.assertNotIn("转交", self.ask.call_args.args[2]["properties"]["choice"]["enum"])

    def test_cancel_or_replace_while_thinking(self):
        for changed in (None, dict(self.ticket, id="new")):
            with self.subTest(changed=changed):
                self.ask.return_value = ({"choice": "接手", "text": "我来"}, "")
                def run(cmd, *args):
                    if cmd == "stardew.host":
                        return {**self.host, "help":changed}
                    self.fail("旧单不应触发 " + cmd)
                demo.relay(run, self.ticket, move=True)
                self.assertFalse(self.lines)

    def test_turn_down_does_not_move(self):
        self.ask.side_effect = [({"choice":"转交", "text":"能帮忙吗"}, ""),
                                ({"choice":"婉拒", "text":"走不开"}, "")]
        demo.relay(self.dispatch, self.ticket, move=True)
        self.assertEqual(self.lines[-1], ("/mcp/p3", "婉拒 · 走不开"))
