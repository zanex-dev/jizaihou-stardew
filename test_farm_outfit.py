"""出行授权和指定箱存取。只用内存中的背包、箱子与工具回执。"""
from copy import deepcopy
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import farm_outfit as outfit


def item(slot, ident, name, count, **attrs):
    return dict(dict(slot=slot, id=ident, name=name, displayName=name, count=count, quality=0,
                     stamp=f"stack-{slot}", safe=True), **attrs)


class OutfitTest(unittest.TestCase):
    def setUp(self):
        self.bag = [item(0, "(O)390", "Stone", 11), item(2, "(O)382", "Coal", 3),
                    item(1, "(O)388", "Wood", 2, safe=False), item(5, "(O)378", "Copper Ore", 2, quality=1),
                    item(6, "(O)74", "Prismatic Shard", 1)]
        self.chest = dict(map="Farm", x=5, y=6, stand=[4,6], stands=[[4,6]], stamp="box", locked=False,
                          space=4, items=[item(8, "(O)196", "Salad", 8)], stock={"(O)196":8})
        self.route = dict(x=4, y=6, foods=[], space=0, freeToolbar=[], ready=True, canEat=True)
        self.view = dict(name="Helper", map="Farm", route=self.route)
        self.frame = dict(time=1000, depot=self.chest, bags=[dict(name="Helper", items=self.bag)])
        self.options = dict(seat="p4", mode="delve", store=True, meal=True, stairs=False)
        self.moves = []
        self.enterContext(patch.object(outfit.crew, "call", side_effect=self.call))

    def plan(self):
        return outfit.plan(self.frame, self.view, self.options)

    def visit(self, grant, returning=False, refresh=None):
        def at(where, *, arrived=None, **kwargs):
            self.assertEqual(where, "Farm")
            if arrived and not arrived(self.view):
                if refresh:
                    refresh()
                if not refresh or not arrived(self.view):
                    raise RuntimeError("读数未核实")
            return deepcopy(self.frame), deepcopy(self.view)

        trip = SimpleNamespace(seat="p4", grant=grant, supplies=deepcopy(grant["supplies"]), at=at,
                               catalog={}, frame=lambda:(deepcopy(self.frame), deepcopy(self.view)), report=lambda s:None)
        outfit.visit(trip, returning=returning)
        return trip

    def call(self, seat, tool, **kwargs):
        self.assertEqual(seat, "p4")
        if tool == "think":
            return "ok", True
        if tool == "inventory":
            return "\n".join(f"  slot {i['slot']}: {i['displayName']} x{i['count']} [{['normal','silver'][i['quality']]}]"
                             for i in self.bag), True
        self.assertEqual(tool, "chest")
        self.assertEqual((kwargs["x"], kwargs["y"], kwargs["quality"]), (5, 6, "normal"))
        action, label, n = kwargs["action"], kwargs["item"], kwargs["quantity"]
        self.moves.append((action, label, n))
        if action == "store":
            i = next(r for r in self.bag if r["displayName"] == label)
            self.bag.remove(i)
            self.chest["items"].append(i)
            self.chest["stock"][i["id"]] = self.chest["stock"].get(i["id"],0)+n
            self.route["space"] += 1
            self.route["freeToolbar"].append(i["slot"])
            return f"Stored {n}x {label} (normal) in Chest at (5,6).", True
        self.assertEqual((action, label, n), ("take", "Salad", 2))
        i = item(0, "(O)196", "Salad", n, stamp="new")
        self.bag.append(i)
        self.route["foods"] = [dict(slot=0, id=i["id"], count=n, stamp="new")]
        self.route["space"] -= 1
        self.chest["items"][0]["count"] -= n
        self.chest["stock"][i["id"]] -= n
        return f"Took {n}x Salad (normal) from Chest at (5,6).", True

    def test_full_bag_before_and_after(self):
        grant = self.plan()
        self.assertEqual(grant["depot"], dict(map="Farm", x=5, y=6, stamp="box"))
        self.assertFalse(self.moves)
        trip = self.visit(grant)
        self.assertEqual(self.moves, [("store", "Stone", 11), ("store", "Coal", 3), ("take", "Salad", 2)])
        self.assertEqual(trip.supplies["food"], dict(id="(O)196", slot=0, count=2, stamp="new", limit=2))
        self.bag.append(item(3, "(O)380", "Iron Ore", 6))
        self.visit(grant, returning=True)
        self.assertEqual(self.moves[-1], ("store", "Iron Ore", 6))
        self.assertEqual(len(self.moves), 4)

    def test_chest_or_bag_replaced_after_confirmation(self):
        grant = self.plan()
        for change in (dict(stamp="replaced"), dict(map="Town"), dict(x=9), dict(locked=True)):
            with patch.dict(self.chest, change), self.assertRaises(RuntimeError):
                self.visit(grant)
        self.bag[0]["stamp"] = "new-stone"
        with self.assertRaises(RuntimeError):
            self.visit(grant)
        self.assertFalse(self.moves)

    def test_no_retry_on_ambiguous_receipt_or_missing_bag_change(self):
        def unknown(seat, tool, **kw):
            if tool == "chest":
                self.moves.append(kw["action"])
                return "Stored 11x Stone (normal) in Chest at (5,6).", True
            return self.call(seat, tool, **kw)

        outfit.crew.call.side_effect = unknown
        with self.assertRaises(RuntimeError):
            self.visit(self.plan())
        self.assertEqual(self.moves, ["store"])

    def test_skip_unverified_and_duplicate_names(self):
        self.options["meal"] = False
        self.bag.append(item(4, "(O)999", "Stone", 1, safe=False))
        self.visit(self.plan())
        self.assertEqual(self.moves, [("store", "Coal", 3)])

    def test_missing_permission_and_no_food_rule_block_supply(self):
        for can_eat in (None, False):
            self.route["canEat"] = can_eat
            with self.assertRaises(RuntimeError):
                self.plan()
        self.assertFalse(self.moves)

    def test_existing_salad_tops_up_only_the_selected_stack(self):
        self.bag[:] = [item(3, "(O)196", "Salad", 1, stamp="host")]
        self.route.update(space=1, foods=[dict(slot=3, id="(O)196", count=1, stamp="local")])
        grant = self.plan()
        self.assertEqual(grant["supplies"]["pickup"]["quantity"], 1)
        self.assertEqual(grant["supplies"]["food"]["slot"], 3)
        self.route["foods"][0]["stamp"] = "replacement"
        with self.assertRaises(RuntimeError):
            self.visit(grant)
        self.assertFalse(self.moves)

        def take_one(seat, tool, **kw):
            if tool != "chest":
                return self.call(seat, tool, **kw)
            self.assertEqual((kw["action"], kw["item"], kw["quantity"]), ("take", "Salad", 1))
            self.bag[0]["count"] = self.route["foods"][0]["count"] = 2
            self.chest["items"][0]["count"] -= 1
            return "Took 1x Salad (normal) from Chest at (5,6).", True

        self.route["foods"][0]["stamp"] = "local"
        outfit.crew.call.side_effect = take_one
        trip = self.visit(grant)
        self.assertEqual(trip.supplies["food"], dict(slot=3, id="(O)196", count=2, stamp="local", limit=2))

    def test_waits_for_split_screen_toolbar_after_the_last_deposit(self):
        # 四人实测中，房主的背包、箱子先更新，本席空位会晚到。
        def lag(seat, tool, **kw):
            result = self.call(seat, tool, **kw)
            if kw.get("action") == "store" and kw["item"] == "Coal":
                self.route["freeToolbar"] = []
            return result

        outfit.crew.call.side_effect = lag
        self.visit(self.plan(), refresh=lambda: self.route.update(freeToolbar=[0,2]))
        self.assertEqual(self.moves, [("store", "Stone", 11), ("store", "Coal", 3), ("take", "Salad", 2)])

    def test_post_transfer_inventory_mismatch_blocks_next_action(self):
        self.bag[:] = self.bag[:1]
        self.options["meal"] = False

        def mismatch(seat, tool, **kw):
            if tool == "inventory" and self.moves:
                return "  slot 9: Wood x2 [normal]", True
            return self.call(seat, tool, **kw)

        outfit.crew.call.side_effect = mismatch
        with self.assertRaises(RuntimeError):
            self.visit(self.plan())
        self.assertEqual(self.moves, [("store", "Stone", 11)])

    def test_replaced_depot_after_first_move_never_retries(self):
        def replace(*args, **kw):
            result = self.call(*args, **kw)
            if args[1] == "chest":
                self.chest["stamp"] = "new"
            return result

        outfit.crew.call.side_effect = replace
        with self.assertRaises(RuntimeError):
            self.visit(self.plan())
        self.assertEqual(self.moves, [("store", "Stone", 11)])

    def test_stop_unloading_if_it_turns_late_during_return(self):
        def late(*args, **kw):
            result = self.call(*args, **kw)
            if args[1] == "chest":
                self.frame["time"] = 2200
            return result

        self.frame["time"] = 2150
        outfit.crew.call.side_effect = late
        self.visit(self.plan(), returning=True)
        self.assertEqual(self.moves, [("store", "Stone", 11)])

    def test_only_depot_can_supply_and_only_into_toolbar(self):
        for row in self.bag:
            row["slot"] += 12
        with self.assertRaises(RuntimeError):
            self.plan()
        self.route["freeToolbar"] = [1]
        self.route["space"] = 2
        self.options["store"] = False
        with self.assertRaises(RuntimeError):
            self.plan()
        self.options["store"] = True
        self.chest["items"][0]["safe"] = False
        with self.assertRaises(RuntimeError):
            self.plan()
        self.assertFalse(self.moves)
