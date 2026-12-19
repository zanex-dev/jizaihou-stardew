"""多席游乐入口只读现场与单次调用。"""
from contextlib import nullcontext
from unittest import TestCase
from unittest.mock import patch
import farm_actions as a
from farm_panel import place, summary


class FestivalTest(TestCase):
    def setUp(self):
        self.view = dict(session="run", map="Town", focused=True,
                         festival=dict(id="festival_spring13", free=True, control="eggHunt"))
        self.enterContext(patch.object(a, "list_actions", return_value=self.view))
        self.enterContext(patch.object(a.crew, "list_tools", return_value={"festival": {}}))
        self.enterContext(patch.object(a.crew, "control_lock", return_value=nullcontext()))
        self.enterContext(patch.object(a.crew, "check", return_value=({}, {}, {"location":"Town"})))
        self.call = self.enterContext(patch.object(a.crew, "call", return_value=("waiting", False)))

    def test_eggs_once_and_upstream_result(self):
        result = a.festival("p2", "eggs", True, 2)
        self.assertEqual(self.call.call_count, 1)
        self.assertEqual(self.call.call_args.kwargs["max"], 2)
        self.assertFalse(result["upstream_ok"])
        self.assertEqual(result["after"]["map"],"Town")

    def test_guard(self):
        for args in [("p1", "eggs", True), ("p2", "leave"), ("p2", "eggs", True, 0),
                     ("p2", "start", 1), ("p2", "eggs", True, 13)]:
            with self.assertRaises(ValueError):
                a.festival(*args)
        for key, value in (("paused",True), ("menu","ItemGrabMenu"), ("focused",False), ("busy",True),
                           ("map","Farm"), ("minigame","Darts")):
            with patch.dict(self.view, {key:value}), self.assertRaises(RuntimeError):
                a.festival("p2","eggs",True)
        self.call.assert_not_called()

    def test_event_boundaries(self):
        for action in ("start","leave"):
            with self.assertRaises(RuntimeError):
                a.festival("p2",action,True)
        self.view["festival"].update(id="festival_fall16", control="fair")
        for action in ("start","eggs","leave"):
            with self.assertRaises(RuntimeError):
                a.festival("p2",action,True)
        self.call.assert_not_called()

    def test_calendar_and_start(self):
        a.festival("p3", "calendar")
        self.assertEqual(self.call.call_args.args, ("p3","calendar"))
        self.view["festival"]["control"]="festival"
        a.festival("p3", "start",True)
        self.assertEqual(self.call.call_args.kwargs["action"], "start")

    def test_display(self):
        self.assertIn("第", summary("arcade", {"status":"第 1 波"}))
        self.assertIn("2 木材", summary("festival", {"display":[None, {"name":"木材"}]}))
        self.assertIn("48 → 22, 33", summary("booth", {"prizes":[dict(x=48,y=33),dict(x=48,y=22)]}))
        self.assertIn("第 2 格", summary("booth",dict(phase="Rewards",prizes=[dict(slot=1,name="奖品",count=1)])))
        self.assertIn("额度还剩 90", summary("casino", dict(coins=40,spent=10,remaining=90)))

    def test_passive_venues_and_squid_progress(self):
        self.assertEqual(place("Submarine"), "夜市潜艇")
        self.assertEqual(place("DesertFestival"), "沙漠节")
        tiers = [dict(target=1, claimed=True), dict(target=3, claimed=False), dict(target=5, claimed=False)]
        text = summary("festival", dict(status="鱿鱼节", score=3, tiers=tiers))
        self.assertIn("1 条已发奖", text)
        self.assertIn("3 条可领", text)
        self.assertIn("5 条还差 2", text)
