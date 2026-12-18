"""用虚拟坐标验证接单人的移动和到场回执。"""
import unittest
from unittest.mock import call, patch

import farm_crew as crew
from farm_arrival import arrive
from stardew_plugin import Stardew


class ArrivalTest(unittest.TestCase):
    def setUp(self):
        self.ticket = {"id": "help-1", "at": {"map": "Farm", "x": 20, "y": 8}}
        self.request = self.enterContext(patch.object(crew, "request"))
        self.action = self.enterContext(patch.object(crew, "call", return_value=("ok", True)))
        self.sleep = self.enterContext(patch("farm_arrival.time.sleep"))

    def positions(self, seat, *locations):
        self.request.side_effect = [
            {"players": [
                {"id": "p1", "active": True, "state": {"location": "Farm", "tile": [25, 8]}},
                {"id": seat, "active": True, "state": {"location": name, "tile": [x, y]}}
            ]} for name, x, y in locations
        ]

    def test_cross_map_and_delayed_walk(self):
        self.positions("p3", ("Town", 20, 8), ("Farm", 5, 3), ("Farm", 5, 3), ("Farm", 19, 9))
        result = arrive("p3", self.ticket, lambda: True)
        self.assertEqual(result["status"], "arrived")
        self.assertTrue(result["text"])
        self.assertEqual(self.action.call_args_list, [
            call("p3", "travel_to", location="Farm", reason=crew.REASONS["travel_to"]),
            call("p3", "walk_to", x=20, y=8, reason=crew.REASONS["walk_to"]),
            call("p3", "emote", name="heart")])
        self.assertEqual(self.request.call_args_list, [call("/api/state")] * 4)
        self.sleep.assert_called_once()

    def test_already_nearby(self):
        self.positions("p2", ("Farm", 21, 7))
        self.assertEqual(arrive("p2", self.ticket, lambda: True)["status"], "arrived")
        self.action.assert_called_once_with("p2", "emote", name="hi")

    def test_near_host_but_two_tiles_from_pot_walks_to_bank(self):
        self.ticket.update(to="p3", pot={"x": 21, "y": 8})
        self.positions("p3", ("Farm", 19, 8), ("Farm", 20, 8))
        self.assertEqual(arrive("p3", self.ticket, lambda: True)["status"], "arrived")
        self.assertEqual(self.action.call_args_list, [
            call("p3", "walk_to", x=20, y=8, reason=crew.REASONS["walk_to"]),
            call("p3", "emote", name="heart")])

    def test_beside_pot_from_other_side(self):
        self.ticket.update(to="p2", pot={"x": 21, "y": 8})
        self.positions("p2", ("Farm", 22, 9))
        self.assertEqual(arrive("p2", self.ticket, lambda: True)["status"], "arrived")
        self.action.assert_called_once_with("p2", "emote", name="hi")

    def test_still_out_of_reach_or_on_water_after_walk(self):
        self.ticket.update(to="p2", pot={"x": 21, "y": 8})
        for final in (("Farm", 19, 8), ("Farm", 21, 8), ("Town", 20, 8)):
            with self.subTest(final=final):
                self.action.reset_mock()
                self.positions("p2", ("Farm", 2, 1), final, final)
                self.assertEqual(arrive("p2", self.ticket, lambda: True)["status"], "blocked")
                self.action.assert_called_once_with("p2", "walk_to", x=20, y=8, reason=crew.REASONS["walk_to"])

    def test_reject_pot_as_walking_target(self):
        self.ticket.update(to="auto", pot={"x": 20, "y": 8})
        self.positions("p2", ("Farm", 2, 1))
        self.assertEqual(arrive("p2", self.ticket, lambda: True)["status"], "blocked")
        self.action.assert_not_called()

    def test_handoff_and_receipt_keep_selected_pot(self):
        plugin = Stardew()
        self.ticket.update(to="auto", pot={"x": 21, "y": 8})
        plugin.send("p2", self.ticket, "帮忙收一下？")
        message = plugin.receive("p3")
        self.assertEqual(message["pot"], self.ticket["pot"])
        plugin.send("p3", message, "我来。")
        self.assertEqual(plugin.receive("p2")["pot"], self.ticket["pot"])

    def test_same_map_only_walk_then_greet(self):
        self.positions("p2", ("Farm", 10, 8), ("Farm", 20, 8))
        self.assertEqual(arrive("p2", self.ticket, lambda: True)["status"], "arrived")
        self.assertEqual(self.action.call_args_list, [
            call("p2", "walk_to", x=20, y=8, reason=crew.REASONS["walk_to"]),
            call("p2", "emote", name="hi")])

    def test_sighting_during_walk_resumes_once_after_readback(self):
        self.positions("p2", ("Farm", 2, 4), ("Farm", 11, 7), ("Farm", 11, 7), ("Farm", 19, 8))
        self.action.side_effect = [("Interrupted: your walk_to was stopped at Farm (11,7) before it "
                                    "finished, because Gemini came into view. Its normal result is lost.", True),
                                   ("Arrived", True), ("ok", True)]
        self.assertEqual(arrive("p2", self.ticket, lambda: True)["status"], "arrived")
        self.assertEqual([c.args[1] for c in self.action.call_args_list], ["walk_to", "walk_to", "emote"])

    def test_other_interruptions_stay_stopped(self):
        self.positions("p2", ("Farm", 2, 4), ("Farm", 11, 7), ("Farm", 11, 7))
        self.action.return_value = ("Interrupted: your walk_to was stopped by the host.", True)
        self.assertEqual(arrive("p2", self.ticket, lambda: True)["status"], "blocked")
        self.assertEqual(self.action.call_count, 1)

    def test_unsupported_destination_or_bad_coordinates(self):
        for at in ({"map": "Unknown", "x": 20, "y": 8}, {"map": "Farm", "x": -1, "y": 8}):
            with self.subTest(at=at):
                self.positions("p2", ("Town", 4, 3))
                self.ticket["at"] = at
                self.assertEqual(arrive("p2", self.ticket, lambda: True)["status"], "blocked")
                self.action.assert_not_called()

    def test_cancel_before_or_during_travel(self):
        self.positions("p2", ("Town", 10, 8))
        self.assertEqual(arrive("p2", self.ticket, lambda: False)["status"], "cancelled")
        self.action.assert_not_called()
        self.assertEqual(arrive("p2", self.ticket, lambda: not self.action.called)["status"], "cancelled")
        self.action.assert_called_once_with("p2", "travel_to", location="Farm", reason=crew.REASONS["travel_to"])

    def test_travel_must_reach_the_right_map(self):
        self.positions("p3", ("Town", 20, 8), ("Town", 20, 8), ("Town", 20, 8))
        self.assertEqual(arrive("p3", self.ticket, lambda: True)["status"], "blocked")
        self.assertEqual([item.args[1] for item in self.action.call_args_list], ["travel_to"])

    def test_cancel_while_waiting_for_position(self):
        self.positions("p3", ("Farm", 4, 8), ("Farm", 4, 8))
        self.assertEqual(arrive("p3", self.ticket, lambda: not self.sleep.called)["status"], "cancelled")
        self.action.assert_called_once_with("p3", "walk_to", x=20, y=8, reason=crew.REASONS["walk_to"])

    def test_cannot_read_position(self):
        self.request.side_effect = TimeoutError()
        self.assertEqual(arrive("p3", self.ticket, lambda: True)["status"], "blocked")
        self.action.assert_not_called()

    def test_walk_success_without_arriving(self):
        self.positions("p2", ("Farm", 3, 8), ("Farm", 18, 8), ("Farm", 18, 8))
        self.assertEqual(arrive("p2", self.ticket, lambda: True)["status"], "blocked")
        self.action.assert_called_once_with("p2", "walk_to", x=20, y=8, reason=crew.REASONS["walk_to"])

    def test_failed_walk(self):
        self.positions("p3", ("Farm", 4, 8))
        self.action.return_value = ("No path", False)
        self.assertEqual(arrive("p3", self.ticket, lambda: True)["status"], "blocked")
        self.assertEqual(self.action.call_count, 1)
