"""离线推进房主位置和回执。沿用日程测试的临时投递槽，不开游戏。"""
from copy import deepcopy
import unittest
from unittest.mock import patch

import farm_follow
import farm_gateway as gateway
import test_farm_cooperation
import test_farm_daily


class FollowTest(unittest.TestCase):
    do = test_farm_daily.DailyTest.do
    pack = test_farm_daily.DailyTest.pack

    def setUp(self):
        test_farm_cooperation.Cooperation.setUp(self)
        self.ticket = dict(id="1"*32, to="p2")
        self.company = dict(follow=self.ticket, cast=None)
        self.host = dict(map="Farm", x=10, y=10)
        self.frame.update(host=self.host, company=self.company)
        self.row = self.rows["p2"]
        self.origin = gateway.Gateway(self.read).view("p2")
        self.tick = self.enterContext(patch("time.sleep"))

    def follow(self, *, fish=False, read=None, **options):
        def current():
            self.assertLess(self.read.call_count, 80, "重复派单或未退出")
            return (read or self.read)()
        unit = farm_follow.Follow("p2", self.ticket, self.origin)
        return unit.run(current, {"p2":0, "p3":0}, fish=fish, report=self.report.append, **options)

    def assert_steps(self, *steps):
        self.assertEqual([job.get("follow") for job in self.jobs if job["kind"] == "job"],
                         [dict(id=self.ticket["id"], step=step) for step in steps])

    def test_follow_current_position_then_hold_and_return_on_second_press(self):
        self.rows["p3"]["tile"] = [9,10]
        def move(job, receipt):
            if len(self.jobs) == 1:
                self.host.update(x=17, y=10)
        self.after = move
        def idle(seconds):
            if len(self.jobs) == 2 and self.tick.call_count >= 4:
                self.company["follow"] = None
        self.tick.side_effect = idle
        result = self.follow()
        self.assertEqual(result["status"], "done")
        self.assertNotIn("visited", result)
        self.assertEqual([j["op"] for j in self.jobs], ["walk"]*3)
        self.assert_steps("seek", "seek", "return")
        for job, x in zip(self.jobs, (10, 17)):
            tile = job["args"]["tile"]
            self.assertNotIn(tile, ([9,10], [x,10]))
            self.assertLessEqual(max(abs(tile[0]-x), abs(tile[1]-10)), 2)
            self.assertEqual(job["team"], {"p2":0,"p3":0})
        self.assertEqual(self.row["tile"], self.origin["tile"])
        self.ask.assert_not_called()

    def test_entering_shop_before_confirmed_outdoor_meeting_returns_to_origin(self):
        self.host["map"] = self.views["p1"]["map"] = "Beach"
        def enter(job, receipt):
            self.host["map"] = self.views["p1"]["map"] = "FishShop"
        self.after = enter
        result = self.follow()
        self.assertEqual([(j["op"],j["args"]["map"]) for j in self.jobs],
                         [("travel", "Beach"), ("travel", "Farm")])
        self.assert_steps("seek", "return")
        self.assertEqual(self.row["tile"], [1,1])
        self.assertIn("回", result["text"])
        self.assertNotIn("visited", result)
        self.assertFalse(any("门外" in line for line in self.report))

    def place_host(self, place, x=10, y=10):
        self.host.update(map=place, x=x, y=y)
        self.views["p1"]["map"] = place

    def visit(self, street, shop, *steps):
        """先让同行实际会合，再逐帧进入商店。最后一次按 F4。"""
        self.place_host(street)
        events = iter((lambda: self.place_host(shop, 4, 5), *steps))
        def tick(seconds):
            if self.report:
                event = next(events, None)
                if event:
                    event()
                else:
                    self.company["follow"] = None
        self.tick.side_effect = tick
        self.waits = []
        def waiting():
            self.waits.append((self.host["map"], self.row["map"], self.row["tile"]))
        return self.follow(on_wait=waiting)

    def test_wait_outside_store_then_follow_host_outdoors(self):
        result = self.visit("Town", "SeedShop", lambda: self.place_host("SeedShop", 8, 12),
                            lambda: self.place_host("Town", 18, 10))
        self.assertEqual(result["status"], "done")
        self.assertEqual(result["visited"], "Town")
        self.assert_steps("seek", "seek", "return")
        self.assertEqual(self.waits, [("SeedShop", "Town", self.jobs[0]["args"]["tile"])])
        self.assertEqual([(j["op"],j["args"]["map"]) for j in self.jobs],
                         [("travel", "Town"), ("walk","Town"), ("travel","Farm")])
        self.assertIn(self.jobs[1]["args"]["tile"][0], (17,18,19))

    def test_wait_notice_only_once_even_after_two_visits(self):
        result = self.visit("Town", "Hospital", lambda: self.place_host("Town"),
                            lambda: self.place_host("Blacksmith"), lambda: self.place_host("Town", 15))
        self.assertEqual(result["status"], "done")
        self.assert_steps("seek", "seek", "return")
        self.assertEqual(len(self.waits), 1)
        self.assertEqual(sum("门外" in line for line in self.report), 1)

    def test_short_panel_delay_at_entry_and_exit_can_settle(self):
        self.place_host("Town")
        frames = iter((("SeedShop", "Town"), ("SeedShop", "SeedShop"),
                       ("Town", "SeedShop"), ("Town", "Town")))
        def tick(seconds):
            if self.report:
                pair = next(frames, None)
                if pair:
                    self.host.update(map=pair[0], x=19)
                    self.views["p1"]["map"] = pair[1]
                else:
                    self.company["follow"] = None
        self.tick.side_effect = tick
        confirmed = []
        self.follow(on_wait=lambda: confirmed.append(self.views["p1"]["map"]))
        self.assertEqual(confirmed, ["SeedShop"])
        self.assert_steps("seek", "seek", "return")

    def test_prolonged_map_disagreement_on_exit_ends_the_walk(self):
        with patch("time.monotonic", return_value=100) as clock:
            def delay():
                clock.return_value += 4
            self.visit("Town", "SeedShop", lambda: self.host.update(map="Town", x=18),
                       delay, lambda: self.place_host("Town", 18))
        self.assertEqual(len(self.waits), 1)
        self.assert_steps("seek", "return")

    def test_new_invitation_while_inside_finishes_original_walk(self):
        self.visit("Forest", "AnimalShop", lambda: self.company.update(follow=dict(id="a"*32, to="p3")))
        self.assertEqual(len(self.waits), 1)
        self.assert_steps("seek", "return")

    def test_second_f4_in_fish_shop_returns_without_entering(self):
        result = self.visit("Beach", "FishShop")
        self.assertEqual(result["status"], "done")
        self.assertEqual(len(self.waits), 1)
        self.assert_steps("seek", "return")
        self.assertEqual([j["args"]["map"] for j in self.jobs], ["Beach", "Farm"])

    def test_indoor_map_must_match_known_exterior(self):
        result = self.visit("Forest", "FishShop", lambda: self.place_host("Forest", 15))
        self.assertEqual(result["status"], "done")
        self.assertFalse(self.waits)
        self.assert_steps("seek", "return")

    def test_moving_to_another_indoor_map_does_not_continue_outing(self):
        self.visit("Town", "SeedShop", lambda: self.place_host("Blacksmith"),
                   lambda: self.place_host("Town", 15))
        self.assertEqual(len(self.waits), 1)
        self.assert_steps("seek", "return")

    def test_indoor_wait_expires_during_shopping_without_dispatching_into_menu(self):
        with patch("time.monotonic", return_value=100) as clock:
            def open_shop():
                self.night["blocked"] = True
                clock.return_value += 91
            def leave_shop():
                self.assert_steps("seek")
                self.night["blocked"] = False
                self.place_host("Mountain", 20)
            result = self.visit("Mountain", "ScienceHouse", open_shop, leave_shop)
        self.assertEqual(len(self.waits), 1)
        self.assertEqual(result["status"], "done")
        self.assertIn("超时", result["text"])
        self.assert_steps("seek", "return")

    def test_missed_shop_transition_is_not_a_meeting(self):
        with patch("time.monotonic", return_value=100) as clock:
            self.place_host("Town")
            def delayed(seconds):
                if self.report:
                    clock.return_value += 5
                    self.place_host("SeedShop")
            self.tick.side_effect = delayed
            self.follow()
        self.assertFalse(any("门外" in line for line in self.report))
        self.assert_steps("seek", "return")

    def test_manual_takeover_while_waiting_does_not_auto_return(self):
        result = self.visit("Forest", "AnimalShop", lambda: self.frame["routine"]["manual"].update(p3=1))
        self.assertEqual(len(self.waits), 1)
        self.assertEqual(result["status"], "cancelled")
        self.assert_steps("seek")

    def test_night_during_farmhouse_visit_goes_directly_to_bedtime(self):
        result = self.visit("Farm", "FarmHouse", lambda: self.frame.update(time=2200))
        self.assertEqual(len(self.waits), 1)
        self.assertNotIn("visited", result)
        self.assert_steps("seek")

    def test_saloon_uses_native_travel_and_returns_to_farm(self):
        self.host["map"] = self.views["p1"]["map"] = "Saloon"
        self.after = lambda *_: self.company.update(follow=None)
        self.assertEqual(self.follow()["status"], "done")
        self.assertEqual([(j["op"],j["args"]["map"]) for j in self.jobs],
                         [("travel", "Saloon"), ("travel", "Farm")])

    def test_only_remembers_last_meeting_after_confirmed_return(self):
        self.host["map"] = self.views["p1"]["map"] = "Forest"
        at_saloon = False
        def outing(seconds):
            nonlocal at_saloon
            if self.row["map"] == "Forest" and self.report:
                self.host["map"] = self.views["p1"]["map"] = "Saloon"
            elif self.row["map"] == "Saloon":
                if at_saloon:
                    self.company["follow"] = None
                at_saloon = True
        self.tick.side_effect = outing
        result = self.follow()
        self.assertEqual(result["status"], "done")
        self.assertEqual(result["visited"], "Saloon")
        self.assertEqual([j["args"]["map"] for j in self.jobs], ["Forest", "Saloon", "Farm"])
        self.assertEqual(self.row["tile"], [1,1])

    def test_meeting_without_verified_homecoming_is_not_remembered(self):
        self.host["map"] = self.views["p1"]["map"] = "Forest"
        def finish(seconds):
            if self.report:
                self.company["follow"] = None
        def blocked(job, receipt):
            if job["args"]["map"] == "Farm":
                self.row.update(map="Forest", tile=[9,10])
                self.views["p2"]["map"] = "Forest"
                receipt.update(status="blocked", reason="no_path", outcome="unknown", evidence={})
        self.tick.side_effect = finish
        self.after = blocked
        result = self.follow()
        self.assertEqual(result["status"], "blocked")
        self.assertNotIn("visited", result)
        self.assertEqual(len(self.jobs), 2)

    def test_return_avoids_host_and_other_helper_on_farm(self):
        def cancel(job, receipt):
            self.company["follow"] = None
            self.host.update(x=1, y=1)
            self.rows["p3"]["tile"] = [1,2]
            self.row["world"]["nearby"] = [dict(x=2, y=1, id="(O)295")]
        self.after = cancel
        result = self.follow()
        self.assertEqual(result["status"], "done")
        self.assertIn("相邻格", result["text"])
        self.assert_steps("seek", "return")
        self.assertNotIn(self.row["tile"], ([1,1], [1,2], [2,1]))
        self.assertEqual(max(abs(i-1) for i in self.row["tile"]), 1)

    def test_return_avoids_known_new_object_on_departure_tile(self):
        def cancel(job, receipt):
            self.company["follow"] = None
            self.row["world"]["nearby"] = [dict(x=1, y=1, id="(O)295")]
        self.after = cancel
        self.assertEqual(self.follow()["status"], "done")
        self.assert_steps("seek", "return")
        self.assertEqual(max(abs(i-1) for i in self.row["tile"]), 1)

    def occupied_crossing(self):
        self.host["map"] = self.views["p1"]["map"] = "Forest"
        self.frame["routine"]["paths"] = dict(day=4, started=999000, updated=999400,
                                              width=3, height=3, cells="###" "#.." "###")
        def finish(seconds):
            if self.report:
                self.rows["p3"]["tile"] = [1,1]
                self.company["follow"] = None
        self.tick.side_effect = finish

    def test_cross_map_goes_straight_to_only_free_farm_neighbor(self):
        self.occupied_crossing()
        result = self.follow()
        self.assertEqual(result["status"], "done")
        self.assertEqual(result["visited"], "Forest")
        self.assertIn("相邻格", result["text"])
        self.assert_steps("seek", "return")
        self.assertEqual(self.jobs[-1]["op"], "travel")
        self.assertEqual(self.jobs[-1]["args"]["map"], "Farm")
        self.assertEqual(self.row["tile"], [2,1])

    def test_cross_map_must_verify_exact_alternate_landing(self):
        self.occupied_crossing()
        def displaced(job, receipt):
            if job["args"]["map"] == "Farm":
                self.row["tile"] = [1,1]
        self.after = displaced
        result = self.follow()
        self.assertEqual(result["status"], "unknown")
        self.assertNotIn("visited", result)
        self.assertEqual(len(self.jobs), 2)

    def test_alternate_taken_before_dispatch_never_issues_a_move(self):
        self.occupied_crossing()
        planned = False
        def current():
            nonlocal planned
            if self.company["follow"] is None:
                if planned:
                    self.host.update(map="Farm", x=2, y=1)
                    self.views["p1"]["map"] = "Farm"
                planned = True
            return self.read()
        result = self.follow(read=current)
        self.assertEqual(result["status"], "blocked")
        self.assertNotIn("visited", result)
        self.assert_steps("seek")

    def test_no_available_neighbor_cannot_claim_homecoming(self):
        self.occupied_crossing()
        self.frame["routine"]["paths"]["cells"] = "###" "#.#" "###"
        result = self.follow()
        self.assertEqual(result["status"], "blocked")
        self.assertNotIn("visited", result)
        self.assertEqual(len(self.jobs), 1)

    def block_return(self, *, status="blocked", twice=False, revoke=False, here=(6,6)):
        self.host["map"] = self.views["p1"]["map"] = "Town"
        def block(job, receipt):
            self.company["follow"] = None
            if len(self.jobs) == 2 or twice and len(self.jobs) > 2:
                self.row.update(tile=list(here))
                receipt.update(status=status, reason="no_path", outcome="unknown", evidence={})
                if revoke:
                    self.frame["routine"]["manual"].update(p3=1)
        self.after = block

    def test_confirmed_no_path_after_crossing_allows_one_short_walk(self):
        self.block_return()
        result = self.follow()
        self.assertEqual(result["status"], "done")
        self.assertIn("相邻格", result["text"])
        self.assert_steps("seek", "return", "return")
        self.assertEqual([j["op"] for j in self.jobs], ["travel","travel","walk"])
        self.assertEqual(self.jobs[1]["args"]["tile"], [1,1])
        self.assertEqual(max(abs(i-1) for i in self.row["tile"]), 1)

    def test_no_extra_walk_if_already_at_free_neighbor(self):
        self.block_return(here=(1,2))
        result = self.follow()
        self.assertEqual(result["status"], "done")
        self.assertIn("相邻格", result["text"])
        self.assertEqual(len(self.jobs), 2)

    def test_waiting_beside_host_at_start_does_not_send_a_job_for_display(self):
        self.host.update(x=1, y=2)
        self.tick.side_effect = lambda _: self.company.update(follow=None)
        self.assertEqual(self.follow()["status"], "done")
        self.assertFalse(self.jobs)

    def test_no_path_twice_cannot_try_more_neighbors(self):
        self.block_return(twice=True)
        self.assertEqual(self.follow()["status"], "blocked")
        self.assertEqual(len(self.jobs), 3)

    def test_no_retry_on_unknown_return_even_when_reason_says_no_path(self):
        self.block_return(status="unknown")
        self.assertEqual(self.follow()["status"], "unknown")
        self.assertEqual(len(self.jobs), 2)
        self.assertEqual(gateway._pending(self.jobs[-1]), self.jobs[-1])

    def test_no_retry_if_revoked_at_failed_return(self):
        self.block_return(revoke=True)
        self.assertEqual(self.follow()["status"], "cancelled")
        self.assertEqual(len(self.jobs), 2)

    def test_even_after_meeting_night_does_not_record_a_trip(self):
        self.host["map"] = self.views["p1"]["map"] = "Forest"
        def night(seconds):
            if self.report:
                self.frame["time"] = 2200
        self.tick.side_effect = night
        self.assertNotIn("visited", self.follow())
        self.assertEqual(len(self.jobs), 1)

    def test_choose_another_tile_only_after_verified_no_path(self):
        def blocked(job, receipt):
            if len(self.jobs) == 1:
                self.row.update(tile=[2,2])
                receipt.update(status="blocked", reason="no_path", outcome="unknown", evidence={})
            else:
                self.company.update(follow=None)
        self.after = blocked
        self.assertEqual(self.follow()["status"], "done")
        self.assertEqual(len(self.jobs), 3)
        self.assertNotEqual(self.jobs[0]["args"]["tile"], self.jobs[1]["args"]["tile"])
        self.assertEqual(self.row["tile"], [1,1])

    def test_replacement_ticket_does_not_retarget_the_old_helper(self):
        self.after = lambda *_: self.company.update(follow=dict(id="2"*32, to="p3"))
        self.assertEqual(self.follow()["status"], "done")
        self.assertEqual(len(self.jobs), 2)
        self.assert_steps("seek", "return")
        self.assertEqual(self.row["tile"], [1,1])

    def test_manual_takeover_never_sends_an_extra_order(self):
        self.after = lambda *_: self.frame["routine"]["manual"].update(p3=1)
        self.assertEqual(self.follow()["status"], "cancelled")
        self.assertEqual(len(self.jobs), 1)

    def test_night_hands_over_without_return(self):
        self.after = lambda *_: self.frame.update(time=2200)
        self.follow()
        self.assertEqual(len(self.jobs), 1)

    def test_wrong_position_does_not_trigger_a_return_order(self):
        def misplaced(job, receipt):
            self.row["tile"] = [2,3]
            self.company["follow"] = None
        self.after = misplaced
        self.assertEqual(self.follow()["status"], "unknown")
        self.assertEqual(len(self.jobs), 1)

    def test_unknown_preserves_original_pending_record(self):
        def unknown(job, receipt):
            receipt["status"] = "unknown"
            self.company["follow"] = None
        self.after = unknown
        self.assertEqual(self.follow()["status"], "unknown")
        self.assertEqual(len(self.jobs), 1)
        self.assertEqual(gateway._pending(self.jobs[0]), self.jobs[0])

    def in_flight(self, *, redirect=False):
        self.host["map"] = self.views["p1"]["map"] = "Town"
        def handle(message):
            if not self.jobs:
                self.do(message)
                active = self.row["receipts"].pop()
                active.update(status="running", evidence={})
                self.row.update(phase="busy", active=active, tile=[4,6])
                if redirect:
                    self.host.update(x=3, y=18)
                else:
                    self.company["follow"] = None
            elif message["kind"] == "cancel":
                self.jobs.append(message)
                active = self.row["active"]
                self.assertEqual(message["target"], active["request"])
                active.update(status="cancelled", reason="cancelled")
                self.row["receipts"].append(active)
                self.row.update(phase="ready", active=None, sample=self.row["sample"]+1)
            else:
                self.do(message)
                self.company["follow"] = None
        self.call.side_effect = handle

    def test_cancel_in_flight_accounts_for_receipt_before_return(self):
        self.in_flight()
        result = self.follow()
        self.assertEqual(result["status"], "done")
        self.assertNotIn("visited", result)
        self.assertEqual([j["kind"] for j in self.jobs], ["job","cancel","job"])
        self.assertEqual(self.row["map"], "Farm")
        self.assertEqual(self.row["tile"], [1,1])

    def test_host_turns_away_while_in_flight(self):
        self.in_flight(redirect=True)
        with patch("time.monotonic", side_effect=range(0,100,2)):
            self.assertEqual(self.follow()["status"], "done")
        self.assertEqual([j["kind"] for j in self.jobs], ["job","cancel","job","job"])
        self.assertIn(self.jobs[2]["args"]["tile"][1], (17,18,19))
        self.assertEqual(self.row["tile"], [1,1])

    def test_revocation_during_action_stops_even_if_next_read_looks_valid(self):
        self.in_flight()
        def read():
            if len(self.jobs) == 1:
                raise RuntimeError("已撤销")
            return self.read()
        self.follow(read=read)
        self.assertEqual([j["kind"] for j in self.jobs], ["job", "cancel"])

    def rod(self):
        rod = test_farm_daily.item(3, "(T)FishingRod", 1, "rod")
        rod["type"] = "StardewValley.Tools.FishingRod"
        self.pack("p2", rod)
        self.row["capabilities"].append("fish")
        self.row["grants"]["fish"] = "e"*32
        self.company["cast"] = dict(id="f"*32)

    def prepare_cast(self):
        self.rod()
        self.host.update(x=2,y=1)
        def fish(job):
            if job["op"] in ("walk", "travel","emote"):
                return self.do(job)
            self.assertEqual(job["op"], "fish")
            self.assertEqual(job["args"]["data"], dict(amount=1, slot=3, stamp="rod"))
            self.jobs.append(job)
            self.send(job)
            gateway._slot(job).unlink()
            before = self.row["sample"]
            self.row.update(sample=before+2, nextSeq=job["seq"]+1)
            catch = test_farm_daily.item(2, "(O)145", 1, "catch")
            catch["displayName"] = "鲱鱼"
            self.pack("p2", self.row["items"][0], catch)
            receipt = dict(job, status="completed", reason="caught", outcome="done",
                done=[], skipped=[], remaining=[], unknown=[],
                evidence=dict(map=self.row["map"], tile=self.row["tile"], beforeSample=before, afterSample=before+2,
                              attempted=True, actorConfirmed=True, casts=1, itemId="(O)145", itemDelta=1))
            self.after(job, receipt)
            self.row["receipts"].append(receipt)
            self.company["cast"] = dict(id="e"*32)
        self.call.side_effect = fish
        def idle(seconds):
            if self.tick.call_count >= 3 and any(j["op"] == "fish" for j in self.jobs):
                self.company["follow"] = None
        self.tick.side_effect = idle

    def test_rain_celebrates_one_verified_catch_with_the_host(self):
        self.prepare_cast()
        self.native["host"]["weather"] = "Rain"
        self.row["options"]["social"]["emotes"].append("happy")
        result = self.follow(fish=True)
        self.assertTrue(result["fished"])
        self.assertEqual([job["op"] for job in self.jobs],["fish","emote"])
        self.assertEqual(self.jobs[-1]["args"]["data"],dict(text="happy",face="p1"))

    def test_rain_no_wave_to_host_who_has_already_ended_follow(self):
        self.prepare_cast()
        self.native["host"]["weather"] = "Rain"
        self.row["options"]["social"]["emotes"].append("happy")
        self.after = lambda job,receipt: self.company.pop("follow",None)
        self.follow(fish=True)
        self.assertEqual([job["op"] for job in self.jobs],["fish"])

    def test_one_verified_fish_even_after_second_cast(self):
        self.prepare_cast()
        result = self.follow(fish=True)
        self.assertEqual(result["status"], "done")
        self.assertIs(result.get("fished"), True)
        self.assertNotIn("visited", result)
        self.assertEqual(len(self.jobs), 1)
        self.assert_steps("fish")
        self.assertTrue(any("钓" in line and "鲱鱼" in line for line in self.report))

    def test_verified_fishing_keeps_the_walk_destination(self):
        self.prepare_cast()
        self.place_host("Beach")
        result = self.follow(fish=True)
        self.assertEqual(result["status"], "done")
        self.assertEqual(result["visited"], "Beach")
        self.assertIs(result.get("fished"), True)
        self.assert_steps("seek", "fish", "return")

    def test_blocked_cast_does_not_mark_a_successful_walk_as_fishing(self):
        self.prepare_cast()
        self.after = lambda _, receipt: receipt.update(status="blocked", reason="no_water",
                                                        outcome="unknown", evidence={})
        result = self.follow(fish=True)
        self.assertEqual(result["status"], "done")
        self.assertNotIn("fished", result)

    def test_fish_receipt_from_another_actor_is_not_a_memory(self):
        self.prepare_cast()
        self.after = lambda _, receipt: receipt["evidence"].update(farmer="-202")
        result = self.follow(fish=True)
        self.assertEqual(result["status"], "unknown")
        self.assertNotIn("fished", result)

    def test_cancelled_fishing_with_late_proof_is_not_a_memory(self):
        self.prepare_cast()
        self.after = lambda _, receipt: receipt.update(status="cancelled", reason="cancelled")
        result = self.follow(fish=True)
        self.assertEqual(result["status"], "cancelled")
        self.assertNotIn("fished", result)

    def test_verified_cast_without_a_verified_return_is_not_a_memory(self):
        self.prepare_cast()
        self.place_host("Beach")
        def fail_return(job, receipt):
            if job["follow"]["step"] == "return":
                self.row.update(tile=[6,6])
        self.after = fail_return
        result = self.follow(fish=True)
        self.assert_steps("seek", "fish", "return")
        self.assertEqual(result["status"], "unknown")
        self.assertNotIn("fished", result)

    def test_night_handover_is_not_a_fishing_memory(self):
        self.prepare_cast()
        self.tick.side_effect = lambda _: self.frame.update(time=2200)
        result = self.follow(fish=True)
        self.assert_steps("fish")
        self.assertEqual(result["status"], "done")
        self.assertNotIn("fished", result)

    def test_fishing_requires_permission_current_cast_rod_energy_and_room(self):
        self.rod()
        self.host.update(x=2, y=1)
        self.tick.side_effect = lambda _: self.company.update(follow=None)
        for missing in ("permission", "cast", "rod", "energy", "space"):
            with self.subTest(missing=missing):
                self.rod()
                self.company.update(follow=deepcopy(self.ticket))
                self.row["energy"] = 7 if missing=="energy" else 32
                if missing=="cast":
                    self.company.update(cast=None)
                elif missing=="rod":
                    self.pack("p2")
                elif missing=="space":
                    self.row["space"] = 0
                self.assertNotIn("fished", self.follow(fish=missing!="permission"))
                self.assertFalse(self.jobs)

    def test_host_reels_in_before_dispatch(self):
        self.rod()
        self.host.update(x=2,y=1)
        def report(text):
            self.company["cast"] = None
        self.report = unittest.mock.Mock(append=report)
        self.tick.side_effect = lambda _: self.company.update(follow=None)
        self.assertNotIn("fished", self.follow(fish=True))
        self.assertFalse(self.jobs)
