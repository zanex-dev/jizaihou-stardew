"""只用内存地块和模型替身验证农活分工。"""

import copy
import json
from subprocess import TimeoutExpired
from threading import Barrier
from unittest import TestCase
from unittest.mock import Mock

from farm_schedule import plan, prefer


def crop(x, y, *, harvest=False, water=False):
    return dict(x=x, y=y, harvest=harvest, water=water)


def worker(x=1, y=1, *, energy=80, space=3, water=12):
    return dict(x=x, y=y, energy=energy, space=space, water=water, canPet=True)


class ScheduleTest(TestCase):
    def setUp(self):
        self.plots = {"p2": (1, 1, 5, 6), "p3": (8, 1, 9, 6), "p4": (10, 1, 15, 6)}
        self.workers = {"p2": worker(), "p3": worker(8), "p4": worker(15)}

    def schedule(self, crops, limit=3, **kwargs):
        return plan(crops, self.workers, plots=self.plots, limit=limit, **kwargs)

    def test_personal_routes_harvest_first_and_one_job_per_tile(self):
        crops = [
            crop(5, 6, harvest=True),
            crop(1, 1, water=True),
            crop(4, 6, water=True),
            crop(5, 6, water=True),
            crop(4, 6, water=True),
            crop(8, 1, harvest=True, water=True),
        ]
        before = copy.deepcopy((crops, self.workers, self.plots))
        tasks = self.schedule(crops)
        self.assertEqual(
            tasks["p2"],
            [
                dict(action="harvest", owner="p2", tile=[5, 6]),
                dict(action="water", owner="p2", tile=[4, 6]),
                dict(action="water", owner="p2", tile=[1, 1]),
            ],
        )
        self.assertEqual(tasks["p3"], [dict(action="harvest", owner="p3", tile=[8, 1])])
        self.assertEqual(tasks["p4"], [])
        self.assertEqual((crops, self.workers, self.plots), before)
        self.assertEqual(self.schedule(list(reversed(crops))), tasks)

    def test_only_authorized_unambiguous_tiles(self):
        self.plots["p3"] = (5, 6, 8, 7)
        self.plots["p1"] = (25, 25, 30, 30)
        self.workers["p1"] = worker()
        crops = [
            crop(0, 1, water=True),
            crop(True, 1, water=True),
            crop(1, 1, water="false"),
            crop(5, 6, harvest=True),
            crop(26, 26, harvest=True),
            crop(10, 1),
            crop(9, 3, water=True),
        ]
        self.assertEqual(self.schedule(crops, relay=True), {"p2": [], "p3": [], "p4": []})

    def test_relay_keeps_the_only_worker_who_can_reach_the_far_tile(self):
        self.workers["p2"] = worker(water=0)
        self.workers["p3"] = dict(worker(x=1), region=(set(), {(1,1),(5,5)}, {}))
        self.workers["p4"] = dict(worker(x=10), region=(set(), {(1,1)}, {}))
        result = self.schedule([crop(1,1,water=True), crop(5,5,water=True)], limit=1, relay=True)
        self.assertEqual(result["p3"][0]["tile"], [5,5])
        self.assertEqual(result["p4"][0]["tile"], [1,1])

    def test_limits_bag_tools_and_energy_reserve(self):
        crops = [
            crop(1, 2, harvest=True, water=True),
            crop(2, 2, harvest=True),
            crop(3, 3, water=True),
            crop(4, 3, water=True),
        ]
        self.workers["p2"] = worker(energy=5.9, space=1)
        self.assertEqual([t["tile"] for t in self.schedule(crops, 8)["p2"]], [[1, 2], [3, 3]])
        self.workers["p2"] = worker(energy=4)
        self.assertEqual([t["action"] for t in self.schedule(crops, preferences={"p2": "water"})["p2"]], ["water"])
        self.workers["p2"] = worker(water=1, space=0)
        self.assertEqual(self.schedule(crops)["p2"], [dict(action="water", owner="p2", tile=[3, 3])])
        for water in (0, None, True, -1):
            self.workers["p2"] = worker(water=water, space=0)
            self.assertFalse(self.schedule(crops)["p2"])
        for energy in (None, True, 2, float("nan"), float("inf")):
            self.workers["p2"] = worker(energy=energy)
            self.assertFalse(self.schedule(crops)["p2"])
        self.workers["p2"] = worker()
        for limit in (0, -1, True, {"p2": 0}, {"p3": 5}):
            self.assertFalse(self.schedule(crops, limit)["p2"])

    def test_handoff_is_explicit_preserves_owner_and_selects_nearest(self):
        self.workers["p2"] = worker(water=0)
        self.workers["p4"] = worker(4, 2)
        crops = [crop(4, 3, water=True), crop(5, 3, water=True), crop(9, 3, water=True)]
        for flag in (False, 1, "true"):
            self.assertFalse(self.schedule(crops, relay=flag)["p4"])
        jobs = self.schedule(crops, {"p2": 0, "p3": 1, "p4": 1}, relay=True)
        self.assertEqual(jobs["p3"], [dict(action="water", owner="p3", tile=[9, 3])])
        self.assertEqual(jobs["p4"], [dict(action="water", owner="p2", tile=[4, 3])])
        del self.workers["p2"]
        self.workers["p4"] = worker(None, None)
        self.assertEqual(self.schedule([crops[0]], relay=True)["p3"][0]["owner"], "p2")
        del self.plots["p2"]
        self.assertFalse(any(self.schedule([crops[0]], relay=True).values()))

    def test_preferences_cannot_create_work_or_override_capacity(self):
        crops = [crop(1, 1, harvest=True), crop(4, 1, water=True)]
        pref = {"p2": "water", "p3": "pet", "p4": "pet"}
        self.assertEqual(self.schedule(crops, 1, preferences=pref)["p2"][0]["action"], "water")
        self.workers["p2"] = worker(water=0)
        jobs = self.schedule(crops, 1, preferences=pref)
        self.assertEqual(jobs["p2"][0]["action"], "harvest")
        self.assertFalse(jobs["p3"] or jobs["p4"])
        self.assertFalse(any(self.schedule([], 0, pets=True, preferences=pref).values()))
        jobs = self.schedule(crops, 1, pets=True, preferences=pref)
        self.assertEqual(jobs["p3"] + jobs["p4"], [dict(action="pet", owner="p3", tile=None)])
        self.assertEqual(self.schedule(crops, 1, preferences={"p2": "gift"})["p2"][0]["action"], "harvest")

    def test_pet_only_by_an_eligible_helper_even_when_relay_enabled(self):
        self.workers["p2"].pop("canPet")
        self.workers["p3"]["canPet"] = False
        self.assertEqual(
            self.schedule([], pets=True, relay=True),
            {"p2": [], "p3": [], "p4": [dict(action="pet", owner="p4", tile=None)]},
        )
        self.workers["p4"]["canPet"] = False
        self.assertFalse(any(self.schedule([], pets=True, relay=True).values()))
        ask = Mock()
        prefer(self.workers, [], plots=self.plots, ask=ask, pets=True)
        ask.assert_not_called()

    def test_preference_is_parallel_and_sends_only_counts(self):
        crops = [crop(1, 1, water=True), crop(9, 6, harvest=True), crop(15, 6, harvest=True)]
        crops[0]["name"] = "私密农作物"
        self.workers["p3"]["name"] = "私密玩家"
        ready = Barrier(3, timeout=3)

        def ask(seat, prompt, schema):
            ready.wait()
            counts = json.loads(prompt.splitlines()[-1])
            self.assertEqual(set(counts), {"workers", "tasks"})
            self.assertEqual(counts["workers"], 3)
            self.assertEqual(counts["tasks"], {"water" if seat == "p2" else "harvest": 1, "pet": 1})
            self.assertNotIn("私密", prompt + json.dumps(schema, ensure_ascii=False))
            self.assertNotIn(seat, prompt)
            self.assertEqual(set(schema["properties"]["choice"]["enum"]), set(counts["tasks"]) | {"auto"})
            return {"choice": {"p2": "water", "p3": "harvest", "p4": "pet"}[seat], "text": "私密回复"}, "私密对话"

        self.assertEqual(
            prefer(self.workers, crops, plots=self.plots, pets=True, ask=ask),
            {"p2": "water", "p3": "harvest", "p4": "pet"},
        )

    def test_only_local_role_counts_reach_models(self):
        rows = {"p2":{"mine":{"private":"not sent"}}, "p3":{"visit":{"name":"Pierre","id":734}}, "p4":{"sell":"bad"}}
        def ask(seat, prompt, schema):
            data = json.loads(prompt.splitlines()[-1])
            action = "mine" if seat=="p2" else "visit"
            self.assertEqual(data, dict(workers=3, goal="friends", tasks={action:1}))
            for token in ("Pierre","734","not sent"):
                self.assertNotIn(token, prompt)
            self.assertEqual(set(schema["properties"]["choice"]["enum"]), {"auto",action})
            return {"choice":"mine" if seat=="p2" else "ship","text":""}, ""
        self.assertEqual(prefer(self.workers, [], plots=self.plots, outings=rows, goal="friends", ask=ask),
                         {"p2":"mine","p3":"auto","p4":"auto"})

    def test_bad_and_unavailable_preferences_fall_back_individually(self):
        crops = [crop(x, 2, water=True) for x in (1, 9, 10)]

        def ask(seat, *_):
            if seat == "p2":
                raise TimeoutExpired("private", 85)
            return {"choice": "harvest" if seat == "p3" else "unknown", "text": ""}, ""

        expected = dict.fromkeys(self.workers, "auto")
        self.assertEqual(prefer(self.workers, crops, plots=self.plots, ask=ask), expected)
        quiet = Mock(side_effect=AssertionError("no task"))
        self.assertEqual(prefer(self.workers, [], plots=self.plots, ask=quiet), expected)
        quiet.assert_not_called()
        self.assertEqual(prefer({}, crops, plots=self.plots, ask=quiet), {})
