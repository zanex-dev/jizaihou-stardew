"""真实内核和控制器，模拟游戏返回值与模型决策。"""
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch

from jizaihou.core.kernel import JizaiKernel

import farm_crew as crew
import farm_help as helpdesk
from stardew_plugin import Stardew
from test_farm_arrival import HelpGame


class FarmQuery(unittest.TestCase):
    def setUp(self):
        home = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.kernel = self.enterContext(JizaiKernel(home=home, auto_load_plugins=False))
        plugin = Stardew()
        self.kernel.register_plugin(plugin)
        self.enterContext(patch.multiple(crew, HOST="房主", SAVE="demo", SEATS={"p2":"甲", "p3":"乙", "p4":"丙"}))
        self.enterContext(patch("http.client.HTTPConnection.request", side_effect=AssertionError("旧服务停用")))
        now = int(time.time()*1000)
        self.host = dict(name="房主", season="summer", dayOfMonth=1, year=1, weather="Storm", time=800, inBed=False)
        self.seats = {}
        self.native = dict(v=1, seq=7, host=self.host, hostUpdated=now, seats=self.seats, night=dict(day=28))
        players = dict(p1=dict(name="房主", menu=None))
        for i, (seat, name) in enumerate(crew.SEATS.items(), start=1):
            players[seat] = dict(name=name)
            self.seats[seat] = dict(name=name, screen=i, farmer=str(-i), sample=10, nextSeq=2, map="Town",
                                    tile=[i,4], day=28, updated=now, worldUpdated=now, world=dict(self.host,name=name),
                                    manual=0, grants={"say":"private"}, items=["private"], menu=None)
        self.frame = dict(save="demo", time=810, host=dict(map="Farm", x=9, y=1),
                          control=dict(players=players, native=self.native, session="bc"*16, day=28),
                          routine=dict(id="r", manual={}))
        self.inspect = self.enterContext(patch.object(plugin.client, "inspect", return_value={"value":self.frame}))

    def farm(self):
        return self.kernel.commands.dispatch("stardew.farm")

    def test_one_frame_public_fields_and_only_present_seats(self):
        farm = self.farm()
        self.inspect.assert_called_once_with("127.0.0.1:8771")
        self.assertEqual({k:v for k,v in farm.items() if k!="players"},
                         dict(ready=True, saveFolder="demo", season="summer", dayOfMonth=1, time="08:10", weather="Storm"))
        players = farm["players"]
        self.assertEqual([(p["id"], p["state"]["name"]) for p in players if p["active"]],
                         [("p1","房主"), ("p2","甲"), ("p3","乙"), ("p4","丙")])
        self.assertEqual(players[0]["state"]["tile"], [9,1])
        self.assertEqual(players[3]["state"]["location"], "Town")
        self.assertNotIn("private", str(farm))
        self.seats.pop("p4")
        self.assertEqual(len(self.farm()["players"]), 3)
        self.assertTrue(self.kernel.unload_plugin("stardew"))
        self.assertFalse(self.kernel.commands.list_commands())

    def test_invalid_or_expired_data_does_not_create_players_or_infer_weather(self):
        self.host.pop("weather")
        self.seats["p2"]["day"] = 27
        self.seats["p3"]["updated"] = 0
        data = self.farm()
        self.assertIsNone(data["weather"])
        self.assertEqual([p["id"] for p in data["players"]], ["p1","p4"])
        for row, key, bad in ((self.frame, "save", "other"), (self.native, "hostUpdated", 0),
                              (self.host, "name", "错人"), (self.native["night"], "changingDay", True)):
            with self.subTest(key=key), patch.dict(row, {key:bad}):
                data = self.farm()
                self.assertFalse(data["ready"])
                self.assertEqual(data["players"], [])
        self.inspect.return_value = {"value":None}
        self.assertFalse(self.farm()["ready"])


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
        self.game = HelpGame(self,self.ticket)
        self.host = self.game.frame
        self.enterContext(patch.object(plugin.client, "inspect", side_effect=lambda _:{"value":self.game.read()}))
        self.players = self.game.seats
        for row in self.players.values():
            row.update(map="Town",tile=[1,1])
        self.ask = self.enterContext(patch.object(helpdesk, "ask", return_value=({"choice":"接手","text":"好"},"")))
        self.actions = self.game.actions

    def test_handoff_reaches_requested_tile_with_one_helper(self):
        self.ask.side_effect = [({"choice":"转交","text":"帮忙"},""),self.ask.return_value]
        helpdesk.relay(self.run_command,self.ticket,move=True)
        self.assertEqual([(s,op) for s,op,_ in self.actions],
                         [("p2","say"),("p3","say"),("p3","travel"),("p3","emote"),("p3","say")])
        self.assertEqual(self.players["p3"]["tile"], [30,21])
        self.assertIn("我到求助点", self.actions[-1][2]["data"]["text"])

    def test_withdraw_during_walk(self):
        self.game.running = True
        def withdraw(job,row):
            if job["op"] == "travel":
                self.host.update(help=None)
        self.game.after = withdraw
        helpdesk.relay(self.run_command,self.ticket,move=True)
        self.assertEqual([op for _,op,_ in self.actions],["say","travel","cancel"])

    def test_unverified_move_returns_blocked(self):
        def misplaced(job,row):
            if job["op"] == "travel":
                row.update(tile=[1,1])
        self.game.after = misplaced
        result = helpdesk.relay(self.run_command,self.ticket,move=True)
        self.assertEqual([op for _,op,_ in self.actions],["say","travel","say"])
        self.assertEqual(result[1],"blocked")
        self.assertIn("还没到",self.actions[-1][2]["data"]["text"])

    def test_night_starts_while_waiting_for_model(self):
        def answer(*args):
            self.host["time"] = 2200
            return self.ask.return_value
        self.ask.side_effect = answer
        helpdesk.relay(self.run_command,self.ticket,move=True)
        self.assertFalse(self.actions)

    def test_assist_returns_both_seats_and_drops_late_request(self):
        self.game.players["p1"]["menu"] = "ReadyCheckDialog"
        self.game.night.update(waiting=True,readyCheck=True,due=True)
        self.players["p2"]["map"] = "Farm"
        self.host["help"] = None
        night = helpdesk.Night(read=self.game.read)
        def tick(_):
            for worker in night._workers:
                worker.join(2)
                self.assertFalse(worker.is_alive())
            if self.host["help"] is None:
                self.host["help"] = self.ticket
            else:
                crew.STOP.touch()
        with patch.object(helpdesk,"Night",return_value=night),patch.object(helpdesk.time,"sleep",tick):
            helpdesk.listen(self.run_command,move=True)
        self.ask.assert_not_called()
        self.assertCountEqual([(s,op,a["map"],a["tile"]) for s,op,a in self.actions],
                              [(s,"bedtime","Cabin"+s,[4,9]) for s in ("p2","p3")])
        self.assertEqual({s:v["status"] for s,v in night.results.items()},{"p2":"completed","p3":"completed"})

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
        self.host.update(orders=[dict(ticket=self.ticket,receipt=None)])

    def test_pot_transfer_only_gemini_gets_the_job(self):
        self.pot_order()
        self.ask.side_effect = [({"choice": "转交", "text": "请照料这只笼"}, ""), self.ask.return_value]
        def tick(_):
            self.assertEqual([p.name for p in crew.ROOT.glob("*.ready")],
                             [f"stardew-trio-{self.ticket['id']}-p3.ready"])
            self.host["orders"][0]["receipt"] = dict(id=self.ticket["id"], seat="p3", text="已补鱼饵 ×1")
        with patch("time.sleep", side_effect=tick) as wait:
            helpdesk.relay(self.run_command, self.ticket, move=True)
        wait.assert_called_once()
        self.assertIn('"pot"', self.ask.call_args_list[1].args[1])
        self.assertEqual(self.actions[-1][:2], ("p3","say"))
        self.assertEqual(self.actions[-1][2]["data"], dict(text="已补鱼饵 ×1",ticket=self.ticket["id"]))
        self.assertFalse(list(crew.ROOT.glob("*.ready")))

    def test_withdraw_during_pot_order(self):
        self.pot_order("p2")
        def cancel(_):
            self.assertTrue(list(crew.ROOT.glob("*-p2.ready")))
            self.host["orders"] = []
        with patch("time.sleep", side_effect=cancel) as wait:
            helpdesk.relay(self.run_command, self.ticket, move=True)
        wait.assert_called_once()
        self.assertEqual([t for _, t, _ in self.actions], ["say", "travel", "emote"])
        self.assertFalse(list(crew.ROOT.glob("*.ready")))

    def test_pot_too_far_even_though_next_to_host(self):
        self.pot_order("p3")
        def wrong_bank(job,row):
            if job["op"] == "travel":
                row.update(tile=[30,20])
        self.game.after = wrong_bank
        def tick(_):
            self.assertFalse(list(crew.ROOT.glob("*.ready")))
        with patch("time.sleep", side_effect=tick):
            helpdesk.relay(self.run_command, self.ticket, move=True)
        self.assertNotIn("emote", [t for _, t, _ in self.actions])
        self.assertIn("够不到这只蟹笼", self.actions[-1][2]["data"]["text"])
