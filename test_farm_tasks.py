"""两席日常任务使用虚拟三席和独立临时锁。"""
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import json
from pathlib import Path
import tempfile
from threading import Barrier
import unittest
from unittest.mock import patch

import farm_crew as crew
import farm_tasks as tasks


class TeamTest(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(tempfile, "tempdir", str(self.root)))
        self.enterContext(patch.multiple(crew, ROOT=self.root, STOP=self.root/"crew.stop", SAVE="trial", HOST="host"))
        self.wait = self.enterContext(patch.object(tasks.time, "sleep"))
        self.players = {k: dict(name=n, energy=20, location="Farm", tile=[5, 7])
                        for k, n in {"p1": "host", **crew.SEATS}.items()}
        self.players["p1"]["tile"] = [10, 7]
        self.state = dict(ready=True, paused=False, frozen=False, day=3, time="09:10", saveFolder="trial",
                          players=[dict(id=k, active=True, state=v) for k, v in self.players.items()])
        self.bags = {seat: [dict(slot=1, id="(O)388", name="Wood", displayName="Wood", count=5, quality=0)]
                     for seat in crew.SEATS}
        self.host = dict(save="trial", bags=[dict(name=crew.SEATS[k], items=v) for k, v in self.bags.items()])
        self.enterContext(patch.object(tasks.Stardew, "host", return_value=self.host))
        self.actions = []
        self.replies = {}
        self.enterContext(patch.object(crew, "request", side_effect=self.game))
        fields = {"walk_to": "x y reason", "travel_to": "location reason",
                  "animals": "action name reason", "inventory": "", "craft": "recipe quantity reason",
                  "chest": "x y action item quality quantity reason", "use_tool": "tool tiles reason",
                  "ship": "item quantity reason", "look": ""}
        self.catalog = {k: dict(type="object", properties={s: dict(type="integer" if s in ("x","y","quantity")
                                                   else "string") for s in names.split()})
                        for k, names in fields.items()}
        self.catalog["use_tool"]["properties"]["tiles"] = dict(type="array", items=dict(type="array",
                                                                  items=dict(type="integer")))
        self.enterContext(patch.object(crew, "list_tools", return_value=self.catalog))

    def game(self, path, data=None, timeout=4):
        if path == "/api/state":
            return self.state
        seat = path.rsplit("/", 1)[1]
        tool, args = data["params"]["name"], data["params"]["arguments"]
        self.actions.append((seat, tool, args))
        if tool == "inventory":
            def slot(row):
                q = row["quality"]
                extra = "" if not q else ", " + {1: "silver", 2: "gold", 4: "iridium"}[q]
                return f"  slot {row['slot']}: {row['displayName']} x{row['count']} [Resource{extra}]"
            text = f"Money 100g · inventory ({len(self.bags[seat])}/12 slots used):\n"
            text += "\n".join(slot(row) for row in self.bags[seat])
        elif tool == "look":
            text = self.replies.get("look", "  O Chest (1 items — interact, then menu take/put) x1: (5,8)")
        elif tool == "craft" and not args.get("recipe"):
            text = "Craftable now:\n  Wood Fence: 2 Wood [you can craft 2]\nMissing ingredients:\n  Chest: 50 Wood"
        elif tool == "animals" and args["action"] == "list":
            text = self.replies.get("list", "Your farm animals: 1.\n1 not pet today: go to them.")
        else:
            text = self.replies[tool](seat, args)
        return {"result": {"content": [{"text": text}]}}

    def test_cross_directory_lock_and_save_binding(self):
        other = self.root / "second"
        other.mkdir()
        with crew.control_lock(), patch.object(crew, "ROOT", other), self.assertRaises(RuntimeError):
            tasks.animals("p2")
        self.assertFalse(self.actions)
        with patch.dict(self.state, saveFolder="elsewhere"), self.assertRaises(SystemExit):
            crew.check("p2", wait=False)
        self.assertEqual(crew.check("p2", wait=False)[1]["name"], "host")
        with (self.root / "crew.lock").open("a+b") as old:
            old.seek(0)
            crew.msvcrt.locking(old.fileno(), crew.msvcrt.LK_NBLCK, 1)
            with self.assertRaises(RuntimeError):
                tasks.stock("p3")

    def test_stock_and_store_only_named_quality(self):
        gold = dict(slot=2, id="(O)24", name="Parsnip", displayName="Parsnip", quality=2, count=3)
        self.bags["p3"].extend([gold, dict(gold, slot=3, quality=0, count=8)])

        def store(seat, args):
            self.assertEqual(seat, "p3")
            self.assertEqual((args["item"], args["quality"], args["quantity"]), ("Parsnip", "gold", 1))
            gold["count"] -= 1
            return "Stored 1x Parsnip (gold) in Chest at (5,8)."

        self.replies["chest"] = store
        with self.assertRaises(ValueError):
            tasks.store("p3", "(O)24", "gold", 2, "Farm", [5, 8], 2)
        result = tasks.store("p3", "(O)24", "gold", 1, "Farm", [5, 8], 2)
        self.assertEqual(result["status"], "done")
        self.assertEqual(gold["count"], 2)
        self.assertEqual(sum(tool == "chest" for _, tool, _ in self.actions), 1)

    def test_wrong_target_or_unverified_stack_never_stores(self):
        for location, tile in [("Town", [5,8]), ("Farm", [3,4])]:
            with self.assertRaises(ValueError):
                tasks.store("p2", "(O)388", "normal", 1, location, tile)
        self.host["bags"][0]["items"] = [dict(self.bags["p2"][0], count=9)]
        with self.assertRaises(RuntimeError):
            tasks.store("p2", "(O)388", "normal", 1, "Farm", [5,8])
        self.assertFalse(any(tool == "chest" for _, tool, _ in self.actions))

    def test_store_waits_for_native_menu_then_fresh_reads_without_second_write(self):
        p = self.players["p2"]
        p["tile"] = [70, 29]
        row = dict(slot=6, id="(O)24", name="Parsnip", displayName="Parsnip", quality=2, count=6)
        self.bags["p2"][:] = [row]
        self.host["bags"][0]["items"] = [dict(row)]
        reply = "Stored 1x Parsnip (gold) in Chest at (71,29). Chest now 1/36 slots used."

        def store(seat, args):
            p["menu"] = "ItemGrabMenu"
            return reply

        def refresh(_):
            p["menu"] = None
            if self.wait.call_count >= 2:
                row["count"] = 5
            if self.wait.call_count >= 3:
                self.host["bags"][0]["items"][0]["count"] = 5

        self.replies["chest"] = store
        self.wait.side_effect = refresh
        result = tasks.store("p2", "(O)24", "gold", 1, "Farm", [71,29], 5)
        self.assertEqual((result["status"], result["remaining"]), ("done", 5))
        self.assertEqual([t for _, t, _ in self.actions if t != "inventory"], ["chest"])

    def test_store_timeout_keeps_original_receipt_and_does_not_close_menu(self):
        reply = "Stored 1x Wood (normal) in Chest at (5,8)."
        def store(seat, args):
            self.players[seat]["menu"] = "ItemGrabMenu"
            return reply
        self.replies["chest"] = store
        result = tasks.store("p2", "(O)388", "normal", 1, "Farm", [5,8])
        self.assertEqual((result["status"], result["text"]), ("unknown", reply))
        self.assertEqual([t for _, t, _ in self.actions], ["inventory", "chest"])
        self.assertTrue(1 <= self.wait.call_count <= 10)

    def test_preexisting_menu_blocks_every_consuming_action(self):
        self.players["p2"]["menu"] = "ItemGrabMenu"
        with self.assertRaises(RuntimeError):
            tasks.store("p2", "(O)388", "normal", 1, "Farm", [5,8])
        with self.assertRaises(RuntimeError):
            tasks.take("p2", "Wood", "normal", 1, "Farm", [5,8])
        with self.assertRaises(RuntimeError):
            tasks.ship("p2", "(O)388", "normal", 1, keep=0, confirm=True)
        with self.assertRaises(RuntimeError):
            tasks.craft("p2", "Wood Fence")
        with self.assertRaises(RuntimeError):
            tasks.animals("p2", "feed")
        self.assertFalse(self.actions)

    def test_ship_gold_requires_keep_and_confirmation_and_leaves_five(self):
        gold = dict(slot=2, id="(O)24", name="Parsnip", displayName="Parsnip", quality=2, count=6)
        self.bags["p2"].append(gold)
        command = ["ship", "p2", "(O)24", "gold", "1"]
        for flags in (["--keep", "5"], ["--confirm"], ["--keep", "5", "--con"]):
            with redirect_stderr(StringIO()), self.assertRaises(SystemExit):
                tasks.main(command + flags)
        with self.assertRaises(ValueError):
            tasks.ship("p2", "(O)24", "gold", 1, keep=5, confirm=False)
        self.assertFalse(self.actions)

        def ship(seat, args):
            self.assertEqual((seat, args["item"], args["quantity"]), ("p2", "Parsnip", 1))
            self.assertNotIn("quality", args)
            self.wait.side_effect = lambda _: gold.update(count=5)
            return "Shipped 1x Parsnip (worth about 52g, paid overnight)."

        self.replies["ship"] = ship
        with redirect_stdout(StringIO()) as output:
            self.assertEqual(tasks.main(command + ["--keep", "5", "--confirm"]), 0)
        receipt = json.loads(output.getvalue())
        self.assertEqual((receipt["status"], receipt["remaining"]), ("done", 5))
        with self.assertRaisesRegex(ValueError, "保留"):
            tasks.ship("p2", "(O)24", "gold", 1, keep=5, confirm=True)
        self.assertEqual(sum(t == "ship" for _, t, _ in self.actions), 1)

    def test_ship_blocks_mixed_quality_short_first_stack_and_ambiguous_names(self):
        gold = dict(slot=2, id="(O)24", name="Parsnip", displayName="Parsnip", quality=2, count=8)
        for extra in (dict(quality=0), dict(count=1), dict(id="(O)other")):
            self.bags["p3"][:] = [gold, dict(gold, slot=0, **extra)]
            with self.assertRaises(ValueError):
                tasks.ship("p3", "(O)24", "gold", 2, keep=5, confirm=True)
        self.players["p3"]["location"] = "Town"
        self.bags["p3"][:] = [gold]
        with self.assertRaises(ValueError):
            tasks.ship("p3", "(O)24", "gold", 2, keep=5, confirm=True)
        self.assertFalse(any(t == "ship" for _, t, _ in self.actions))

    def test_ship_unverified_receipt_does_not_repeat(self):
        reply = "Shipped 1x Wood (worth about 2g, paid overnight)."
        self.replies["ship"] = lambda s, a: reply
        result = tasks.ship("p3", "(O)388", "normal", 1, keep=0, confirm=True)
        self.assertEqual((result["status"], result["text"]), ("unknown", reply))
        self.assertEqual(sum(t == "ship" for _, t, _ in self.actions), 1)

    def ship_harvest(self, **opts):
        args = dict(day=3, stamp="fresh", local_stamp="seat", keep=4, catalog=self.catalog, authorized=lambda: True)
        return tasks.ship_locked("p3", "(O)24", 2, **{**args, **opts})

    def bin_offer(self, ready=True):
        row = dict(slot=3, id="(O)24", name="Parsnip", displayName="Parsnip", quality=0, count=6,
                   stamp="fresh", safe=True)
        self.bags["p3"].append(row)
        self.stale_walk = 0
        self.pending_receipt = None
        self.delivery = []
        self.adjacent = ready
        self.ship_result = None
        self.emit = None
        self.last = None

        def view(seat):
            self.assertEqual(seat, "p3")
            buttons = []
            if self.stale_walk:
                self.stale_walk -= 1
            elif not self.adjacent:
                buttons.append(dict(id="walk", op="ship.walk", confirm=True))
            else:
                for n in {1, row["count"]}:
                    shipment = dict(id=row["id"], slot=row["slot"], stamp="seat", count=row["count"])
                    buttons.append(dict(id=str(n), op="ship.send", confirm=True, shipment=dict(shipment, quantity=n)))
            return dict(session="day3", map="Farm", buttons=buttons, busy=False, focused=True, stopped=self.last, receipt=self.pending_receipt,
                        panels={"ship":dict(adjacent=self.adjacent, busy=False)})

        def submit(seat, token, confirmed, **kwargs):
            self.assertEqual(seat, "p3")
            self.assertTrue(confirmed)
            self.delivery.append(token)
            if token == "walk":
                if self.ship_result is None:
                    self.adjacent = True
                    self.last = "已到出货箱旁"
                self.pending_receipt = dict(request="r",result=self.ship_result or "已开始走向出货箱")
                return self.pending_receipt
            if self.emit:
                self.emit()
            else:
                row["count"] -= int(token)
                if not row["count"]:
                    self.bags["p3"].remove(row)
            self.stale_walk = 2
            self.pending_receipt = dict(request="sale"+str(row["count"]),result=self.ship_result or "已核实出货 ×" + token)
            return self.pending_receipt

        self.enterContext(patch("farm_actions.list_actions", side_effect=view))
        self.enterContext(patch("farm_actions.submit", side_effect=submit))
        return row

    def test_ship_locked_verifies_exact_single_harvest_and_delta(self):
        row = self.bin_offer(False)
        self.stale_walk = 2
        checks = []

        def authorized():
            checks.append(row["count"])
            return True

        with crew.control_lock():
            self.assertEqual(self.ship_harvest(authorized=authorized), 2)
        self.assertEqual(row["count"], 4)
        self.assertTrue({6,5,4}.issubset(checks))
        self.assertEqual(self.delivery, ["walk", "1", "1"])
        self.assertEqual([t for _, t, _ in self.actions if t != "inventory"], [])

    def test_stop_after_walk_receipt_only_cancels_same_trip(self):
        self.bin_offer(False)
        for owner in ("ours","later"):
            calls = []
            def live(s):
                if not calls:
                    return dict(session="day3", map="Farm", buttons=[dict(id="start",op="ship.walk",confirm=True)],
                                busy=False, focused=True, panels={"ship":dict(adjacent=False)})
                opts = [dict(id="stop",op="play.stop")] if live.ready else []
                live.ready = True
                return dict(session="day3", shipping=True, buttons=opts, receipt=dict(request=owner))
            live.ready = False
            def press(s, token, confirmed=False):
                calls.append(token)
                if token == "start":
                    self.assertTrue(confirmed)
                return dict(request="ours", result="已开始走向出货箱")
            with patch("farm_actions.list_actions",side_effect=live), patch("farm_actions.submit",side_effect=press):
                with self.assertRaises(RuntimeError):
                    self.ship_harvest(authorized=lambda: not calls)
            self.assertEqual(calls, ["start","stop"] if owner=="ours" else ["start"])

    def test_whole_harvest_one_click(self):
        row = self.bin_offer()
        row["count"] = 2
        self.assertEqual(self.ship_harvest(keep=0), 2)
        self.assertEqual(self.delivery, ["2"])
        self.assertNotIn(row, self.bags["p3"])

    def test_missed_bin_has_zero_delta_only_with_identical_inventory(self):
        row = self.bin_offer(False)
        self.ship_result = "无路到出货箱"
        self.assertEqual(self.ship_harvest(), 0)
        self.assertEqual(self.delivery, ["walk"])
        self.assertEqual(row["count"], 6)
        self.assertFalse(any(t == "ship" for _, t, _ in self.actions))

    def test_ship_locked_never_sends_unapproved_or_ambiguous_stack(self):
        row = self.bin_offer()
        for changes in (dict(quality=1), dict(stamp="other"), dict(safe=False), dict(count=5),dict(count=7)):
            with patch.dict(row, changes), self.assertRaises(RuntimeError):
                self.ship_harvest()
        for opts in (dict(authorized=lambda:False), dict(day=2), dict(stamp=""), dict(local_stamp="other")):
            with self.assertRaises(RuntimeError):
                self.ship_harvest(**opts)
        self.bags["p3"].append(dict(row, slot=5))
        with self.assertRaises(RuntimeError):
            self.ship_harvest()
        self.assertFalse(any(t == "ship" for _, t, _ in self.actions))
        self.assertFalse(self.delivery)

    def test_ship_locked_unknown_delta_or_revocation_stops_without_retry(self):
        row = self.bin_offer()
        self.emit = lambda: None
        with self.assertRaises(RuntimeError):
            self.ship_harvest()
        self.emit = None
        with self.assertRaises(RuntimeError):
            self.ship_harvest(authorized=lambda: row["count"] == 6)
        self.assertEqual(self.delivery, ["1", "1"])
        self.assertEqual(row["count"], 5)
        self.assertFalse(any(t == "ship" for _, t, _ in self.actions))

    def test_shipment_swapped_stack_and_unknown_receipt_stop_partial_sale(self):
        row = self.bin_offer()
        self.emit = lambda: row.update(count=5, stamp="other")
        with self.assertRaises(RuntimeError):
            self.ship_harvest()
        self.assertEqual(self.delivery, ["1"])
        row.update(count=6, stamp="fresh")
        self.emit = None
        self.ship_result = "未能核实"
        with self.assertRaises(RuntimeError):
            self.ship_harvest()
        self.assertEqual(self.delivery, ["1", "1"])

    def test_take_by_exact_name_quality_and_count_opens_chest_only_once(self):
        def chest(seat, args):
            if args["action"] == "all":
                self.assertNotIn("x", args)
                return ("Chests on the farm:\n- chest at Farm (5,7): 2 Parsnip (gold)\n"
                        "- chest (yours) at Farm (5,8): 8 Parsnip, 6 Parsnip (gold)")
            self.assertEqual((seat, args["x"], args["y"]), ("p3", 5, 8))
            self.assertEqual((args["item"], args["quality"]), ("Parsnip", "gold"))
            self.assertFalse(self.players[seat].get("menu"))
            self.players[seat]["menu"] = "ItemGrabMenu"
            self.assertEqual((args["action"], args["quantity"]), ("take", 2))
            self.bags[seat].append(dict(slot=2, id="(O)24", name="Parsnip", displayName="Parsnip", quality=2, count=2))
            return "Took 2x Parsnip (gold) from Chest at (5,8). Chest now 2/36 slots used."

        self.replies["chest"] = chest
        self.wait.side_effect = lambda _: self.players["p3"].update(menu=None)
        with redirect_stdout(StringIO()) as output:
            self.assertEqual(tasks.main(["take", "p3", "Parsnip", "gold", "2", "Farm", "5,8"]), 0)
        result = json.loads(output.getvalue())
        self.assertEqual((result["status"], result["id"], result["remaining"]), ("done", "(O)24", 2))
        self.assertEqual([a["action"] for _, t, a in self.actions if t == "chest"], ["all", "take"])
        self.assertGreaterEqual(self.wait.call_count, 1)

    def test_take_rejects_bad_tile_bulk_or_full_bag_before_opening_chest(self):
        for item, quality, n, place, tile in (("all", "gold", 1, "Farm", [5,8]),
                                             (" everything ", "gold", 1, "Farm", [5,8]),
                                             ("Parsnip", "gold", 0, "Farm", [5,8]),
                                             ("Parsnip", "all", 1, "Farm", [5,8]),
                                             ("Wood", "normal", 1, "Town", [5,8]),
                                             ("Wood", "normal", 1, "Farm", [5,9])):
            with self.assertRaises(ValueError):
                tasks.take("p2", item, quality, n, place, tile)
        self.replies["look"] = "  O Chest (1 items — interact, then menu take/put) x1: (15,8)"
        with self.assertRaises(ValueError):
            tasks.take("p2", "Wood", "normal", 1, "Farm", [5,8])
        self.replies.clear()
        self.bags["p2"][:] = [dict(self.bags["p2"][0], slot=i) for i in range(12)]
        with self.assertRaisesRegex(ValueError, "背包"):
            tasks.take("p2", "Wood", "normal", 1, "Farm", [5,8])
        self.assertFalse(any(t == "chest" for _, t, _ in self.actions))

    def test_take_rejects_fridge_or_nonexact_chest_contents(self):
        for label, contents in (("fridge", "2 Wood"), ("chest", "2 Hardwood"), ("chest", "1 Wood"),
                                ("chest", "2 Wood (silver)"), ("chest", "empty")):
            self.replies["chest"] = lambda s, a: (f"Chests on the farm:\n- {label} at Farm (5,8): {contents}\n"
                                                   "- chest at Town (5,8): 22 Wood\nRecent chest changes:\n"
                                                   "- day 5 06:00: Codex put 5 Wood into their own chest at Farm (5,8)")
            with self.assertRaises(ValueError):
                tasks.take("p2", "Wood", "normal", 2, "Farm", [5,8])
        self.assertEqual([a["action"] for _, t, a in self.actions if t == "chest"], ["all"] * 5)

    def test_take_never_retries_on_unverified_bag(self):
        reply = "Took 1x Wood (normal) from Chest at (5,8)."
        self.replies["chest"] = lambda s, a: ("Chests on the farm:\n- chest at Farm (5,8): 1 Wood"
                                               if a["action"] == "all" else reply)
        result = tasks.take("p2", "Wood", "normal", 1, "Farm", [5,8])
        self.assertEqual((result["status"], result["text"]), ("unknown", reply))
        self.assertEqual([a["action"] for _, t, a in self.actions if t == "chest"], ["all", "take"])

    def test_take_wrong_quality_in_bag_cannot_confirm_receipt(self):
        def take(seat, args):
            if args["action"] == "all":
                return "Chests on the farm:\n- chest at Farm (5,8): 1 Wood (gold)"
            self.bags[seat][0]["count"] += 1
            return "Took 1x Wood (gold) from Chest at (5,8)."

        self.replies["chest"] = take
        result = tasks.take("p2", "Wood", "gold", 1, "Farm", [5,8])
        self.assertEqual(result["status"], "unknown")
        self.assertEqual([a["action"] for _, t, a in self.actions if t == "chest"], ["all", "take"])

    def test_craft_exact_recipe_and_check_ingredients_and_output(self):
        def craft(seat, args):
            self.bags[seat][0]["count"] -= 2
            self.bags[seat].append(dict(slot=2, id="(O)322", name="Wood Fence", displayName="Wood Fence",
                                         quality=0, count=1))
            return "Crafted 1x Wood Fence."

        self.replies["craft"] = craft
        for recipe, n in (("Wood", 1), ("Chest", 1), ("Wood Fence", 2)):
            with self.assertRaises(ValueError):
                tasks.craft("p2", recipe, n, [("(O)388", "normal", 3)])
        with redirect_stdout(StringIO()) as output:
            self.assertEqual(tasks.main(["craft", "p2", "Wood Fence", "--keep", "(O)388:normal:3"]), 0)
        self.assertEqual(json.loads(output.getvalue())["status"], "done")
        self.assertEqual(self.bags["p2"][0]["count"], 3)

    def test_craft_receipt_without_inventory_change_is_unknown_not_retried(self):
        self.replies["craft"] = lambda s, a: "Crafted 1x Wood Fence."
        self.assertEqual(tasks.craft("p3", "Wood Fence")["status"], "unknown")
        self.assertEqual(sum(t == "craft" and bool(a.get("recipe")) for _, t, a in self.actions), 1)

    def test_localized_display_and_mixed_qualities(self):
        row = self.bags["p2"][0]
        self.host["bags"][0]["items"] = [dict(row, displayName="木材")]
        self.assertEqual(tasks.stock("p2")["items"][0]["id"], "(O)388")
        self.bags["p2"].append(dict(row, quality=1, slot=2))
        self.host["bags"][0]["items"] = self.bags["p2"]
        with self.assertRaises(ValueError):
            tasks.craft("p2", "Wood Fence", 1, [("(O)388", "silver", 5)])
        self.assertFalse(any(t == "craft" and a.get("recipe") for _, t, a in self.actions))

    def test_both_farmhands_gather_using_separate_calls(self):
        with patch.dict(crew.SEATS, {s:crew.SEATS[s] for s in ("p2","p3")}, clear=True):
            self._gather_concurrently(["p2","p3"])

    def test_four_screen_gather_uses_three_independent_calls(self):
        name = crew.SEATS.get("p4", "P4")
        if "p4" not in self.players:
            self.players["p4"] = dict(name=name, energy=20, location="Farm", tile=[5,7])
            self.state["players"].append(dict(id="p4", active=True, state=self.players["p4"]))
        with patch.dict(crew.SEATS, {"p4":name}), patch.dict(crew.PLOTS, {"p4":(29,11,34,15)}):
            self._gather_concurrently(["p2","p3","p4"])

    def _gather_concurrently(self, seats):
        together = Barrier(len(seats), timeout=2)

        def walk(seat, args):
            together.wait()
            self.players[seat]["tile"] = [9, 7]
            return "walked"

        self.replies["walk_to"] = walk
        result = tasks.gather()
        self.assertCountEqual(result, seats)
        self.assertEqual([result[k]["status"] for k in seats], ["arrived"]*len(seats))
        self.assertCountEqual([seat for seat, t, _ in self.actions if t == "walk_to"], seats)

    def test_follow_stops_on_map_change_and_does_not_claim_success(self):
        def walk(seat, args):
            self.players["p1"]["location"] = "Beach"
            return "walked"
        self.replies["walk_to"] = walk
        self.assertEqual(tasks.follow("p3", 4)["status"], "stopped")
        self.assertEqual([t for _, t, _ in self.actions], ["walk_to"])

    def test_relay_only_unfinished_tiles_in_original_plot(self):
        def water(seat, args):
            x, y = args["tiles"][0]
            return "Interrupted: unknown" if x == 4 else f"({x},{y}) watered"
        self.replies["use_tool"] = water
        result = tasks.relay("p2", "water", [[3,7],[4,7],[5,7]])
        self.assertEqual(result["unknown"], [[4,7]])
        self.assertEqual(result["done"], [[3,7],[5,7]])
        self.assertEqual([(s,a["tiles"]) for s,t,a in self.actions],
                         [("p2",[[3,7]]), ("p2",[[4,7]]), ("p3",[[5,7]])])
        with self.assertRaises(ValueError):
            tasks.relay("p2", "water", [[3,43]])

    def test_relay_does_not_cross_to_next_day(self):
        def water(seat, args):
            self.state["day"] += 1
            return "(3,7) watered"
        self.replies["use_tool"] = water
        result = tasks.relay("p2", "water", [[3,7],[4,7]])
        self.assertEqual(result["remaining"], [[4,7]])
        self.assertEqual(len(self.actions), 1)

    def test_handoff_cannot_change_action_or_tiles(self):
        first = dict(action="water", seat="p2", remaining=[[3,7]], done=[[4,7]], unknown=[[5,7]])
        for action, tile in [("harvest", [3,7]), ("water", [4,7]), ("water", [5,7])]:
            with self.assertRaises(ValueError):
                crew.work_tiles("p3", action, [tile], day=3, handoff=first)
        self.assertFalse(self.actions)

    def test_animals_check_native_list_after_pet(self):
        def pet(seat, args):
            self.replies["list"] = "Your farm animals: 1.\nHay in the silo: 2."
            return "Pet 1 of 1 animal(s) in Farm."
        self.replies["animals"] = pet
        self.assertEqual(tasks.animals("p2", "pet")["status"], "done")
        self.assertEqual([a["action"] for _, _, a in self.actions], ["list", "pet", "list"])

    def test_animals_collect_only_confirmed_gain_and_report_partial_pet(self):
        def collect(seat, args):
            self.bags[seat].append(dict(slot=2, id="(O)176", name="Egg", displayName="Egg", quality=0, count=1))
            return "Picked up from the floor: 1 of 1 spot(s)."

        self.replies["animals"] = collect
        self.assertEqual(tasks.animals("p3", "collect")["status"], "done")
        def pet(seat, args):
            self.replies["list"] = "Your farm animals: 2.\n1 not pet today: go to them."
            return "Pet 1 of 2 animal(s) in Farm."

        self.replies["animals"] = pet
        self.assertEqual(tasks.animals("p2", "pet")["status"], "partial")

    def test_no_animals_and_unavailable_tool_do_not_write(self):
        self.replies["list"] = "No farm animals yet."
        self.assertEqual(tasks.animals("p3", "feed")["status"], "blocked")
        self.catalog["walk_to"]["required"] = ["new_field"]
        with self.assertRaises(ValueError):
            tasks.follow("p2", 1)
        self.assertEqual(len(self.actions), 1)
