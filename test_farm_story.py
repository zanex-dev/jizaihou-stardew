"""日程记忆只接受已核实的数字。测试无须游戏、模型或本机席位配置。"""

import unittest
from collections import Counter

from farm_story import Story


class StoryTest(unittest.TestCase):
    def test_same_day_replaces_cumulative_snapshot_and_load_excludes_today(self):
        story = Story(("p2", "p3"))
        rows = {"p2": Counter(water=1), "p3": Counter()}
        story.update(5, rows, {})
        rows["p2"]["water"] = 4
        story.update(5, rows, {})
        first = story.lines()
        story.update(5, rows, {})
        rows["p2"]["water"] = 99
        self.assertEqual(story.lines(), first)
        self.assertIn("浇水 4 格", story.diary("p2"))
        self.assertEqual(story.load("p2", "water"), 0)
        story.update(6, {"p2": Counter(water=2)}, {})
        self.assertEqual(story.load("p2", "water"), 4)
        self.assertEqual(story.load("p3", "water"), 0)
        self.assertIn("浇水 6 格", "\n".join(story.lines()))
        self.assertNotIn("6 格", story.diary("p2"))
        story.update(5, rows, {})
        self.assertIn("浇水 2 格", story.diary("p2"))

    def test_daily_report_uses_own_units_and_fits_night_template(self):
        story = Story(("p2", "p3", "p4"))
        story.update(5, {"p2": Counter(harvest=3, sow=2, till=5, buy=1, refill=1, pet=1),
                         "p3": Counter(visit=1, gift=1, ship=7), "p4": Counter(mine=1)}, {"p4": "miner"})
        for part in ("采收 3 格", "播种 2 格", "锄地 5 格", "买种 1 次", "补水 1 次", "抚摸畜禽 1 批"):
            self.assertIn(part, story.diary("p2"))
        for part in ("走访 1 次", "送礼 1 份", "出货 7 份"):
            self.assertIn(part, story.diary("p3"))
        self.assertIn("往返沙漠 1 次", story.diary("p4"))
        for seat in ("p2", "p3", "p4"):
            note = story.diary(seat)
            self.assertTrue(note.startswith("我"))
            self.assertNotIn("农场第", note)
            self.assertNotIn("\n", note)
            self.assertFalse(note.endswith("。"))
            self.assertNotIn("通关", note)
            self.assertNotIn("明天", note)
        self.assertNotIn("出货", story.diary("p4"))

    def test_preferences_do_not_become_events_or_plans(self):
        story = Story(("p2", "p3", "p4"))
        self.assertEqual(story.lines(), [])
        self.assertEqual(story.load("p2", "mine"), 0)
        roles = {"p2": "grower", "p3": "neighbor", "p4": "miner"}
        story.update(8, {"p2": Counter(mine=1)}, roles)
        roles["p4"] = "neighbor"
        self.assertIn("偏好种植", story.lines()[0])
        self.assertNotIn("种植", story.diary("p2"))
        self.assertIn("未核实", story.diary("p4"))
        self.assertNotIn("沙漠", story.diary("p4"))
        self.assertIn("明天", story.lines()[-1])
        self.assertIn("P4", story.lines()[-1])
        self.assertIn("授权", story.lines()[-1])
        story.update(9, {"p3": Counter(mine=1), "p4": Counter(mine=1)}, {})
        self.assertNotIn("明天", "\n".join(story.lines()))
        self.assertEqual(story.load("p2", "mine"), 1)

    def test_identical_verified_work_can_be_recapped_from_different_roles(self):
        story = Story(("p2", "p3"))
        work = Counter(water=2, pet=1)
        story.update(3, {"p2": work, "p3": work}, {"p2": "grower", "p3": "rancher"})
        self.assertLess(story.diary("p2").index("浇水"), story.diary("p2").index("抚摸畜禽"))
        self.assertLess(story.diary("p3").index("抚摸畜禽"), story.diary("p3").index("浇水"))
        self.assertNotIn("明天", "\n".join(story.lines()))
        for invalid in (True, -1, 0, 3.5, "4"):
            story.update(invalid, {}, {})
        self.assertIn("抚摸畜禽 1 批", story.diary("p2"))

    def test_bundle_crops_and_non_crop_reservations(self):
        story = Story(("p2",))
        story.update(2, {}, {}, reserved={"p2": {"(O)188": 1, "(O)254": 2, "(O)276": 3, "(O)390": 7}})
        note = story.diary("p2")
        for part in ("青豆 1 份", "甜瓜 2 份", "南瓜 3 份", "其他物品 7 份"):
            self.assertIn(part, note)
        self.assertNotIn("采收", note)

    def test_reserved_stock_is_not_a_harvest_or_cumulative_donation(self):
        story = Story(("p2", "p3"))
        reserved = {"p2": {"(O)24": 3, "(O)188": 1, "(O)254": 2, "(O)276": 4, "秘密": 5}}
        story.update(1, {}, {}, reserved=reserved)
        reserved["p2"]["(O)24"] = 70
        text = story.diary("p2")
        self.assertIn("防风草 3 份", text)
        self.assertIn("留", text)
        self.assertNotIn("秘密", text)
        self.assertNotIn("捐", text)
        self.assertNotIn("防风草", story.diary("p3"))
        story.update(2, {}, {}, reserved={"p2": {"(O)24": 1}})
        self.assertIn("防风草 1 份", story.diary("p2"))
        self.assertNotIn("防风草 4 份", "\n".join(story.lines()))
        self.assertEqual(story.load("p2", "harvest"), 0)
        story.update(2, {}, {})
        self.assertNotIn("防风草", "\n".join(story.lines()))

    def test_never_include_unselected_seats_unverified_counts_or_input_text(self):
        story = Story(("p1", "p2", "p2", "unknown"))
        story.update(7, {"p1": {"mine": 1}, "p2": {"water": True, "ship": -1, "pet": "1",
                                              "buy": 2.5, "travel": 1, "SECRET": 1}, "p4": {"gift": 1}},
                     {"p2": "SECRET"}, reserved={"p2": {"(O)24": 0, "SECRET": True}})
        self.assertEqual(len(story.lines()), 1)
        self.assertIn("未核实", story.diary("p2"))
        self.assertEqual(story.diary("p1"), "")
        self.assertNotIn("SECRET", story.lines()[0])
        story.update(8, {}, {})
        self.assertEqual(story.load("p1", "mine"), 0)
        self.assertEqual(story.load("p2", "water"), 0)
        self.assertEqual(story.load("p2", "travel"), 0)
        self.assertEqual(story.load("p2", "SECRET"), 0)

    def test_keep_only_28_game_days_and_no_memory_between_runs(self):
        story = Story(("p4",))
        for day in range(10, 40):
            story.update(day, {"p4": {"water": 1}}, {"p4": "rancher"})
        self.assertEqual(story.load("p4", "water"), 27)
        self.assertIn("浇水 28 格", "\n".join(story.lines()))
        self.assertNotIn("明天", "\n".join(story.lines()))
        self.assertEqual(Story(("p4",)).load("p4", "water"), 0)
        story.update(68, {}, {})
        self.assertEqual(story.load("p4", "water"), 0)


if __name__ == "__main__":
    unittest.main()
