"""模拟三席、0.8.0 工具参数和逐格回执。锁只用临时目录。"""
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import farm_crew as crew
import farm_permissions as cli


class PermissionsTest(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(tempfile, "tempdir", str(root)))
        self.enterContext(patch.multiple(crew, HOST="host", ROOT=root, STOP=root / "crew.stop", SAVE="trial"))
        self.players = {key: dict(name=name, energy=40, location="Farm", menu=None)
                        for key, name in {"p1": "host", **crew.SEATS}.items()}
        self.state = dict(ready=True, paused=False, frozen=False, day=3, time="09:10", saveFolder="trial",
                          players=[dict(id=k, active=True, state=v) for k, v in self.players.items()])
        coords = dict(type="array", items=dict(type="array", minItems=2, maxItems=2, items=dict(type="integer")))
        fields = dict(tiles=coords, reason=dict(type="string"))
        self.catalog = {}
        for name, props in (("harvest", fields), ("use_tool", dict(fields, tool=dict(type="string")))):
            self.catalog[name] = dict(type="object", properties=props, required=list(props))
        self.actions = []
        self.replies = []
        self.request = self.enterContext(patch.object(crew, "request", side_effect=self.game))

    def game(self, path, data=None, timeout=4):
        if path == "/api/state":
            return self.state
        self.assertIn(path, ("/mcp/p2", "/mcp/p3"))
        if data["method"] == "tools/list":
            return {"result": {"tools": [dict(name=k, inputSchema=v) for k, v in self.catalog.items()]}}
        self.assertEqual(data["method"], "tools/call")
        self.actions.append((path, data["params"]["name"], data["params"]["arguments"]))
        reply = self.replies.pop(0)
        if callable(reply):
            reply = reply()
        return {"result": {"content": [{"text": reply}]}}

    def test_water_only_named_tiles_and_stop_on_energy_drop(self):
        def first():
            self.players["p2"]["energy"] = 2
            return "(3,7) watered · can 19/40"

        self.replies = [first]
        result = crew.work_tiles("p2", "water", [[3, 7], [4, 7]])
        self.assertEqual(result["done"], [[3, 7]])
        self.assertEqual(result["remaining"], [[4, 7]])
        self.assertFalse(result["unknown"])
        self.assertEqual(self.actions, [("/mcp/p2", "use_tool",
            {"tool": "Watering Can", "tiles": [[3, 7]], "reason": crew.REASONS["use_tool"]})])

    def test_cli_harvest_and_unfinished(self):
        self.replies = ["(8,47) Parsnip → now: empty\nParsnip +1", "(9,47) empty → now: empty\nNothing was collected."]
        with redirect_stdout(StringIO()) as output:
            code = cli.main(["harvest", "p3", "8,47", "9,47", "10,47"])
        result = json.loads(output.getvalue())
        self.assertEqual(code, 1)
        self.assertEqual(result["done"], [[8, 47]])
        self.assertEqual(result["remaining"], [[9, 47], [10, 47]])
        self.assertEqual([a[2]["tiles"] for a in self.actions], [[[8, 47]], [[9, 47]]])
        self.assertTrue(all(a[:2] == ("/mcp/p3", "harvest") for a in self.actions))

    def test_refuse_entire_batch_if_invalid(self):
        for tiles in ([[3, 7], [3, 43]], [[39, 7]], [[True, 7]], [[10, 7], [10, 7]], []):
            with self.subTest(tiles=tiles), self.assertRaises(ValueError):
                crew.work_tiles("p2", "water", tiles)
        with self.assertRaises(ValueError):
            crew.work_tiles("p1", "harvest", [[3, 7]])
        self.request.assert_not_called()

    def test_unknown_result_is_not_requeued(self):
        def timeout():
            raise TimeoutError("network")

        for reply in ("(5,7) watered", "Interrupted: unknown", timeout):
            with self.subTest(reply=reply):
                self.replies = [reply]
                result = crew.work_tiles("p2", "water", [[3, 7], [4, 7]])
                self.assertEqual(result["remaining"], [[4, 7]])
                self.assertEqual(result["unknown"], [[3, 7]])
                self.assertFalse(result["done"])

    def test_change_of_day_after_first_tile(self):
        def next_day():
            self.state["day"] += 1
            return "(3,7) watered · can 39/40"

        self.replies = [next_day]
        result = crew.work_tiles("p2", "water", [[3, 7], [4, 7]])
        self.assertEqual(result["remaining"], [[4, 7]])
        self.assertEqual(len(self.actions), 1)

    def test_wrong_save_role_location_stop_and_menu(self):
        for target, key, value in ((self.state, "saveFolder", "other"), (self.state, "time", "22:00"),
                                   (self.state, "paused", True), (self.state, "stopNow", True),
                                   (self.state["players"][1], "active", False),
                                   (self.players["p3"], "name", "wrong"),
                                   (self.players["p2"], "menu", "LetterViewerMenu"),
                                   (self.players["p2"], "location", "Town")):
            with self.subTest(key=key), patch.dict(target, {key: value}):
                result = crew.work_tiles("p2", "harvest", [[3, 7]])
                self.assertTrue(result["reason"])
                self.assertEqual(result["remaining"], [[3, 7]])
        self.assertFalse(self.actions)

    def test_tool_mismatch_blocks_before_call(self):
        self.assertTrue(cli.capabilities("p3")["water"])
        del self.catalog["harvest"]
        self.catalog["use_tool"]["required"].append("new_field")
        self.assertFalse(cli.capabilities("p2")["water"])
        for action in ("water", "harvest"):
            self.assertTrue(crew.work_tiles("p2", action, [[3, 7]])["reason"])
        self.assertFalse(self.actions)

    def test_stop_while_reading_state(self):
        def stop(path, data=None, timeout=4):
            if path == "/api/state":
                crew.STOP.touch()
            return self.game(path, data, timeout)

        self.request.side_effect = stop
        result = crew.work_tiles("p2", "water", [[3, 7]])
        self.assertEqual(result["remaining"], [[3, 7]])
        self.assertFalse(self.actions)

    def test_legacy_model_controller_uses_the_same_tile_checks(self):
        self.state.update(season="spring", dayOfMonth=3, weather="sunny")
        self.catalog.update(inventory=dict(type="object"), farm_summary=dict(type="object"),
                            look=dict(type="object", properties=dict(radius=dict(type="integer"),
                                kinds=dict(type="array", items=dict(type="string")))))
        self.replies = ["items", "view", "farm", "(3,7) watered · can 40/80", "(4,7) watered · can 39/80"]
        move = dict(tool="use_tool", args=json.dumps({"tool": "Watering Can", "tiles": [[3, 7], [4, 7]]}))
        decision = dict(say="", memory="", actions=[move])

        def feed(path, data=None, timeout=4):
            if path.startswith("/api/feed"):
                return {"entries": []}
            return self.game(path, data, timeout)

        self.request.side_effect = feed
        with patch.object(crew, "decide", return_value=(decision, "")), \
                patch.object(crew.time, "sleep", side_effect=lambda _: crew.STOP.touch()):
            crew.play("p2")
        self.assertEqual([a[1] for a in self.actions], ["inventory", "look", "farm_summary", "use_tool", "use_tool"])
        self.assertEqual([a[2]["tiles"] for a in self.actions[-2:]], [[[3, 7]], [[4, 7]]])

    def test_control_lock_excludes_other_controllers(self):
        with crew.control_lock(), redirect_stderr(StringIO()), self.assertRaises(SystemExit):
            cli.main(["water", "p2", "3,7"])
        self.request.assert_not_called()
        self.replies = ["(3,7) watered · can 18/40"]
        with redirect_stdout(StringIO()):
            self.assertEqual(cli.main(["water", "p2", "3,7"]), 0)

    def test_validate_menus_money_plots_and_routes(self):
        def check(name, menu=None, **args):
            return crew.validate("p2", {"tool": name, "args": json.dumps(args)}, "Farm", menu)

        for menu in ("LetterViewerMenu", "ItemGrabMenu", "PendingProposalDialog", "Unknown", None):
            with self.subTest(menu=menu), self.assertRaises(ValueError):
                check("close_menu", menu)
        for menu in ("ShopMenu", "GameMenu"):
            self.assertEqual(check("close_menu", menu), ("close_menu", {}))
        for name, args in (("water_all", {}), ("harvest_all", {}), ("give", {}), ("buy", {}), ("pay", {}),
                           ("quests", {"action": "claim_reward"}), ("talk_to", {"gift_item": "Parsnip"}),
                           ("till_area", dict(x=38, y=20, w=2, h=2)),
                           ("use_tool", {"tool": "Axe", "tiles": [[10, 8]]})):
            with self.subTest(name=name), self.assertRaises(ValueError):
                check(name, **args)
        for location in ("FarmHouse", "SeedShop", "Saloon", "Mine", "Blacksmith"):
            self.assertEqual(check("travel_to", location=location)[1]["location"], location)
