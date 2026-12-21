"""同一席游戏快照、结构化走访回执和临时目录的真实原子投递。"""
import json
from pathlib import Path
import tempfile
import unittest
from copy import deepcopy
from unittest.mock import patch
from threading import Event

import farm_crew as crew
import farm_gateway as gateway
import farm_life as life


class LifeTest(unittest.TestCase):
    def setUp(self):
        self.team = ("p2", "p3", "p4")
        self.manual = {"p2": 0, "p3": 1}
        self.plan = dict(id="b"*32, day=0, days=2, gold=100, visits=2, gifts=1)
        self.stop = Event()
        self.notes = []
        self.sent = []
        self.after = lambda job, receipt: None
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(tempfile, "tempdir", str(self.root)))
        self.enterContext(patch.multiple(crew, SAVE="farm", HOST="host", STOP=self.root/"stop",
                                         SEATS={"p2":"A", "p3":"B", "p4":"C"}))
        self.enterContext(patch("http.client.HTTPConnection.request", side_effect=AssertionError("旧服务")))
        self.now = 0
        self.enterContext(patch.object(gateway.time, "time", return_value=1000))
        self.enterContext(patch.object(gateway.time, "monotonic", side_effect=lambda: self.now))
        self.enterContext(patch.object(gateway.time, "sleep", side_effect=self.tick))
        self.send = gateway._send
        self.enterContext(patch.object(gateway, "_send", side_effect=self.post))
        self.crop = dict(id="(O)24", name="Parsnip", displayName="防风草", quality=0, slot=4, count=6,
                         safe=True, plain=True, maxStack=999, stamp="a")
        self.gift = {k: self.crop[k] for k in ("slot", "count", "id", "quality", "stamp")}
        self.pierre = dict(name="Pierre", label="皮埃尔", points=20, map="SeedShop", tile=[5, 7],
                           given=0, birthday=False, loved=False, gift=self.gift)
        self.people = [self.pierre]
        self.view = dict(name="A", map="Farm", focused=True, busy=False, menu=None, minigame=None, festival=None)
        grants = {"visit":"c"*32, "travel":"d"*32}
        self.local = dict(name="A", farmer="-201", screen=1, day=0, manual=0, map="Farm", tile=[3,8],
                          sample=41, updated=1000000, phase="ready", nextSeq=7, grants=grants,
                          capabilities=list(grants), active=None, receipts=[], options=dict(visits=self.people),
                          menu=None, dialogue=False, sleep="awake", world=dict(name="A", home="Cabin_A"),
                          items=[self.crop], emptySlots=[0,1,2,3], capacity=5, space=4)
        self.community = dict(state="ready", partial=False, needs=[])
        self.night = dict(day=0, blocked=False, changingDay=False, due=False, readyCheck=False, waiting=False)
        self.native = dict(v=1, seq=30, night=self.night, hostUpdated=1000000,
                           host=dict(name="host", community=self.community), seats={"p2":self.local})
        players = {"p1":dict(name="host", focused=True, menu=None), "p2":self.view}
        self.frame = dict(save="farm", time=1100, paused=False, routine=dict(id="a"*32, manual=self.manual.copy()),
                          control=dict(session="b"*32, day=0, native=self.native, players=players))

    def tick(self, delay):
        self.now += 10

    def post(self, message):
        self.send(message)
        path = gateway._slot(message)
        job = json.loads(path.read_text("utf8"))
        self.sent.append(job)
        path.unlink()
        args = job["args"]
        if job["kind"] == "cancel":
            self.assertEqual(job["target"], self.sent[0]["request"])
            original = self.sent[0]
            self.local.update(active=None, receipts=[dict(original,status="cancelled",reason="stopped")])
            return
        self.native["seq"] += 1
        sample = self.local["sample"]
        self.local.update(sample=sample+2, nextSeq=job["seq"]+1, map=args["map"])
        self.view["map"] = args["map"]
        facts = dict(map=args["map"], tile=args["tile"], beforeSample=sample, afterSample=sample+1,
                     actorConfirmed=True, attempted=True, ready=True)
        if job["op"] == "visit":
            gift = args["data"].get("gift")
            n = int(bool(gift))
            facts.update(target=deepcopy(args["data"]), stand=[4,7], accepted=True, otherSlotsUnchanged=True,
                         talked=not gift, givenBefore=0, givenAfter=n, weekBefore=0, weekAfter=n,
                         itemBefore=0, itemAfter=n, bagBefore=gift and gift["count"],
                         bagAfter=gift["count"]-1 if gift else 0)
            if gift:
                self.crop["count"] -= 1
                if not self.crop["count"]:
                    self.local["items"].remove(self.crop)
                    self.local["emptySlots"].append(gift["slot"])
                    self.local["space"]+=1
            self.local["tile"] = facts["stand"].copy()
            self.people.clear()
        else:
            self.assertEqual(job["op"], "travel")
            self.local["tile"] = args["tile"].copy()
        receipt = dict(job, status="completed", outcome="done", reason="不依赖显示语言", evidence=facts,
                       done=[], skipped=[], remaining=[], unknown=[])
        self.local["receipts"].append(receipt)
        self.after(job, receipt)

    def target(self, give=True):
        return life.neighbor(self.frame, self.view, give)

    def visit(self, target, **kw):
        options = dict(plan=self.plan, team=self.manual)
        options.update(kw)
        return life.visit("p2", target, lambda:deepcopy(self.frame), self.stop, self.notes.append, **options)

    def test_opt_in_caps(self):
        self.assertEqual(life.settings(None, self.team), {})
        for row in (
            {"tickets": True},
            {"tickets": 14001},
            {"ship": 1000},
            {"visits": 29},
            {"gifts": 1},
            {"visits": 1, "gifts": True},
            {"miner": "p1", "tickets": 500},
            {"meal": True},
            {"visits": 1, "gifts": 2},
            {"goal": "all"},
            {"store": 1},
            {"typo": 1},
        ):
            with self.subTest(row=row), self.assertRaises(ValueError):
                life.settings(row, self.team)
        self.assertFalse(life.settings({"ship": 2}, self.team)["store"])

    def test_shipping_uses_local_slot_and_instance_only(self):
        self.frame["bags"] = []
        self.view["panels"] = {"ship":{"lots":[dict(self.crop, stamp="wrong")]}}
        row = life.harvest_stack(self.frame, self.view, "(O)24")
        self.assertEqual((row["slot"], row["count"], row["stamp"]), (4, 6, "a"))
        self.assertNotIn("local_stamp", row)
        for delta in (dict(safe=False), dict(plain=False), dict(quality=1), dict(id="(O)74"), dict(id="(O)268")):
            with patch.dict(self.crop, delta):
                self.assertIsNone(life.harvest_stack(self.frame,self.view,"(O)24"))
        with patch.dict(self.crop, stamp=""), self.assertRaises(RuntimeError):
            life.harvest_stack(self.frame, self.view, "(O)24")
        self.local.update(items=[self.crop, dict(self.crop,quality=2,slot=3,stamp="other")], emptySlots=[0,1,2], space=3)
        self.assertIsNone(life.harvest_stack(self.frame, self.view, "(O)24"))

    def test_only_new_crop_and_same_stack_can_ship(self):
        row = life.stack(self.frame, self.view, "(O)24")
        self.assertEqual(life.credit(row, dict(row, count=8)), 2)
        self.assertEqual(life.credit(None, row), 0)
        self.assertEqual(life.credit(None, dict(row, count=1)), 1)
        for bad in (dict(stamp="b"), dict(slot=1), dict(quality=2), dict(count=20), dict(safe=False),
                    dict(count=True), dict(id="(O)74")):
            with self.subTest(bad=bad):
                self.assertEqual(life.credit(row, {**row, "count":8, **bad}), 0)

    def test_birthday_beats_friends_and_gifts_never_guess(self):
        friend = dict(self.pierre, name="Leah", label="莉亚", map="Town", points=2000, gift=None, birthday=True)
        self.people.append(friend)
        self.assertEqual(self.target()["name"], "Leah")
        self.people.remove(friend)
        self.assertIsNone(self.target(False)["gift"])
        self.assertEqual(self.target()["gift"], self.gift)
        self.pierre["given"] = 1
        self.assertIsNone(self.target()["gift"])
        self.pierre["given"] = 0
        for change in (dict(quality=1), dict(stamp="b"), dict(count=2), dict(safe=False), dict(plain=False)):
            with patch.dict(self.crop, change):
                self.assertIsNone(self.target()["gift"])
        self.pierre["map"] = "AbigailRoom"
        self.assertIsNone(self.target())

    def test_community_needs_reserved_and_unknown(self):
        for changes in (dict(partial=True), dict(state="unknown"), dict(needs=[dict(id=self.crop["id"])])):
            with patch.dict(self.community, changes):
                self.assertIsNone(self.target()["gift"])
        with patch.dict(self.native, hostUpdated=990000):
            self.assertIsNone(self.target()["gift"])
        target = self.target()
        self.community["needs"].append(dict(id=self.crop["id"]))
        self.assertIsNone(self.visit(target))
        self.assertFalse(self.sent)

    def test_exact_gift_same_label_and_verified_return(self):
        other = dict(self.crop, slot=2, id="(O)192", stamp="b")
        self.local.update(items=[other,self.crop], space=3, emptySlots=[0,1,3])
        target = self.target()
        self.pierre["label"] = "翻译变化"
        self.assertEqual(self.visit(target), "gift")
        self.assertEqual([job["op"] for job in self.sent], ["visit","travel"])
        visit,back = self.sent
        self.assertEqual((visit["day"],visit["farmer"],visit["team"],visit["plan"]),(0,"-201",self.manual,self.plan))
        self.assertEqual(visit["args"],dict(owner="p2",map="SeedShop",tile=[5,7],
                                          data=dict(name="Pierre",gift=self.gift)))
        self.assertEqual((back["args"]["map"],back["args"]["tile"],back["team"]),("Farm",[3,8],self.manual))
        self.assertEqual((self.crop["count"],other["count"]),(5,6))
        self.assertTrue(self.notes)

    def test_plain_chat_no_gift_and_cabin_return(self):
        self.view["map"]=self.local["map"]="Cabin_A"
        self.assertEqual(self.visit(self.target(False)), "visit")
        self.assertIsNone(self.sent[0]["args"]["data"].get("gift"))
        self.assertEqual(self.sent[1]["args"]["map"],"Cabin_A")
        self.assertEqual(self.crop["count"],6)

    def test_last_item_disappears_only_from_the_selected_slot(self):
        self.gift["count"]=self.crop["count"]=1
        self.assertEqual(self.visit(self.target()),"gift")
        self.assertFalse(self.local["items"])
        self.assertEqual(self.local["space"],5)

    def test_unknown_or_duplicate_actor_and_closed_shop(self):
        self.people.append(dict(self.pierre,map="Town"))
        self.assertIsNone(self.target())
        self.people.pop()
        self.pierre["map"]="Saloon"
        self.assertIsNone(self.target())
        self.frame["time"]=1200
        self.assertIsNotNone(self.target())
        with patch.dict(self.local,menu="DialogueBox"):
            self.assertIsNone(self.target())
        with patch.dict(self.view,name="B"), self.assertRaises(RuntimeError):
            self.target()

    def test_missed_villager_returns_without_another_visit(self):
        def miss(job, receipt):
            if job["op"]=="visit":
                receipt.update(status="blocked",reason="target_changed",outcome="unknown",evidence={})
        self.after=miss
        self.assertIsNone(self.visit(self.target(False)))
        self.assertEqual([job["op"] for job in self.sent],["visit","travel"])

    def test_wrong_return_position_is_not_arrival(self):
        def wrong(job, receipt):
            if job["op"]=="travel":
                self.local["tile"]=[99,99]
        self.after=wrong
        with self.assertRaisesRegex(RuntimeError,"返程"):
            self.visit(self.target())
        self.assertEqual([job["op"] for job in self.sent],["visit","travel"])

    def test_already_sent_moved_or_replaced_before_departure(self):
        target = self.target()
        for row,change in ((self.crop,dict(stamp="swapped")),(self.crop,dict(count=4)),(self.pierre,dict(given=1)),
                           (self.pierre,dict(tile=[6,7])),(self.pierre,dict(map="Town")),(self.pierre,dict(gift=None)),
                           (self.frame,dict(time=1530)),(self.frame,dict(time=850))):
            with self.subTest(change=change), patch.dict(row,change):
                self.assertIsNone(self.visit(target))
        self.people.clear()
        self.assertIsNone(self.visit(target))
        self.assertFalse(self.sent)

    def test_no_calendar_authority_no_action(self):
        target=self.target()
        for change in (dict(gifts=0), dict(visits=0), dict(days=0), dict(day=1), dict(gifts=True),
                       dict(days=29), dict(id="x"), dict(gifts=3)):
            with patch.dict(self.plan,change), self.assertRaises((ValueError,RuntimeError)):
                self.visit(target)
        for team in ({}, {"p3":1}, {"p2":0,"p3":0}):
            with self.assertRaises((ValueError,RuntimeError)):
                self.visit(target,team=team)
        with patch.dict(self.local,farmer="42"), self.assertRaises(RuntimeError):
            self.visit(target)
        self.assertFalse(self.sent)

    def test_coming_home_after_host_bedtime_skips_new_gift(self):
        target = self.target()
        self.night.update(due=True, waiting=True, readyCheck=True)
        self.frame["control"]["players"]["p1"]["menu"]="ReadyCheckDialog"
        self.assertIsNone(self.visit(target))
        self.assertFalse(self.sent)

    def test_night_after_confirmed_gift_leaves_return_to_bedtime(self):
        def close(job, receipt):
            self.night.update(due=True, waiting=True, readyCheck=True)
        self.after=close
        self.assertEqual(self.visit(self.target()),"gift")
        self.assertEqual([job["op"] for job in self.sent],["visit"])

    def test_questions_and_unrelated_dialogue_never_advance(self):
        def interrupt(job, receipt):
            receipt.update(status="interrupted",reason="needs_player")
            self.local.update(menu="DialogueBox",dialogue=True)
        self.after=interrupt
        with self.assertRaisesRegex(RuntimeError, "接管"):
            self.visit(self.target(False))
        self.assertEqual([job["op"] for job in self.sent],["visit"])

    def test_no_repeat_when_record_and_inventory_disagree(self):
        self.after=lambda job,receipt: receipt["evidence"].update(itemAfter=0)
        with self.assertRaises(RuntimeError):
            self.visit(self.target())
        self.assertEqual([job["op"] for job in self.sent],["visit"])
        self.assertTrue(list(self.root.glob("*.pending")))

    def test_current_inventory_after_gift_must_match_proof(self):
        self.after=lambda job,receipt: self.crop.update(stamp="replaced")
        with self.assertRaises(RuntimeError):
            self.visit(self.target())
        self.assertEqual(len(self.sent),1)

    def running(self,job,receipt):
        self.local.update(phase="busy",active=dict(receipt,status="running"),receipts=[])

    def test_teammate_takeover_cancels_the_original_request(self):
        def changed(job, receipt):
            self.running(job,receipt)
            self.frame["routine"]["manual"]["p3"]+=1
        self.after=changed
        with self.assertRaises(RuntimeError):
            self.visit(self.target())
        self.assertEqual([job["kind"] for job in self.sent],["job","cancel"])
        self.assertLess(self.now,100)

    def test_missing_night_state_cancels_even_without_a_gift(self):
        def changed(job, receipt):
            self.running(job, receipt)
            del self.native["night"]
        self.after = changed
        with self.assertRaises(RuntimeError):
            self.visit(self.target(False))
        self.assertEqual([job["kind"] for job in self.sent], ["job", "cancel"])
        self.assertLess(self.now, 100)

    def test_dialogue_opened_after_receipt_prevents_return(self):
        self.after = lambda job, receipt: self.local.update(menu="DialogueBox", dialogue=True)
        with self.assertRaisesRegex(RuntimeError, "接管"):
            self.visit(self.target(False))
        self.assertEqual([job["op"] for job in self.sent], ["visit"])

    def test_check_stops_on_revoked_daily_authority(self):
        def check():
            if self.sent:
                raise RuntimeError("日程撤销")
            return self.frame
        self.after = self.running
        with self.assertRaises(RuntimeError):
            life.visit("p2", self.target(), check, self.stop, self.notes.append, plan=self.plan, team=self.manual)
        self.assertEqual([job["kind"] for job in self.sent], ["job", "cancel"])
        self.assertLess(self.now, 100)

    def test_new_bundle_need_stops_in_flight_gift(self):
        def changed(job, receipt):
            self.running(job,receipt)
            self.community["needs"].append(dict(id=self.crop["id"]))
        self.after=changed
        with self.assertRaises(RuntimeError):
            self.visit(self.target())
        self.assertEqual([job["kind"] for job in self.sent],["job","cancel"])
        self.assertLess(self.now,100)

    def test_return_permit_must_be_fresh(self):
        def unavailable(job, receipt):
            self.local.update(phase="unavailable",grants={})
        self.after=unavailable
        with self.assertRaisesRegex(RuntimeError,"返程"):
            self.visit(self.target(False))
        self.assertEqual(len(self.sent),1)

    def test_timeout_only_cancels_once(self):
        self.after=self.running
        with self.assertRaises(RuntimeError):
            self.visit(self.target())
        self.assertEqual([job["kind"] for job in self.sent],["job","cancel"])

    def test_assign_once_and_rotate(self):
        # 若从前往后优先挑 P2 出货，唯一能下矿的席位就被占了。
        offers = {"p2":["ship","mine"], "p3":["ship","visit"], "p4":["visit"]}
        self.assertEqual(life.choose(offers, {}, set(), "balanced", 0),
                         {"p3":"ship", "p2":"mine", "p4":"visit"})
        self.assertEqual(life.choose({"p2":["visit"],"p3":["visit"]}, {}, set(), "balanced", 0,
                                     load={"p2":4, "p3":1}), {"p3":"visit"})
        jobs = {"p2": ["mine", "visit"], "p3": ["visit"], "p4": ["visit"]}
        self.assertEqual(life.choose(jobs, {}, set(), "mining", 0), {"p2": "mine", "p3": "visit"})
        self.assertEqual(life.choose(jobs, {"p4": "visit"}, set(), "mining", 1), {"p2": "mine", "p4": "visit"})
        self.assertEqual(life.choose(jobs, {}, set(self.team), "income", 0), {})
        self.assertEqual(life.choose(jobs, {}, set(self.team), "friends", 0), {"p3": "visit"})
        self.assertEqual(life.choose({"p2": ["visit"], "p4": ["visit"]}, {}, set(), "balanced", 1), {"p4": "visit"})


if __name__ == "__main__":
    unittest.main()
