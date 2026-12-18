"""席位、求助和接力，使用自在法内核和离线分屏快照。"""
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import tempfile
from threading import Barrier
import unittest
from unittest.mock import patch

from jizaihou.core.kernel import JizaiKernel
import farm_crew as crew
import farm_help as helpdesk
import farm_tasks as tasks
from farm_seats import FIELDS, load_seats
from stardew_plugin import Stardew


class SeatsTest(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(tempfile, "tempdir", str(self.root)))
        self.enterContext(patch.multiple(crew, SAVE="test", HOST="房主", ROOT=self.root, STOP=self.root/"stop"))
        self.enterContext(patch.dict(crew.SEATS, {"p2":"稻子", "p3":"小麦", "p4":"玉米"}, clear=True))
        self.enterContext(patch.dict(crew.PLOTS, FIELDS, clear=True))
        self.players = {k: dict(id=k, active=True, state=dict(name=v))
                        for k,v in {"p1":crew.HOST, **crew.SEATS}.items()}
        self.state = dict(day=2, time="12:00", ready=True, paused=False, frozen=False, saveFolder=crew.SAVE,
                          players=list(self.players.values()))
        self.enterContext(patch.object(crew, "request", return_value=self.state))
        self.ticket = {"id":"test-1", "at":dict(map="Farm", x=2, y=3)}
        self.host = dict(save=crew.SAVE, help=self.ticket)
        self.plugin = Stardew()
        self.enterContext(patch.object(self.plugin.client, "inspect", return_value={"value":self.host}))
        kernel = self.enterContext(JizaiKernel(home=self.root, auto_load_plugins=False))
        kernel.register_plugin(self.plugin)
        self.send = kernel.commands.dispatch
        self.say = self.enterContext(patch.object(helpdesk, "say"))

    def test_config_roles_and_plots(self):
        config = self.root/"custom.json"
        def configured(data):
            config.write_text(json.dumps({"seats":data}, ensure_ascii=False), encoding="utf-8-sig")
            return load_seats(config)
        ai = dict(backend="openai", name="秋", model="same", base_url="http://127.0.0.1:1111/v1")
        clone = dict(ai, name="冬")
        self.assertEqual(list(configured(dict(p4=ai,p2=clone))), ["p2","p4"])
        self.assertEqual(configured(dict(p4=ai))["p4"]["plot"], FIELDS["p4"])
        for bad in ({}, dict(p1=ai), dict(p2=ai,p4=ai), dict(p4=dict(ai,api_key="inline")),
                    dict(p4=dict(ai,base_url="http://remote.example/v1")), dict(p4=dict(ai,api_key_env=None)),
                    dict(p2=ai,p4=dict(clone,plot=[38,37,50,50]))):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                configured(bad)

    def test_joining_seat_does_not_stop_ready_seats(self):
        self.players["p2"]["active"] = False
        self.players["p4"]["state"] = None
        self.assertEqual(crew.check(wait=False)[2]["name"], "小麦")
        self.assertEqual(crew.online(self.state), ["p3"])
        with self.assertRaises(RuntimeError):
            crew.check("p4",wait=False)
        self.players["p4"]["state"] = {"name":"玉米"}
        self.assertEqual(crew.online(self.state), ["p3","p4"])
        self.players["p4"]["state"]["name"] = "别人"
        with self.assertRaises(SystemExit):
            crew.check(wait=False)

    def test_only_one_online_no_transfer_or_redirect(self):
        self.players["p2"]["active"] = self.players["p3"]["active"] = False
        with patch.object(helpdesk, "ask", return_value=({"choice":"接手","text":"来了"}, "")) as ask:
            self.assertEqual(helpdesk.relay(self.send, self.ticket), ("p4","accepted","来了"))
            self.assertNotIn("转交", ask.call_args.args[2]["properties"]["choice"]["enum"])
            self.ticket["to"] = "p2"
            self.assertIsNone(helpdesk.relay(self.send,self.ticket))
            ask.assert_called_once()
        with patch.dict(crew.SEATS, {"p4":"玉米"}, clear=True):
            with self.assertRaises(ValueError):
                self.send("stardew.send", "p4", self.ticket, "问", "p3")
            with self.assertRaises(ValueError):
                crew.check("p3", wait=False)

    def test_three_way_help(self):
        answers = [({"choice":choice, "text":msg}, "") for choice,msg in
                   (("转交","问小麦"), ("转交","问玉米"), ("接手","我去"))]
        with patch.object(helpdesk, "ask", side_effect=answers) as ask:
            self.assertEqual(helpdesk.relay(self.send,self.ticket), ("p4","accepted","我去"))
        self.assertEqual([c.args[0] for c in ask.call_args_list], ["p2","p3","p4"])
        self.assertIn("问小麦", ask.call_args_list[1].args[1])
        self.assertIn("问玉米", ask.call_args_list[2].args[1])
        self.assertNotIn("转交", ask.call_args_list[2].args[2]["properties"]["choice"]["enum"])
        self.assertFalse(self.plugin.mail)

    def test_parallel_orders(self):
        orders = [dict(ticket=dict(self.ticket, id=s, to=s, pot=dict(x=i,y=2)))
                  for i,s in enumerate(crew.SEATS)]
        self.host.update(help=None, orders=orders)
        group = Barrier(3)
        def answer(seat, message, *, move, forward):
            group.wait(2)
            return "婉拒",seat
        jobs = helpdesk.Dispatcher(self.send, True, {})
        with patch.object(helpdesk, "decide", side_effect=answer), ThreadPoolExecutor(3) as pool:
            jobs.poll(pool, self.host, self.state, {}, None)
            for future in jobs.running:
                future.result()
        for seat in crew.SEATS:
            self.assertEqual(jobs.status[seat]["stage"], "declined")
            self.assertEqual(jobs.status[seat]["result"], seat)

    def test_field_relay_does_not_replay_uncertain_tiles(self):
        tiles = [[3,7],[4,7],[5,7]]
        def work(seat,action,points,*,day,handoff=None):
            if seat != "p2":
                self.assertEqual(handoff["seat"], "p2")
                self.assertEqual(handoff["remaining"],points)
            if seat == "p4":
                self.assertEqual(handoff["unknown"],[tiles[1]])
                self.assertEqual(points,tiles[2:])
            uncertain = seat=="p3"
            return dict(seat=seat, action=action, done=[] if uncertain else points[:1],
                        remaining=points[1:], unknown=points[:1] if uncertain else [])
        with patch.object(crew, "work_tiles", side_effect=work):
            result=tasks.relay("p2", "water", tiles)
        self.assertEqual(result["status"],"partial")
        self.assertEqual(result["done"],tiles[::2])
        self.assertEqual(result["unknown"],[tiles[1]])
