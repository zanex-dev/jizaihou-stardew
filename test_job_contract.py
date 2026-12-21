"""由 C# 账本生成回执，用原始请求核对 JSON 里的实际结果。"""
from itertools import permutations
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

from farm_receipts import classify, summarize


ROOT = Path(__file__).resolve().parent
SAMPLE = json.loads((ROOT / "tests/native/receipts.json").read_text("utf8"))
JOBS = SAMPLE["jobs"]
PEER = dict(JOBS[2], seat="p3", farmer="-9100200300400500600")
HARVEST = dict(JOBS[0], op="harvest", args=SAMPLE["cases"]["harvested"]["args"])
WALK = dict(JOBS[0], op="walk", args=SAMPLE["cases"]["walk_interrupted"]["args"])


class JobContractTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # 只交给 C# 原始请求。期望状态、证据和分组留在 Python 侧做独立对照。
        with tempfile.TemporaryDirectory(prefix="回执 ") as tmp:
            requests, receipts = Path(tmp, "requests.json"), Path(tmp, "receipts.json")
            data = dict(jobs=JOBS, peer=PEER, harvest=HARVEST, walk=WALK)
            requests.write_text(json.dumps(data), encoding="utf8")
            result = subprocess.run(
                ["pwsh", "-NoProfile", "-NonInteractive", "-File", ROOT / "StardewBridge/test-job-contract.ps1",
                 "-Requests", requests, "-Receipts", receipts],
                cwd=tmp, capture_output=True, timeout=30, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            if result.returncode:
                raise RuntimeError((result.stderr or result.stdout).decode("utf8", "replace"))
            cls.rows = json.loads(receipts.read_text("utf8"))

    def test_actual_three_map_trip_has_returned_control(self):
        out = subprocess.check_output(
            ["pwsh", "-NoProfile", "-File", ROOT / "StardewBridge/test-travel.ps1"],
            env=dict(os.environ, JIZAI_TRAVEL_TEST="print"), timeout=30, encoding="utf8")
        record = json.loads(next(line for line in out.splitlines() if line.startswith("{")))
        job, row = record["job"], record["receipt"]
        self.assertEqual(job["op"], "travel")
        self.assertEqual(classify(job, row)["status"], "completed")
        del row["evidence"]["ready"]
        self.assertEqual(classify(job, row)["status"], "unknown")

    def test_real_receipts_cover_every_target_once(self):
        rows = self.rows["batch"]
        self.assertEqual(len(rows), 4)
        for job, row, expected in zip(JOBS, rows, SAMPLE["receipts"], strict=True):
            with self.subTest(request=job["request"]):
                self.assertEqual({k: row[k] for k in expected}, expected)
                result = classify(job, row)
                self.assertEqual(result, {k: expected[k] for k in result})
        self.assertEqual(self.rows["redelivered"], rows)
        for order in permutations(rows):
            reports = [*order, *self.rows["redelivered"], *self.rows["accepted"], *self.rows["running"]]
            self.assertEqual(summarize(JOBS, reports), SAMPLE["expected"])

    def test_wait_and_refuse_are_distinct_from_completion(self):
        for stage in ("accepted", "running"):
            for job, row in zip(JOBS, self.rows[stage], strict=True):
                result = classify(job, row)
                self.assertEqual(result["status"], stage)
                self.assertEqual(result["unknown"], [job["args"]["tile"]])
                self.assertFalse(result["done"] or result["skipped"] or result["remaining"])
        expired = classify(JOBS[0], self.rows["expired"])
        self.assertEqual((expired["status"], expired["reason"]), ("rejected", "expired"))
        self.assertEqual(expired["unknown"], [[3, 7]])

    def test_cancellation_before_execution_has_no_effect_to_credit(self):
        cancelled = self.rows["beforeStart"]
        self.assertEqual(cancelled, self.rows["neverStartedLate"])
        self.assertEqual(cancelled, self.rows["neverStartedReplay"])
        result = classify(JOBS[0], cancelled)
        self.assertEqual(result["status"], "cancelled")
        self.assertEqual(result["unknown"], [[3, 7]])
        self.assertFalse(result["done"] or result["remaining"])

    def test_late_proof_counts_once_and_does_not_stop_the_next_job(self):
        stopped, late, replay = (self.rows[key] for key in ("stopped", "late", "lateReplay"))
        self.assertEqual(late, replay)
        self.assertEqual(classify(JOBS[0], stopped)["unknown"], [[3, 7]])
        for row in (stopped, late):
            self.assertEqual(classify(JOBS[0], row)["status"], "cancelled")
        following = self.rows["following"]
        self.assertEqual(classify(JOBS[1], following)["status"], "running")
        expected = dict(done=[[3, 7]], skipped=[], unknown=[[4, 7]], remaining=[])
        for order in permutations([stopped, late, replay, following]):
            self.assertEqual(summarize(JOBS[:2], order), expected)

    def test_stale_missing_and_other_seat_samples_cannot_complete_p2(self):
        # p3 在自己的账本上同号、同格、同日，且拥有确凿后验。
        peer = self.rows["peer"]
        self.assertEqual(peer["farmer"], PEER["farmer"])
        self.assertEqual(classify(PEER, peer)["done"], [[5, 7]])
        self.assertEqual(classify(JOBS[2], peer)["unknown"], [[5, 7]])
        for case in ("missing", "stale", "foreign"):
            with self.subTest(case=case):
                row = self.rows[case]
                self.assertEqual((row["status"], row["reason"]), ("unknown", "unverified"))
                self.assertEqual(classify(JOBS[2], row)["unknown"], [[5, 7]])
                batch = self.rows["batch"].copy()
                batch[2] = row
                self.assertEqual(summarize(JOBS, [peer, *batch, peer]), SAMPLE["expected"])

    def test_harvest_and_walk_use_different_proof(self):
        harvested = classify(HARVEST, self.rows["harvest"])
        self.assertEqual(harvested["status"], "completed")
        self.assertEqual(harvested["done"], SAMPLE["cases"]["harvested"]["receipt"]["done"])
        for key, status in (("arrived", "completed"), ("interrupted", "interrupted")):
            result = classify(WALK, self.rows[key])
            self.assertEqual(result["status"], status)
            self.assertTrue(all(result[group] == [] for group in SAMPLE["expected"]))


if __name__ == "__main__":
    unittest.main()
