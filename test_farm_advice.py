"""在内存里核对剩余农活和两份分屏读数。"""
from copy import deepcopy
import unittest

from farm_advice import reason
from farm_schedule import region


class AdviceTest(unittest.TestCase):
    def setUp(self):
        self.plots = {"p2":(1,1,4,4), "p3":(5,1,7,4)}
        self.water = dict(x=2, y=1, water=True, harvest=False)
        self.ripe = dict(x=3, y=1, water=True, harvest=True)
        self.worker = dict(energy=20, water=0, capacity=40, canSlot=0, canStamp="can", space=1)
        world = dict(home="Cabin_1", farmGate=[1,1], gateBlocks=[])
        self.row = dict(name="A", day=3, plot=list(self.plots["p2"]), tile=[1,1], map="Farm",
                        phase="ready", sleep="awake", active=None, menu=None, dialogue=False,
                        energy=20, space=1, emptySlots=[1], world=world, worldUpdated=100)
        self.screen = dict(name="A", map="Farm", focused=True, busy=False, menu=None, worker=self.worker)
        self.host = dict(name="H", focused=True, menu=None)
        night = dict(day=3, blocked=False, changingDay=False, due=False, readyCheck=False)
        control = dict(day=3, players={"p1":self.host,"p2":self.screen},
                       native=dict(seats={"p2":self.row}, night=night))
        self.frame = dict(time=1100, control=control, paused=False, routine={})

    def check(self, *crops, refill=False):
        return reason(self.frame, "p2", crops, self.plots, self.worker, refill=refill)

    def test_requires_owned_unfinished_crop(self):
        self.assertEqual(self.check(self.water), "water")
        self.assertIsNone(self.check())
        self.assertIsNone(self.check(dict(self.water, x=5), dict(self.water, water=False)))
        self.plots["p3"] = (2,1,7,4)
        self.assertIsNone(self.check(self.water))

    def test_no_warning_with_refill_or_without_a_real_water_can(self):
        self.worker["refill"] = {"x":4,"y":1}
        self.assertIsNone(self.check(self.water, refill=True))
        for key, bad in (("capacity",0),("capacity",None),("canSlot",-1),("canSlot",None),
                         ("canStamp",None),("water",False),("water",1)):
            old = self.worker[key]
            self.worker[key] = bad
            self.assertIsNone(self.check(self.water))
            self.worker[key] = old

    def test_harvest_takes_priority_and_full_bag_requires_both_samples(self):
        self.assertIsNone(self.check(self.ripe, self.water))
        self.worker["space"] = 0
        self.assertIsNone(self.check(self.ripe))
        self.row.update(space=0, emptySlots=[])
        self.assertEqual(self.check(self.ripe), "bag")
        self.worker["refill"] = dict(x=4,y=1)
        self.assertIsNone(self.check(self.ripe, self.water, refill=True))
        self.worker["water"] = 1
        self.assertIsNone(self.check(self.ripe, self.water))
        self.assertEqual(self.check(self.ripe, dict(self.water, x=3)), "bag")

    def test_same_energy_reserve_as_planner(self):
        self.worker["water"] = 1
        for energy, water, mixed in [(2,"energy","energy"), (3.9,"energy",None), (4,None,None),
                                     (None,None,None), (float("inf"),None,None), (True,None,None)]:
            self.row["energy"] = self.worker["energy"] = energy
            self.assertEqual(self.check(self.water), water)
            self.assertEqual(self.check(self.water, self.ripe), mixed)

    def test_only_warn_for_paths_when_all_remaining_targets_are_cut_off(self):
        self.frame["routine"]["paths"] = dict(width=5, height=3, cells="#####" "#.###" "#####")
        self.worker.update(water=1, region=region(self.frame, self.row))
        self.assertEqual(self.check(self.ripe), "path")
        self.assertIsNone(self.check(self.water, self.ripe))
        self.worker["water"] = 0
        self.assertEqual(self.check(self.water, self.ripe), "water")

    def test_only_current_gate_at_home_or_exact_exit(self):
        gate = dict(gate=[1,1], stamp=100, farm=100, reason="四面受阻")
        self.row["world"]["gateBlocks"] = [dict(x=x,y=y) for x,y in ((1,0),(1,2),(0,1),(2,1))]
        def warning(crops):
            return reason(self.frame, "p2", crops, self.plots, None, gate=gate)
        self.assertEqual(warning([self.water]), "gate")
        self.assertIsNone(warning([]))
        self.row["tile"] = [2,1]
        self.assertIsNone(warning([self.water]))
        self.row["map"] = self.screen["map"] = "Cabin_1"
        self.assertEqual(warning([self.water]), "gate")
        blocks = self.row["world"]["gateBlocks"]
        self.row["world"]["gateBlocks"] = []
        self.assertIsNone(warning([self.water]))
        self.row["world"]["gateBlocks"] = blocks
        self.row["worldUpdated"] += 1
        self.assertIsNone(warning([self.water]))

    def test_busy_or_changed_screens_and_night_are_quiet(self):
        for obj, key, value in [
            (self.frame,"paused",True), (self.frame,"time",2200), (self.host,"menu","GameMenu"),
            (self.host,"focused",False), (self.screen,"busy",True), (self.screen,"menu","DialogueBox"),
            (self.row,"menu","GameMenu"), (self.row,"active",{"request":"move"}), (self.row,"phase","busy"),
            (self.row,"dialogue",True), (self.row,"sleep","in_bed"), (self.row,"day",2),
            (self.frame["control"]["native"]["night"], "due", True),
        ]:
            old = obj[key]
            obj[key] = value
            self.assertIsNone(self.check(self.water), key)
            obj[key] = old
        self.screen["map"] = self.row["map"] = "Town"
        self.assertIsNone(self.check(self.water))

    def test_calls_do_not_mutate_snapshots_or_remember_a_previous_seat(self):
        before = deepcopy(self.frame)
        self.assertEqual(self.check(self.water), "water")
        self.assertEqual(self.check(self.water), "water")
        self.assertEqual(self.frame, before)
