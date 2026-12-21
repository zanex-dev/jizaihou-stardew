"""远征物资授权。用隔离投递槽和内存快照，通过真实 Gateway 和 move_locked 核对每笔账。"""
from contextlib import nullcontext
from copy import deepcopy
import json
from pathlib import Path
import tempfile
from threading import Event, Lock
import time
import unittest
from unittest.mock import patch

import farm_actions
import farm_crew as crew
import farm_expedition as trip
import farm_outfit as outfit


def item(slot, ident, name, count, **attrs):
    return dict(dict(slot=slot, id=ident, name=name, displayName=name, count=count, quality=0,
                     stamp=f"stack-{slot}", safe=True, plain=True, maxStack=999), **attrs)


def stack(i):
    return {k: i[k] for k in ("slot", "id", "count", "stamp")} if i else None


class NativeFarm(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.multiple(crew, SAVE="farm", HOST="Host", SEATS=dict(p2="A", p3="B", p4="C")))
        self.enterContext(patch.object(farm_actions, "SEATS", ("p1", *crew.SEATS)))
        self.enterContext(patch.object(crew, "control_lock", return_value=nullcontext()))
        self.enterContext(patch.object(crew, "STOP")).exists.return_value = False
        self.enterContext(patch.object(trip, "POLL", .001))
        root = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.object(tempfile, "tempdir", root))
        self.slot = Path(root) / ("stardew-trio-"+("a"*32)+"-p4.action")
        self.enterContext(patch.object(farm_actions, "_host", side_effect=self.host))
        self.lock = Lock()
        self.stop, self.notes, self.jobs, self.actions = Event(), [], [], []
        self.route = dict(x=4, y=6, foods=[], space=12, freeToolbar=list(range(12)), ready=True, canEat=True,
                          fare=500, limit=500, gold=500, unlocked=True, driver=True, key=True, desert="DesertFestival",
                          hasPick=True, pick=False, sword=True, hp=80, maxHp=100, stamina=40)
        self.view = dict(name="C", map="Farm", route=self.route, focused=True, busy=False,
                         panels={}, activeRequest=None, buttons=[])
        self.views = dict(p1=dict(name="Host", focused=True), p4=self.view)
        self.night = dict(day=0, due=False, waiting=False, readyCheck=False, changingDay=False, blocked=False)
        self.bag = []
        self.row = dict(name="C", day=0, farmer="-9123456789012345678", screen=7, manual=0, map="Farm", tile=[4,6],
                        phase="ready", active=None, receipts=[], sleep="awake", sample=1, nextSeq=1,
                        world=dict(home="Cabin_4", entry=[3,11], bed=[8,6]), capacity=12, items=self.bag,
                        emptySlots=list(range(12)), space=12, chests=[])
        self.native = dict(v=1, seq=1, seats=dict(p4=self.row), night=self.night)
        self.frame = dict(save="farm", time=1000, paused=False,
                          control=dict(session="a"*32, day=0, players=self.views, native=self.native),
                          routine=dict(id="grant", manual=dict(p2=0, p4=0)))
        self.clock(1000)
        self.after = lambda job: None
        self.observe = lambda: None

    def clock(self, when, *, waiting=False):
        self.frame["time"] = when
        self.night.update(due=waiting or when >= 2200, waiting=waiting, readyCheck=waiting)
        self.views["p1"]["menu"] = "ReadyCheckDialog" if waiting else None
        ops = ["bedtime"] if self.night["due"] else ["travel", "walk", "depot_take", "depot_store"]
        self.row.update(capabilities=ops, grants={op: "b"*32 for op in ops})

    def pack(self):
        free = [s for s in range(self.row["capacity"]) if all(i["slot"] != s for i in self.bag)]
        self.row.update(space=len(free), emptySlots=free)
        self.route.update(space=len(free), freeToolbar=[s for s in free if s < 12],
                          foods=[stack(i) for i in self.bag if i["id"] in outfit.FOODS and i["slot"] < 12])

    def depot(self):
        self.chest = self.frame["depot"] = dict(map="Farm", x=5, y=6, stand=[4,6], stands=[[4,6]], stamp="box",
                                              locked=False, syncing=False, capacity=12)
        self.local = dict(map="Farm", x=5, y=6, stamp="local", locked=False, capacity=12,
                          items=[item(8, "(O)196", "Salad", 8, stamp="local-salad")])
        self.row.update(chests=[self.local])
        self.sync_box()
        return self.chest

    def sync_box(self):
        items = self.local["items"]
        free = [s for s in range(self.local["capacity"]) if all(i["slot"] != s for i in items)]
        self.local.update(emptySlots=free, space=len(free))
        self.chest.update(items=[dict(i, stamp="host-"+i["stamp"]) for i in items], space=len(free),
                          stock={i["id"]: self.count(items, i["id"]) for i in items})

    @staticmethod
    def count(items, ident):
        return sum(i["count"] for i in items if i["id"] == ident and i["quality"] == 0)

    def host(self):
        with self.lock:
            if self.slot.exists():
                job = json.loads(self.slot.read_text("utf8"))
                self.slot.unlink()
                self.jobs.append(job)
                if "kind" in job:
                    self.assertEqual((job["seat"], job["day"], job["farmer"]), ("p4", 0, self.row["farmer"]))
                self.receive(job)
                self.after(job)
            self.observe()
            self.row["updated"] = int(time.time()*1000)
            return deepcopy(self.frame)

    def publish(self, job, status="completed", **facts):
        self.native["seq"] += 1
        self.row["sample"] += 2
        self.row["nextSeq"] = job["seq"] + 1
        evidence = dict(map=job["args"]["map"], tile=job["args"]["tile"], beforeSample=self.row["sample"]-2,
                        afterSample=self.row["sample"], attempted=True, actorConfirmed=True, **facts)
        receipt = dict(job, status=status, reason=status, outcome="done", evidence=evidence,
                       done=[], skipped=[], remaining=[], unknown=[])
        self.row["receipts"].append(receipt)

    def receive(self, job):
        action, d = job["op"], job["args"]["data"]
        self.assertIn(action, ("depot_store", "depot_take"))
        self.assertEqual((job["args"]["tile"], d["quality"], d["depot"], d["chest"]), ([5,6], 0, "box", "local"))
        taking = action == "depot_take"
        ident, n = d["id"], d["quantity"]
        self.actions.append((action, ident, n))
        stored = self.local["items"]
        old, before = self.count(stored, ident), self.count(self.bag, ident)
        source, dest = (stored, self.bag) if taking else (self.bag, stored)
        orig = next(i for i in source if i["slot"] == d["slot"])
        target = next((i for i in dest if i["slot"] == d["destSlot"]), None)
        self.assertEqual((orig["id"], orig["stamp"], orig["count"]), (ident, d["stamp"], d["count"]))
        self.assertEqual(d["depotItem"], "host-"+orig["stamp"] if taking else "host-"+target["stamp"] if target else None)
        orig["count"] -= n
        if not target:
            target = dict(orig, slot=d["destSlot"], count=0, stamp="new" if orig["count"] else orig["stamp"])
            dest.append(target)
        target["count"] += n
        if not orig["count"]:
            source.remove(orig)
            orig = None
        self.pack()
        self.sync_box()
        self.publish(job, move=d, sourceAfter=stack(orig), destAfter=stack(target), bagBefore=before,
                     chestBefore=old, bagAfter=self.count(self.bag, ident), chestAfter=self.count(stored, ident))


class OutfitTest(NativeFarm):
    def setUp(self):
        super().setUp()
        self.bag.extend([item(0, "(O)390", "Stone", 11), item(2, "(O)382", "Coal", 3),
                         item(1, "(O)388", "Wood", 2, safe=False), item(5, "(O)378", "Copper Ore", 2, quality=1),
                         item(6, "(O)74", "Prismatic Shard", 1)])
        self.bag.extend(item(s, "(T)1", "Tool", 1, safe=False, plain=False) for s in (3,4,7,8,9,10,11))
        self.pack()
        self.depot()
        self.options = dict(seat="p4", fare=500, mode="delve", store=True, meal=True, stairs=False)

    def plan(self):
        return trip.preview(**self.options)

    def visit(self, grant, *, returning=False):
        controller = trip._Trip(grant, self.stop, self.notes.append)
        outfit.visit(controller, returning=returning)
        return controller

    def test_full_bag_before_and_after(self):
        grant = self.plan()
        self.assertEqual(grant["depot"], dict(map="Farm", x=5, y=6, stamp="box"))
        self.assertFalse(self.jobs)
        controller = self.visit(grant)
        self.assertEqual(self.actions, [("depot_store", "(O)390", 11), ("depot_store", "(O)382", 3),
                                        ("depot_take", "(O)196", 2)])
        self.assertEqual(controller.supplies["food"], dict(id="(O)196", slot=0, count=2, stamp="new", limit=2))
        self.bag.append(item(2, "(O)380", "Iron Ore", 6, stamp="iron"))
        self.pack()
        self.visit(grant, returning=True)
        self.assertEqual(self.actions[-1], ("depot_store", "(O)380", 6))
        self.assertEqual(len(self.jobs), 4)

    def test_chest_or_bag_replaced_after_confirmation(self):
        grant = self.plan()
        for change in (dict(stamp="replaced"), dict(map="Town"), dict(x=9), dict(locked=True), dict(syncing=True)):
            with patch.dict(self.chest, change), self.assertRaises(RuntimeError):
                self.visit(grant)
        self.bag[0]["stamp"] = "new-stone"
        with self.assertRaises(RuntimeError):
            self.visit(grant)
        self.assertFalse(self.jobs)

    def test_no_retry_on_ambiguous_receipt_or_missing_bag_change(self):
        def unknown(job):
            self.actions.append(job["op"])
            self.publish(job, move=job["args"]["data"])
        self.receive = unknown
        with self.assertRaisesRegex(RuntimeError, "未重试"):
            self.visit(self.plan())
        self.assertEqual(self.actions, ["depot_store"])
        self.assertEqual(len(self.jobs), 1)

    def test_same_label_different_ids_does_not_hide_the_approved_stack(self):
        self.options["meal"] = False
        self.bag[5] = item(3, "(O)999", "Stone", 1, safe=False)
        plan = self.plan()
        self.assertEqual([i["id"] for i in plan["supplies"]["deposit"]], ["(O)390", "(O)382"])
        self.visit(plan)
        self.assertEqual(self.actions, [("depot_store", "(O)390", 11), ("depot_store", "(O)382", 3)])
        self.assertTrue(any(i["id"] == "(O)999" for i in self.bag))

    def test_missing_permission_and_no_food_rule_block_supply(self):
        for can_eat in (None, False):
            self.route["canEat"] = can_eat
            with self.assertRaises(RuntimeError):
                self.plan()
        self.route["canEat"] = True
        self.row["grants"].pop("depot_store")
        with self.assertRaises(RuntimeError):
            self.visit(self.plan())
        self.assertFalse(self.jobs)

    def test_existing_salad_tops_up_only_the_selected_stack(self):
        self.bag[:] = [item(3, "(O)196", "Salad", 1, stamp="local")]
        self.pack()
        grant = self.plan()
        self.assertEqual(grant["supplies"]["pickup"]["quantity"], 1)
        self.assertEqual(grant["supplies"]["food"]["slot"], 3)
        with patch.dict(self.route["foods"][0], stamp="replacement"), self.assertRaises(RuntimeError):
            self.visit(grant)
        with patch.dict(self.bag[0], stamp="replacement"), self.assertRaises(RuntimeError):
            self.visit(grant)
        with patch.dict(self.chest["items"][0], stamp="replacement"), self.assertRaises(RuntimeError):
            self.visit(grant)
        self.assertFalse(self.jobs)
        controller = self.visit(grant)
        self.assertEqual(self.actions, [("depot_take", "(O)196", 1)])
        self.assertEqual(controller.supplies["food"], dict(slot=3, id="(O)196", count=2, stamp="local", limit=2))

    def test_waits_for_split_screen_toolbar_after_the_last_deposit(self):
        held = 0
        def lag():
            nonlocal held
            if len(self.jobs) == 2:
                held += 1
                self.route.update(freeToolbar=[] if held < 5 else [0,2])
                self.chest["syncing"] = held < 4
        self.observe = lag
        self.visit(self.plan())
        self.assertGreaterEqual(held, 5)
        self.assertEqual(self.actions, [("depot_store", "(O)390", 11), ("depot_store", "(O)382", 3),
                                        ("depot_take", "(O)196", 2)])

    def test_post_transfer_inventory_mismatch_blocks_next_action(self):
        self.after = lambda job: self.bag[0].update(count=9)
        with self.assertRaises(RuntimeError):
            self.visit(self.plan())
        self.assertEqual(self.actions, [("depot_store", "(O)390", 11)])

    def test_replaced_depot_after_first_move_never_retries(self):
        self.after = lambda job: self.chest.update(stamp="new")
        with self.assertRaises(RuntimeError):
            self.visit(self.plan())
        self.assertEqual(self.actions, [("depot_store", "(O)390", 11)])

    def test_stop_unloading_if_it_turns_late_during_return(self):
        self.after = lambda job: self.clock(2200)
        controller = trip._Trip(self.plan(), self.stop, self.notes.append)
        self.clock(2150)
        outfit.visit(controller, returning=True)
        self.assertEqual(self.actions, [("depot_store", "(O)390", 11)])

    def test_only_depot_can_supply_and_only_into_toolbar(self):
        self.row["capacity"] = 24
        for row in self.bag:
            row["slot"] += 12
        self.bag.extend(item(s, "(T)1", "Tool", 1, safe=False, plain=False, stamp="t"+str(s)) for s in range(12))
        self.pack()
        with self.assertRaises(RuntimeError):
            self.plan()
        del self.bag[-2:]
        self.pack()
        self.options["store"] = False
        with self.assertRaises(RuntimeError):
            self.plan()
        self.options["store"] = True
        self.chest["items"][0]["safe"] = False
        with self.assertRaises(RuntimeError):
            self.plan()
        self.assertFalse(self.jobs)

    def test_deposit_splits_into_exact_merges_and_preserves_original_stamp(self):
        self.options["meal"] = False
        self.local["items"].append(item(7, "(O)390", "Stone", 996, stamp="near-full"))
        self.sync_box()
        self.visit(self.plan())
        self.assertEqual(self.actions[:2], [("depot_store", "(O)390", 3), ("depot_store", "(O)390", 8)])
        self.assertEqual([j["args"]["data"]["stamp"] for j in self.jobs[:2]], ["stack-0"]*2)
        self.assertEqual(self.chest["stock"]["(O)390"], 1007)

    def test_swapped_exact_stack_after_first_move_blocks_later_transfer(self):
        original = self.receive
        def replace(job):
            if self.jobs and len(self.jobs) == 1:
                original(job)
                self.chest["items"][0].update(stamp="replaced")
            else:
                original(job)
        self.receive = replace
        self.bag.pop(1)
        self.pack()
        with self.assertRaisesRegex(RuntimeError, "沙拉"):
            self.visit(self.plan())
        self.assertEqual(self.actions, [("depot_store", "(O)390", 11)])

    def test_after_receipt_allows_host_bedtime_but_never_new_order_or_rollover(self):
        self.after = lambda job: self.clock(1500, waiting=True)
        self.visit(self.plan(), returning=True)
        self.assertEqual(self.actions, [("depot_store", "(O)390", 11)])
        row = trip.Gateway().view("p4")
        with self.assertRaises(RuntimeError):
            outfit.tasks._ready(row)
        with self.assertRaises(RuntimeError):
            outfit.tasks._resume(trip.Gateway(), row)
        for field in ("day", "manual", "screen", "farmer"):
            with self.assertRaises(RuntimeError):
                outfit.tasks._after(trip.Gateway(), dict(row, sample=0, **{field: "different"}), {"afterSample": 1})
        self.night["changingDay"] = True
        with self.assertRaises(RuntimeError):
            outfit.tasks._after(trip.Gateway(), dict(row, sample=0), {"afterSample": 1})
