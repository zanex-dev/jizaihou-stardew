"""在一份离线分屏快照中核实岸边相遇。不投递动作，不向模型询问。"""
from copy import deepcopy
from threading import Event
import unittest
from unittest.mock import patch

import farm_crew as crew
import farm_together


class ShoreMeeting(unittest.TestCase):
    def setUp(self):
        names = dict(p2="A", p3="B")
        self.enterContext(patch.multiple(crew, SAVE="farm", HOST="H", SEATS=names))
        self.enterContext(patch("time.time", return_value=1000))
        self.stop = Event()
        self.enterContext(patch.object(crew, "STOP")).exists.side_effect = self.stop.is_set
        self.views = {s:dict(name=name, map="Farm", focused=True, busy=False, menu=None)
                      for s,name in dict(p1="H", **names).items()}
        self.rows = {s:dict(day=4, name=name, farmer=str(-200-i), screen=i, map="Farm", tile=[1,1],
                            manual=0, phase="ready", active=None, menu=None, dialogue=False, sleep="awake",
                            updated=999500, sample=22, nextSeq=1, capabilities=[], grants={}, options={})
                     for i,(s,name) in enumerate(names.items(),1)}
        self.night = dict(day=4, blocked=False, changingDay=False, readyCheck=False, due=False)
        self.native = dict(v=1, seq=40, night=self.night, seats=self.rows, farmUpdated=999500,
                           host=dict(name="H", weather="Rain"))
        self.control = dict(players=self.views, native=self.native, session="b"*32, day=4)
        self.frame = dict(save="farm", time=1130, paused=False, host=dict(map="Farm", x=7, y=4),
                          company={}, orders=[], control=self.control, routine=dict(id="a"*32, manual={}))
        self.frame["routine"]["paths"] = dict(day=4, started=999000, updated=999500, width=10,
                                              height=6, cells="."*60, shores=[[3,1], [4,1]])
        self.actors = {s:[p["farmer"],p["screen"]] for s,p in self.rows.items()}
        self.manual = dict(p2=0,p3=0)
        self.request = "d"*32
        self.speaker, self.angler = self.rows["p2"], self.rows["p3"]
        self.speaker["options"]["social"] = dict(emotes=["hi"])
        self.speaker["capabilities"].append("emote")
        self.speaker["grants"]["emote"] = "e"*32
        self.views["p3"].update(busy=True, menu="BobberBar")
        job = dict(request=self.request, seq=2, op="fish", status="running", seat="p3",
                   farmer=self.angler["farmer"], manual=0, session=self.control["session"],
                   save=self.frame["save"], day=4, routine=self.frame["routine"]["id"])
        self.angler.update(tile=[3,1], nextSeq=3, phase="busy", active=job, menu="BobberBar",
                           grants={}, capabilities=[], grantUntil=0)

    def meet(self, request=None, *, frame=None, shore=(3,1), speaker="p2", angler="p3"):
        return farm_together.shore_meeting(self.frame if frame is None else frame, speaker, angler,
                                           shore, self.actors, self.manual, request)

    def test_uses_fishing_job_not_anglers_next_grant(self):
        before = deepcopy(self.frame)
        self.assertEqual(self.meet(shore=[3,1]), self.request)
        self.assertEqual(self.meet(self.request), self.request)
        self.assertIsNone(self.meet("9"*32))
        self.assertEqual(self.frame, before)

    def test_only_confirmed_current_fishing_job(self):
        for key, value in dict(seat="p2", farmer="10", save="other", session="c"*32, day=5, manual=1,
                               routine="2"*32, op="walk", status="accepted", seq=1, request="broken").items():
            with self.subTest(key=key):
                frame = deepcopy(self.frame)
                frame["control"]["native"]["seats"]["p3"]["active"][key] = value
                self.assertIsNone(self.meet(frame=frame))
        self.angler.update(menu=None)
        self.assertIsNone(self.meet())

    def test_lagging_panel_is_allowed_but_new_cast_or_lost_shore_is_not(self):
        self.views["p3"].pop("menu")
        self.assertEqual(self.meet(self.request), self.request)
        self.angler["active"]["request"] = "2"*32
        self.assertIsNone(self.meet(self.request))
        self.frame["routine"]["paths"]["shores"] = [[4,1]]
        self.assertIsNone(self.meet())

    def test_angler_must_still_be_at_original_shore_and_speaker_close(self):
        self.assertIsNone(self.meet(shore=[4,1]))
        self.assertIsNone(self.meet(shore=[3,True]))
        self.assertIsNone(self.meet(angler="p2"))
        self.speaker["tile"] = [3,1]
        self.assertIsNone(self.meet())
        self.speaker["tile"] = [6,1]
        self.assertIsNone(self.meet())
        self.speaker["tile"] = [2,1]
        self.assertEqual(self.meet(), self.request)
        self.angler["map"] = self.views["p3"]["map"] = "Beach"
        self.assertIsNone(self.meet())

    def test_stop_focus_night_menus_and_busy_speaker_win(self):
        for who, change in (("p1", {"menu":"ShopMenu"}), ("p2", {"busy":True}),
                            ("p3", {"focused":False}), ("p2", {"minigame":"Arcade"})):
            frame = deepcopy(self.frame)
            frame["control"]["players"][who].update(change)
            self.assertIsNone(self.meet(frame=frame))
        self.stop.set()
        self.assertIsNone(self.meet())
        self.stop.clear()
        self.night.update(readyCheck=True)
        self.assertIsNone(self.meet())

    def test_new_requests_preempt_and_closed_pot_is_not_a_new_request(self):
        ticket = dict(id="3"*32, to="auto")
        for change in (dict(help=ticket), dict(company=dict(follow=ticket)),
                       dict(orders=[dict(ticket=ticket, pending=False, receipt=None)])):
            self.assertIsNone(self.meet(frame=dict(self.frame, **change)))
        pot = dict(ticket, pot=dict(x=7,y=1))
        self.frame.update(help=pot, orders=[dict(ticket=pot, pending=False, receipt=dict(id=pot["id"]))])
        self.assertEqual(self.meet(), self.request)

    def test_either_identity_change_stale_frame_or_takeover_stops(self):
        for seat in ("p2", "p3"):
            for change in (dict(updated=996000), dict(screen=12), dict(manual=1)):
                with self.subTest(seat=seat, change=change):
                    frame = deepcopy(self.frame)
                    frame["control"]["native"]["seats"][seat].update(change)
                    if "manual" in change:
                        frame["routine"]["manual"][seat] = 1
                    self.assertIsNone(self.meet(frame=frame))
        self.manual.pop("p2")
        self.assertIsNone(self.meet())

    def test_only_real_hi_emote_with_fresh_speaker_grant(self):
        self.speaker["options"]["social"]["emotes"] = ["happy"]
        self.assertIsNone(self.meet())
        self.speaker["options"]["social"]["emotes"] = ["hi"]
        self.speaker.update(grantUntil=1000200)
        self.assertIsNone(self.meet())
        self.speaker.update(grantUntil=1005000, grants={})
        self.assertIsNone(self.meet())
        self.speaker["grants"]["emote"] = "not-a-grant"
        self.assertIsNone(self.meet())

    def test_boolean_is_not_a_screen_or_manual_counter(self):
        self.actors["p2"][1] = True
        self.assertIsNone(self.meet())
        self.actors["p2"][1] = 1
        self.manual["p2"] = False
        self.assertIsNone(self.meet())
