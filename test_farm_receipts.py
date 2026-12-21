"""重放合成请求和离线执行器实际发出的证据，不连游戏或使用玩家日志。"""
from copy import deepcopy
from itertools import permutations
import json
from pathlib import Path
import unittest

from farm_receipts import classify, summarize


FIXTURE = json.loads(Path(__file__).with_name("tests").joinpath("native", "receipts.json").read_text("utf8"))
JOBS, RECEIPTS = FIXTURE["jobs"], FIXTURE["receipts"]
GROUPS = ("done", "skipped", "remaining", "unknown")


def example(name):
    # 独立反例沿用首单身份，回执仅带 CONTRACT 例子中的必要身份字段。
    case = FIXTURE["cases"][name]
    job = dict(JOBS[0], op=case["op"], args=case["args"])
    identity = {k: job[k] for k in ("request", "session", "seat", "farmer", "day", "seq", "op")}
    return job, {**identity, **case["receipt"]}


class ReceiptTest(unittest.TestCase):
    def test_directed_emote_needs_the_actual_recipient_and_a_direction(self):
        job, receipt = example("travel_interrupted")
        job.update(op="emote",args=dict(owner=job["seat"],map="Farm",tile=[4,1],data=dict(text="happy",face="p1")))
        facts = dict(map="Farm",tile=[4,1],actorConfirmed=True,attempted=True,beforeSample=10,afterSample=12,
                     emote="happy",facing=3,faced="p1")
        receipt.update(op="emote",status="completed",outcome="done",done=[],skipped=[],remaining=[],unknown=[],evidence=facts)
        self.assertEqual(classify(job,receipt)["status"],"completed")
        for changed in (dict(faced=None),dict(faced="p3"),dict(facing=True),dict(facing=4),dict(facing=-1)):
            self.assertEqual(classify(job,dict(receipt,evidence=dict(facts,**changed)))["status"],"unknown")
        job["args"]["data"].pop("face")
        facts.pop("faced")
        facts.pop("facing")
        self.assertEqual(classify(job,receipt)["status"],"completed")

    def test_public_entry_cannot_be_mistaken_for_exact_travel_or_lack_a_landing(self):
        job, receipt = example("travel_interrupted")
        origin = [4,1]
        job["args"] = dict(map="BusStop", tile=origin, data=dict(enterOnly=True))
        facts = dict(map="BusStop", tile=origin, actualTile=[2,1], enterOnly=True, actorConfirmed=True,
                     beforeSample=10, afterSample=12, ready=True)
        receipt.update(status="completed", outcome="done", done=[], skipped=[], remaining=[], unknown=[], evidence=facts)
        self.assertEqual(classify(job, receipt)["status"], "completed")
        for change in (dict(actualTile=None), dict(actualTile=[False,1]), dict(actualTile=[-1,2]),
                       dict(enterOnly=False), dict(tile=[2,1]), dict(map="Farm"), dict(ready=False)):
            with self.subTest(change=change):
                self.assertEqual(classify(job, dict(receipt, evidence=dict(facts, **change)))["status"], "unknown")
        for data in (dict(enterOnly=1), dict(enterOnly=True, extra=True), None):
            self.assertEqual(classify(dict(job,args=dict(job["args"], data=data)), receipt)["status"], "unknown")
        exact = dict(job, args=dict(map="BusStop", tile=origin))
        facts.pop("actualTile")
        facts.pop("enterOnly")
        self.assertEqual(classify(exact, receipt)["status"], "completed")
        self.assertEqual(classify(job, receipt)["status"], "unknown")

    def assertTile(self, result, target, outcome):
        for key in GROUPS:
            self.assertEqual(result[key], [target] if key == outcome else [])

    def test_relay_counterexamples(self):
        for case, group in (("watered", "done"), ("water_interrupted", "unknown"),
                            ("already_wet", "skipped"), ("nothing_to_harvest", "skipped")):
            with self.subTest(case=case):
                job, receipt = example(case)
                self.assertTile(classify(job, receipt), [3, 7], group)

    def test_only_the_untouched_dry_tile_can_be_considered_for_relay(self):
        self.assertEqual(FIXTURE["source"], "synthetic")
        self.assertEqual([job["day"] for job in JOBS], [0] * 4)
        result = summarize(JOBS, RECEIPTS)
        self.assertEqual(result, FIXTURE["expected"])
        self.assertEqual(result["done"], [[3, 7]])
        self.assertEqual(result["remaining"], [[6, 7]])
        self.assertCountEqual([tile for group in GROUPS for tile in result[group]],
                              [job["args"]["tile"] for job in JOBS])

    def test_reordered_and_repeated_reports_count_once(self):
        for order in permutations(RECEIPTS):
            self.assertEqual(summarize(JOBS, order * 2), FIXTURE["expected"])

    def test_words_and_success_flags_cannot_decide_the_result(self):
        for name in FIXTURE["cases"]:
            job, receipt = example(name)
            for text in ("  (3,7) Watered ", "没有收获", "-> now: empty", "  ARRIVED  ", ""):
                with self.subTest(name=name, text=text):
                    actual = classify(job, dict(receipt, text=text, ok=False))
                    self.assertEqual(actual, classify(job, receipt))
        job, receipt = example("nothing_to_harvest")
        for reply in ({"text": "没有收获", "ok": True}, dict(receipt, evidence={})):
            self.assertTile(classify(job, reply), [3, 7], "unknown")

    def test_pending_rejected_and_missing_do_not_report_success(self):
        job, receipt = JOBS[0], RECEIPTS[0]
        for status in ("accepted", "running", "rejected", "unknown"):
            with self.subTest(status=status):
                result = classify(job, dict(receipt, status=status))
                self.assertEqual(result["status"], status)
                self.assertTile(result, [3, 7], "unknown")
        for row in (None, {}, True, dict(receipt, status="ok"), dict(receipt, evidence=None)):
            self.assertTile(classify(job, row), [3, 7], "unknown")
        self.assertTile(summarize([job], []), [3, 7], "unknown")

    def test_late_effect_survives_stop_once_without_finishing_the_next_request(self):
        first, second = JOBS[:2]
        late = dict(RECEIPTS[0], status="cancelled")
        stopped = dict(late, done=[], unknown=[[3, 7]], evidence={})
        self.assertTile(classify(first, stopped), [3, 7], "unknown")
        self.assertEqual(classify(first, late)["status"], "cancelled")
        self.assertTile(classify(second, late), [4, 7], "unknown")
        rows = [stopped, late, late, dict(late, status="accepted"), dict(RECEIPTS[1], status="running")]
        for order in (rows, reversed(rows)):
            self.assertEqual(summarize([first, second], order),
                             dict(done=[[3, 7]], skipped=[], remaining=[], unknown=[[4, 7]]))
        partial = classify(first, dict(late, status="interrupted"))
        self.assertEqual(partial["status"], "interrupted")
        self.assertTile(partial, [3, 7], "done")

    def test_no_credit_for_wrong_request_or_wrong_source_of_observation(self):
        job = dict(JOBS[0], name="同名助手")
        receipt = dict(RECEIPTS[0], name=job["name"])
        for key, value in (("seat", "p3"), ("farmer", "303"), ("farmer", 202),
                           ("session", "another-session"), ("save", "another-save"),
                           ("routine", "another-round"), ("day", 1), ("day", False),
                           ("seq", 8), ("manual", 1), ("request", JOBS[1]["request"]), ("op", "harvest")):
            with self.subTest(key=key, value=value):
                for row in (dict(receipt, **{key: value}),
                            dict(receipt, evidence=dict(receipt["evidence"], name=job["name"], **{key: value}))):
                    self.assertTile(classify(job, row), [3, 7], "unknown")
                    self.assertTile(summarize([job], [row]), [3, 7], "unknown")
        negative = "-9100200300400500600"
        job = dict(job, farmer=negative)
        self.assertTile(classify(job, dict(receipt, farmer=negative)), [3, 7], "done")
        self.assertTile(classify(job, dict(receipt, farmer=str(int(negative) + 1))), [3, 7], "unknown")

    def test_fresh_publication_does_not_prove_fresh_sample_or_actor(self):
        for case in ("watered", "harvested"):
            job, receipt = example(case)
            facts = receipt["evidence"]
            for patch in ({"afterSample": facts["beforeSample"]}, {"afterSample": 1},
                          {"afterSample": None}, {"beforeSample": False}, {"actorConfirmed": False},
                          {"actorConfirmed": 1}, {"attempted": False}, {"map": "Town"}, {"tile": [4, 7]}):
                with self.subTest(case=case, patch=patch):
                    row = dict(receipt, evidence=dict(facts, publishedSeq=5000, **patch))
                    self.assertTile(classify(job, row), [3, 7], "unknown")
                    self.assertEqual(classify(job, row)["status"], "unknown")

    def test_harvest_requires_matching_positive_item_gain_and_crop_change(self):
        job, receipt = example("harvested")
        job = dict(job, args=dict(job["args"], itemId="(O)258"))
        self.assertTile(classify(job, receipt), [3, 7], "done")
        for patch in ({"itemDelta": 0}, {"itemDelta": True}, {"itemId": "(O)24"},
                      {"readyBefore": False}, {"readyAfter": True}, {"readyAfter": None}):
            with self.subTest(patch=patch):
                row = dict(receipt, evidence=dict(receipt["evidence"], **patch))
                self.assertTile(classify(job, row), [3, 7], "unknown")

    def test_no_credit_for_animation_or_tool_cost_alone(self):
        job, receipt = example("watered")
        facts = dict(receipt["evidence"], waterCost=0)
        self.assertTile(classify(job, dict(receipt, evidence=facts)), [3, 7], "done")
        for patch in ({"dryBefore": False}, {"wetAfter": False}, {"wetAfter": 1}):
            row = dict(receipt, evidence=dict(facts, waterCost=1, animation=True, **patch))
            self.assertTile(classify(job, row), [3, 7], "unknown")

    def test_incomplete_or_conflicting_partitions_never_grant_credit(self):
        for patch in ({"done": []}, {"skipped": [[3, 7]]}, {"unknown": None},
                      {"done": [[3, 7], [3, 7]]}, {"done": [[4, 7]]}, {"done": [[3.0, 7]]}):
            with self.subTest(patch=patch):
                self.assertTile(classify(JOBS[0], dict(RECEIPTS[0], **patch)), [3, 7], "unknown")
        for jobs in ([JOBS[0], JOBS[0]], [JOBS[0], dict(JOBS[1], args=JOBS[0]["args"])]):
            with self.assertRaises(ValueError):
                summarize(jobs, RECEIPTS)

    def test_candidate_needs_no_attempt_and_current_need(self):
        job, receipt = JOBS[-1], RECEIPTS[-1]
        for patch in ({"attempted": True}, {"attempted": None}, {"dryBefore": None},
                      {"beforeSample": None}, {"afterSample": 45, "wetAfter": False}):
            row = dict(receipt, evidence=dict(receipt["evidence"], **patch))
            self.assertTile(classify(job, row), [6, 7], "unknown")
        updated = dict(receipt, evidence=dict(receipt["evidence"], afterSample=46, wetAfter=True))
        self.assertTile(classify(job, updated), [6, 7], "skipped")
        for order in ([receipt, updated], [updated, receipt]):
            self.assertTile(summarize([job], order), [6, 7], "skipped")
        for status in ("cancelled", "rejected", "unknown", "completed"):
            self.assertTile(classify(job, dict(receipt, status=status)), [6, 7], "unknown")
        cancelled = dict(receipt, status="cancelled", remaining=[], unknown=[[6, 7]], evidence={})
        self.assertTile(summarize([job], [receipt, cancelled]), [6, 7], "unknown")
        self.assertTile(summarize([job], [dict(receipt, day=1)]), [6, 7], "unknown")

    def test_interruptions_and_arrival_require_direct_position_evidence(self):
        for name in ("harvest_interrupted", "walk_interrupted", "travel_interrupted"):
            job, receipt = example(name)
            with self.subTest(name=name):
                result = classify(job, receipt)
                self.assertEqual(result["status"], "interrupted")
                self.assertFalse(result["done"] or result["remaining"])
                self.assertEqual(classify(job, dict(receipt, status="completed"))["status"], "unknown")
                if job["op"] == "harvest":
                    self.assertTile(result, [3, 7], "unknown")
                    continue
                final = dict(receipt["evidence"], tile=job["args"]["tile"], ready=True)
                arrived = dict(receipt, evidence=final, status="completed")
                self.assertEqual(classify(job, arrived)["status"], "completed")
                for patch in ({"afterSample": final["beforeSample"]}, {"actorConfirmed": False},
                              {"map": "Beach"}, {"seat": "p3"}):
                    stale = dict(arrived, evidence=dict(final, **patch))
                    self.assertEqual(classify(job, stale)["status"], "unknown")


# 取自 test-growing、test-animal-work、test-inventory-work、test-seed-purchase、
# test-workshop、test-bedtime、test-visit 和 test-free-actions 的 C# 执行器序列化结果。
# 物品和菜单标记来自离线测试。
NATIVE = {
    "sow": {"map": "Farm", "tile": [3, 7], "slot": 1, "stamp": "0874deebeaa14443bfb0326cabec7704",
           "attempted": True, "beforeSample": 2, "seedId": "472", "itemId": "(O)472", "occupiedBefore": False,
           "cropBefore": None, "stackBefore": 4, "itemDelta": -1, "stackAfter": 3, "cropAfter": "472",
           "afterSample": 3, "actorConfirmed": True},
    "last_seed": {"map": "Farm", "tile": [3, 7], "slot": 1, "stamp": "81645885823b46668034517e55685955",
                 "attempted": True, "beforeSample": 2, "seedId": "472", "itemId": "(O)472", "occupiedBefore": False,
                 "cropBefore": None, "stackBefore": 1, "itemDelta": -1, "stackAfter": 0, "cropAfter": "472",
                 "afterSample": 3, "actorConfirmed": True},
    "occupied": {"map": "Farm", "tile": [3, 7], "slot": 1, "stamp": "9972b910cc794db885511e335fa99c95",
                "attempted": False, "beforeSample": 3, "seedId": "472", "itemId": "(O)472", "occupiedBefore": True,
                "cropBefore": None, "stackBefore": 4},
    "till": {"map": "Farm", "tile": [3, 7], "slot": 1, "stamp": "f13342a71e4041729fd404e0ec30b780",
            "attempted": True, "beforeSample": 2, "tilledBefore": False, "tilledAfter": True, "hoedDelta": 1,
            "afterSample": 3, "actorConfirmed": True},
    "tilled": {"map": "Farm", "tile": [3, 7], "slot": 1, "stamp": "72a9987de7354f6998d538cbd5a54572",
              "attempted": False, "beforeSample": 2, "tilledBefore": True},
    "refill": {"map": "Farm", "tile": [3, 7], "slot": 1, "stamp": "8df9e91d312c4898a9741929c23105df",
              "attempted": True, "beforeSample": 2, "bottomless": False, "waterBefore": 0, "capacity": 40,
              "waterAfter": 40, "afterSample": 3, "actorConfirmed": True},
    "full": {"map": "Farm", "tile": [3, 7], "slot": 1, "stamp": "be20e01422ab4acca3ce032e797b2b57",
            "attempted": False, "beforeSample": 2, "bottomless": True, "waterBefore": 0, "capacity": 40},
    "pet": {"map": "Farm", "tile": [3, 4], "beforeSample": 2, "target": {"animalId": "-91234567890123456",
           "ownerId": "-99", "itemId": None, "quality": 0, "count": 1, "slot": -1, "stamp": None},
           "attempted": True, "petBefore": False, "petAfter": True, "afterSample": 3, "actorConfirmed": True},
    "petted": {"map": "Farm", "tile": [3, 4], "beforeSample": 3, "target": {"animalId": "-91234567890123456",
              "ownerId": "-99", "itemId": None, "quality": 0, "count": 1, "slot": -1, "stamp": None},
              "attempted": False, "petBefore": True},
    "feed": {"map": "Barn_fa8", "tile": [3, 4], "beforeSample": 2, "target": {"animalId": None, "ownerId": None,
            "itemId": "(O)178", "quality": 0, "count": 1, "slot": -1, "stamp": None}, "attempted": True,
            "filledBefore": False, "hayBefore": 2, "filledAfter": True, "hayAfter": 1, "afterSample": 3,
            "actorConfirmed": True},
    "fed": {"map": "Barn_fa8", "tile": [3, 4], "beforeSample": 3, "target": {"animalId": None, "ownerId": None,
           "itemId": "(O)178", "quality": 0, "count": 1, "slot": -1, "stamp": None}, "attempted": False,
           "filledBefore": True},
    "egg": {"map": "Barn_fa8", "tile": [3, 4], "beforeSample": 2, "target": {"animalId": None, "ownerId": "0",
           "itemId": "(O)176", "quality": 2, "count": 1, "slot": -1,
           "stamp": "e079447359b14a5baae6f48626916832"}, "attempted": True, "floorEmpty": True,
           "qualityAfter": 2, "itemDelta": 1, "afterSample": 3, "actorConfirmed": True},
    "picked": {"map": "Barn_fa8", "tile": [3, 4], "beforeSample": 3, "target": {"animalId": None, "ownerId": "0",
              "itemId": "(O)176", "quality": 2, "count": 1, "slot": -1,
              "stamp": "88f5dfa936c5445ca6419098255d25b4"}, "attempted": False},
    "truffle": {"map": "Farm", "tile": [3, 4], "beforeSample": 2, "target": {"animalId": None, "ownerId": "0",
               "itemId": "(O)430", "quality": 0, "count": 1, "slot": -1,
               "stamp": "e937ae8b265c43089c4d9fe08581a377"}, "attempted": True, "floorEmpty": True,
               "qualityAfter": 4, "itemDelta": 2, "afterSample": 3, "actorConfirmed": True},
    "milk": {"map": "Farm", "tile": [3, 4], "beforeSample": 2, "target": {"animalId": "-91234567890123456",
            "ownerId": "-99", "itemId": "(O)184", "quality": 2, "count": 2, "slot": 1,
            "stamp": "b09fd61056014072949018f371364b6f"}, "attempted": True, "produceBefore": "(O)184",
            "produceAfter": None, "itemDelta": 2, "afterSample": 4, "actorConfirmed": True},
    "milked": {"map": "Farm", "tile": [3, 4], "beforeSample": 2, "target": {"animalId": "-91234567890123456",
              "ownerId": "-99", "itemId": "(O)184", "quality": 0, "count": 1, "slot": 1,
              "stamp": "ac2872f0aa9947efa8adc0b4d14fc8a6"}, "attempted": False},
    "take": {"map": "Farm", "tile": [7, 7], "move": {"chest": "b2550cb3eef44e50a1e4772797c4c517", "id": "(O)196",
            "quality": 0, "slot": 0, "stamp": "6f918d366cac45e1bb0f38c73439fb4b", "count": 5, "quantity": 2,
            "destSlot": 0, "destCount": 0, "destStamp": None, "depot": None, "depotItem": None},
            "beforeSample": 11, "attempted": True, "bagBefore": 0, "chestBefore": 5, "afterSample": 12,
            "bagAfter": 2, "chestAfter": 3, "sourceAfter": {"id": "(O)196", "slot": 0, "count": 3,
            "stamp": "6f918d366cac45e1bb0f38c73439fb4b"}, "destAfter": {"id": "(O)196", "slot": 0, "count": 2,
            "stamp": "2fad8051d2634cf1b6141fa114e86dd0"}, "actorConfirmed": True},
    "depot_take": {"map": "Farm", "tile": [7, 7], "move": {"chest": "b4b68cc6131e48bda3dde7955ed747d1",
                  "id": "(O)196", "quality": 0, "slot": 0, "stamp": "5dc876f4df4749aeaa7f7fc38686e6d8",
                  "count": 5, "quantity": 2, "destSlot": 0, "destCount": 8,
                  "destStamp": "c8c79ad6342847119cddac365f0fa8dc", "depot": "9d5b2fa5f31a422b9bd4c5a99e3a26fd",
                  "depotItem": "3163094ae0a3435fbfd090fd8aa7f9d9"}, "beforeSample": 11, "attempted": True,
                  "bagBefore": 8, "chestBefore": 5, "afterSample": 12, "bagAfter": 10, "chestAfter": 3,
                  "sourceAfter": {"id": "(O)196", "slot": 0, "count": 3,
                  "stamp": "5dc876f4df4749aeaa7f7fc38686e6d8"}, "destAfter": {"id": "(O)196", "slot": 0,
                  "count": 10, "stamp": "c8c79ad6342847119cddac365f0fa8dc"}, "actorConfirmed": True},
    "depot_store": {"map": "Farm", "tile": [7, 7], "move": {"chest": "3b287afc661c423a969200da77f5d795",
                   "id": "(O)390", "quality": 0, "slot": 0, "stamp": "b4a511d152e249999d872141309dd9d3",
                   "count": 5, "quantity": 5, "destSlot": 0, "destCount": 0, "destStamp": None,
                   "depot": "63e1797c332d4acaa76545ac276be338", "depotItem": None}, "beforeSample": 11,
                   "attempted": True, "bagBefore": 5, "chestBefore": 0, "afterSample": 12, "bagAfter": 0,
                   "chestAfter": 5, "sourceAfter": None, "destAfter": {"id": "(O)390", "slot": 0, "count": 5,
                   "stamp": "b4a511d152e249999d872141309dd9d3"}, "actorConfirmed": True},
    "merge": {"map": "Farm", "tile": [7, 7], "move": {"chest": "dca6bda30e79448cad6a5d577bfe20ff", "id": "(O)390",
             "quality": 0, "slot": 0, "stamp": "79be0ca53865407cafcfbbf7a5946379", "count": 5, "quantity": 2,
             "destSlot": 0, "destCount": 8, "destStamp": "df097afbff3b4d0d97d22266d0688ac7",
             "depot": "3d03cb7bef464ae78288b9c0005485b1", "depotItem": "b7ed475fce0845a6b6251bbf9572fdc9"},
             "beforeSample": 11, "attempted": True, "bagBefore": 5, "chestBefore": 8, "afterSample": 12,
             "bagAfter": 3, "chestAfter": 10, "sourceAfter": {"id": "(O)390", "slot": 0, "count": 3,
             "stamp": "79be0ca53865407cafcfbbf7a5946379"}, "destAfter": {"id": "(O)390", "slot": 0, "count": 10,
             "stamp": "df097afbff3b4d0d97d22266d0688ac7"}, "actorConfirmed": True},
    "seed_quote": {"map": "SeedShop", "tile": [2, 3], "beforeSample": 11, "attempted": True,
                  "offers": [{"id": "472", "price": 20, "stock": 6}], "money": 400, "separate": False,
                  "limit": 100, "afterSample": 12, "actorConfirmed": True, "menuClosed": True},
    "buy": {"map": "SeedShop", "tile": [2, 3], "beforeSample": 12, "attempted": True, "order": {"id": "472",
           "quantity": 2, "price": 20, "stock": 6, "money": 400, "remaining": 100, "separate": False},
           "moneyBefore": 400, "stockBefore": 6, "bagBefore": 0, "slot": 0, "afterSample": 13, "moneyAfter": 360,
           "stockAfter": 4, "bagAfter": 2, "stamp": "874e7c396599494bb711a1e5a09ffbb0", "menuClosed": True,
           "remaining": 60, "actorConfirmed": True},
    "unlimited": {"map": "SeedShop", "tile": [2, 3], "beforeSample": 12, "attempted": True, "order": {"id": "472",
                 "quantity": 2, "price": 20, "stock": 2147483647, "money": 400, "remaining": 100,
                 "separate": False}, "moneyBefore": 400, "stockBefore": 2147483647, "bagBefore": 0, "slot": 0,
                 "afterSample": 13, "moneyAfter": 360, "stockAfter": 2147483647, "bagAfter": 2,
                 "stamp": "ca0b5826ecde497fbad43137ccc6f315", "menuClosed": True, "remaining": 60,
                 "actorConfirmed": True},
    "craft": {"map": "Farm", "tile": [2, 5], "recipe": "Wood Fence", "output": "(O)322", "perCraft": 3,
             "quantity": 2, "beforeSample": 11, "attempted": True, "menuClosed": True, "completed": 2,
             "produced": 6, "spent": [{"id": "(O)388", "quality": 0, "count": 4},{"id": "(O)390", "quality": 0,
             "count": 2}], "attemptedCount": 2, "afterSample": 14, "actorConfirmed": True},
    "bedtime": {"map": "Cabin_a", "tile": [4, 1], "beforeSample": 1, "answerSample": 12, "afterSample": 13,
               "actorConfirmed": True, "inBed": True, "phase": "waiting"},
    "talk": {"target": {"name": "Leah", "gift": None}, "map": "Town", "tile": [3, 1], "stand": [2, 1],
            "beforeSample": 2, "givenBefore": 0, "weekBefore": 0, "bagBefore": None, "itemBefore": 0,
            "attempted": True, "accepted": True, "afterSample": 3, "givenAfter": 0, "weekAfter": 0,
            "itemAfter": 0, "bagAfter": 0, "talked": True, "otherSlotsUnchanged": True, "actorConfirmed": True},
    "visit": {"target": {"name": "Leah", "gift": {"id": "(O)24", "slot": 1, "quality": 0, "count": 2, "stamp": "a"}},
             "map": "Town", "tile": [3, 1], "stand": [2, 1], "beforeSample": 2, "givenBefore": 0,
             "weekBefore": 2, "bagBefore": 2, "itemBefore": 4, "attempted": True, "accepted": True,
             "afterSample": 3, "givenAfter": 1, "weekAfter": 3, "itemAfter": 5, "bagAfter": 1,
             "talked": False, "otherSlotsUnchanged": True, "actorConfirmed": True},
    "say": {"map": "Farm", "tile": [2, 4], "beforeSample": 1, "attempted": True,
           "actorConfirmed": True, "afterSample": 2},
    "emote": {"map": "Farm", "tile": [2, 4], "beforeSample": 1, "attempted": True, "emote": "hi",
             "actorConfirmed": True, "afterSample": 2},
    "close_menu": {"map": "Farm", "tile": [2, 4], "beforeSample": 1, "attempted": True,
                  "menu": "322ee3835d064ef8834b4efd11b41c4a", "actorConfirmed": True, "afterSample": 2},
    "clear_area": {"map": "Farm", "tile": [3, 4], "beforeSample": 1, "attempted": True,
                  "cleared": [[3, 4]], "tilled": [], "skipped": [], "actorConfirmed": True, "afterSample": 2},
    "till_area": {"map": "Farm", "tile": [3, 4], "beforeSample": 1, "attempted": True,
                 "cleared": [[3, 4]], "tilled": [[3, 4]], "skipped": [], "actorConfirmed": True, "afterSample": 3},
    "empty": {"map": "Farm", "tile": [3, 4], "beforeSample": 1, "attempted": False,
             "cleared": [], "tilled": [], "skipped": [[3, 4]]},
    "fish": {"map": "Farm", "tile": [2, 4], "beforeSample": 1, "attempted": True,
            "casts": 1, "itemId": "(O)128", "itemDelta": 1, "actorConfirmed": True, "afterSample": 8},
    "rest": {"map": "Cabin_P2", "tile": [3, 4], "beforeSample": 1, "attempted": True, "energyBefore": 30,
            "minutes": 30, "energyAfter": 39, "actorConfirmed": True, "afterSample": 6},
}


def native_pair(case):
    facts = deepcopy(NATIVE[case])
    op = {"occupied": "sow", "last_seed": "sow", "tilled": "till", "full": "refill",
          "petted": "pet", "fed": "feed", "merge": "depot_store",
          "unlimited": "buy", "milk": "collect", "milked": "collect", "egg": "collect",
          "picked": "collect", "truffle": "collect", "empty": "clear_area"}.get(case, case)
    tile = facts["tile"].copy()
    args = dict(owner="p2", map=facts["map"], tile=tile)
    field = op in ("till", "sow", "refill")
    if field:
        args["data"] = {key: facts[key] for key in ("slot", "stamp", "seedId") if key in facts}
    elif op == "craft":
        args["data"] = dict(recipe="Wood Fence", key="a"*32, quantity=2)
    elif op in ("clear_area", "till_area"):
        args["data"] = dict(width=1, height=1)
    elif op in ("say", "emote"):
        args["data"] = dict(text="一起出发" if op == "say" else "hi")
    elif op == "close_menu":
        args["data"] = dict(menu=facts["menu"])
    elif op == "fish":
        args["data"] = dict(amount=1, slot=3, stamp="b"*32)
    elif op == "rest":
        args["data"] = dict(amount=30)
    else:
        for key in ("order", "target", "move"):
            if key in facts:
                args["data"] = deepcopy(facts[key])
    job = dict(JOBS[0], farmer="-99", op=op, args=args)
    row = {key: job[key] for key in ("save", "routine", "session", "manual", "day", "seat", "farmer",
                                      "seq", "request", "op")}
    outcome = "skipped" if facts.get("attempted") is False else "done"
    row.update(status="completed", outcome=outcome, reason="本地化文本不参与判定", evidence=facts)
    row.update({k: [tile.copy()] if field and outcome == k else [] for k in GROUPS})
    return job, row


class NativeReceiptTest(unittest.TestCase):
    def invalid(self, case, *changes):
        for patch in changes:
            job, row = native_pair(case)
            row["evidence"].update(patch)
            with self.subTest(case=case, patch=patch):
                self.assertEqual(classify(job, row)["status"], "unknown")

    def test_replay_executor_observations_with_outcomes(self):
        for case in NATIVE:
            job, row = native_pair(case)
            with self.subTest(case=case):
                result = classify(job, row)
                self.assertEqual((result["status"], result["outcome"]), ("completed", row["outcome"]))
                self.assertEqual(result["evidence"], row["evidence"])
                self.assertEqual(classify(job, dict(row, outcome="unknown"))["status"], "unknown")
                self.assertEqual(classify(job, dict(row, outcome="remaining"))["status"], "unknown")
                self.invalid(case, {"beforeSample": -1}, {"farmer": "99"}, {"tile": [99, 14]})

    def test_growing_requires_same_tool_or_seed_and_net_changes(self):
        self.invalid("sow", {"seedId": "475"}, {"itemId": "(O)475"}, {"itemId": None},
                     {"cropAfter": "475"}, {"cropBefore": "472"}, {"stackAfter": 4},
                     {"itemDelta": -1.0}, {"itemDelta": 1}, {"slot": True}, {"stamp": "replacement"})
        self.invalid("till", {"hoedDelta": True}, {"hoedDelta": 2}, {"tilledAfter": False})
        self.invalid("refill", {"waterAfter": 39}, {"waterBefore": 1}, {"capacity": 1, "waterAfter": True})
        self.invalid("full", {"bottomless": False, "waterBefore": -1})
        job, row = native_pair("sow")
        for k in ("cropAfter", "stackAfter", "itemDelta", "afterSample", "actorConfirmed"):
            row["evidence"].pop(k)
        row["evidence"]["attempted"] = False
        row.update(status="blocked", outcome="remaining", remaining=row["done"], done=[])
        self.assertEqual(classify(job, row)["remaining"], [[3, 7]])
        row["evidence"]["attempted"] = True
        self.assertEqual(classify(job, row)["remaining"], [])

    def test_sow_observes_an_existing_crop_even_before_its_seed_id_is_available(self):
        self.invalid("sow", {"occupiedBefore": True}, {"occupiedBefore": 0})
        job, row = native_pair("occupied")
        self.assertEqual(classify(job, row)["skipped"], [[3, 7]])
        row["evidence"]["occupiedBefore"] = False
        self.assertEqual(classify(job, row)["status"], "unknown")
        row["evidence"]["cropBefore"] = "475"
        self.assertEqual(classify(job, row)["status"], "unknown")
        row["evidence"]["occupiedBefore"] = True
        self.assertEqual(classify(job, row)["skipped"], [[3, 7]])

    def test_chest_and_bag_require_opposite_changes_and_exact_stacks(self):
        for case in ("take", "depot_take", "depot_store", "merge"):
            job, row = native_pair(case)
            facts = row["evidence"]
            move = facts["move"]
            self.invalid(case, {"chestAfter": facts["chestBefore"]}, {"bagAfter": facts["bagBefore"]},
                         {"move": dict(move, id="(O)24")}, {"move": dict(move, quality=False)},
                         {"move": dict(move, quantity=move["quantity"]+1)},
                         {"destAfter": dict(facts["destAfter"], id="(O)24")},
                         {"destAfter": dict(facts["destAfter"], count=move["quantity"]+1)})
        self.invalid("take", {"sourceAfter": None},
                     {"sourceAfter": dict(NATIVE["take"]["sourceAfter"], stamp="replaced")})
        self.invalid("merge", {"destAfter": dict(NATIVE["merge"]["destAfter"], stamp="replaced")})
        job, row = native_pair("take")
        for key in ("depot", "depotItem", "destStamp"):
            job["args"]["data"].pop(key)
        self.assertEqual(classify(job, row)["status"], "completed")
        for case, op in (("depot_take", "take"), ("take", "depot_take")):
            job, row = native_pair(case)
            self.assertEqual(classify(dict(job, op=op), dict(row, op=op))["status"], "unknown")

    def test_live_shop_price_money_quantity_and_menu_all_match(self):
        self.invalid("seed_quote", {"menuClosed": False}, {"offers": [{"id": "472", "price": -1, "stock": 2}]},
                     {"offers": NATIVE["seed_quote"]["offers"]*2}, {"separate": 0})
        self.invalid("buy", {"order": dict(NATIVE["buy"]["order"], id="475")}, {"bagAfter": 1},
                     {"moneyAfter": 440}, {"moneyBefore": 500, "moneyAfter": 460}, {"remaining": 61},
                     {"bagBefore": 1, "bagAfter": 3}, {"stockAfter": 6}, {"stamp": ""}, {"slot": False},
                     {"menuClosed": False}, {"order": dict(NATIVE["buy"]["order"], separate=0)})
        self.invalid("unlimited", {"stockAfter": 2147483645})
        job, row = native_pair("buy")
        row.update(status="unknown", outcome="unknown")
        row["evidence"]["menuClosed"] = False
        result = classify(job, row)
        self.assertEqual(result["status"], "unknown")
        self.assertEqual(result["evidence"]["moneyAfter"], 360)

    def test_store_is_an_explicit_deposit_without_a_depot_grant(self):
        job, row = native_pair("depot_store")
        job["op"] = row["op"] = "store"
        for move in (job["args"]["data"], row["evidence"]["move"]):
            move.update(depot=None, quality=2)
        self.assertEqual(classify(job, row)["status"], "completed")
        for patch in (dict(bagAfter=10, chestBefore=5, chestAfter=0), dict(chestAfter=4),
                      dict(move=dict(row["evidence"]["move"], quality=0))):
            self.assertEqual(classify(job, dict(row, evidence=dict(row["evidence"], **patch)))["status"], "unknown")
        for move in (job["args"]["data"], row["evidence"]["move"]):
            move.update(depot="not-single-use")
        self.assertEqual(classify(job, row)["status"], "unknown")

    def test_animals_require_target_and_the_right_kind_of_effect(self):
        self.invalid("pet", {"petAfter": False}, {"target": dict(NATIVE["pet"]["target"], animalId="7")})
        self.invalid("feed", {"hayAfter": 3}, {"filledAfter": False}, {"hayBefore": True})
        self.invalid("milk", {"itemDelta": 1}, {"itemDelta": 3}, {"produceBefore": "(O)440"},
                     {"produceAfter": "(O)184", "floorEmpty": True})
        self.invalid("egg", {"itemDelta": 2}, {"floorEmpty": False}, {"qualityAfter": 3})
        self.invalid("truffle", {"itemDelta": 3}, {"qualityAfter": True})
        self.invalid("petted", {"petBefore": False}, {"attempted": True})
        self.invalid("fed", {"filledBefore": False})
        self.invalid("milked", {"itemDelta": 1}, {"actorConfirmed": True})
        for case in ("petted", "fed", "picked", "milked"):
            job, row = native_pair(case)
            self.assertEqual(classify(job, row)["outcome"], "skipped")
            self.assertEqual(classify(job, dict(row, outcome="done"))["status"], "unknown")

    def test_craft_partial_and_bad_yield_never_complete_whole_order(self):
        self.invalid("craft", {"recipe": "Wood"}, {"output": ""}, {"perCraft": True},
                     {"quantity": 1}, {"completed": 1}, {"produced": 2}, {"menuClosed": False},
                     {"attemptedCount": 1}, {"spent": []}, {"spent": [{"count": 1}]},
                     {"spent": [dict(id="(O)388", quality=0, count=3)]})
        job, row = native_pair("craft")
        row.update(status="unknown", outcome="unknown")
        row["evidence"].update(completed=1, produced=3, spent=[dict(id="(O)388", quality=0, count=2)])
        result = classify(job, row)
        self.assertEqual((result["status"], result["outcome"]), ("unknown", "unknown"))
        self.assertEqual(result["evidence"]["completed"], 1)

    def test_actual_uncertain_charge_and_partial_craft_remain_reconcilable(self):
        # 关店回调抛错。实际扣款、到货均已发生，不能报成交或再次购买。
        job, row = native_pair("buy")
        row.update(status="unknown", outcome="unknown")
        facts = row["evidence"]
        del facts["remaining"], facts["actorConfirmed"]
        facts.update(stamp="648227df2e014de999a55e43cba50641", menuClosed=False, error="InvalidOperationException")
        result = classify(job, row)
        self.assertEqual(result["evidence"], facts)
        self.assertEqual(result["outcome"], "unknown")
        self.assertEqual(classify(job, dict(row, status="completed", outcome="done"))["status"], "unknown")

        # 三次制作的第二次发生额外扣料。actorConfirmed=true 仅证明第一次。
        job, row = native_pair("craft")
        job["args"]["data"]["quantity"] = 3
        facts = dict(map="Farm", tile=[2, 5], recipe="Wood Fence", output="(O)322", perCraft=1,
                     quantity=3, beforeSample=11, attempted=True, menuClosed=True, completed=1, produced=1,
                     spent=[dict(id="(O)388", quality=0, count=2)], attemptedCount=2,
                     afterSample=12, actorConfirmed=True)
        row.update(status="unknown", outcome="unknown", evidence=facts)
        result = classify(job, row)
        self.assertEqual(result["evidence"], facts)
        self.assertEqual(result["outcome"], "unknown")
        self.assertEqual(classify(job, dict(row, status="completed", outcome="done"))["status"], "unknown")

    def test_bed_requires_answer_before_real_ready_observation(self):
        self.invalid("bedtime", {"answerSample": 13}, {"answerSample": 1}, {"inBed": 1}, {"phase": "got_up"})

    def test_gift_and_talk_have_different_social_and_inventory_effects(self):
        self.invalid("talk", {"talked": False}, {"givenAfter": 1}, {"otherSlotsUnchanged": False},
                     {"target": {"name": "Robin", "gift": None}}, {"bagAfter": 1})
        self.invalid("visit", {"accepted": False}, {"talked": "no"}, {"bagAfter": 2}, {"bagBefore": 3, "bagAfter": 2},
                     {"itemAfter": 4}, {"weekAfter": 2}, {"givenAfter": 0}, {"stand": [3, 1]},
                     {"target": dict(name="Leah", gift=dict(NATIVE["visit"]["target"]["gift"], slot=True))})
        job, row = native_pair("talk")
        job["args"]["data"].pop("gift")
        self.assertEqual(classify(job, row)["status"], "completed")
        self.assertEqual(classify(dict(job, op="visit"), dict(row, op="visit"))["status"], "completed")
        job, row = native_pair("visit")
        self.assertEqual(classify(dict(job, op="talk"), dict(row, op="talk"))["status"], "unknown")
        stopped = classify(job, dict(row, status="interrupted"))
        self.assertEqual((stopped["status"], stopped["outcome"]), ("interrupted", "done"))
        row["evidence"]["accepted"] = False
        self.assertEqual(classify(job, dict(row, status="interrupted"))["outcome"], "unknown")

    def test_free_actions_require_operation_specific_effect(self):
        self.invalid("fish", {"itemId": None}, {"itemDelta": 0}, {"itemDelta": True}, {"casts": 2})
        self.invalid("emote", {"emote": "other"})
        self.invalid("say", {"attempted": False}, {"actorConfirmed": False})
        self.invalid("close_menu", {"menu": "another"})
        self.invalid("rest", {"minutes": 20}, {"energyAfter": 29}, {"energyAfter": float("inf")})
        for case, patch in (("say", {"text": " /help"}), ("fish", {"amount": 2}), ("rest", {"amount": 60})):
            job, row = native_pair(case)
            job["args"]["data"].update(patch)
            self.assertEqual(classify(job, row)["status"], "unknown")

    def test_area_requires_every_cell_in_scope_without_duplicate_strikes(self):
        self.invalid("clear_area", {"cleared": []}, {"cleared": [[4, 4]]}, {"cleared": [[3, 4], [3, 4]]},
                     {"skipped": [[3, 4]]}, {"tilled": [[3, 4]]})
        self.invalid("empty", {"skipped": []}, {"tilled": [[3, 4]]})
        self.invalid("till_area", {"skipped": [[3, 4]]}, {"tilled": [[4, 4]]})
        job, row = native_pair("till_area")
        job["args"]["data"]["width"] = 2
        self.assertEqual(classify(job, row)["status"], "unknown")
        row["evidence"]["skipped"] = [[4, 4]]
        self.assertEqual(classify(job, row)["status"], "completed")

    def test_envelope_does_not_trump_wrong_or_unusable_evidence(self):
        for case in NATIVE:
            job, row = native_pair(case)
            with self.subTest(case=case):
                no_outcome = row.copy()
                no_outcome.pop("outcome")
                self.assertEqual(classify(job, no_outcome)["status"], "unknown")
                for wrong in ({"tile": None}, {"seat": "p3"}, {"map": "elsewhere"}):
                    result = classify(job, dict(row, status="unknown", evidence=dict(row["evidence"], **wrong)))
                    self.assertFalse(result.get("evidence"))
                if "data" in job["args"]:
                    job["args"]["data"] = ["bad"]
                    self.assertEqual(classify(job, row)["status"], "unknown")


if __name__ == "__main__":
    unittest.main()
