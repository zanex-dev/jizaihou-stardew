"""旧接口不存在时，从入口检查实际投递的席位和每一格的归属。"""
import ast
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch

import farm_crew as crew
import farm_tasks as tasks
import farm_permissions
from stardew_plugin import Stardew
from test_native_loop import NativeCase, SAMPLE


class Boundary(NativeCase):
    def test_no_legacy_runtime_or_fallback(self):
        root = Path(__file__).parent
        retired = {"request", "check", "call", "list_tools", "supports", "online", "_players"}
        self.assertEqual(retired.intersection(vars(crew)), set())
        self.assertFalse({"_inventory", "_bag"}.intersection(vars(tasks)))
        paths = [p for p in root.glob("*.py") if not p.name.startswith("test_")]
        for folder in (root/"HostView", root/"StardewBridge"):
            paths.extend(folder.glob("*.cs"))
        paths.extend(root.glob("*.ps1"))
        for path in paths:
            code = path.read_text("utf-8-sig")
            with self.subTest(file=path.name):
                self.assertNotRegex(code, r"(?i)\b8770\b|StardewMCP|/api/(state|feed|tools)|/mcp/|tools/(call|list)")
                if path.suffix != ".py":
                    continue
                tree = ast.parse(code, filename=str(path))
                aliases = {a.asname or a.name for n in ast.walk(tree) if isinstance(n, ast.Import)
                           for a in n.names if a.name == "farm_crew"}
                for n in ast.walk(tree):
                    if isinstance(n, ast.ImportFrom) and n.module == "farm_crew":
                        self.assertFalse(retired.intersection(a.name for a in n.names))
                    if isinstance(n, ast.Attribute) and isinstance(n.value, ast.Name) and n.value.id in aliases:
                        self.assertNotIn(n.attr, retired)

    def test_no_legacy_bridge_never_invents_a_capability(self):
        self.native["v"] = 0
        service = Stardew()
        with patch.object(service, "host", return_value=self.frame):
            self.assertFalse(service.farm()["ready"])
        self.assertFalse(farm_permissions.capabilities("p2")["active"])
        with self.assertRaises(RuntimeError):
            tasks.relay("p2", "water", [[3, 7]])
        self.assertFalse(self.actions)
        self.assertFalse(list(self.root.glob("*.action")))

    def test_replay_single_target(self):
        for case, op, group in (("watered", "water", "done"), ("water_interrupted", "water", "unknown"),
                                ("already_wet", "water", "skipped"), ("nothing_to_harvest", "harvest", "skipped")):
            with self.subTest(case=case):
                self.actions.clear()
                row = self.seats["p2"]
                row.update(receipts=[], sample=41, nextSeq=7)
                self.frame["control"]["session"] = f"{len(case):032x}"
                r = deepcopy(SAMPLE["cases"][case]["receipt"])
                self.farm["crops"][0].update(water=op=="water", harvest=op=="harvest")
                r["text"] = "unrelated message"
                self.replies = [r]
                result = tasks.relay("p2", op, [[3, 7]])
                self.assertEqual(result[group], [[3, 7]])
                self.assertEqual(len(result["done"]), int(group=="done"))
                self.assertFalse(result["remaining"])
                self.assertEqual([(j["seat"], j["op"], j["args"]["tile"]) for j in self.actions],
                                 [("p2", op, [3, 7])])

    def test_only_six_seven_is_handed_over(self):
        fourth = deepcopy(SAMPLE["receipts"][0])
        fourth["done"] = [[6, 7]]
        fourth["evidence"]["tile"] = [6, 7]
        self.replies = [*SAMPLE["receipts"][:3], fourth]
        out = tasks.relay("p2", "water", [[x, 7] for x in range(3, 7)])
        self.assertEqual([(j["seat"], j["args"]["tile"]) for j in self.actions],
                         [("p2", [3, 7]), ("p2", [4, 7]), ("p2", [5, 7]), ("p3", [6, 7])])
        self.assertEqual(out["attempts"][0]["done"], [[3, 7]])
        self.assertEqual(out["done"], [[3, 7], [6, 7]])
        self.assertEqual(out["skipped"], [[4, 7]])
        self.assertEqual(out["unknown"], [[5, 7]])
        self.assertEqual(out["remaining"], [])
        self.assertEqual(out["status"], "partial")

    def test_changed_after_first_attempt_no_action_by_peer(self):
        def watered(job):
            self.farm["crops"][-1]["water"] = False
            return SAMPLE["receipts"][3]
        self.replies = [watered]
        out = tasks.relay("p2", "water", [[6, 7]])
        self.assertEqual([j["seat"] for j in self.actions], ["p2"])
        self.assertEqual(out["skipped"], [[6, 7]])
        self.assertFalse(out["done"] or out["remaining"])
