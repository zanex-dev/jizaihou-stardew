import unittest
from copy import deepcopy
from unittest.mock import patch
from threading import Event
import farm_life as life


class LifeTest(unittest.TestCase):
    def setUp(self):
        self.team = ("p2", "p3", "p4")
        self.crop = dict(
            id="(O)24", name="Parsnip", displayName="防风草", quality=0, slot=4, count=6, safe=True, stamp="a"
        )
        self.gift = {k: self.crop[k] for k in ("name", "slot", "count", "id")}
        self.gift["loved"] = False
        self.pierre = dict(
            name="Pierre",
            label="皮埃尔",
            points=20,
            map="SeedShop",
            talked=False,
            given=0,
            birthday=False,
            gift=self.gift,
        )
        self.view = dict(name="A", neighbors=dict(people=[self.pierre]))
        self.frame = dict(time=1100, bags=[dict(name="A", items=[self.crop])])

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

    def test_shipping_binds_both_local_and_host_stacks(self):
        self.assertIsNone(life.harvest_stack(self.frame, self.view, "(O)24"))
        lot = dict(id="(O)24", slot=4, count=6, stamp="local")
        self.view["panels"] = {"ship": {"lots":[lot]}}
        r = life.harvest_stack(self.frame, self.view, "(O)24")
        self.assertEqual((r["stamp"], r["local_stamp"]), ("a","local"))
        self.assertEqual(life.credit(r, dict(r,count=7,local_stamp="replaced")),0)
        for delta in (dict(count=7), dict(slot=5), dict(id="(O)25"), dict(stamp="")):
            with patch.dict(lot, delta):
                self.assertIsNone(life.harvest_stack(self.frame, self.view, "(O)24"))

    def test_only_new_crop_and_same_stack_can_ship(self):
        row = life.stack(self.frame, self.view, "(O)24")
        self.assertEqual(life.credit(row, dict(row, count=8)), 2)
        self.assertEqual(life.credit(row, dict(row, count=9, stamp="b")), 0)
        self.assertEqual(life.credit(None, row), 0)
        self.assertEqual(life.credit(None, dict(row, count=1)), 1)
        self.assertEqual(life.credit(row, dict(row, count=20)), 0)
        for bad in (dict(safe=False), dict(quality=1), dict(stamp=""), dict(id="(O)74"), dict(id="(O)268")):
            f = deepcopy(self.frame)
            f["bags"][0]["items"][0].update(bad)
            self.assertIsNone(life.stack(f, self.view, "(O)24"))
        self.frame["bags"][0]["items"].append(dict(row, quality=2))
        self.assertIsNone(life.stack(self.frame, self.view, "(O)24"))

    def test_birthday_beats_friends_and_gifts_never_guess(self):
        friend = dict(self.pierre, name="Leah", label="莉亚", map="Town", points=2000, gift=None, birthday=True)
        self.view["neighbors"]["people"].append(friend)
        self.assertEqual(life.neighbor(self.frame, self.view, True)["name"], "Leah")
        friend["talked"] = True
        self.assertIsNone(life.neighbor(self.frame, self.view, False)["gift"])
        self.assertEqual(life.neighbor(self.frame, self.view, True)["gift"]["stamp"], "a")
        self.pierre["given"] = 1
        self.assertIsNone(life.neighbor(self.frame, self.view, True)["gift"])
        self.pierre["given"] = 0
        self.frame["bags"][0]["items"].append(dict(self.crop, quality=2))
        self.assertIsNone(life.neighbor(self.frame, self.view, True)["gift"])
        self.pierre["map"] = "AbigailRoom"
        self.assertIsNone(life.neighbor(self.frame, self.view, True))

    def test_coming_home_after_host_bedtime_skips_new_gift(self):
        import farm_crew

        target = life.neighbor(self.frame, self.view, True)
        self.view.update(map="SeedShop", menu=None)
        self.frame["closing"] = True
        me = {"location": "SeedShop"}

        def call(s, tool, **kw):
            if tool == "think":
                return "ok", True
            self.assertEqual((tool, kw["location"]), ("travel_to", "Farm"))
            self.view["map"] = me["location"] = "Farm"
            return "Arrived in Farm at (11,12).", True

        with (
            patch.object(farm_crew, "list_tools", return_value={}),
            patch.object(farm_crew, "call", side_effect=call),
        ):
            self.assertIsNone(life.visit("p3", target, lambda: (self.frame, self.view, me, 5), Event(), print))
        self.assertEqual(me["location"], "Farm")

    def test_questions_and_unrelated_dialogue_never_advance(self):
        import farm_crew

        target = life.neighbor(self.frame, self.view, False)
        self.view.update(map="SeedShop", menu=None)
        me = {"location": "SeedShop"}
        stop = Event()
        for speaker, plain in (("Pierre", False), ("Abigail", True)):
            seen = []
            self.view["menu"] = me["menu"] = None

            def call(s, tool, **kw):
                seen.append(tool)
                if tool == "think":
                    return "ok", True
                self.assertEqual(tool, "talk_to")
                self.assertFalse(kw["go"])
                self.assertNotIn("gift_item", kw)
                self.view["menu"] = me["menu"] = "DialogueBox"
                self.view["neighbors"].update(speaker=speaker, plain=plain)
                return "Talking to Pierre (friendship 0 hearts).", True

            with (
                patch.object(farm_crew, "list_tools", return_value={}),
                patch.object(farm_crew, "call", side_effect=call),
                patch.object(stop, "wait", return_value=False),
                self.assertRaisesRegex(RuntimeError, "接管"),
            ):
                life.visit("p3", target, lambda: (self.frame, self.view, me, 5), stop, print)
            self.assertEqual(seen, ["think", "talk_to"])

    def test_assign_once_and_rotate(self):
        jobs = {"p2": ["mine", "visit"], "p3": ["visit"], "p4": ["visit"]}
        self.assertEqual(life.choose(jobs, {}, set(), "mining", 0), {"p2": "mine", "p3": "visit"})
        self.assertEqual(life.choose(jobs, {"p4": "visit"}, set(), "mining", 1), {"p2": "mine", "p4": "visit"})
        self.assertEqual(life.choose(jobs, {}, set(self.team), "income", 0), {})
        self.assertEqual(life.choose(jobs, {}, set(self.team), "friends", 0), {"p3": "visit"})
        self.assertEqual(life.choose({"p2": ["visit"], "p4": ["visit"]}, {}, set(), "balanced", 1), {"p4": "visit"})


if __name__ == "__main__":
    unittest.main()
