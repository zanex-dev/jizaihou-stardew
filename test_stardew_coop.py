"""真实内核和控制器，模拟游戏返回值与模型决策。"""
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from jizaihou.core.kernel import JizaiKernel

import farm_crew as crew
import farm_help as helpdesk
from stardew_plugin import Stardew


class CoopTest(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(tempfile, "tempdir", str(root)))
        kernel = self.enterContext(JizaiKernel(home=root, auto_load_plugins=False))
        plugin = Stardew()
        kernel.register_plugin(plugin)
        self.run_command = kernel.commands.dispatch
        self.enterContext(patch.multiple(crew, HOST="host", ROOT=root, STOP=root / "crew.stop", SAVE="demo"))
        self.ticket = {"id": "a", "at": {"map": "Farm", "x": 30, "y": 21}}
        self.host = {"save": crew.SAVE, "help": self.ticket}
        self.enterContext(patch.object(plugin.client, "inspect", return_value={"value": self.host}))
        self.players = {seat: dict(name=name, tile=[1, 1], location="Cabin")
                        for seat, name in {"p1": "host", **crew.SEATS}.items()}
        self.state = dict(ready=True, frozen=False, paused=False, day=3, time="08:10",
                          saveFolder=crew.SAVE, players=[dict(id=k, active=True, state=v)
                          for k, v in self.players.items()])
        self.enterContext(patch.object(crew, "request", side_effect=self.game))
        self.ask = self.enterContext(patch.object(helpdesk, "ask", return_value=({"choice": "接手", "text": "好"}, "")))
        self.actions = []
        self.on_walk = lambda player: player.update(tile=[29, 21])

    def game(self, path, data=None, timeout=4):
        if path == "/api/state":
            return self.state
        seat = path.split("/")[-1]
        self.assertIn(seat, crew.SEATS)
        tool, args = data["params"]["name"], data["params"]["arguments"]
        self.actions.append((seat, tool, args))
        if tool == "travel_to":
            self.players[seat]["location"] = args["location"]
        if tool == "walk_to":
            self.assertEqual((args["x"], args["y"]), (30, 21))
            self.on_walk(self.players[seat])
        return {"result": {"content": [{"text": "OK"}]}}

    def test_handoff_reaches_requested_tile_with_one_helper(self):
        self.ask.side_effect = [({"choice": "转交", "text": "帮忙"}, ""), self.ask.return_value]
        helpdesk.relay(self.run_command, self.ticket, move=True)
        self.assertEqual([(x, y) for x, y, _ in self.actions],
                         [("p2", "say"), ("p3", "say"), ("p3", "travel_to"), ("p3", "walk_to"),
                          ("p3", "emote"), ("p3", "say")])
        self.assertIn("我到求助点", self.actions[-1][2]["text"])

    def test_withdraw_during_walk(self):
        self.on_walk = lambda player: self.host.update(help=None)
        helpdesk.relay(self.run_command, self.ticket, move=True)
        self.assertEqual([t for _, t, _ in self.actions], ["say", "travel_to", "walk_to"])

    def test_unverified_move_returns_blocked(self):
        self.on_walk = lambda player: None
        with patch("farm_arrival.time.sleep"):
            helpdesk.relay(self.run_command, self.ticket, move=True)
        self.assertEqual([t for _, t, _ in self.actions], ["say", "travel_to", "walk_to", "say"])
        self.assertIn("还没到", self.actions[-1][2]["text"])

    def test_night_starts_while_waiting_for_model(self):
        def answer(*args):
            self.state["time"] = "22:00"
            return self.ask.return_value
        self.ask.side_effect = answer
        helpdesk.relay(self.run_command, self.ticket, move=True)
        self.assertFalse(self.actions)

    def test_assist_returns_both_seats_and_drops_late_request(self):
        self.players["p1"]["menu"] = "ReadyCheckDialog"
        self.players["p2"]["location"] = "Farm"
        self.host["help"] = None
        night = helpdesk.Night()
        def tick(_):
            if self.state["day"] == 4:
                crew.STOP.touch()
                return
            for worker in night._workers:
                worker.join(2)
                self.assertFalse(worker.is_alive())
            if self.host["help"] is None:
                self.host["help"] = self.ticket
            else:
                self.players["p1"]["menu"] = None
                self.state["day"] = 4
        with patch.object(helpdesk, "Night", return_value=night), patch.object(helpdesk.time, "sleep", tick):
            helpdesk.listen(self.run_command, move=True)
        self.ask.assert_not_called()
        self.assertEqual([t for s, t, _ in self.actions if s == "p2"], ["travel_to", "journal", "go_to_bed"])
        self.assertEqual([t for s, t, _ in self.actions if s == "p3"], ["journal", "go_to_bed"])

    def test_preview_and_single_pool_in_the_same_kernel(self):
        run = self.run_command
        self.assertFalse(run("stardew.pots")["available"])
        self.assertFalse(run("stardew.preview")["available"])
        self.host.update(pots={"baitCount": 3, "pots": []}, preview={"buildings": [], "tailoring": {"open": True}})
        self.assertTrue(run("stardew.preview")["tailoring"]["open"])
        self.assertEqual(run("stardew.pots", 2)["availableBait"], 1)
        self.assertEqual(run("stardew.reserve", "a", "p2", "Beach:1,2", 3, 2)["status"], "reserved")
        self.assertEqual(run("stardew.pots", 2)["availableBait"], 0)
        self.assertEqual(run("stardew.reserve", "b", "p3", "Beach:2,2", 3, 2)["status"], "short")
        self.assertEqual(run("stardew.release", "a")["status"], "released")
        self.assertEqual(run("stardew.available", 3, 2), 1)
        self.assertFalse(self.actions)

    def pot_order(self, target="auto"):
        self.ticket.update(id="ab" * 16, pot={"x": 30, "y": 22}, to=target)
        self.enterContext(patch.object(tempfile, "tempdir", str(crew.ROOT)))

    def test_pot_transfer_only_gemini_gets_the_job(self):
        self.pot_order()
        self.ask.side_effect = [({"choice": "转交", "text": "请照料这只笼"}, ""), self.ask.return_value]
        def tick(_):
            self.assertEqual([p.name for p in crew.ROOT.glob("*.ready")],
                             [f"stardew-trio-{self.ticket['id']}-p3.ready"])
            self.host["potReceipt"] = dict(id=self.ticket["id"], seat="p3", text="已补鱼饵 ×1")
        with patch("time.sleep", side_effect=tick) as wait:
            helpdesk.relay(self.run_command, self.ticket, move=True)
        wait.assert_called_once()
        self.assertIn('"pot"', self.ask.call_args_list[1].args[1])
        self.assertEqual(self.actions[-1], ("p3", "say", {"text": "已补鱼饵 ×1"}))
        self.assertFalse(list(crew.ROOT.glob("*.ready")))

    def test_withdraw_during_pot_order(self):
        self.pot_order("p2")
        def cancel(_):
            self.assertTrue(list(crew.ROOT.glob("*-p2.ready")))
            self.host["help"] = None
        with patch("time.sleep", side_effect=cancel) as wait:
            helpdesk.relay(self.run_command, self.ticket, move=True)
        wait.assert_called_once()
        self.assertEqual([t for _, t, _ in self.actions], ["say", "travel_to", "walk_to", "emote"])
        self.assertFalse(list(crew.ROOT.glob("*.ready")))

    def test_pot_too_far_even_though_next_to_host(self):
        self.pot_order("p3")
        self.on_walk = lambda player: player.update(tile=[30, 20])
        def tick(_):
            self.assertFalse(list(crew.ROOT.glob("*.ready")))
        with patch("time.sleep", side_effect=tick):
            helpdesk.relay(self.run_command, self.ticket, move=True)
        self.assertNotIn("emote", [t for _, t, _ in self.actions])
        self.assertIn("够不到这只蟹笼", self.actions[-1][2]["text"])
