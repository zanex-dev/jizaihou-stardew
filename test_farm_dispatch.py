"""以临时控制目录和虚拟游戏快照验证派单与撤销。"""
import json
from pathlib import Path
from threading import Barrier, Event, get_ident
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import farm_crew as crew
import farm_help as desk
from farm_pot_order import tend
from stardew_plugin import Stardew
from test_farm_arrival import HelpGame


def order(key, seat, x):
    ticket = {"id": key * 32, "to": seat, "at": {"map": "Farm", "x": x, "y": 8},
              "pot": {"x": x, "y": 9}}
    return {"ticket": ticket, "receipt": None}


class DispatchTest(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.multiple(crew, SAVE="demo", HOST="host"))
        self.ask = self.enterContext(patch.object(desk, "decide", return_value=("接手", "好")))
        self.say = self.enterContext(patch.object(desk, "say"))
        self.a, self.b = order("a", "p2", 2), order("b", "p3", 3)
        self.game = HelpGame(self,self.b["ticket"])
        self.root = crew.ROOT
        self.host = self.game.frame
        self.host.update(orders=[self.a,self.b])
        self.startup = {"save": "demo", "help": None, "orders": []}
        self.arrivals = []

    def dispatch(self, name, *args):
        if name == "stardew.host":
            if self.startup is not None:
                initial, self.startup = self.startup, None
                return initial
            for row in self.host["orders"]:
                ticket = row["ticket"]
                seat = ticket["to"]
                if (self.root / f"stardew-trio-{ticket['id']}-{seat}.ready").exists():
                    row["receipt"] = dict(id=ticket["id"], seat=seat, text=seat + " 已补饵")
            return self.host
        if name == "stardew.arrive":
            self.arrivals.append(args[:2])
            at = args[1]["at"]
            self.game.seats[args[0]].update(map=at["map"],tile=[at["x"],at["y"]])
            return {"status": "arrived", "text": "到了"}
        if name == "stardew.tend":
            return tend(*args)
        self.fail(name)

    def run_listener(self, tick):
        # 只替换主循环的时钟，工作线程可正常等待。
        owner = get_ident()
        def sleep(delay):
            if get_ident() == owner and delay == .5:
                tick(delay)
            else:
                time.sleep(delay)
        clock = SimpleNamespace(sleep=sleep, time_ns=time.time_ns)
        with patch.object(desk, "time", clock):
            desk.listen(self.dispatch, move=True)

    def status(self):
        return json.loads((self.root / "crew-status.json").read_text(encoding="utf8"))

    def test_status_recovers_when_an_open_reader_delays_replace(self):
        original = Path.replace
        attempts = []
        def replace(source, destination):
            attempts.append(destination)
            if len(attempts) == 1:
                raise PermissionError("reader busy")
            return original(source,destination)
        with patch.object(Path,"replace",replace):
            jobs = desk.Dispatcher(self.dispatch,True,{})
        self.assertEqual(self.status(),jobs.status)
        self.assertEqual(len(attempts),2)

    def test_both_seats_work_concurrently_and_receive_their_own_receipt(self):
        together = Barrier(2, timeout=2)
        done = {seat: Event() for seat in crew.SEATS}

        def decide(seat, ticket, *, move, forward=None):
            together.wait()
            return "接手", "好"

        def speak(order, text):
            seat = order.seat
            if text == seat + " 已补饵":
                done[seat].set()

        def tick(_):
            for event in done.values():
                self.assertTrue(event.wait(3))
            crew.STOP.touch()

        self.ask.side_effect = decide
        self.say.side_effect = speak
        self.run_listener(tick)
        self.assertCountEqual(self.arrivals, [("p2", self.a["ticket"]), ("p3", self.b["ticket"])])
        state = self.status()
        for seat, row in zip(crew.SEATS, [self.a, self.b]):
            self.assertEqual(state[seat]["id"], row["ticket"]["id"])
            self.assertEqual(state[seat]["seat"], seat)
            self.assertEqual(state[seat]["stage"], "reported")
            self.assertEqual(state[seat]["result"], seat + " 已补饵")
        self.assertFalse(list(self.root.glob("*.ready")))

    def test_one_seat_queues_and_a_failed_job_does_not_end_the_loop(self):
        self.b["ticket"]["to"] = "p2"
        first, release, second = Event(), Event(), Event()
        self.addCleanup(release.set)
        polls = []

        def decide(seat, ticket, *, move, forward=None):
            if ticket == self.a["ticket"]:
                first.set()
                release.wait(2)
                raise RuntimeError("离线模拟失败")
            second.set()
            return "婉拒", "走不开"

        def tick(_):
            polls.append(1)
            self.assertLess(len(polls), 20)
            self.assertTrue(first.wait(1))
            if len(polls) == 1:
                self.assertFalse(second.is_set())
                release.set()
            elif second.wait(0.03):
                crew.STOP.touch()

        self.ask.side_effect = decide
        self.run_listener(tick)
        self.assertEqual([c.args[1] for c in self.ask.call_args_list], [self.a["ticket"], self.b["ticket"]])

    def test_startup_includes_all_orders_and_completed_ones_are_skipped(self):
        self.startup = dict(self.host)
        done = order("c", "p2", 4)
        done["receipt"] = {"id": done["ticket"]["id"], "seat": "p2", "text": "已收"}
        self.host.update(orders=[self.a, self.b, done], help=done["ticket"])
        self.run_listener(lambda _: crew.STOP.touch())
        self.ask.assert_not_called()

    def test_automatic_order_waits_for_both_seats(self):
        self.a["ticket"]["to"] = "auto"
        entered, release, done = Event(), Event(), Event()
        self.addCleanup(release.set)
        polls = []

        def decide(seat, ticket, *, move, forward=None):
            if ticket == self.a["ticket"]:
                entered.set()
                release.wait(2)
            else:
                done.set()
            return "婉拒", seat

        def tick(_):
            polls.append(1)
            self.assertLess(len(polls), 20)
            if len(polls) == 1:
                self.assertTrue(entered.wait(1))
                self.assertFalse(done.wait(0.03))
                release.set()
            elif done.wait(0.03):
                crew.STOP.touch()

        self.ask.side_effect = decide
        self.run_listener(tick)
        self.assertEqual([c.args[0] for c in self.ask.call_args_list], ["p2", "p3"])

    def test_f6_replacing_pot_order_needs_both_seats(self):
        self.host.update(help=self.a["ticket"], orders=[self.a])
        f6 = dict(id="ordinary", at=self.a["ticket"]["at"], to="p3")
        entered, release, done = Event(), Event(), Event()
        self.addCleanup(release.set)
        polls = []

        def decide(seat, ticket, *, move, forward=None):
            if seat == "p2":
                entered.set()
                release.wait(2)
            return "婉拒", seat

        def tick(_):
            polls.append(1)
            self.assertLess(len(polls), 20)
            if len(polls) == 1:
                self.assertTrue(entered.wait(1))
                self.host.update(help=f6, orders=[])
            elif len(polls) == 2:
                self.assertFalse(done.wait(0.03))
                release.set()
            elif done.wait(0.03):
                crew.STOP.touch()

        self.ask.side_effect = decide
        self.say.side_effect = lambda seat, text: done.set()
        self.run_listener(tick)
        self.assertEqual([(c.args[0].seat,c.args[1]) for c in self.say.call_args_list],[("p3","婉拒 · p3")])
        self.assertEqual(self.status()["p3"]["id"], "ordinary")

    def test_reassignment_cancels_old_work_and_paused_orders_wait(self):
        self.host.update(help=self.a["ticket"], orders=[self.a], paused=True)
        before, resume, after = Event(), Event(), Event()
        self.addCleanup(resume.set)
        polls = []

        def decide(seat, ticket, *, move, forward=None):
            if seat == "p2":
                before.set()
                resume.wait(2)
            return "婉拒", seat

        def tick(_):
            polls.append(1)
            self.assertLess(len(polls), 20)
            if len(polls) == 1:
                self.ask.assert_not_called()
                self.host["paused"] = False
            elif len(polls) == 2:
                self.assertTrue(before.wait(1))
                replacement = order("c", "p3", 2)
                self.host.update(orders=[replacement], help=replacement["ticket"])
                resume.set()
            elif after.wait(0.03):
                crew.STOP.touch()

        self.ask.side_effect = decide
        self.say.side_effect = lambda order, text: after.set() if order.seat == "p3" else None
        self.run_listener(tick)
        self.assertEqual([(c.args[0].seat,c.args[1]) for c in self.say.call_args_list],[("p3","婉拒 · p3")])
        self.assertEqual(self.status()["p2"]["stage"], "cancelled")

    def test_no_old_mirror_fallback_on_removal_pause_save_change_night_or_stop(self):
        ticket = self.a["ticket"]
        self.startup = None
        order = desk.HelpOrder("p2",ticket,lambda:True,lambda:self.dispatch("stardew.host"))
        self.assertTrue(order.current())
        self.host["help"] = ticket
        for change in (dict(orders=[]), dict(paused=True), dict(save="other"), dict(time=2200)):
            with self.subTest(change=change), patch.dict(self.host, change):
                self.assertFalse(order.current())
        with patch.dict(self.game.night,waiting=True,readyCheck=True,due=True):
            self.assertFalse(order.current())
        crew.STOP.touch()
        self.assertFalse(order.current())

    def test_pot_query_exposes_host_state_separately_from_local_estimate(self):
        plugin = Stardew()
        self.host.update(paused=True, keep=2, baitChest={"stock": 3, "keep": 2, "available": 1},
                         pots={"baitCount": 5})
        with patch.object(plugin, "host", return_value=self.host):
            view = plugin.pots(1)
        self.assertTrue(view["paused"])
        self.assertEqual(view["orders"], [self.a, self.b])
        self.assertEqual(view["baitChest"], self.host["baitChest"])
        self.assertEqual((view["hostKeep"], view["keep"], view["availableBait"]), (2, 1, 4))

    def test_removed_order_cannot_use_stale_mirrored_receipt(self):
        ticket = self.b["ticket"]
        self.host.update(orders=[self.a], potReceipt=dict(id=ticket["id"], seat="p3", text="旧回执"))
        with patch("farm_pot_order.time.sleep"):
            result = tend("p3", ticket, lambda: True, lambda: self.host)
        self.assertEqual(result["status"], "cancelled")
        self.assertFalse(list(self.root.glob("*.ready")))

    def test_game_pause_during_tending_releases_marker_immediately(self):
        self.startup = None
        ticket = self.a["ticket"]
        order = desk.HelpOrder("p2",ticket,lambda:True,self.game.read)
        with patch("farm_pot_order.time.sleep",side_effect=lambda _:self.host.update(paused=True)) as wait:
            result = tend("p2",ticket,order.current,self.game.read)
        wait.assert_called_once()
        self.assertEqual(result["status"], "cancelled")
        self.assertFalse(list(self.root.glob("*.ready")))
