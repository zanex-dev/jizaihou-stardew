"""只使用离线快照和游戏日名册检验久别重逢。"""

from copy import deepcopy
import unittest
from unittest.mock import patch

import farm_crew as crew
import farm_reunion as reunion


class Reunion(unittest.TestCase):
    def setUp(self):
        self.names = {"p2":"A", "p3":"B", "p4":"C"}
        self.enterContext(patch.multiple(crew, SAVE="farm", HOST="H", SEATS=self.names))
        self.enterContext(patch("time.time", return_value=1000))
        self.enterContext(patch.object(crew, "STOP")).exists.return_value = False
        self.players = {s:dict(name=n, map="Farm", focused=True, busy=False, menu=None)
                        for s,n in dict(p1="H", **self.names).items()}
        self.bags = [dict(name=p["name"]) for p in self.players.values()]
        self.seats = {s:dict(day=8, name=n, farmer=str(-200-i), screen=i, tile=[i,1], map="Farm",
                             manual=0, phase="ready", active=None, menu=None, dialogue=False, sleep="awake",
                             updated=999500, sample=22, nextSeq=1, capabilities=[], grants={}, options={})
                      for i,(s,n) in enumerate(self.names.items(),1)}
        self.a, self.b, self.c = self.seats.values()
        self.a.update(capabilities=["walk", "emote"], grants=dict(walk="e"*32, emote="f"*32),
                      options=dict(social=dict(emotes=["hi"])))
        self.c["tile"] = [1,4]
        self.night = dict(day=8, blocked=False, changingDay=False, readyCheck=False, due=False)
        native = dict(v=1, seq=40, night=self.night, seats=self.seats, farmUpdated=999500)
        control = dict(players=self.players, native=native, session="b"*32, day=8)
        self.paths = dict(day=8, started=999000, updated=999500, width=10, height=6, cells="."*60)
        self.frame = dict(save="farm", time=820, paused=False, host=dict(map="Farm",x=8,y=5),
                          company={}, orders=[], bags=self.bags, control=control,
                          routine=dict(id="a"*32, manual={}, paths=self.paths))
        # p4 也在线，没被选进本轮。
        self.actors = {s:[self.seats[s]["farmer"],self.seats[s]["screen"]] for s in ("p2","p3")}
        self.manual = dict(p2=0,p3=0)
        self.days = {4:{"-201","-202"}, 5:{"-201"}, 6:{"-201"}, 7:{"-201"}, 8:{"-201","-202","-203"}}

    def test_roster_uses_all_online_helpers_and_not_the_selected_team(self):
        before = deepcopy(self.frame)
        self.assertEqual(reunion.roster(self.frame), ("-201","-202","-203"))
        self.assertEqual(self.frame, before)
        self.seats.pop("p4")
        self.assertIsNone(reunion.roster(self.frame))
        self.players.pop("p4")
        self.assertIsNone(reunion.roster(self.frame))  # 在线名单仍有 C
        self.bags.pop()
        self.assertEqual(reunion.roster(self.frame), ("-201","-202"))

    def test_incomplete_roster_never_becomes_a_day_of_absence(self):
        for obj, key, value in ((self.frame,"paused",True), (self.frame,"save","other"),
                                (self.night,"changingDay",True), (self.night,"day",7),
                                (self.bags[1],"name","B"), (self.players["p1"],"focused",False),
                                (self.players["p4"],"name","someone"), (self.a,"screen",2),
                                (self.a,"farmer","-202"), (self.c,"updated",996999),
                                (self.frame,"bags",None), (self.frame,"control",{})):
            with self.subTest(key=key), patch.dict(obj,{key:value}):
                self.assertIsNone(reunion.roster(self.frame))

    def test_requires_a_joint_day_then_three_consecutive_absences(self):
        def pairs():
            return reunion.returning(8, self.days, self.actors)
        self.assertEqual(pairs(), [("p2","p3",4)])
        for day, members in ((4,{"-201"}), (5,{"-201","-202"}), (6,{"-203"}), (8,{"-201"})):
            with self.subTest(day=day), patch.dict(self.days,{day:members}):
                self.assertEqual(pairs(), [])
        self.days.pop(7)
        self.assertEqual(pairs(), [])
        self.days[7] = {"-201","-202"}
        self.assertEqual(pairs(), [])

    def test_prior_day_by_farmer_identity_not_seat_or_calendar_guess(self):
        history = dict(self.days)
        history[3] = history[2] = history[4]
        history[4] = {"-201"}
        actors = {"p2":["-202",3],"p3":["-201",7],"p4":["-203",1]}
        self.assertEqual(reunion.returning(8, history, actors), [("p3","p2",3)])
        actors["p2"] = ["-205",3]
        self.assertEqual(reunion.returning(8, history, actors), [])
        self.assertEqual(reunion.returning(8, self.days, {}), [])
        actors["p2"] = ["-202",7]
        self.assertEqual(reunion.returning(8, history, actors), [])

    def meet(self):
        return reunion.meeting(self.frame,"p2","p3",self.actors,self.manual)

    def approach(self):
        return reunion.approach(self.frame,"p2","p3",self.actors,self.manual)

    def test_greet_only_next_to_an_idle_teammate(self):
        self.assertTrue(self.meet())
        self.assertIsNone(self.approach())
        self.b["tile"] = [3,3]
        self.assertTrue(self.meet())
        for row, key, value in ((self.b,"tile",[1,1]), (self.b,"tile",(1,1)), (self.b,"tile",[4,2]), (self.b,"map","Town"),
                                (self.a,"grantUntil",1000001), (self.a,"grants",{}), (self.a,"options",{}),
                                (self.a,"capabilities",["walk"]), (self.b,"phase","busy"), (self.b,"active",{"op":"walk"}),
                                (self.players["p3"],"busy",True), (self.players["p1"],"menu","GameMenu"),
                                (self.actors,"p3",["-202",7]), (self.manual,"p3",1)):
            with self.subTest(key=key), patch.dict(row,{key:value}):
                self.assertFalse(self.meet())

    def test_short_approach_respects_new_obstacles_and_occupants(self):
        self.b["tile"] = [6,1]
        before = deepcopy(self.frame)
        self.assertEqual(self.approach(),(5,1))
        self.assertEqual(self.frame,before)
        self.assertFalse(self.meet())
        for row, key, value in ((self.frame["host"],"x",2), (self.c,"tile",[5,1]),
                                (self.paths,"cells","."*14+"#"+"."*45), (self.paths,"day",7),
                                (self.paths,"updated",996000), (self.a,"capabilities",["emote"]),
                                (self.b,"tile",[7,1]), (self.b,"phase","busy")):
            with self.subTest(key=key), patch.dict(row,{key:value}):
                if row is self.frame["host"]:
                    row["y"] = 1
                self.assertIsNone(self.approach())
        self.a["tile"] = [5,1]
        self.assertTrue(self.meet())

    def test_motion_waits_for_valid_grant_and_newer_world_obstacles(self):
        self.b["tile"] = [6,1]
        self.a["world"] = dict(nearby=[dict(x=3,y=1,id="(O)390")])
        self.assertIsNone(self.approach())
        self.a["world"] = {}
        self.a["grants"]["walk"] = 1
        self.assertIsNone(self.approach())
        self.assertIsNone(reunion.approach(None,"p2","p3",self.actors,self.manual))

    def test_new_requests_cancel_greeting_and_approach(self):
        for change in (dict(help={"id":"call"}), dict(company={"follow":{"id":"abc"}}),
                       dict(orders=[dict(pending=True)]), dict(company={"water":dict(x=1,y=1)}),
                       dict(company={"harvest":{"id":"abc"}}), dict(company={"cast":{"id":"abc"}})):
            with self.subTest(change=change), patch.dict(self.frame, change):
                self.b["tile"] = [2,1]
                self.assertFalse(self.meet())
                self.b["tile"] = [5,1]
                self.assertIsNone(self.approach())
