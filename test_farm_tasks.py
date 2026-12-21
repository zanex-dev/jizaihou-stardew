"""两席日常任务使用虚拟三席和独立临时锁。"""
from copy import deepcopy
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
from test_native_loop import NativeCase, SAMPLE


def item(slot=1, ident="(O)388", count=5, quality=0, stamp="wood", label="Wood"):
    return dict(slot=slot, id=ident, count=count, quality=quality, stamp=stamp, safe=quality == 0, plain=True,
                name=label, displayName=label, objectItem=True, maxStack=999)


class ItemsTest(unittest.TestCase):
    """用真实 Gateway 与原子动作槽，在内存里模拟本地分屏发布的状态和回执。"""

    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(tempfile, "tempdir", str(self.root)))
        self.enterContext(patch.multiple(crew, ROOT=self.root, STOP=self.root/"stop", SAVE="trial", HOST="host"))
        self.enterContext(patch("http.client.HTTPConnection.request", side_effect=AssertionError("旧服务已停用")))
        self.enterContext(patch.object(tasks.time, "sleep", side_effect=self.advance))
        self.enterContext(patch.object(tasks.time, "time", side_effect=lambda: 1000 + self.elapsed))
        self.enterContext(patch.object(tasks.time, "monotonic", side_effect=lambda: self.elapsed))
        self.elapsed = 0
        self.session = "b"*32
        self.seat = "p2"
        self.wood = item()
        self.chest = dict(map="Farm", x=5, y=8, capacity=36, stamp="box", items=[], locked=False)
        self.recipe = dict(recipe="Wood Fence", label="木栅栏", output="(O)322", perCraft=1, available=2,
                           key="recipe-v1", ingredients=[dict(id="(O)388", quality=0, count=2, stock=5)])
        ops = ("store", "take", "depot_store", "depot_take", "craft", "pet", "feed", "collect")
        self.row = dict(name=crew.SEATS[self.seat], farmer="-9000000000000001", screen=5, manual=0, day=3,
                        map="Farm", tile=[5, 7], phase="ready", sample=10, menu=None, dialogue=False,
                        sleep="awake", energy=50, capacity=12, items=[self.wood], chests=[self.chest],
                        options=dict(animals=[], recipes=[self.recipe]), nextSeq=1, active=None, receipts=[],
                        grants={op: "d"*32 for op in ops}, capabilities=list(ops))
        self.panel = dict(name=crew.SEATS[self.seat], map="Farm", focused=True, busy=False, buttons=[],
                          panels=dict(ship=dict(adjacent=True, lots=[])), receipt=None, shipping=False)
        night = dict(day=3, due=False, waiting=False, changingDay=False, readyCheck=False, blocked=False)
        native = dict(v=1, seq=10, seats={self.seat: self.row}, night=night)
        self.frame = dict(save="trial", paused=False, time=910, routine=dict(id="round", manual={}),
                          control=dict(session=self.session, day=3, players=dict(p1=dict(name="host"), p2=self.panel),
                                       native=native))
        self.sent = []
        self.receive = self.transfer
        self.damage = None
        self.path = self.root/f"stardew-trio-{self.session}-{self.seat}.action"
        self.enterContext(patch("farm_actions._host", side_effect=self.read))

    def advance(self, seconds):
        self.elapsed += seconds

    def read(self):
        if self.path.exists():
            job = json.loads(self.path.read_text("utf8"))
            self.path.unlink()
            self.sent.append(job)
            self.row["sample"] += 1
            if "kind" in job:
                self.assertEqual(job["kind"], "job")
                self.assertEqual((job["seat"], job["farmer"]), (self.seat, self.row["farmer"]))
                self.row["nextSeq"] += 1
                result = {k: job[k] for k in ("session", "save", "routine", "day", "seq", "manual", "seat",
                                              "farmer", "op", "request")}
                facts = dict(map=job["args"]["map"], tile=job["args"]["tile"], attempted=True,
                             beforeSample=self.row["sample"]-1, afterSample=self.row["sample"], actorConfirmed=True)
                result.update(status="completed", reason="任意本地化显示", outcome="done", evidence=facts,
                              done=[], skipped=[], remaining=[], unknown=[])
                self.receive(job, result, facts)
                if self.damage:
                    self.damage(result)
                self.row["receipts"].append(result)
            else:
                self.button(job)
        self.row["updated"] = int((1000+self.elapsed)*1000)
        for container in (self.row, self.chest):
            occupied = {i["slot"] for i in container["items"]}
            container["space"] = container["capacity"] - len(occupied)
            empty = sorted(set(range(container["capacity"])) - occupied)
            container["emptySlots"] = empty[:1] if container is self.chest else empty
        return deepcopy(self.frame)

    def transfer(self, job, result, facts):
        data = job["args"]["data"]
        taking = job["op"] in ("take", "depot_take")
        n = data["quantity"]
        self.assertEqual(job["args"]["tile"], [5, 8])
        self.assertEqual(data["chest"], self.chest["stamp"])
        bag, box = self.row["items"], self.chest["items"]
        def total(rows):
            return sum(i["count"] for i in rows if (i["id"], i["quality"]) == (data["id"], data["quality"]))
        def proof(stack):
            return {k: stack[k] for k in ("id", "slot", "count", "stamp")} if stack else None
        src, dest = (box, bag) if taking else (bag, box)
        stack = next(i for i in src if i["slot"] == data["slot"])
        self.assertEqual(proof(stack), proof(data))
        self.assertEqual(stack["quality"], data["quality"])
        facts.update(move=data, bagBefore=total(bag), chestBefore=total(box))
        target = next((i for i in dest if i["slot"] == data["destSlot"]), None)
        if target:
            self.assertEqual(target["stamp"], data["destStamp"])
            self.assertEqual(target["count"], data["destCount"])
            target["count"] += n
        else:
            target = dict(stack, slot=data["destSlot"], count=n, stamp=stack["stamp"] if n == stack["count"] else "split")
            dest.append(target)
        stack["count"] -= n
        if not stack["count"]:
            src.remove(stack)
            stack = None
        facts.update(bagAfter=total(bag), chestAfter=total(box), sourceAfter=proof(stack), destAfter=proof(target))

    def test_one_local_bag_and_strict_stock_identity(self):
        self.wood.update(displayName="木材")
        self.frame["bags"] = [dict(name=crew.SEATS[self.seat], items=[dict(self.wood, count=9)])]
        self.assertEqual(tasks.stock(self.seat)["items"], [self.wood])
        for bad in (dict(stamp=""), dict(count=True), dict(quality=False), dict(slot=-1)):
            with patch.dict(self.wood, bad), self.assertRaises(RuntimeError):
                tasks.stock(self.seat)
        self.row["items"].append(dict(self.wood, slot=3))
        with self.assertRaises(RuntimeError):
            tasks.stock(self.seat)
        self.assertFalse(self.sent)

    def test_stock_and_store_only_named_quality_and_merge_selected_stack(self):
        gold = item(2, "(O)24", 3, 2, "gold", "Parsnip")
        self.row["items"] += [gold, dict(gold, slot=3, quality=0, count=8, stamp="normal")]
        self.chest["items"] = [dict(gold, slot=4, count=8, stamp="old")]
        with self.assertRaisesRegex(ValueError, "保留"):
            tasks.store(self.seat, "(O)24", "gold", 2, "Farm", [5, 8], 2)
        result = tasks.store(self.seat, "(O)24", "gold", 1, "Farm", [5, 8], 2)
        self.assertEqual((result["status"], result["remaining"]), ("done", 2))
        self.assertEqual([j["op"] for j in self.sent], ["store"])
        move = self.sent[0]["args"]["data"]
        self.assertEqual((move["id"], move["quality"], move["destStamp"]), ("(O)24", 2, "old"))
        self.assertIsNone(move.get("depot"))
        self.assertEqual(self.chest["items"][0]["count"], 9)

    def test_store_rejects_wrong_tile_locked_box_protected_item_or_bad_reservation(self):
        for place, tile in (("Town", [5, 8]), ("Farm", [3, 4]), ("Farm", [5, 7])):
            with self.assertRaises(ValueError):
                tasks.store(self.seat, "(O)388", "normal", 1, place, tile)
        for bad in (dict(plain=False), dict(safe=False)):
            with patch.dict(self.wood, bad), self.assertRaises(ValueError):
                tasks.store(self.seat, "(O)388", "normal", 1, "Farm", [5, 8])
        with patch.dict(self.chest, locked=True), self.assertRaises(RuntimeError):
            tasks.store(self.seat, "(O)388", "normal", 1, "Farm", [5, 8])
        self.assertFalse(self.sent)

    def test_only_one_transfer_even_when_bag_evidence_is_missing_or_menu_appears(self):
        def damage(result):
            self.row["menu"] = "ItemGrabMenu"
            result["evidence"].pop("chestAfter")
        self.damage = damage
        result = tasks.store(self.seat, "(O)388", "normal", 1, "Farm", [5, 8])
        self.assertEqual(result["status"], "unknown")
        self.assertEqual(result["request"], self.sent[0]["request"])
        self.assertEqual(len(self.sent), 1)
        self.assertEqual(self.panel["buttons"], [])

    def test_preexisting_menu_night_or_manual_conflict_blocks_all_consuming_actions(self):
        calls = [lambda:tasks.store("p2", "(O)388", "normal", 1, "Farm", [5, 8]),
                 lambda:tasks.take("p2", "Wood", "normal", 1, "Farm", [5, 8]),
                 lambda:tasks.ship("p2", "(O)388", "normal", 1, keep=0, confirm=True),
                 lambda:tasks.craft("p2", "Wood Fence"), lambda:tasks.animals("p2", "feed")]
        for bad in (dict(menu="ItemGrabMenu"), dict(dialogue=True), dict(manual=1), dict(sleep="in_bed")):
            for call in calls:
                with patch.dict(self.row, bad), self.assertRaises(RuntimeError):
                    call()
        with patch.dict(self.frame, time=2200), self.assertRaises(RuntimeError):
            tasks.store("p2", "(O)388", "normal", 1, "Farm", [5, 8])
        self.assertFalse(self.sent)

    def test_take_by_exact_name_quality_and_count_opens_chest_only_once(self):
        gold = item(2, "(O)24", 6, 2, "gold", "Parsnip")
        self.chest["items"] = [gold, dict(gold, slot=3, quality=0, count=8, stamp="plain")]
        with redirect_stdout(StringIO()) as output:
            self.assertEqual(tasks.main(["take", "p2", "Parsnip", "gold", "2", "Farm", "5,8"]), 0)
        result = json.loads(output.getvalue())
        self.assertEqual((result["status"], result["id"], result["remaining"]), ("done", "(O)24", 2))
        self.assertEqual([(j["op"], j["args"]["data"]["stamp"]) for j in self.sent], [("take", "gold")])

    def test_take_rejects_bad_tile_bulk_full_bag_or_nonexact_contents(self):
        for label, quality, n, place, tile in (("all", "gold", 1, "Farm", [5, 8]), (" everything ", "gold", 1, "Farm", [5, 8]),
                ("Wood", "normal", 0, "Farm", [5, 8]), ("Wood", "all", 1, "Farm", [5, 8]), ("Wood", "normal", 1, "Town", [5, 8]),
                ("Wood", "normal", 1, "Farm", [5, 9])):
            with self.assertRaises(ValueError):
                tasks.take(self.seat, label, quality, n, place, tile)
        for items in ([], [item(count=1)], [item(label="Hardwood")], [item(quality=1)],
                      [item(), item(2, "(O)999", stamp="duplicate")]):
            self.chest["items"] = items
            with self.assertRaises(ValueError):
                tasks.take(self.seat, "Wood", "normal", 2, "Farm", [5, 8])
        with patch.dict(self.row, chests=[]), self.assertRaises(ValueError):
            tasks.take(self.seat, "Wood", "normal", 1, "Farm", [5, 8])
        self.chest["items"] = [item(stamp="stored")]
        self.row["items"] = [item(i, stamp=str(i)) for i in range(12)]
        with self.assertRaisesRegex(ValueError, "背包"):
            tasks.take(self.seat, "Wood", "normal", 1, "Farm", [5, 8])
        self.assertFalse(self.sent)

    def test_take_wrong_quality_in_bag_cannot_confirm_or_retry(self):
        self.chest["items"] = [item(2, "(O)24", 6, 2, "gold", "Parsnip")]
        self.damage = lambda result: self.row["items"][-1].update(quality=0)
        result = tasks.take(self.seat, "Parsnip", "gold", 1, "Farm", [5, 8])
        self.assertEqual(result["status"], "unknown")
        self.assertEqual(len(self.sent), 1)

    def test_chest_swap_and_disagreeing_totals_are_not_accepted(self):
        self.chest["items"] = [item(stamp="stored")]
        self.damage = lambda result: self.chest.update(stamp="replaced")
        self.assertEqual(tasks.take(self.seat, "Wood", "normal", 1, "Farm", [5, 8])["status"], "unknown")
        self.damage = lambda result: result["evidence"].update(bagBefore=19, bagAfter=20)
        self.assertEqual(tasks.take(self.seat, "Wood", "normal", 1, "Farm", [5, 8])["status"], "unknown")
        self.assertEqual(len(self.sent), 2)

    def test_receipt_frame_can_be_temporarily_without_next_grant(self):
        self.damage = lambda result: self.row.update(phase="unavailable", grants={})
        result = tasks.store(self.seat, "(O)388", "normal", 1, "Farm", [5, 8])
        self.assertEqual((result["status"], len(self.sent)), ("done", 1))

    def test_depot_store_into_empty_slot_is_not_an_ordinary_store(self):
        self.frame["depot"] = dict(self.chest, stamp="grant", syncing=False)
        client = tasks.Gateway()
        result = tasks.move_locked(client, client.view("p2"), "depot_store", [5, 8], self.wood, 5)
        self.assertEqual((result["status"], result["remaining"]), ("done", 0))
        self.assertEqual([job["op"] for job in self.sent], ["depot_store"])
        self.assertEqual(self.sent[0]["args"]["data"]["depot"], "grant")
        self.assertIsNone(self.sent[0]["args"]["data"]["depotItem"])

    def test_depot_must_bind_both_chest_instances_and_selected_toolbar_slot(self):
        food = item(2, "(O)196", 6, stamp="local-salad", label="Salad")
        self.chest["items"] = [food]
        self.frame["depot"] = dict(self.chest, stamp="grant", syncing=False, items=[dict(food, stamp="host-salad")])
        client = tasks.Gateway()
        for bad in (dict(syncing=True), dict(locked=True), dict(x=6), dict(items=[dict(food, count=5)])):
            with patch.dict(self.frame["depot"], bad), self.assertRaises(RuntimeError):
                tasks.move_locked(client, client.view("p2"), "depot_take", [5, 8], food, 2, dest_slot=3)
        self.assertFalse(self.sent)
        result = tasks.move_locked(client, client.view("p2"), "depot_take", [5, 8], food, 2, dest_slot=3, team={"p2": 0})
        self.assertEqual(result["status"], "done")
        job = self.sent[0]
        data = job["args"]["data"]
        self.assertEqual((job["op"], job["team"], data["destSlot"]), ("depot_take", {"p2": 0}, 3))
        self.assertEqual((data["chest"], data["stamp"], data["depot"], data["depotItem"]),
                         ("box", "local-salad", "grant", "host-salad"))

    def craft(self, job, result, facts):
        self.assertEqual(job["args"]["data"], dict(recipe="Wood Fence", key="recipe-v1", quantity=1))
        self.wood["count"] -= 2
        self.row["items"].append(item(2, "(O)322", 1, stamp="fence", label="Fence"))
        facts.update(recipe="Wood Fence", output="(O)322", perCraft=1, quantity=1, completed=1, produced=1,
                     spent=[dict(id="(O)388", quality=0, count=2)], attemptedCount=1, menuClosed=True)

    def test_craft_exact_recipe_preview_reservations_and_real_yield(self):
        self.receive = self.craft
        self.assertEqual(tasks.craft("p2")["recipes"], [self.recipe])
        for recipe, n in (("Wood", 1), ("Chest", 1), ("Wood Fence", 2), ("Wood Fence", True)):
            with self.assertRaises(ValueError):
                tasks.craft("p2", recipe, n, [("(O)388", "normal", 3)])
        self.row["items"].append(item(3, quality=1, stamp="silver"))
        with self.assertRaises(ValueError):
            tasks.craft("p2", "Wood Fence", 1, [("(O)388", "silver", 5)])
        self.row["items"].pop()
        with redirect_stdout(StringIO()) as output:
            self.assertEqual(tasks.main(["craft", "p2", "Wood Fence", "--keep", "(O)388:normal:3"]), 0)
        self.assertEqual(json.loads(output.getvalue())["produced"], 1)
        self.assertEqual((self.wood["count"], len(self.sent)), (3, 1))

    def test_craft_no_inventory_change_or_wrong_output_is_unknown_not_retried(self):
        self.receive = self.craft
        self.damage = lambda result: self.row.update(items=[item()])
        self.assertEqual(tasks.craft("p2", "Wood Fence")["status"], "unknown")
        self.assertEqual(len(self.sent), 1)

    def test_partial_craft_preserves_verified_count_without_reissuing(self):
        def partial(job, result, facts):
            self.assertEqual(job["args"]["data"]["quantity"], 2)
            result.update(status="unknown", outcome="unknown")
            facts.update(quantity=2, recipe="Wood Fence", completed=1, produced=1, attemptedCount=2,
                         output="(O)322", perCraft=1, spent=[dict(id="(O)388", quality=0, count=2)], menuClosed=False)
        self.receive = partial
        result = tasks.craft("p2", "Wood Fence", 2)
        self.assertEqual((result["status"], result["produced"], result["completed"]), ("unknown", 1, 1))
        self.assertEqual(len(self.sent), 1)

    def animal(self, job, result, facts):
        target = job["args"]["data"]
        facts.update(target=target)
        op = job["op"]
        if op == "pet":
            facts.update(petBefore=False, petAfter=True)
        elif op == "feed":
            facts.update(filledBefore=False, filledAfter=True, hayBefore=2, hayAfter=1)
        elif op == "collect":
            facts.update(itemDelta=1, floorEmpty=True, qualityAfter=0)
            self.row["items"].append(item(3, "(O)176", 1, stamp="new", label="Egg"))
        self.row["options"]["animals"].pop(0)

    def offer(self, op, x, name=None):
        hay = op == "feed"
        target = dict(animalId=str(-x) if op == "pet" else None, ownerId=None if hay else "0", quality=0,
                      count=1, slot=-1, stamp="egg" if op == "collect" else None,
                      itemId={"pet": None, "feed": "(O)178", "collect": "(O)176"}[op])
        return dict(op=op, map=self.row["map"], x=x, y=8, name=name, target=target)

    def test_daily_pet_uses_frozen_team_and_stops_before_the_next_animal(self):
        self.receive = self.animal
        self.row["options"]["animals"] = [self.offer("pet", 5), self.offer("pet", 6)]
        team = {"p2": 0, "p3": 0}
        def stop():
            return bool(self.sent) and len(self.row["options"]["animals"]) == 1
        result = tasks.animals_locked("p2", "pet", team=team, stop=stop)
        self.assertEqual(len(self.sent), 1)
        self.assertEqual(self.sent[0]["team"], team)
        self.assertNotEqual(result["status"], "done")

    def test_animal_exact_name_no_duplicates_and_partial_pet(self):
        self.receive = self.animal
        rows = self.row["options"]["animals"]
        rows.extend([self.offer("pet", 5, "Moo"), self.offer("pet", 6, "Moo")])
        self.assertEqual(tasks.animals("p2")["animals"], rows)
        with self.assertRaises(ValueError):
            tasks.animals("p2", "pet", "Moo")
        with self.assertRaises(ValueError):
            tasks.animals("p2", "collect", "Moo")
        self.damage = lambda result: rows.clear()
        result = tasks.animals("p2", "pet")
        self.assertEqual((result["status"], result["done"]), ("partial", 1))
        self.assertEqual(len(self.sent), 1)
        self.assertEqual(self.sent[0]["args"]["data"]["animalId"], "-5")

    def test_collect_only_real_inventory_gain_and_no_second_attempt(self):
        self.receive = self.animal
        self.row["options"]["animals"] = [self.offer("collect", 5)]
        self.damage = lambda result: self.row["items"].pop()
        result = tasks.animals("p2", "collect")
        self.assertEqual(result["status"], "unknown")
        self.assertEqual(len(self.sent), 1)

    def test_feed_and_collect_and_empty_animal_list(self):
        self.receive = self.animal
        self.assertEqual(tasks.animals("p2", "feed")["status"], "blocked")
        self.row["options"]["animals"] = [self.offer("collect", 5)]
        with patch.dict(self.row, energy=2):
            self.assertEqual(tasks.animals("p2", "collect")["status"], "blocked")
        self.assertFalse(self.sent)
        self.assertEqual(tasks.animals("p2", "collect")["status"], "done")
        self.row["map"] = "Barn_a"
        self.row["options"]["animals"] = [self.offer("feed", 5)]
        self.assertEqual(tasks.animals("p2", "feed")["status"], "done")
        self.assertEqual([j["op"] for j in self.sent], ["collect", "feed"])

    def test_already_petted_does_not_count_as_another_pet(self):
        def skipped(job, result, facts):
            result.update(outcome="skipped")
            del facts["actorConfirmed"], facts["afterSample"]
            facts.update(attempted=False, target=job["args"]["data"], petBefore=True)
        self.receive = skipped
        self.row["options"]["animals"] = [self.offer("pet", 5, "Moo")]
        result = tasks.animals("p2", "pet", "Moo")
        self.assertEqual((result["done"], result["skipped"]), (0, 1))
        self.assertEqual(len(self.sent), 1)

    def test_pet_waits_for_fresh_grant_between_distinct_animals(self):
        self.receive = self.animal
        self.row["options"]["animals"] = [self.offer("pet", 5, "A"), self.offer("pet", 6, "B")]
        def hold(result):
            if len(self.sent) == 1:
                self.row.update(phase="unavailable")
        def refresh(seconds):
            self.advance(seconds)
            self.row.update(phase="ready", sample=self.row["sample"]+1)
        self.damage = hold
        with patch.object(tasks.time, "sleep", side_effect=refresh):
            result = tasks.animals("p2", "pet")
        self.assertEqual((result["status"], result["done"]), ("done", 2))
        self.assertEqual([j["args"]["data"]["animalId"] for j in self.sent], ["-5", "-6"])

    def test_partial_craft_never_counts_unconfirmed_last_click(self):
        self.receive = self.craft
        self.damage = lambda result: result["evidence"].update(menuClosed=False)
        result = tasks.craft("p2", "Wood Fence")
        self.assertEqual((result["status"], result["completed"], result["produced"]), ("unknown", 0, 0))
        self.assertEqual(len(self.sent), 1)

    def bin_offer(self, *, quality=0, ready=True, count=6):
        self.crop = item(3, "(O)24", count, quality, "fresh", "Parsnip")
        self.row["items"].append(self.crop)
        self.adjacent = ready
        self.walk = "arrived"
        self.ship_result = "completed"
        self.emit = None
        self.refresh_bin()

    def refresh_bin(self):
        buttons = []
        lots = []
        if self.crop in self.row["items"]:
            lot = {k: self.crop[k] for k in ("id", "slot", "count", "stamp", "quality")}
            lots.append(dict(lot, daily=self.crop["quality"] == 0))
            if self.adjacent:
                for n in {1, self.crop["count"]}:
                    buttons.append(dict(id=str(n), op="ship.send", confirm=True, shipment=dict(lot, quantity=n)))
            else:
                buttons.append(dict(id="walk", op="ship.walk", confirm=True, shipment=None))
        self.panel.update(buttons=buttons, panels=dict(ship=dict(adjacent=self.adjacent, lots=lots)))

    def button(self, job):
        token = job["id"]
        self.assertEqual(job["confirmed"], token != "stop")
        receipt = dict(request=job["request"], result="随意文案，不作核验依据", quantity=0)
        self.panel.update(receipt=receipt)
        if token == "walk":
            phase = {"arrived": "completed", "no_path": "blocked", "walking": "started"}[self.walk]
            receipt.update(op="ship.walk", phase=phase, reason=self.walk)
            if self.walk == "walking":
                self.panel.update(busy=True, shipping=True, activeRequest=job["request"],
                                  buttons=[dict(id="stop", op="play.stop", confirm=False, target=job["request"])])
                return
            self.adjacent = self.walk == "arrived"
        elif token == "stop":
            receipt.update(op="play.stop", phase="cancelled", reason="stopped", target=self.panel["activeRequest"])
            self.panel.update(busy=False, shipping=False, activeRequest=None)
        else:
            receipt.update(op="ship.send", phase=self.ship_result, reason="shipped", quantity=int(token))
            self.crop["count"] -= int(token)
            if not self.crop["count"]:
                self.row["items"].remove(self.crop)
        if self.emit:
            self.emit(receipt)
        self.refresh_bin()

    def daily(self, **kw):
        args = dict(keep=4, day=3, local_stamp="fresh", authorized=lambda:True)
        return tasks.ship_locked("p2", "(O)24", 2, **{**args, **kw})

    def test_ship_gold_requires_keep_and_confirmation_and_leaves_five(self):
        self.bin_offer(quality=2)
        command = ["ship", "p2", "(O)24", "gold", "1"]
        for flags in (["--keep", "5"], ["--confirm"], ["--keep", "5", "--con"]):
            with redirect_stderr(StringIO()), self.assertRaises(SystemExit):
                tasks.main(command+flags)
        with self.assertRaises(ValueError):
            tasks.ship("p2", "(O)24", "gold", 1, keep=5, confirm=False)
        self.assertFalse(self.sent)
        with redirect_stdout(StringIO()) as output:
            self.assertEqual(tasks.main(command+["--keep", "5", "--confirm"]), 0)
        result = json.loads(output.getvalue())
        self.assertEqual((result["status"], result["remaining"]), ("done", 5))
        with self.assertRaisesRegex(ValueError, "保留"):
            tasks.ship("p2", "(O)24", "gold", 1, keep=5, confirm=True)
        self.assertEqual([j["id"] for j in self.sent], ["1"])

    def test_ship_rejects_unverified_quality_ambiguous_stack_wrong_map_or_reserved_amount(self):
        self.bin_offer(quality=2)
        for extra in (dict(quality=0), dict(count=1)):
            self.row["items"].append(dict(self.crop, slot=4, stamp="other", **extra))
            with self.assertRaises(ValueError):
                tasks.ship("p2", "(O)24", "gold", 1, keep=5, confirm=True)
            self.row["items"].pop()
        with patch.dict(self.row, map="Town"), self.assertRaises(ValueError):
            tasks.ship("p2", "(O)24", "gold", 1, keep=5, confirm=True)
        with self.assertRaises(ValueError):
            tasks.ship("p2", "(O)24", "normal", 1, keep=0, confirm=True)
        self.assertFalse(self.sent)

    def test_ship_reconciles_interrupted_native_job_before_using_buttons(self):
        self.bin_offer()
        client = tasks.Gateway()
        job = client.submit("p2", "pet", [5, 8])
        self.receive = lambda job, result, facts: result.update(status="unknown", outcome="unknown")
        self.read()
        self.frame["routine"]["id"] = "after_f7"
        with self.assertRaises(RuntimeError):
            self.daily()
        self.assertEqual(client.pending("p2"), job)
        self.row["receipts"][0].update(status="cancelled", reason="f7")
        self.assertEqual(self.daily(), 2)
        self.assertIsNone(client.pending("p2"))
        self.assertEqual([j.get("id") for j in self.sent], [None, "1", "1"])

    def test_ship_locked_verifies_exact_single_harvest_and_delta(self):
        self.bin_offer(ready=False)
        checks = []
        def authorized():
            checks.append(self.crop["count"])
            return True
        with crew.control_lock():
            self.assertEqual(self.daily(authorized=authorized), 2)
        self.assertTrue({6, 5, 4}.issubset(checks))
        self.assertEqual([j["id"] for j in self.sent], ["walk", "1", "1"])

    def test_waits_for_new_button_after_receipt_with_previous_panel(self):
        self.bin_offer()
        refresh = self.refresh_bin
        def update():
            # Actions.Update 先生成面板，再执行按钮，结单帧暂时保留旧面板并清空按钮。
            if self.crop["count"] == 5:
                self.panel["buttons"] = []
            else:
                refresh()
        def publish(seconds):
            self.advance(seconds)
            if not self.panel["buttons"]:
                refresh()
        with patch.object(self, "refresh_bin", side_effect=update), patch.object(tasks.time, "sleep", side_effect=publish):
            self.assertEqual(self.daily(), 2)
        self.assertEqual([j["id"] for j in self.sent], ["1", "1"])
    def test_stop_after_walk_receipt_only_cancels_same_trip(self):
        for owner in ("ours", "later"):
            self.row["items"] = [self.wood]
            self.sent = []
            self.bin_offer(ready=False)
            self.walk = "walking"
            def authorized():
                if not self.sent:
                    return True
                if owner == "later":
                    self.panel["activeRequest"] = "later"
                return False
            with self.assertRaises(RuntimeError):
                self.daily(authorized=authorized)
            self.assertEqual([j["id"] for j in self.sent], ["walk", "stop"] if owner == "ours" else ["walk"])
            self.panel.update(busy=False, shipping=False, activeRequest=None)

    def test_whole_harvest_one_click(self):
        self.bin_offer(count=2)
        self.assertEqual(self.daily(keep=0), 2)
        self.assertEqual([j["id"] for j in self.sent], ["2"])
        self.assertNotIn(self.crop, self.row["items"])

    def test_missed_bin_has_zero_delta_only_with_identical_inventory(self):
        self.bin_offer(ready=False)
        self.walk = "no_path"
        self.assertEqual(self.daily(), 0)
        self.emit = lambda receipt: self.crop.update(stamp="swapped")
        with self.assertRaises(RuntimeError):
            self.daily()
        self.assertEqual([j["id"] for j in self.sent], ["walk", "walk"])
        self.assertEqual(self.crop["count"], 6)

    def test_ship_locked_never_sends_unapproved_or_ambiguous_stack(self):
        self.bin_offer()
        for changes in (dict(quality=1), dict(stamp="other"), dict(safe=False), dict(count=5), dict(count=7)):
            with patch.dict(self.crop, changes), self.assertRaises(RuntimeError):
                self.daily()
        for opts in (dict(authorized=lambda:False), dict(day=2), dict(local_stamp="other"), dict(local_stamp="")):
            with self.assertRaises(RuntimeError):
                self.daily(**opts)
        with patch.dict(self.panel["panels"]["ship"]["lots"][0], daily=False), self.assertRaises(RuntimeError):
            self.daily()
        self.row["items"].append(dict(self.crop, slot=5, stamp="new"))
        with self.assertRaises(RuntimeError):
            self.daily()
        self.assertFalse(self.sent)

    def test_ship_locked_unknown_delta_or_revocation_stops_without_retry(self):
        self.bin_offer()
        self.emit = lambda receipt: self.crop.update(count=6)
        with self.assertRaises(RuntimeError):
            self.daily()
        self.emit = None
        with self.assertRaises(RuntimeError):
            self.daily(authorized=lambda:self.crop["count"] == 6)
        self.assertEqual([j["id"] for j in self.sent], ["1", "1"])
        self.assertEqual(self.crop["count"], 5)

    def test_shipment_swapped_stack_and_unknown_receipt_stop_partial_sale(self):
        self.bin_offer()
        self.emit = lambda receipt: self.crop.update(stamp="other")
        with self.assertRaises(RuntimeError):
            self.daily()
        self.crop.update(count=6, stamp="fresh")
        self.refresh_bin()
        self.emit = None
        self.ship_result = "unknown"
        with self.assertRaises(RuntimeError):
            self.daily()
        self.assertEqual([j["id"] for j in self.sent], ["1", "1"])

    def test_wrong_quantity_and_unverified_receipt_stop_manual_sale(self):
        self.bin_offer()
        self.emit = lambda receipt: receipt.update(quantity=True)
        result = tasks.ship("p2", "(O)24", "normal", 2, keep=4, confirm=True)
        self.assertEqual(result["status"], "unknown")
        self.assertEqual(len(self.sent), 1)

    def test_button_quality_and_count_must_be_strict_integers(self):
        self.bin_offer()
        for bad in (dict(quantity=True), dict(quality=False), dict(quality=2)):
            one = next(b for b in self.panel["buttons"] if b["id"] == "1")
            with patch.dict(one["shipment"], bad):
                self.assertEqual(tasks.ship("p2", "(O)24", "normal", 1, keep=5, confirm=True)["status"], "unknown")
        self.assertFalse(self.sent)


class TeamTest(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(tempfile, "tempdir", str(self.root)))
        self.enterContext(patch.multiple(crew, ROOT=self.root, STOP=self.root/"crew.stop", SAVE="trial", HOST="host"))
        self.wait = self.enterContext(patch.object(tasks.time, "sleep"))
        self.actions = []
        self.enterContext(patch("http.client.HTTPConnection.request", side_effect=AssertionError("旧服务已停用")))

    def test_cross_directory_lock_and_save_binding(self):
        self.native(["p2", "p3"])
        other = self.root / "second"
        other.mkdir()
        with crew.control_lock(), patch.object(crew, "ROOT", other), self.assertRaises(RuntimeError):
            tasks.animals("p2")
        self.assertFalse(self.actions)
        with patch.dict(self.frame, save="elsewhere"), self.assertRaises(RuntimeError):
            tasks.follow("p2")
        with patch.dict(self.frame["control"]["players"]["p1"], name="wrong"), self.assertRaises(RuntimeError):
            tasks.follow("p2")
        self.assertEqual(tasks.Gateway().view("p2")["save"], "trial")
        with (self.root / "crew.lock").open("a+b") as old:
            old.seek(0)
            crew.msvcrt.locking(old.fileno(), crew.msvcrt.LK_NBLCK, 1)
            with self.assertRaises(RuntimeError):
                tasks.stock("p3")

    def test_both_farmhands_gather_using_separate_calls(self):
        with patch.dict(crew.SEATS, {s: crew.SEATS[s] for s in ("p2", "p3")}, clear=True):
            self._gather_concurrently(["p2", "p3"])

    def test_four_screen_gather_uses_three_independent_calls(self):
        name = crew.SEATS.get("p4", "P4")
        with patch.dict(crew.SEATS, {"p4": name}), patch.dict(crew.PLOTS, {"p4": (29, 11, 34, 15)}):
            self._gather_concurrently(["p2", "p3", "p4"])


    def native(self, seats):
        self.native_rows = {s: dict(name=crew.SEATS[s], farmer=str(-int(s[1:])), screen=int(s[1:]), day=3,
                             manual=0, updated=1000000, map="Farm", tile=[5, 7], phase="ready", sample=10, menu=None,
                             sleep="awake", dialogue=False, active=None, receipts=[], nextSeq=1,
                             energy=20, plot=list(crew.PLOTS[s]), grants=dict(walk="f"*32, travel="e"*32,
                             water="d"*32, harvest="c"*32), capabilities=["walk","travel","water","harvest"]) for s in seats}
        self.host = dict(map="Farm", x=10, y=7)
        night = dict(day=3, due=False, changingDay=False, waiting=False, readyCheck=False, blocked=False)
        native = dict(v=1, seq=10, seats=self.native_rows, night=night, host=dict(nearby=[]), farmUpdated=999900)
        self.native_frame = native
        self.frame = dict(save="trial", paused=False, time=910, host=self.host, routine=dict(id="round", manual={}),
                          control=dict(session="a"*32, day=3, players=dict(p1=dict(name="host", map="Farm")), native=native))
        self.enterContext(patch.object(tasks.time, "time", return_value=1000))
        self.enterContext(patch("farm_actions._host", side_effect=lambda:deepcopy(self.frame)))
        self.wait_for_all = Barrier(len(seats), timeout=3)
        self.change = None
        self.enterContext(patch.object(tasks.Gateway, "wait", side_effect=self.finish_walk))

    def finish_walk(self, job, *, stop, timeout):
        seat = job["seat"]
        slot = self.root/f"stardew-trio-{'a'*32}-{seat}.action"
        self.assertEqual(job, json.loads(slot.read_text("utf8")))
        self.actions.append(job)
        self.wait_for_all.wait()
        if self.change:
            self.change()
            self.assertTrue(stop())
            return dict(status="cancelled", reason="host_changed")
        self.assertFalse(stop())
        self.native_rows[seat].update(map=job["args"]["map"], tile=job["args"]["tile"], sample=12)
        return dict(status="completed", reason="任意文案")

    def _gather_concurrently(self, seats):
        self.native(seats)
        result = tasks.gather()
        self.assertCountEqual(result, seats)
        self.assertEqual([result[k]["status"] for k in seats], ["arrived"]*len(seats))
        self.assertCountEqual([j["seat"] for j in self.actions if j["op"] == "walk"], seats)
        targets = {tuple(j["args"]["tile"]) for j in self.actions}
        self.assertEqual(len(targets), len(seats))
        self.assertNotIn((10, 7), targets)

    def test_follow_stops_on_map_change_and_does_not_claim_success(self):
        self.native(["p3"])
        self.change = lambda: self.host.update(map="Beach")
        self.assertEqual(tasks.follow("p3", 4)["status"], "stopped")
        self.assertEqual([j["op"] for j in self.actions], ["walk"])

    def test_follow_cancel_checks_solo_takeover_while_moving(self):
        self.native(["p3"])
        def takeover():
            self.frame["routine"]["manual"]["p3"] = self.native_rows["p3"]["manual"] = 1
        self.change = takeover
        self.assertEqual(tasks.follow("p3", 4)["status"], "stopped")
        self.assertEqual([j["op"] for j in self.actions], ["walk"])

    def test_gather_from_other_map_travels_directly_to_adjacent_tile(self):
        self.native(["p2"])
        self.native_rows["p2"]["map"] = "Town"
        self.assertEqual(tasks.gather("p2")["p2"]["status"], "arrived")
        self.assertEqual([j["op"] for j in self.actions], ["travel"])
        self.assertEqual(self.actions[0]["args"]["map"], "Farm")

    def test_unavailable_movement_capability_does_not_write(self):
        self.native(["p2"])
        self.native_rows["p2"]["capabilities"] = []
        with self.assertRaises(RuntimeError):
            tasks.follow("p2", 1)
        self.assertFalse(self.actions)
        self.assertFalse(list(self.root.glob("*.action")))

    def test_relay_only_unfinished_tiles_in_original_plot(self):
        # 隔离调度器，模拟执行席只受理 p2 原单及 p3 的明确剩余项。
        # 无跨席许可时的真实文件投递次数另见 test_native_loop。
        self.native(["p2","p3"])
        self.native_rows["p3"]["manual"] = self.frame["routine"]["manual"]["p3"] = 8
        accepted = []

        def work(seat, action, tiles, *, day, handoff=None, team, expected):
            self.assertEqual((action, day), ("water", self.frame["control"]["day"]))
            self.assertEqual(team, {"p2":0, "p3":8})
            self.assertEqual(expected["farmer"], self.native_rows[seat]["farmer"])
            if handoff is not None:
                self.assertEqual((seat, handoff["seat"]), ("p3", "p2"))
                self.assertEqual((handoff["done"], handoff["unknown"]), ([[3,7]], [[4,7]]))
                self.assertEqual(tiles, handoff["remaining"])
                self.assertEqual(tiles, [[5,7]])
            else:
                self.assertEqual(seat, "p2")
            result = dict(seat=seat, action=action, done=[], skipped=[], remaining=tiles.copy(), unknown=[],
                          routine="round", session="a"*32, farmUpdated=expected["farmUpdated"])
            self.native_frame["farmUpdated"] += 1
            while result["remaining"]:
                tile = result["remaining"].pop(0)
                accepted.append((seat, [tile]))
                if tile == [4,7]:
                    result["unknown"].append(tile)
                    break
                result["done"].append(tile)
            return result

        with patch.object(crew, "work_tiles", side_effect=work):
            result = tasks.relay("p2", "water", [[3,7],[4,7],[5,7]])
        self.assertEqual(result["unknown"], [[4,7]])
        self.assertEqual(result["done"], [[3,7],[5,7]])
        self.assertEqual(accepted, [("p2",[[3,7]]), ("p2",[[4,7]]), ("p3",[[5,7]])])
        with self.assertRaises(ValueError):
            tasks.relay("p2", "water", [[3,43]])

    def test_relay_does_not_cross_to_next_day(self):
        self.native(["p2","p3"])
        accepted = []
        original = self.frame["control"]["day"]

        def work(seat, action, tiles, *, day, handoff=None, team, expected):
            self.assertEqual(day, original)
            result = dict(seat=seat, action=action, done=[], skipped=[], remaining=tiles.copy(), unknown=[],
                          routine="round", session="a"*32, farmUpdated=expected["farmUpdated"])
            if day == self.frame["control"]["day"]:
                tile = result["remaining"].pop(0)
                accepted.append((seat, tile))
                result["done"].append(tile)
                self.frame["control"]["day"] += 1
                self.native_frame["farmUpdated"] += 1
                for row in self.native_rows.values():
                    row["day"] += 1
            return result

        with patch.object(crew, "work_tiles", side_effect=work):
            result = tasks.relay("p2", "water", [[3,7],[4,7]])
        self.assertEqual(result["remaining"], [[4,7]])
        self.assertEqual(accepted, [("p2", [3,7])])

    def test_handoff_cannot_change_action_or_tiles(self):
        first = dict(action="water", seat="p2", remaining=[[3,7]], done=[[4,7]], unknown=[[5,7]], skipped=[[6,7]])
        for action, tile in [("harvest", [3,7]), ("water", [4,7]), ("water", [5,7]), ("water", [6,7])]:
            with self.assertRaises(ValueError):
                crew.work_tiles("p3", action, [tile], day=3, handoff=first)
        self.assertFalse(self.actions)

    def test_relay_no_current_field_or_grant_writes_nothing(self):
        self.native(["p2","p3"])
        for spec in (dict(grants={}), dict(capabilities=[]), dict(updated=996999), dict(map="Town"),
                     dict(active={"request":"other"}), dict(plot=[0,0,99,99]), dict(manual=1)):
            with patch.dict(self.native_rows["p2"], spec), self.assertRaises(RuntimeError):
                tasks.relay("p2", "water", [[3,7]])
        with patch.dict(self.native_frame, farmUpdated=996999), self.assertRaises(RuntimeError):
            tasks.relay("p2", "water", [[3,7]])
        self.assertFalse(list(self.root.glob("*.action")))

    def test_relay_waits_for_new_field_sample_not_new_publication(self):
        self.native(["p2","p3"])
        def work(seat, action, tiles, *, day, handoff=None, team, expected):
            if seat == "p3":
                self.fail("没有新田况仍派给下一席")
            self.native_frame["seq"] += 1
            return dict(seat=seat,action=action,done=[],unknown=[],remaining=tiles,skipped=[],
                        session=expected["session"],routine=expected["routine"],farmUpdated=expected["farmUpdated"])
        with patch.object(crew, "work_tiles", side_effect=work), patch.object(
                tasks.time, "monotonic", side_effect=[0,1,2,3,4,5]):
            result = tasks.relay("p2","water",[[3,7]])
        self.assertEqual(result["remaining"], [[3,7]])
        self.assertEqual(result["status"], "partial")
        self.assertTrue(self.wait.called)

    def test_relay_manual_or_session_and_round_change_stop_before_next_seat(self):
        self.native(["p2","p3"])
        for key in ("session","routine","manual"):
            with self.subTest(key=key):
                self.frame["control"]["session"] = "a"*32
                self.frame["routine"].update(id="round", manual={})
                self.native_rows["p3"]["manual"] = 0
                def work(seat, action, tiles, *, day, handoff=None, team, expected):
                    self.assertEqual(seat, "p2")
                    if key == "manual":
                        self.frame["routine"]["manual"]["p3"] = self.native_rows["p3"]["manual"] = 1
                    elif key == "session":
                        self.frame["control"]["session"] = "b"*32
                    else:
                        self.frame["routine"]["id"] = "new"
                    self.native_frame["farmUpdated"] += 1
                    return dict(seat=seat, action=action, done=[], skipped=[], remaining=tiles, unknown=[],
                                session=expected["session"], routine=expected["routine"], farmUpdated=expected["farmUpdated"])
                with patch.object(crew, "work_tiles", side_effect=work) as submit:
                    result = tasks.relay("p2", "water", [[3,7]])
                self.assertEqual(submit.call_count, 1)
                self.assertEqual(result["remaining"], [[3,7]])

    def test_relay_rejects_an_invented_remaining_tile_even_inside_original_plot(self):
        self.native(["p2","p3"])
        with patch.object(crew, "work_tiles", return_value=dict(seat="p2", action="water", done=[],
                skipped=[], unknown=[], remaining=[[8,7]], farmUpdated=999900, routine="round", session="a"*32)) as submit:
            with self.assertRaises(ValueError):
                tasks.relay("p2", "water", [[3,7]])
        self.assertEqual(submit.call_count, 1)


class RelayDeliveryTest(NativeCase):
    def test_third_seat_gets_latest_unstarted_request_with_original_owner(self):
        self.seats["p4"] = dict(deepcopy(self.seats["p3"]), name="C", farmer="-404", screen=3, manual=2)
        self.frame["routine"]["manual"]["p4"] = 2
        self.native["farmUpdated"] = self.now()-100
        self.replies = [deepcopy(SAMPLE["receipts"][3]) for _ in range(2)]
        done = deepcopy(SAMPLE["receipts"][0])
        done["done"] = [[6,7]]
        done["evidence"]["tile"] = [6,7]
        self.replies.append(done)
        with patch.dict(crew.SEATS, p4="C"), patch.dict(crew.PLOTS, p4=(39,7,49,18)):
            result = tasks.relay("p2", "water", [[6,7]])
        self.assertEqual(result["done"], [[6,7]])
        self.assertEqual([job["seat"] for job in self.actions], ["p2","p3","p4"])
        for i, job in enumerate(self.actions):
            self.assertEqual(job["team"], {"p2":0,"p3":0,"p4":2})
            self.assertEqual(job["args"]["owner"], "p2")
            if i:
                self.assertEqual(job["args"]["previous"], self.actions[i-1]["request"])

    def test_delayed_refresh_turns_candidate_into_skipped_without_another_submission(self):
        start = self.native["farmUpdated"]

        def unchanged(job):
            self.native["farmUpdated"] = start-1
            return SAMPLE["receipts"][3]

        def refresh(_):
            self.native["farmUpdated"] = start+1
            self.farm["crops"][-1]["water"] = False

        self.replies = [unchanged]
        with patch.object(tasks.time, "sleep", side_effect=refresh) as delay:
            result = tasks.relay("p2", "water", [[6,7]])
        delay.assert_called_once()
        self.assertEqual(result["status"], "skipped")
        self.assertEqual(result["skipped"], [[6,7]])
        self.assertFalse(result["done"] or result["remaining"])
        self.assertEqual([job["seat"] for job in self.actions], ["p2"])
