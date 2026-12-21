"""日程中的求助、续作和重启。使用临时目录与离线游戏帧。"""
from copy import deepcopy
from concurrent.futures import Future, ThreadPoolExecutor
import json
import subprocess
import sys
from threading import Event, get_ident
import unittest
from unittest.mock import patch

import farm_daily as d
import farm_events
import test_farm_daily as base


def call(target="p2", place="Farm", key="1"):
    return dict(id=key*32, to=target, at=dict(map=place, x=12, y=12))


def pot(target="auto", key="2", x=8, place="Farm"):
    return dict(ticket=dict(id=key*32, to=target, at=dict(map=place, x=x, y=1),
                            pot=dict(x=x, y=2)), pending=False, receipt=None)


class Cooperation(unittest.TestCase):
    do = base.DailyTest.do
    wake = base.DailyTest.wake
    shop = base.DailyTest.shop
    season = base.DailyTest.season
    pack = base.DailyTest.pack
    begin = base.DailyTest.begin
    step = base.DailyTest.step

    def setUp(self):
        base.DailyTest.setUp(self)
        for row in self.rows.values():
            row["world"]["farmGate"] = [10, 10]
            row["options"]["social"] = {"emotes":["hi"]}
            for n, op in enumerate(("walk", "emote", "say"), 2000):
                row["grants"][op] = f"{n:032x}"
                row["capabilities"].append(op)
        self.crops.append(dict(x=8, y=1, water=True, harvest=False))

    def play(self, team=("p2", "p3"), **kw):
        def report(text):
            self.report.append(text)
            if "当下无可派任务" in text:
                self.frame["time"] = 2200
                self.night["due"] = True
        with patch.object(d.Night, "handle", side_effect=self.wake):
            return d.run(team, report=report, stop=self.stop, **kw)

    def block_gate(self):
        row = self.rows["p2"]
        row["map"] = self.views["p2"]["map"] = row["world"]["home"]
        row["world"]["gateBlocks"] = [
            dict(x=10, y=11, terrain="Tree"), dict(x=9, y=10, id="(O)295"),
            dict(x=11, y=10, id="(O)675"), dict(x=10, y=9),
        ]
        return row

    def test_open_inventory_before_first_check_returns_unissued_field_slot(self):
        self.crops[:] = self.crops[:1]
        r = self.begin(limit=1)
        def before_work(*args):
            self.night["blocked"] = True
            self.views["p1"]["menu"] = "GameMenu"
            return perform(*args)
        perform = r.perform
        with patch.object(r,"perform",side_effect=before_work), d.farm_ledger.recording(None) as r.book:
            self.step(r)
            self.assertFalse(self.jobs)
            self.assertEqual(r.left["p2"], 1)
            self.assertNotIn(("water",(1,1)), r.seen)
            state = d.farm_ledger.latest()
            self.assertFalse(state["uncertain"])
            self.assertEqual(state["recent"][0][-1], "deferred")
        r.book = None
        self.night["blocked"] = False
        self.views["p1"]["menu"] = None
        self.step(r,2)
        self.assertEqual([j["op"] for j in self.jobs], ["water"])

    def test_host_menu_at_final_harvest_check_does_not_stop_the_helpers_day(self):
        self.crops[:] = [dict(x=1,y=1,water=False,harvest=True), self.crops[1]]
        r = self.begin(limit=2)
        def before_send(*args, **kwargs):
            self.night["blocked"] = True
            self.views["p1"]["menu"] = "GameMenu"
            return self.work._mock_wraps(*args, **kwargs)
        self.work.side_effect = before_send
        self.step(r)
        self.assertFalse(self.jobs)
        self.assertEqual(r.left["p2"], 2)
        self.assertFalse(r.seen)
        self.assertFalse(r.missed)
        self.night["blocked"] = False
        self.views["p1"]["menu"] = None
        self.work.side_effect = None
        self.step(r,2)
        self.assertEqual([j["op"] for j in self.jobs], ["harvest","water"])

    def test_host_waters_before_submit_helper_moves_on_without_credit_or_cost(self):
        self.crops[:] = self.crops[:2]
        self.frame.update(host=dict(map="Farm", x=1, y=2), company={})
        r = self.begin(limit=1, together=True)
        def before_send(*args, **kwargs):
            self.crops.pop(0)
            self.farm["settled"] = [[1,1]]
            self.native["farmUpdated"] += 1
            self.work.side_effect = None
            return self.work._mock_wraps(*args, **kwargs)
        self.work.side_effect = before_send
        self.step(r)
        self.assertFalse(self.jobs)
        self.assertEqual(r.left["p2"], 1)
        self.assertFalse(r.missed)
        self.assertFalse(r.watered_together)
        self.assertIn(("water",(1,1)), r.seen)
        self.step(r,2)
        self.assertEqual([j["args"]["tile"] for j in self.jobs], [[2,1]])
        self.assertEqual(r.counts["p2"]["water"], 1)

    def test_empty_soil_before_first_check_does_not_credit_or_replant_host_harvest(self):
        self.crops[:] = [dict(x=1,y=1,water=False,harvest=True)]
        r = self.begin(limit=1)
        perform = r.perform
        def before_work(*args):
            self.crops.clear()
            self.farm["empty"] = [dict(x=1,y=1,wet=True)]
            self.native["farmUpdated"] += 1
            return perform(*args)
        with patch.object(r,"perform",side_effect=before_work):
            self.step(r)
        self.assertFalse(self.jobs)
        self.assertEqual(r.left["p2"], 1)
        self.assertFalse(r.counts["p2"])
        self.assertFalse(r.missed)
        self.assertIn(("sow",(1,1)), r.seen)

    def test_reserve_walk_is_taken_from_the_limit_and_never_spent_on_farming_or_models(self):
        self.frame.update(host=dict(map="Farm", x=5, y=1), company={})
        with self.assertRaises(ValueError):
            d.preview(("p2",), reserve_walk=True)
        with self.assertRaises(ValueError):
            d.preview(("p2",), together=True, reserve_walk=1)
        r = self.begin(limit=2, together=True, reserve_walk=True, free=1)
        self.assertEqual(len(r.grant["plans"]["p2"]), 1)
        self.assertIn("预留", r.grant["text"])
        with patch.object(d.farm_follow.Follow,"run",return_value=dict(status="done", text="已回")) as follow, \
                patch.object(r,"ask_idle",side_effect=AssertionError("预留项不问模型")), \
                d.farm_ledger.recording(None) as r.book:
            self.step(r,2)
            self.assertEqual([j["op"] for j in self.jobs], ["water"])
            self.assertIn("F4", d.farm_ledger.describe(d.farm_ledger.latest()))
            self.assertFalse(d.resume_preview()["plans"]["p2"])
            self.frame["company"]["follow"] = dict(id="e"*32,to="p2")
            self.step(r,2)
            self.native["farmUpdated"] += 1
            self.frame["company"]["follow"] = dict(id="f"*32,to="auto")
            self.step(r)
            follow.assert_called_once()
            self.assertEqual(r.left["p2"], 0)
            self.assertFalse(d.farm_ledger.latest()["walk_held"])
            self.assertEqual(len(self.jobs), 1)

    def test_reserved_walk_only_day_and_early_follow_keep_the_budget(self):
        self.frame.update(host=dict(map="Farm", x=5, y=1), company={})
        for limit in (1,2):
            with self.subTest(limit=limit):
                r = self.begin(limit=limit, together=True, reserve_walk=True)
                self.frame["company"]["follow"] = dict(id=str(limit)*32,to="p2")
                with patch.object(d.farm_follow.Follow,"run",return_value=dict(status="done",text="完成")):
                    self.step(r,2)
                    self.native["farmUpdated"] += 1
                    self.step(r,2)
                self.assertEqual(r.counts["p2"]["water"], limit-1)
                self.assertEqual(r.left["p2"], 0)

    def test_unknown_field_result_blocks_even_a_reserved_walk(self):
        self.frame.update(host=dict(map="Farm", x=5,y=1), company={})
        r = self.begin(limit=2, together=True, reserve_walk=True)
        self.after = lambda job, receipt: receipt["evidence"].update(actorConfirmed=False)
        self.step(r)
        self.frame["company"]["follow"] = dict(id="c"*32,to="p2")
        with patch.object(d.farm_follow.Follow,"run", side_effect=AssertionError("待核实不得再派")):
            self.step(r,2)
        self.assertIn("未核实", r.cooperation_log[-1])

    def test_f4_explains_an_unavailable_seat_once_without_issuing_a_job(self):
        self.crops.clear()
        self.frame.update(host=dict(map="Farm",x=2,y=1), company={})
        r = self.begin(together=True)
        off = self.begin()
        self.frame["company"]["follow"] = dict(id="1"*32,to="p3")
        self.step(r,3)
        self.assertEqual(len(r.cooperation_log), 1)
        self.assertIn("未选择 P3", r.cooperation_log[0])
        first = self.root / ("stardew-trio-" + "1"*32 + ".follow")
        self.assertEqual(first.read_bytes(), b"seat")
        self.frame["company"]["follow"] = dict(id="2"*32,to="p2")
        self.step(off,2)
        self.assertIn("未开启", off.cooperation_log[-1])
        second = self.root / ("stardew-trio-" + "2"*32 + ".follow")
        self.assertEqual(second.read_bytes(), b"off")
        self.frame["company"].clear()
        self.step(off)
        self.assertFalse(second.exists())
        self.frame["company"]["follow"] = dict(id="3"*32,to="p2")
        r.left["p2"] = 0
        self.step(r,3)
        self.assertEqual(len(r.cooperation_log), 2)
        self.assertIn("次数已用完", r.cooperation_log[-1])
        self.assertFalse(first.exists())
        third = self.root / ("stardew-trio-" + "3"*32 + ".follow")
        self.assertEqual(third.read_bytes(), b"limit")
        self.frame["company"].clear()
        self.step(r)
        self.assertFalse(third.exists())
        self.assertFalse(self.jobs)

    def test_f4_map_wait_changes_to_busy_then_clears_on_dispatch(self):
        self.crops.clear()
        self.frame.update(host=dict(map="Cabin", x=2, y=1), company={})
        r = self.begin(together=True)
        self.frame["company"]["follow"] = dict(id="a"*32, to="p2")
        marker = self.root / ("stardew-trio-" + "a"*32 + ".follow")
        self.step(r)
        self.assertEqual(marker.read_bytes(), b"map")
        self.frame["host"]["map"] = "Farm"
        self.rows["p2"]["phase"] = "unavailable"
        self.step(r,2)
        self.assertEqual(marker.read_bytes(), b"busy")
        self.assertEqual(len(r.cooperation_log), 2)
        self.rows["p2"]["phase"] = "ready"
        with patch.object(d.farm_follow.Follow,"run",return_value=dict(status="done",text="完成")):
            self.step(r)
        self.assertFalse(marker.exists())
        self.assertFalse(self.jobs)

    def test_goodnight_replaces_a_stale_hint_without_a_command_or_model_call(self):
        r = self.begin(("p2","p3"),together=True)
        r.advise("p2","water")
        path = r.advice_marker[0]
        r.goodnight("p3")
        self.assertEqual(path.read_bytes(),b"p3 night")
        self.assertIn("晚安",r.cooperation_log[-1])
        self.assertFalse(self.jobs)
        self.ask.assert_not_called()

    def test_crew_advice_uses_no_actions_and_limits_duplicate_or_simultaneous_messages(self):
        self.views["p2"]["worker"]["water"] = 0
        self.rows["p3"]["energy"] = 1
        r = self.begin(("p2","p3"))
        marker = self.root / ("stardew-trio-" + "b"*32 + "-" + "a"*32 + ".advice")
        with patch.object(d.time,"monotonic",return_value=800) as clock:
            self.step(r,2)
            self.assertEqual(marker.read_bytes(), b"p2 water")
            self.assertIn("水壶",r.cooperation_log[-1])
            self.assertEqual(len(r.cooperation_log),1)
            clock.return_value += 20
            self.step(r,2)
            self.assertEqual(marker.read_bytes(), b"p3 energy")
            self.assertIn("体力",r.cooperation_log[-1])
            clock.return_value += 20
            self.step(r)
            self.assertEqual(len(r.cooperation_log),2)
            self.assertFalse(marker.exists())
        self.assertFalse(self.jobs)
        self.ask.assert_not_called()
        self.assertEqual(r.left, {"p2":8,"p3":8})

    def test_crew_advice_when_refill_has_no_source_and_panel_still_works_on_io_error(self):
        self.views["p2"]["worker"].update(water=0,refill=None)
        r = self.begin(refill=True)
        with patch.object(d,"show_advice",side_effect=OSError("模拟提示不可写")) as show:
            self.step(r,2)
            show.assert_called_once()
        self.assertIn("水壶",r.cooperation_log[-1])
        self.assertEqual(r.left["p2"],8)
        self.assertFalse(self.jobs)

    def test_crew_advice_keeps_quiet_on_working_relay_and_skips_unused_plots(self):
        self.crops[:] = self.crops[:1]
        self.views["p2"]["worker"]["water"] = 0
        r = self.begin(("p2","p3"), relay=True)
        self.step(r)
        self.assertEqual([(j["op"],j["seat"]) for j in self.jobs], [("water","p3")])
        self.assertFalse(r.cooperation_log)
        self.assertFalse(list(self.root.glob("*.advice")))

    def test_crew_advice_waits_at_door_for_this_f4_only(self):
        self.crops.clear()
        self.frame.update(host=dict(map="Farm",x=4,y=1), company={})
        r = self.begin(together=True)
        self.frame["company"]["follow"] = dict(id="f"*32,to="p2")
        ready, finish = Event(), Event()
        def waiting(*args,on_wait,**kwargs):
            on_wait()
            ready.set()
            self.assertTrue(finish.wait(2))
            return dict(status="done",text="已回农场")
        with patch.object(d.farm_follow.Follow,"run", side_effect=waiting), d.ThreadPoolExecutor(1) as pool:
            try:
                r.work(pool,self.read(),False)
                self.assertTrue(ready.wait(1))
                self.frame["host"]["map"] = self.views["p1"]["map"] = "FarmHouse"
                r.work(pool,self.read(),False)
                marker, = self.root.glob("*.advice")
                self.assertEqual(marker.read_bytes(), b"p2 door "+b"f"*32)
                self.frame["company"].clear()
                r.work(pool,self.read(),False)
                self.assertFalse(marker.exists())
            finally:
                finish.set()

    def test_together_works_from_far_end_and_greets_only_after_shared_row(self):
        self.frame["host"] = dict(map="Farm", x=1, y=2)
        self.crops[:] = [dict(x=i, y=1, water=True, harvest=False) for i in (2, 3, 4, 5)]
        self.farm["settled"] = [[1,1]]
        self.rows["p2"]["options"]["social"]["emotes"].append("happy")
        r = self.begin(together=True, limit=2)
        self.frame["company"] = dict(water=dict(id="a"*32, x=1, y=1))
        def wet(job, receipt):
            if job["op"] == "water":
                self.farm["settled"].append([self.crops.pop()["x"],1])
        self.after = wet
        with patch("farm_models.ask", side_effect=AssertionError("本地同行不调模型")), \
                d.farm_ledger.recording(None) as r.book:
            self.step(r)
            self.assertEqual(self.jobs[0]["args"]["tile"], [5,1])
            self.farm["settled"].append([2,1])
            self.crops.pop(0)
            self.frame["company"]["water"] = dict(id="b"*32, x=2, y=1)
            self.step(r)
            self.assertEqual(self.jobs[1]["args"]["tile"], [4,1])
            self.rows["p2"]["tile"] = [4,2]
            self.frame["host"]["x"] = 3
            self.step(r)
            self.assertEqual(len(self.jobs), 2)
            self.crops.clear()
            self.farm["settled"].append([3,1])
            self.step(r, 2)
        self.assertEqual([j["op"] for j in self.jobs], ["water","water","emote"])
        self.assertEqual(self.jobs[-1]["args"]["data"]["text"], "happy")
        self.assertEqual(self.jobs[-1]["args"]["data"]["face"], "p1")
        self.assertEqual(r.left["p2"], 0)
        self.assertEqual(r.counts["p2"], {"water":2})
        self.assertEqual(d.farm_journal.entries(4, r.grant["actors"]),
                         [(4,"greet","-201","0"), (4,"water","-201","0")])
        self.assertIn("碰头", " ".join(self.report))

    def test_worker_only_waves_between_jobs_after_the_host_walks_up(self):
        self.frame["host"] = dict(map="Farm",x=7,y=2)
        r = self.begin(together=True,limit=2)
        self.step(r)
        self.frame["host"]["x"] = 2
        self.step(r,2)
        self.assertEqual([j["op"] for j in self.jobs],["water","emote","water"])
        self.assertEqual(self.jobs[1]["args"]["data"],{"text":"hi","face":"p1"})
        self.assertEqual(r.left["p2"],0)
        self.assertEqual(r.counts["p2"],{"water":2})
        self.frame["host"]["x"] = 7
        self.step(r)
        self.frame["host"]["x"] = 2
        self.step(r)
        self.assertEqual(len(self.jobs),3)
        self.assertNotIn("一起浇完"," ".join(self.report))
        self.assertIn("路过"," ".join(self.report))

    def test_worker_does_not_wave_if_worker_moved_or_host_left_before_sending(self):
        self.frame["host"] = dict(map="Farm",x=7,y=2)
        r = self.begin(together=True)
        self.step(r)
        self.rows["p2"]["tile"] = [6,1]
        self.step(r)
        self.assertNotIn("emote",[j["op"] for j in self.jobs])
        self.frame["host"]["x"] = 2
        self.step(r)
        self.frame["host"]["x"] = 6
        send = r.free_action
        def leave(*args,**kw):
            self.frame["host"]["x"] = 9
            return send(*args,**kw)
        with patch.object(r,"free_action",side_effect=leave):
            self.step(r)
        self.assertNotIn("emote",[j["op"] for j in self.jobs])

    def together_record(self):
        self.frame.update(host=dict(map="Farm",x=1,y=2),company={})
        self.crops[:] = [dict(x=i,y=1,water=True,harvest=False) for i in (2,3,4)]
        self.farm["settled"] = [[1,1]]
        self.farm["plants"] = [[i,1,str(i)*32] for i in (1,2,3,4)]
        r = self.begin(together=True)
        self.frame["company"]["water"] = dict(id="b"*32,x=1,y=1,plant="1"*32)
        self.after = lambda job,receipt: receipt["evidence"].update(plant=str(job["args"]["tile"][0])*32)
        with d.farm_ledger.recording(None) as r.book:
            self.step(r)
        self.assertEqual(self.jobs[-1]["args"]["tile"],[4,1])
        self.jobs.clear()
        self.night["due"] = True
        self.frame["time"] = 2200
        self.wake(self.frame)
        self.frame["company"] = {}
        self.frame["time"] = 940
        self.crops[:] = [dict(x=i,y=1,water=False,harvest=True,produce="(O)24") for i in (1,2,3,4)]
        self.farm["settled"] = []
        return self.begin(together=True)

    def test_together_reaps_far_end_only_after_host_and_original_row_both_confirm(self):
        r = self.together_record()
        with d.farm_ledger.recording(None) as r.book:
            self.step(r)
            self.assertFalse(self.jobs)
            self.assertIn("今天能收"," ".join(self.report))
            self.frame["company"]["harvest"] = dict(id="c"*32,x=1,y=1,plant="1"*32)
            self.crops.pop(0)
            self.farm["plants"].pop(0)
            self.step(r)
            self.assertEqual(self.jobs[-1]["args"]["tile"],[4,1])
            self.assertEqual(d.farm_journal.entries(5,r.grant["actors"])[0],(5,"picked","-201","0",4))
            self.frame["host"]["x"] = 2
            self.rows["p2"]["tile"] = [3,2]
            self.step(r)
            self.assertEqual(self.jobs[-1]["op"],"emote")
            self.assertEqual(self.jobs[-1]["args"]["data"]["face"],"p1")
            self.assertEqual(r.left["p2"],7)
            self.assertNotIn("greet",[e[1] for e in d.farm_journal.entries(5,r.grant["actors"])])

    def test_ripe_row_is_not_held_after_timeout_or_repeat(self):
        r = self.together_record()
        with d.farm_ledger.recording(None) as r.book, patch("time.monotonic",return_value=100) as clock:
            self.step(r)
            self.assertFalse(self.jobs)
            clock.return_value = 120
            self.step(r)
            self.assertEqual(self.jobs[-1]["op"],"harvest")
            self.assertNotIn("picked",[e[1] for e in d.farm_journal.entries(5,r.grant["actors"])])
            self.assertEqual(sum("今天能收" in x for x in self.report),1)

    def test_harvest_wrong_plant_receipt_does_not_invent_shared_memory(self):
        r = self.together_record()
        self.frame["company"]["harvest"] = dict(id="c"*32,x=1,y=1,plant="1"*32)
        self.crops.pop(0)
        self.farm["plants"].pop(0)
        self.after = lambda job,receipt: receipt["evidence"].update(plant="9"*32)
        with d.farm_ledger.recording(None) as r.book:
            self.step(r)
            self.assertEqual(r.counts["p2"]["harvest"],1)
            self.assertEqual(d.farm_journal.entries(5,r.grant["actors"]),[(4,"water","-201","0")])

    def test_split_screen_pick_waits_for_positive_empty_soil_on_a_fresh_farm(self):
        r = self.together_record()
        self.frame["company"]["harvest"] = dict(id="c"*32,x=1,y=1,plant="1"*32)
        self.crops.pop(0)
        self.farm["plants"].pop(0)
        self.after = lambda *_: None
        with d.farm_ledger.recording(None) as r.book:
            self.step(r)
            self.assertTrue(r.await_plants)
            self.farm["plants"].pop()
            self.crops.pop()
            r.check_plants(self.frame)
            self.assertTrue(r.await_plants)
            self.farm["empty"] = [dict(x=4,y=1)]
            self.native["farmUpdated"] += 1
            r.check_plants(self.frame)
            self.assertFalse(r.await_plants)
            self.assertEqual(d.farm_journal.entries(5,r.grant["actors"])[0],(5,"picked","-201","0",4))

    def test_watering_signal_arrives_before_farm_survey_without_wasting_a_slot(self):
        self.frame["host"] = dict(map="Farm", x=1, y=2)
        self.crops[:] = self.crops[:1]
        r = self.begin(together=True)
        self.frame["company"] = dict(water=dict(id="a"*32, x=1, y=1))
        self.step(r)
        self.assertFalse(self.jobs)
        self.assertEqual(r.left["p2"], 8)
        self.assertNotIn(("water",(1,1)), r.seen)

    def test_journal_only_credits_actual_relay_in_the_right_direction(self):
        self.crops[:] = self.crops[:1]
        self.result = lambda job: "remaining" if job["seat"] == "p2" else "done"
        r = self.begin(("p2", "p3"), relay=True)
        with d.farm_ledger.recording(None) as r.book:
            self.step(r)
            self.assertEqual(d.farm_journal.entries(4, r.grant["actors"]), [])
            self.step(r, 2)
            self.assertEqual(d.farm_journal.entries(4, r.grant["actors"]), [(4,"relay","-202","-201")])
            path = self.root / f"stardew-trio-{r.session}.journal"
            self.assertEqual(path.read_bytes(), b"4 relay -202 -201\n")

    def test_water_together_respects_gaps_and_skipped_tiles(self):
        self.frame["host"] = dict(map="Farm", x=1, y=2)
        self.crops[:] = [dict(x=i, y=1, water=True, harvest=False) for i in (2,3,5)]
        self.farm["settled"] = [[1,1]]
        r = self.begin(together=True, limit=1)
        self.frame["company"] = dict(water=dict(id="a"*32, x=1, y=1))
        self.result = lambda j: "skipped"
        self.step(r)
        self.assertEqual(self.jobs[0]["args"]["tile"], [3,1])
        self.crops.clear()
        self.farm["settled"].extend([[2,1],[3,1]])
        self.step(r)
        self.assertEqual(len(self.jobs), 1)

    def test_follow_local_picks_a_free_seat_once_and_waits_for_fresh_farm(self):
        self.frame["host"] = dict(map="Farm", x=5, y=2)
        self.frame["company"] = dict(follow=dict(id="a"*32, to="auto"))
        self.crops.clear()
        r = self.begin(("p2","p3"), together=True, fish_along=True)
        def done(order, read, team, *, fish, report, on_wait):
            self.assertTrue(fish)
            self.assertEqual(read()["company"]["follow"], order.ticket)
            self.assertEqual(team, r.manual)
            return dict(status="done", text="回到出发处")
        with patch.object(d.farm_follow.Follow, "run", autospec=True, side_effect=done) as run:
            self.step(r)
            run.assert_not_called()
            self.frame["company"]["follow"] = dict(id="b"*32, to="auto")
            self.step(r,2)
            self.assertEqual([q.args[0].seat for q in run.call_args_list], ["p3"])
            self.assertEqual(r.left, {"p2":8,"p3":7})
            self.crops.append(dict(x=7,y=1,water=True,harvest=False))
            self.step(r)
            self.assertFalse(self.jobs)
            self.native["farmUpdated"] += 1
            self.step(r)
            self.assertEqual([j["seat"] for j in self.jobs], ["p3"])
            self.frame["company"]["follow"] = dict(id="c"*32, to="p2")
            self.step(r)
            self.assertEqual(run.call_args.args[0].seat, "p2")
            self.assertEqual(run.call_count, 2)

    def test_follow_opt_in_and_uncertain_seat_does_not_resume(self):
        self.frame["host"] = dict(map="Farm", x=1, y=1)
        self.crops.clear()
        with self.assertRaises(ValueError):
            d.preview(("p2",), fish_along=True)
        ordinary = self.begin()
        r = self.begin(together=True)
        self.frame["company"] = dict(follow=dict(id="c"*32, to="p2"))
        with patch.object(d.farm_follow.Follow, "run", return_value=dict(status="unknown", text="核对")) as run:
            self.step(ordinary)
            run.assert_not_called()
            with d.farm_ledger.recording(None) as r.book:
                self.step(r)
                self.frame["company"]["follow"] = dict(id="f"*32, to="p2")
                self.step(r)
                self.assertEqual(run.call_count, 1)
                self.assertIn("p2", r.needs_review)
                self.assertFalse(d.resume_preview()["options"]["together"])

    def test_follow_meeting_returns_resumes_farm_and_recounts_only_next_day(self):
        self.frame.update(host=dict(map="Farm",x=4,y=4), company={})
        self.crops[:] = self.crops[:1]
        r = self.begin(together=True)
        self.views["p1"]["map"] = self.frame["host"]["map"] = "Forest"
        self.frame["company"]["follow"] = dict(id="c"*32, to="p2")
        def on_tick(seconds):
            self.assertLess(tick.call_count, 10)
            if any("跟上房主" in line for line in self.report):
                self.frame["company"].clear()
        with patch("time.sleep", side_effect=on_tick) as tick, d.farm_ledger.recording(None) as r.book:
            self.step(r,2)
            self.assertEqual([j["args"]["map"] for j in self.jobs], ["Forest","Farm"])
            self.assertEqual(self.rows["p2"]["tile"], [1,1])
            self.native["farmUpdated"] += 1
            self.step(r)
            self.assertEqual([j["op"] for j in self.jobs], ["travel","travel","water"])
            self.assertIn((4,"p2","follow","Forest","done"), d.farm_ledger.latest()["recent"])
            self.assertEqual(d.farm_journal.entries(4, r.grant["actors"]), [(4,"follow","-201","0")])
            self.assertNotIn("昨天", " ".join(self.report))
        self.night["due"] = True
        self.frame["time"] = 2200
        self.wake(self.frame)
        tomorrow = self.begin(together=True)
        self.assertIn("昨天你们一起去过森林", " ".join(tomorrow.cooperation_log))

    def test_f4_from_cabin_with_no_field_work_leaves_once_and_obeys_withdrawal(self):
        self.frame["host"] = dict(map="Farm", x=1, y=1)
        self.crops.clear()
        row = self.rows["p2"]
        row["map"] = self.views["p2"]["map"] = row["world"]["home"]
        r = self.begin(together=True)
        self.frame["company"] = dict(follow=dict(id="a"*32, to="p2"))
        with patch.object(d.farm_follow.Follow, "run", return_value=dict(status="done", text="归位")) as run:
            self.step(r)
            self.assertEqual([j["op"] for j in self.jobs], ["travel"])
            self.assertEqual(row["tile"], row["world"]["farmGate"])
            self.frame["company"].clear()
            self.step(r)
            run.assert_not_called()
            self.frame["company"]["follow"] = dict(id="b"*32, to="p2")
            self.step(r)
            run.assert_called_once()
            self.assertEqual(r.left["p2"], 7)

    def fishing_day(self):
        self.crops.clear()
        self.native["host"]["weather"] = "Rain"
        self.frame.update(time=1020, host=dict(map="Farm",x=2,y=1))
        self.frame["routine"]["paths"] = dict(width=10, height=6, day=4, started=999000, updated=999500,
            cells="."*60, shores=[[2,1],[3,1],[6,1]])
        rod = base.item(3, "(T)FishingRod", 1, "rod")
        rod["type"] = "StardewValley.Tools.FishingRod"
        self.pack("p2", rod)
        self.rows["p2"]["grants"]["fish"] = "e"*32
        self.rows["p2"]["capabilities"].append("fish")
        return self.begin(together=True, fish_along=True)

    def shore_pair(self):
        self.fishing_day()
        self.rows["p3"]["tile"] = [4,1]
        r = self.begin(("p2","p3"), together=True, fish_along=True, reserve_walk=True)
        angler = self.rows["p2"]
        receipt = dict(request="d"*32, seq=2, op="fish", status="running", seat="p2",
                       farmer=angler["farmer"], manual=0, session=self.control["session"],
                       save=self.frame["save"], day=4, routine=self.frame["routine"]["id"])
        self.views["p2"].update(busy=True, menu="BobberBar")
        angler.update(phase="busy", tile=[3,1], active=receipt, menu="BobberBar",
                      nextSeq=3, grants={}, capabilities=[])
        r.active["p2"] = Future(), dict(action="rain_fish", tile=[3,1])
        return r

    def past_cast(self):
        self.fishing_day()
        with d.farm_ledger.recording(None) as old:
            old.save(dict(day=1,farmers={"p2":"-201"}),event=farm_events.Event("cast","p2"))
        return self.begin(("p2","p3"),together=True,fish_along=True,reserve_walk=True)

    def test_rain_invitation_only_accepted_via_fresh_f4_same_companion(self):
        r = self.past_cast()
        self.frame["host"]["x"] = 6
        with d.farm_ledger.recording(None) as r.book, patch.object(d.farm_follow.Follow,"run",autospec=True,
                return_value=dict(status="done",fished=True,text="回来了")) as follow:
            self.step(r,2)
            self.assertFalse(self.jobs)
            self.assertEqual(r.left["p2"],7)
            self.assertIn("p2",r.walk_held)
            self.assertIn("一起钓鱼", " ".join(self.report))
            self.frame["company"] = dict(follow=dict(id="6"*32,to="auto"))
            self.step(r)
            self.assertEqual(follow.call_args.args[0].seat,"p2")
            self.assertNotIn("p2",r.walk_held)
            self.assertEqual(d.farm_journal.entries(4,r.grant["actors"])[0],(4,"rainfish","-201","0",1))
            self.ask.assert_not_called()

    def test_no_rain_story_for_directed_other_follow_or_no_cast(self):
        r = self.past_cast()
        with d.farm_ledger.recording(None) as r.book, patch.object(d.farm_follow.Follow,"run",autospec=True,
                return_value=dict(status="done",text="回来了")) as follow:
            self.step(r)
            self.frame["company"] = dict(follow=dict(id="7"*32,to="p3"))
            with patch("farm_permissions._send", return_value={"status":"completed"}):
                self.step(r)
            self.assertEqual(follow.call_args.args[0].seat,"p3")
            self.assertFalse(d.farm_journal.entries(4,r.grant["actors"]))

    def old_friends(self,distance=2):
        self.crops.clear()
        self.rows["p3"]["tile"] = [1+distance,1]
        self.frame.update(bags=[dict(name=p["name"]) for p in self.views.values()],
                          host=dict(map="Farm",x=8,y=5))
        self.frame["routine"]["paths"] = dict(width=10,height=6,day=4,started=999000,updated=999500,
                                               cells="."*60,shores=[])
        with d.farm_ledger.recording(None) as old:
            for day in range(4):
                old.save(dict(day=day,farmers={}),roster=("-201","-202") if not day else ("-201",))
        return self.begin(("p2","p3"),together=True,reserve_walk=True)

    def test_welcome_happens_once_after_three_absent_days(self):
        r = self.old_friends()
        with d.farm_ledger.recording(None) as r.book:
            self.step(r,2)
            self.assertEqual([j["op"] for j in self.jobs],["emote"])
            self.assertEqual(self.jobs[0]["args"]["data"]["text"],"hi")
            self.assertEqual(self.jobs[0]["args"]["data"]["face"],"p3")
            self.assertEqual(r.left,{"p2":6,"p3":7})
            self.assertEqual(r.walk_held,{"p2","p3"})
            self.assertEqual(d.farm_journal.entries(4,r.grant["actors"]),[(4,"welcome","-201","-202",0)])
            self.assertIn("欢迎"," ".join(self.report))

    def test_reunion_may_walk_a_few_steps_but_a_call_prevents_the_wave(self):
        r = self.old_friends(distance=4)
        def interrupt(job,receipt):
            if job["op"]=="walk":
                self.frame["help"] = call()
        self.after = interrupt
        with d.farm_ledger.recording(None) as r.book:
            self.step(r)
            self.assertEqual([j["op"] for j in self.jobs],["walk"])
            self.assertEqual(r.left["p2"],6)
            self.assertFalse(d.farm_journal.entries(4,r.grant["actors"]))

    def test_shore_wave_once_in_live_gameplay_without_model_or_reserved_walk(self):
        r = self.shore_pair()
        left = r.left["p3"]
        with patch("farm_models.ask", side_effect=AssertionError("岸边碰头不调用模型")), \
                d.farm_ledger.recording(None) as r.book:
            for _ in range(2):
                with ThreadPoolExecutor(1) as pool:
                    r.work(pool, deepcopy(self.frame), False)
                r.collect()
            self.assertEqual([j["op"] for j in self.jobs], ["emote"])
            self.assertEqual(self.jobs[0]["args"]["data"]["text"], "hi")
            self.assertEqual(self.jobs[0]["args"]["data"]["face"], "p2")
            self.assertEqual(r.left["p3"], left-1)
            self.assertIn("p3",r.walk_held)
            self.assertIn("岸边", " ".join(self.report))
            self.assertEqual(d.farm_journal.entries(4,r.grant["actors"]), [])

    def test_shore_wave_backs_off_if_the_cast_ended_or_work_is_waiting(self):
        r = self.shore_pair()
        left = r.left["p3"]
        queued = deepcopy(self.frame)
        self.rows["p2"]["active"]["request"] = "c"*32
        with ThreadPoolExecutor(1) as pool:
            r.free_time(pool, queued, {"p3":[dict(action="water")]})
            self.assertNotIn("p3", r.active)
            r.free_time(pool, queued, {"p3":[]})
            self.assertIn("p3", r.active)
        r.collect()
        self.assertFalse(self.jobs)
        self.assertEqual(r.left["p3"],left)
        self.assertNotIn("一起浇完", " ".join(self.report))

    def test_rain_fishing_walks_to_free_shore_once_without_model(self):
        r = self.fishing_day()
        with patch("farm_models.ask", side_effect=AssertionError("本地雨天钓鱼不调模型")), \
                patch("farm_permissions._send", return_value={"status":"completed"}) as cast:
            self.step(r)
            self.assertEqual([j["op"] for j in self.jobs], ["walk"])
            self.assertEqual(self.rows["p2"]["tile"], [3,1])
            self.assertEqual(cast.call_args.args[2:4], ("fish", [3,1]))
            self.assertEqual(cast.call_args.kwargs["data"], dict(amount=1,slot=3,stamp="rod"))
            self.assertEqual(r.left["p2"], 7)
            self.step(r)
            self.native["farmUpdated"] += 1
            self.step(r)
            cast.assert_called_once()

    def test_rain_fishing_checks_permission_weather_and_shore_after_walking(self):
        r = self.fishing_day()
        with patch("farm_permissions._send") as cast:
            self.step(self.begin(together=True))
            self.native["host"]["weather"] = "GreenRain"
            self.step(r)
            self.native["host"]["weather"] = "Storm"
            self.frame["routine"]["paths"]["shores"] = [[2,1],[6,1]]
            r.paths = None
            self.step(r)
            self.assertFalse(self.jobs)
            self.assertEqual(r.left["p2"], 8)
            self.frame["routine"]["paths"]["shores"].append([3,1])
            r.paths = None
            self.after = lambda j, receipt: self.native["host"].update(weather="Sun")
            self.step(r)
            self.assertEqual(len(self.jobs), 1)
            cast.assert_not_called()

    def test_rain_fishing_withdraws_if_a_help_call_arrives_on_the_way(self):
        r = self.fishing_day()
        self.after = lambda *_: self.frame.update(help=call())
        with patch("farm_permissions._send") as cast:
            self.step(r)
            self.assertEqual([j["op"] for j in self.jobs], ["walk"])
            cast.assert_not_called()

    def test_rain_waits_for_lunch_before_spending_invitation_budget(self):
        self.native["host"]["weather"] = "Rain"
        r = self.outing("invite:Saloon", "join:Saloon")
        self.step(r)
        self.assertIsNone(r.invite)
        self.assertEqual(r.free_left, {"p2":1,"p3":1})
        self.frame["time"] = 1200
        self.step(r)
        self.assertIn("invite:Saloon", r.invite.question()[1])
        r.invite.reply.result(timeout=1)

    def test_idle_pair_can_leave_their_cabins_on_a_rainy_no_work_day(self):
        self.crops.clear()
        for seat, row in self.rows.items():
            row["map"] = self.views[seat]["map"] = row["world"]["home"]
        self.native["host"]["weather"] = "Rain"
        self.frame.update(time=1020)
        r = self.begin(("p2","p3"), free=1, explore=True)
        with patch("farm_models.ask", return_value=({"choice":"wait","text":""}, "")) as ask:
            self.step(r)
            ask.assert_not_called()
            self.frame["time"] = 1200
            self.step(r)
            self.assertCountEqual([j["op"] for j in self.jobs], ["travel","travel"])
            self.step(r)
            r.invite.reply.result(timeout=1)
            ask.assert_called_once()
        self.assertEqual(r.left, {"p2":8,"p3":8})

    def test_orders_only_new_selected_unreported_and_one_per_seat(self):
        self.frame["orders"] = [pot("p2", "a")]
        r = self.begin(("p2", "p3"), pots=True)
        self.frame["orders"].extend([pot("p4", "c"), dict(pot("p3", "d"), pending=True),
                                     dict(pot("p2", "e"), receipt={"id":"e"*32, "seat":"p2"}),
                                     pot("auto", "1", 2), pot("p2", "2", 3)])
        self.frame["help"] = self.frame["orders"][-1]["ticket"]
        seen = []
        def tend(seat, ticket, current, read):
            self.assertTrue(current())
            self.assertEqual(self.rows[seat]["tile"], [ticket["at"]["x"], 1])
            seen.append((seat, ticket["id"][0]))
            return dict(status="reported", text="原版回执")
        with patch("farm_pot_order.tend", side_effect=tend), d.farm_ledger.recording(None) as r.book:
            self.step(r)
            self.assertCountEqual(seen, [("p2","2"),("p3","1")])
            self.assertEqual(r.left, {"p2":8, "p3":8})
            self.assertEqual([j[-1] for j in d.farm_ledger.latest()["recent"]], ["reported"]*2)
            self.step(r, 2)
            self.assertEqual(len(seen), 2)
            self.assertTrue(all(j["team"]=={"p2":0,"p3":0} for j in self.jobs))

    def test_pot_auto_chooses_near_seat_and_rechecks_exact_shore(self):
        r = self.begin(("p2","p3"), pots=True)
        self.frame["orders"] = [pot()]
        def displace(job, receipt):
            if job["op"]=="emote":
                self.rows[job["seat"]]["tile"] = [8,3]
        self.after = displace
        with patch("farm_pot_order.tend") as tend:
            self.step(r)
        self.assertEqual([j["seat"] for j in self.jobs if j["op"]=="emote"], ["p3"])
        tend.assert_not_called()
        self.assertTrue(any(j["seat"]=="p2" and j["op"]=="water" for j in self.jobs))

    def test_pot_owner_wins_even_when_farther_or_the_host_has_left_the_map(self):
        owner = self.rows["p2"]["farmer"]
        self.frame["orders"] = [dict(pot("auto","a"), owner=owner),
                                dict(pot("p3","b",3), owner=owner)]
        self.frame["host"] = dict(map="Beach", x=1, y=2)
        calls = d.farm_arrival.Calls({}, pots=True)
        self.assertEqual(calls.assign(self.frame, ["p2","p3"]), [("p2",self.frame["orders"][0]["ticket"])])
        self.frame["orders"] = [dict(pot("auto","c"), owner="0", pending=True)]
        self.assertFalse(calls.assign(self.frame, ["p3"]))
        self.frame["orders"][0]["pending"] = False
        self.assertFalse(calls.assign(self.frame, ["p3"]))

    def test_blocked_idle_activity_does_not_discard_remaining_work(self):
        self.crops.clear()
        r = self.begin(free=1, limit=2)
        with patch("farm_models.ask", return_value=({"choice":"emote:hi","text":""}, "")):
            self.step(r)
            r.idle_pending["p2"][1].result(timeout=1)
            with patch("farm_permissions._send", return_value=dict(status="blocked", reason="unavailable")):
                self.step(r)
        self.assertEqual(r.left["p2"], 1)
        self.crops.append(dict(x=1,y=1,water=True,harvest=False))
        self.step(r)
        self.assertEqual([j["op"] for j in self.jobs], ["water"])

    def test_pot_receipt_is_not_replayed_or_counted_as_harvest(self):
        self.crops.clear()
        r = self.begin(pots=True)
        self.frame["orders"] = [pot("p2","a",3,"Beach")]
        name = self.root / ("stardew-trio-" + "a"*32 + "-p2.ready")
        def receive(_):
            self.assertTrue(name.exists())
            self.frame["orders"][0]["receipt"] = dict(id="a"*32, seat="p2", text="没有鱼饵")
        with patch("farm_pot_order.time.sleep", side_effect=receive), d.farm_ledger.recording(None) as r.book:
            self.step(r, 3)
        self.assertFalse(name.exists())
        self.assertEqual([(j["op"],j["args"]["map"]) for j in self.jobs],
                         [("travel","Beach"), ("emote","Beach"), ("travel","Farm")])
        self.assertFalse(r.counts["p2"])
        self.assertIn("没有鱼饵", " ".join(self.report))

    def test_pots_off_by_default_and_idle_never_calls_without_consent(self):
        self.crops.clear()
        r = self.begin()
        self.frame["orders"] = [pot("p2")]
        with patch("farm_pot_order.tend") as tend, patch("farm_models.ask") as ask:
            self.step(r, 2)
        tend.assert_not_called()
        ask.assert_not_called()
        self.assertEqual(self.jobs, [])

    def test_shared_pot_or_shore_locked_until_the_previous_worker_returns(self):
        calls = d.farm_arrival.Calls({}, pots=True)
        first, change, next_order = pot("p2"), pot("p3","3"), pot("p3","4",7)
        self.frame["orders"] = [change, next_order]
        results = calls.assign(self.frame, ["p3"], occupied=[first["ticket"]])
        self.assertEqual(results, [("p3", next_order["ticket"])])
        self.assertEqual(calls.assign(self.frame, ["p3"]), [("p3", change["ticket"])])

    def test_recall_hints_opt_in_no_new_calls_and_no_identifiers(self):
        self.crops.clear()
        with d.farm_ledger.recording(None) as old:
            old.save(dict(day=1,farmers={"p2":"-201"}),memory=("cast","p2",None))
        with self.assertRaises(ValueError):
            self.begin(recall=True)
        for enabled in (True,False):
            r = self.begin(free=1,recall=enabled)
            with patch("farm_models.ask",return_value=({"choice":"wait","text":""},"")) as ask, \
                    d.farm_ledger.recording(None) as r.book:
                self.step(r)
                r.idle_pending["p2"][1].result(timeout=1)
                self.step(r)
                self.assertEqual(ask.call_count,1)
                prompt = ask.call_args.args[1]
                self.assertEqual("一起钓过鱼" in prompt,enabled)
                for private in ("-201",self.frame["routine"]["id"],"Cabin_","第 2 天"):
                    self.assertNotIn(private,prompt)
                self.assertFalse(self.jobs)
                self.assertFalse(d.resume_preview()["options"]["recall"])

    def test_idle_choice_is_bounded_deferred_and_uses_team_authority(self):
        self.crops.clear()
        with patch("farm_models.ask", return_value=({"choice":"emote:hi","text":""}, "")) as ask:
            r = self.begin(("p2","p3"), free=1, limit=2)
            self.assertFalse(ask.called)
            with d.farm_ledger.recording(None) as r.book:
                self.step(r)
                for _, future in r.idle_pending.values():
                    future.result(timeout=1)
                self.step(r, 3)
                state = d.farm_ledger.latest()
                self.assertEqual(state["free_left"], {"p2":0,"p3":0})
                self.assertEqual(d.resume_preview()["options"]["free"], 0)
        self.assertEqual(ask.call_count, 2)
        self.assertCountEqual([(j["seat"], j["op"]) for j in self.jobs], [("p2","emote"),("p3","emote")])
        self.assertTrue(all(j["team"]=={"p2":0,"p3":0} for j in self.jobs))
        self.assertEqual(r.left, {"p2":1,"p3":1})
        for request in ask.call_args_list:
            self.assertNotIn("Cabin_", request.args[1])
            self.assertNotIn(self.frame["routine"]["id"], request.args[1])

    def test_new_call_beats_slow_idle_reply_without_charging_twice(self):
        self.crops.clear()
        release = Event()
        def slow(*args):
            release.wait(2)
            return {"choice":"emote:hi","text":""}, ""
        with patch("farm_models.ask", side_effect=slow) as ask:
            r = self.begin(free=1)
            self.step(r)
            _, reply = r.idle_pending["p2"]
            self.frame["help"] = call()
            try:
                self.step(r)
                self.assertEqual([j["op"] for j in self.jobs], ["walk","emote"])
            finally:
                release.set()
            reply.result(timeout=1)
            self.native["farmUpdated"] += 1
            self.step(r, 2)
            self.assertEqual(ask.call_count, 1)
            self.assertEqual(len(self.jobs), 2)

    def outing(self, *answers, team=("p2","p3")):
        self.crops.clear()
        self.events = []
        self.after = self.landing
        self.outing_ask = self.enterContext(patch(
            "farm_models.ask", side_effect=[({"choice":x, "text":""}, "") for x in answers]))
        r = self.begin(team, free=1, explore=True, limit=2)
        r.report_event = self.events.append
        return r

    def landing(self, job, receipt):
        if job["args"].get("data", {}).get("enterOnly"):
            tile = [14, 8]
            receipt["evidence"].update(enterOnly=True, actualTile=tile, stepAside=[14,9])
            self.rows[job["seat"]]["tile"] = tile

    def invite_pair(self, r):
        self.step(r)
        r.invite.reply.result(timeout=1)
        self.step(r)
        r.invite.reply.result(timeout=1)
        self.assertFalse(self.jobs)

    def test_outing_requires_opt_in_two_people_and_budget(self):
        for seats, free in [(("p2",), 1), (("p2","p3"), 0)]:
            with self.assertRaises(ValueError):
                d.preview(seats, explore=True, free=free)
        self.assertFalse(d.preview(("p2","p3"), free=1)["options"]["explore"])

    def test_outing_meet_then_verify_each_return_and_leave_one_report(self):
        r = self.outing("invite:Forest", "join:Forest")
        self.assertFalse(self.outing_ask.called)
        with d.farm_ledger.recording(None) as r.book:
            self.invite_pair(r)
            self.step(r, 2)
            self.assertEqual(d.farm_journal.entries(4, r.grant["actors"]), [(4,"Forest","-202","-201")])
            state = d.farm_ledger.latest()
            self.assertEqual(state["free_left"], {"p2":0, "p3":0})
            self.assertEqual(state["uncertain"], [])
            self.assertFalse(d.resume_preview()["options"]["explore"])
        self.assertEqual([c.args[0] for c in self.outing_ask.call_args_list], ["p2","p3"])
        self.assertIn("森林", self.outing_ask.call_args_list[1].args[1])
        for request in self.outing_ask.call_args_list:
            for secret in ("Cabin_", self.frame["routine"]["id"], "-201"):
                self.assertNotIn(secret, request.args[1])
        self.assertEqual(r.left, {"p2":1, "p3":1})
        self.assertEqual([(j["seat"],j["op"],j["args"]["tile"]) for j in self.jobs[:3]],
                         [("p2","travel",[1,1]), ("p2","walk",[14,9]), ("p3","travel",[14,8])])
        self.assertEqual([j["outing"]["step"] for j in self.jobs],
                         ["lead","aside","join","greet","greet","return","return"])
        self.assertEqual([j["args"]["data"]["face"] for j in self.jobs if j["op"]=="emote"],["p3","p2"])
        self.assertEqual(len({j["outing"]["id"] for j in self.jobs}), 1)
        for job in self.jobs:
            self.assertEqual(job["outing"], dict(id=self.jobs[0]["outing"]["id"], leader="p2", guest="p3",
                                                  destination="Forest", step=job["outing"]["step"]))
            self.assertNotIn("helpId", job)
        for s, tile in [("p2",[1,1]), ("p3",[6,1])]:
            moves = [j for j in self.jobs if j["seat"] == s]
            self.assertEqual([(j["op"],j["args"]["map"]) for j in moves],
                             [("travel","Forest")] + ([("walk","Forest")] if s=="p2" else [])
                             + [("emote","Forest"), ("travel","Farm")])
            self.assertEqual(bool(moves[0]["args"].get("data", {}).get("enterOnly")), s=="p2")
            self.assertEqual(moves[-1]["args"]["tile"], tile)
            self.assertTrue(all(j["team"] == r.manual for j in moves))
        self.assertEqual({(e["day"],e["kind"]) for e in self.events}, {(4,"outing")})
        for text in ("P2", "邀请", "P3", "应邀", "森林", "让开入口", "打了招呼", "都已回到农场"):
            self.assertIn(text, self.events[-1]["body"])
        self.assertTrue(any("让开入口" in e["body"] and "回到农场" not in e["body"] for e in self.events))

    def test_outing_decline_costs_only_model_calls(self):
        r = self.outing("invite:Town", "wait")
        self.invite_pair(r)
        self.step(r, 2)
        self.assertEqual(self.outing_ask.call_count, 2)
        self.assertFalse(self.jobs)
        self.assertEqual(r.left, {"p2":2,"p3":2})
        self.assertIn("婉拒", self.events[-1]["body"])

    def test_outing_new_help_invalidates_acceptance(self):
        r = self.outing("invite:Town", "join:Town")
        self.invite_pair(r)
        self.frame["help"] = call()
        self.step(r, 2)
        self.assertEqual([j["op"] for j in self.jobs], ["walk", "emote"])
        self.assertIsNone(r.invite)
        self.assertIn("取消", [e for e in self.events if e["kind"]=="outing"][-1]["body"])
        self.assertIn("到求助点", [e for e in self.events if e["kind"]=="cooperation"][-1]["body"])

    def test_outing_unverified_landing_never_gets_greeting_or_blind_return(self):
        r = self.outing("invite:BusStop", "join:BusStop")
        def mismatch(job, receipt):
            self.landing(job, receipt)
            if job["seat"] == "p3":
                self.rows["p3"]["tile"] = [99,99]
        self.after = mismatch
        with d.farm_ledger.recording(None) as r.book:
            self.invite_pair(r)
            self.step(r)
            self.assertEqual([x[1] for x in d.farm_ledger.latest()["uncertain"]], ["p3"])
            self.assertEqual(d.farm_journal.entries(4, r.grant["actors"]), [])
        self.assertEqual([j["op"] for j in self.jobs if j["seat"]=="p3"], ["travel"])
        self.assertEqual([j["args"]["map"] for j in self.jobs if j["seat"]=="p2"], ["BusStop","BusStop","Farm"])
        self.assertIn("请接管", self.events[-1]["body"])
        self.assertNotIn("都已回到农场", self.events[-1]["body"])
        self.frame["help"] = call("p3")
        self.step(r)
        self.assertEqual([j["op"] for j in self.jobs if j["seat"]=="p3"], ["travel"])

    def test_outing_no_safe_step_means_guest_stays_on_farm(self):
        r = self.outing("invite:Forest", "join:Forest")
        def blocked(job, receipt):
            self.landing(job, receipt)
            receipt["evidence"]["stepAside"] = [100,200]
        self.after = blocked
        self.invite_pair(r)
        self.step(r)
        self.assertEqual([(j["seat"],j["args"]["map"]) for j in self.jobs],
                         [("p2","Forest"),("p2","Farm")])
        self.assertIn("未出发", self.events[-1]["body"])
        self.assertEqual(r.left["p3"], 2)

    def test_outing_revoked_after_landing_no_followup_input(self):
        r = self.outing("invite:Town", "join:Town")
        def revoke(job, receipt):
            self.landing(job, receipt)
            self.frame["routine"]["id"] = "d"*32
        self.after = revoke
        self.invite_pair(r)
        self.step(r)
        self.assertEqual([(j["seat"], j["op"]) for j in self.jobs], [("p2","travel")])
        self.assertIn("请接管", self.events[-1]["body"])

    def test_outing_clear_refusal_of_optional_emote_still_returns(self):
        r = self.outing("invite:Town", "join:Town")
        def refusal(job, receipt):
            self.landing(job, receipt)
            if job["op"] == "emote":
                receipt.update(status="blocked", reason="invalid_emote", outcome="unknown")
        self.after = refusal
        self.invite_pair(r)
        self.step(r)
        self.assertEqual([self.rows[s]["map"] for s in r.team], ["Farm", "Farm"])
        self.assertIn("都已回到农场", self.events[-1]["body"])
        self.assertNotIn("打了招呼", self.events[-1]["body"])

    def test_outing_changed_order_before_guest_departure_brings_leader_back(self):
        r = self.outing("invite:Town", "join:Town")
        def new_call(job, receipt):
            self.landing(job, receipt)
            if job["op"] == "walk":
                self.frame["help"] = call("p3")
        self.after = new_call
        self.invite_pair(r)
        self.step(r)
        self.assertEqual([(j["seat"], j["op"]) for j in self.jobs],
                         [("p2","travel"), ("p2","walk"), ("p2","travel")])
        self.assertEqual(self.rows["p2"]["tile"], [1,1])
        self.assertIn("未出发", self.events[-1]["body"])
        self.assertEqual(r.left["p3"], 2)
        self.step(r)
        self.assertTrue(any(j["seat"] == "p3" and j["op"] == "emote" for j in self.jobs))

    def test_outing_expired_invitation_does_not_poll_guest(self):
        r = self.outing("invite:Forest")
        self.step(r)
        r.invite.reply.result(timeout=1)
        r.invite.deadline = 0
        self.step(r)
        self.assertEqual(self.outing_ask.call_count, 1)
        self.assertFalse(self.jobs)
        self.assertIsNone(r.invite)
        self.assertIn("取消", self.events[-1]["body"])

    def test_outing_reserves_last_request_for_workmate_and_waits_for_grant(self):
        r = self.outing("invite:Forest", "join:Forest")
        self.crops.append(dict(x=7, y=1, water=True, harvest=False))
        self.step(r)
        self.assertFalse(self.outing_ask.called)
        self.crops.clear()
        self.native["farmUpdated"] += 1
        self.step(r)
        r.invite.reply.result(timeout=1)
        self.rows["p2"]["grantUntil"] = 1000300
        self.step(r)
        self.assertIsNotNone(r.invite)
        self.assertEqual(self.outing_ask.call_count, 1)
        self.rows["p2"]["grantUntil"] = 1029000
        self.step(r)
        r.invite.reply.result(timeout=1)
        self.step(r)
        self.assertIn("都已回到农场", self.events[-1]["body"])

    def test_outing_late_reply_on_changed_ticket_has_no_authority(self):
        r = self.outing("invite:BusStop")
        self.step(r)
        r.invite.reply.result(timeout=1)
        self.frame["help"] = call("p4")
        self.step(r)
        self.assertIsNone(r.invite)
        self.assertEqual(self.outing_ask.call_count, 1)
        self.assertFalse(self.jobs)
        self.assertEqual(r.free_left["p3"], 1)

    def test_outing_revoked_travel_is_not_a_routine_renewal(self):
        r = self.outing("invite:Town", "join:Town")
        self.invite_pair(r)
        self.rows["p2"].update(grantUntil=0, phase="unavailable", grants={})
        self.step(r)
        self.assertIsNone(r.invite)
        self.assertFalse(self.jobs)
        self.assertIn("取消", self.events[-1]["body"])

    def test_outing_third_helper_can_water_while_pair_is_away(self):
        d.crew.SEATS["p4"] = "C"
        d.crew.PLOTS["p4"] = (11, 1, 15, 5)
        self.enterContext(patch.object(d.farm_actions, "SEATS", ("p1","p2","p3","p4")))
        self.views["p4"] = deepcopy(self.views["p3"])
        self.views["p4"].update(name="C")
        self.views["p4"]["worker"]["x"] = 11
        self.rows["p4"] = deepcopy(self.rows["p3"])
        self.rows["p4"].update(name="C", farmer="-203", screen=3, tile=[11,1], plot=[11,1,15,5])
        r = self.outing("invite:Forest", "join:Forest", team=("p2","p3","p4"))
        self.rows["p4"]["grantUntil"] = 1000100
        self.invite_pair(r)
        entered, resume = Event(), Event()
        wait = d.Gateway.wait
        def at_destination(client, job, **kwargs):
            if job["seat"] == "p3" and job["args"]["map"] == "Forest" and job["op"] == "travel":
                entered.set()
                self.assertTrue(resume.wait(2))
            return wait(client, job, **kwargs)
        with patch.object(d.Gateway, "wait", at_destination), d.ThreadPoolExecutor(3) as pool:
            try:
                r.work(pool, self.read(), False)
                self.assertTrue(entered.wait(1))
                self.rows["p4"]["grantUntil"] = 1029000
                self.crops.append(dict(x=11,y=1,water=True,harvest=False))
                r.work(pool, self.read(), False)
                r.active["p4"][0].result(timeout=1)
                r.collect()
                self.assertEqual(r.counts["p4"]["water"], 1)
                self.assertEqual(set(r.active), {"p2","p3"})
                self.assertEqual([self.rows[s]["map"] for s in ("p2","p3")], ["Forest","Forest"])
            finally:
                resume.set()
        r.collect()
        self.assertFalse(r.active)
        self.assertEqual(self.outing_ask.call_count, 2)
        self.assertIn("都已回到农场", self.events[-1]["body"])

    def test_cooperation_timeline_links_call_to_verified_outcome(self):
        self.crops.clear()
        events = []
        r = self.begin(("p2","p3"), pots=True)
        r.report_event = events.append
        self.frame["help"] = call()
        self.step(r)
        self.assertEqual({(e["kind"],e["day"]) for e in events}, {("cooperation",4)})
        self.assertIn("P2", events[0]["body"])
        self.assertIn("求助", events[0]["body"])
        self.assertNotIn("已到", events[0]["body"])
        self.assertIn("到求助点", events[-1]["body"])
        self.native["farmUpdated"] += 1
        self.frame["orders"] = [pot("p3")]
        with patch("farm_pot_order.tend", return_value=dict(status="reported", text="没有可用鱼饵")):
            self.step(r)
        self.assertIn("没有可用鱼饵", events[-1]["body"])
        self.assertIn("P3", events[-1]["body"])
        self.assertIn("P2", events[-1]["body"])
        self.assertNotIn("1"*32, events[-1]["body"])

    def test_only_the_reassigned_helper_drops_a_pending_reply(self):
        self.crops.clear()
        r = self.begin(("p2","p3"), free=1, pots=True)
        with patch("farm_models.ask", return_value=({"choice":"emote:hi","text":""}, "")), \
                patch("farm_pot_order.tend", return_value={"status":"reported","text":"收到"}):
            self.step(r)
            for _, future in r.idle_pending.values():
                future.result(timeout=1)
            self.frame["orders"] = [dict(pot("auto", "8", 1), owner=self.rows["p2"]["farmer"])]
            self.step(r, 2)
        self.assertCountEqual([(j["seat"],j["op"]) for j in self.jobs],
                              [("p2","emote"),("p3","emote")])
        self.assertEqual(r.left, {"p2":8, "p3":7})
        self.assertNotIn("当下无可派任务", self.report[2])

    def test_two_walk_proposals_never_claim_the_same_square(self):
        self.crops.clear()
        self.wall(gap=True)
        self.rows["p2"]["tile"] = [5,1]
        self.rows["p3"]["tile"] = [7,1]
        r = self.begin(("p2","p3"), free=1)
        def move(seat, *_):
            return {"choice":"walk:east" if seat=="p2" else "walk:west","text":""}, ""
        with patch("farm_models.ask", side_effect=move):
            self.step(r)
            for _, future in r.idle_pending.values():
                future.result(timeout=1)
            self.step(r,2)
        self.assertEqual([j["args"]["tile"] for j in self.jobs], [[6,1]])
        self.assertEqual(sum(r.left.values()),15)

    def test_new_crop_preempts_an_idle_proposal_and_malformed_choice_is_ignored(self):
        self.crops.clear()
        with patch("farm_models.ask", return_value=({"choice":"emote:hi","text":""}, "")):
            r = self.begin(free=1)
            self.step(r)
            r.idle_pending["p2"][1].result(timeout=1)
            self.crops.append(dict(x=1,y=1,water=True,harvest=False))
            self.step(r, 3)
        self.assertEqual([j["op"] for j in self.jobs], ["water"])
        self.crops.clear()
        with patch("farm_models.ask", return_value=({"choice":"buy","text":"untrusted"}, "")):
            r = self.begin(free=1)
            self.step(r)
            with self.assertRaises(ValueError):
                r.idle_pending["p2"][1].result(timeout=1)
            self.step(r)
        self.assertIn("空闲建议无效", " ".join(self.report))
        self.assertEqual(len(self.jobs), 1)

    def test_invalid_permission_and_changed_preview_never_dispatch(self):
        for opts in (dict(free=True),dict(free=-1),dict(free=65),dict(pots=1)):
            with self.assertRaises(ValueError):
                d.preview(("p2",),**opts)
        granted = d.preview(("p2",))
        with self.assertRaises(RuntimeError):
            d.run(("p2",), expected=granted, free=1, pots=True)
        self.assertFalse(self.jobs)

    def wall(self, gap=False):
        cells = list("." * (16*14))
        for y in range(14):
            cells[y*16+3] = "#" if y != 1 else "T"
        if gap:
            cells[3+16*8] = "."
        self.native["farmUpdated"] += 1
        self.frame["routine"]["paths"] = dict(width=16, height=14, day=4, started=999000,
                                              updated=self.native["farmUpdated"], cells="".join(cells))

    def test_field_reply_needs_same_unfinished_tile_and_fresh_path(self):
        self.crops[:] = [dict(x=5,y=1,water=True,harvest=False)]
        self.wall()
        r = self.begin(limit=1)
        with d.farm_ledger.recording(None) as r.book:
            self.step(r, 2)
            marker, = self.root.glob("*.advice")
            self.assertEqual(marker.read_bytes(), b"p2 path")
            self.wall(gap=True)
            self.step(r, 3)
            self.assertEqual(marker.read_bytes(), b"p2 path_ok")
            self.assertEqual(sum("又能走到" in line for line in r.cooperation_log), 1)
            self.assertEqual(r.left["p2"], 0)
            self.assertEqual([j["op"] for j in self.jobs], ["water"])
            self.assertEqual(d.farm_journal.entries(4,r.grant["actors"]), [(4,"path","-201","0")])

    def test_a_finished_or_replaced_crop_is_not_a_rescue(self):
        self.crops[:] = [dict(x=5,y=1,water=True,harvest=False)]
        self.wall()
        r = self.begin()
        self.step(r)
        self.crops[0]["water"] = False
        self.wall(gap=True)
        self.step(r,2)
        self.assertEqual(len(r.cooperation_log), 1)
        self.assertFalse(self.jobs)

    def test_paths_keep_reachable_work_then_replan_blocked_crop(self):
        self.crops[1]["x"] = 5
        self.wall()
        r = self.begin(("p2","p3"), limit=2)
        self.assertEqual([t["tile"] for t in r.grant["plans"]["p2"]], [[1,1]])
        self.assertIn("树 (3,1)", r.grant["text"])
        with d.farm_ledger.recording(None) as r.book:
            self.step(r, 5)
            self.assertEqual(r.left, {"p2":1,"p3":0})
            state = d.farm_ledger.latest()
            self.assertIn("树 (3,1)", d.farm_ledger.describe(state))
            self.step(r, 3)
            self.assertEqual(state["revision"], d.farm_ledger.latest()["revision"])
            self.wall(gap=True)
            self.step(r, 3)
            self.assertEqual([j["args"]["tile"] for j in self.jobs if j["seat"]=="p2"], [[1,1],[5,1]])
            self.assertNotIn("树 (3,1)", d.farm_ledger.describe(d.farm_ledger.latest()))
            self.assertEqual(r.left["p2"], 0)

    def test_paths_from_cabin_keep_f6_and_quota_until_reachable(self):
        row = self.rows["p2"]
        row["map"] = self.views["p2"]["map"] = row["world"]["home"]
        self.wall()
        r = self.begin()
        self.frame["help"] = call()
        self.frame["help"]["at"]["x"] = 1
        self.step(r, 3)
        self.assertFalse(self.jobs)
        self.frame.pop("help")
        self.crops[0]["water"] = False
        self.wall(gap=True)
        self.step(r, 4)
        self.assertEqual([j["op"] for j in self.jobs], ["travel","water"])
        self.assertEqual(self.jobs[-1]["args"]["tile"], [2,1])

    def test_paths_missing_late_or_corrupt_cannot_reopen_the_route(self):
        self.crops = self.farm["crops"] = [dict(x=5,y=1,water=True,harvest=False)]
        self.wall()
        r = self.begin()
        self.step(r)
        stale = self.frame["routine"].pop("paths")
        self.step(r)
        self.wall(gap=True)
        fresh = self.frame["routine"]["paths"]
        for bad in (None, dict(fresh,day=3), dict(fresh, cells="."), dict(fresh, updated=999999),
                    dict(fresh, updated=stale["updated"]), dict(fresh,started=888000,updated=888001)):
            self.frame["routine"]["paths"] = bad
            self.step(r)
        self.assertFalse(self.jobs)
        self.frame["routine"]["paths"] = fresh
        self.step(r)
        self.assertEqual([j["args"]["tile"] for j in self.jobs], [[5,1]])

    def test_paths_enforce_orthogonal_reach_and_exclude_sealed_tilling(self):
        self.wall()
        self.crops.clear()
        self.views["p2"]["worker"].update(hoe=True)
        self.farm["tillable"] = [[1,4,5]]
        self.assertEqual(d.preview(("p2",), till=True)["plans"]["p2"], [])
        self.wall(gap=True)
        self.assertEqual(d.preview(("p2",), till=True)["plans"]["p2"][0]["tile"], [4,1])
        self.crops.append(dict(x=5,y=1,water=False,harvest=True))
        paths = self.frame["routine"]["paths"]
        cells = list(paths["cells"])
        for x,y in ((5,0),(5,2),(4,1),(6,1)):
            cells[y*16+x] = "O"
        paths["cells"] = "".join(cells)
        self.assertEqual(d.preview(("p2",))["plans"]["p2"], [])
        cells[5] = "."
        paths["cells"] = "".join(cells)
        self.assertEqual(d.preview(("p2",))["plans"]["p2"][0]["action"], "harvest")

    def test_paths_choose_reachable_responder_only(self):
        self.wall()
        r = self.begin(("p2","p3"))
        self.frame["help"] = call("auto")
        self.step(r)
        self.assertEqual([j["seat"] for j in self.jobs if j["op"]=="emote"], ["p3"])

    def test_paths_unreachable_seed_and_refill_do_not_start_side_trips(self):
        self.wall()
        self.shop()
        self.farm["empty"] = [dict(x=5,y=1,wet=False)]
        self.assertEqual(d.preview(("p2",), sow=True, gold=40)["plans"]["p2"], [])
        base.DailyTest.seeds(self)
        self.farm["empty"] = [dict(x=5,y=1,wet=False)]
        self.assertEqual(d.preview(("p2",), sow=True)["plans"]["p2"], [])
        self.views["p2"]["worker"].update(water=0,refill=dict(x=5,y=2))
        self.crops.append(dict(x=2,y=1,water=True,harvest=False))
        self.assertEqual(d.preview(("p2",), refill=True)["plans"]["p2"], [])
        self.wall(gap=True)
        self.assertEqual(d.preview(("p2",), refill=True)["plans"]["p2"][0]["action"], "refill")

    def test_paths_unknown_farm_position_does_not_grant_unrestricted_access(self):
        self.wall()
        self.rows["p2"]["tile"] = [500,500]
        with self.assertRaisesRegex(RuntimeError, "站位|位置|落点"):
            d.preview(("p2",))
        self.assertFalse(self.jobs)

    def test_gap_recovery_requires_a_post_gap_survey_before_dispatch(self):
        self.wall()
        def resume(n):
            if n == 3:
                self.native["farmUpdated"] = self.rows["p2"]["updated"] = 1000000
            if n == 6:
                self.assertEqual(len(self.jobs), 1)
                d.time.time.return_value = 1000.05
                self.wall(gap=True)
                self.frame["routine"]["paths"]["started"] = 1000000
        self.interrupt_monitor(resume)
        self.assertIn("已完成", self.play(("p2",), limit=2))
        self.assertEqual([j["args"]["tile"] for j in self.jobs], [[1,1],[2,1]])

    def test_expiring_grant_waits_for_replacement_before_travel(self):
        row = self.rows["p2"]
        row["map"] = self.views["p2"]["map"] = row["world"]["home"]
        row["grantUntil"] = 1000120
        r = self.begin(("p2","p3"),limit=2)
        self.step(r, 3)
        self.assertEqual([j["seat"] for j in self.jobs], ["p3","p3"])
        self.assertEqual(r.left["p2"], 2)
        self.assertNotIn("p2", r.trips)
        row["grantUntil"] = 1030000
        row["grants"]["travel"] = "d"*32
        self.step(r, 4)
        jobs = [j for j in self.jobs if j["seat"] == "p2"]
        self.assertEqual([j["op"] for j in jobs], ["travel","water","water"])
        self.assertEqual(jobs[0]["grant"],"d"*32)

    def test_expiring_grant_does_not_consume_a_help_request(self):
        row = self.rows["p2"]
        row["grantUntil"] = 999900
        r = self.begin()
        self.frame["help"] = call()
        self.step(r)
        self.assertFalse(self.jobs)
        row["grantUntil"] = 1029500
        self.step(r)
        self.assertEqual([j["op"] for j in self.jobs], ["walk","emote"])

    def interrupt_monitor(self, resume):
        owner = get_ident()
        sent = Event()
        self.after = lambda *args: sent.set()
        read = self.read.side_effect
        attempts = 0
        def disconnected():
            nonlocal attempts
            if get_ident()==owner and sent.is_set():
                attempts += 1
                if attempts <= 2:
                    raise ConnectionResetError("模拟桥接短时无响应")
                resume(attempts)
            return read()
        self.read.side_effect = disconnected

    def test_gap_recovery_needs_fresh_farm_and_seat_without_replaying(self):
        def resume(n):
            if n <= 5:
                self.assertEqual(len(self.jobs), 1)
            if n==4:
                self.native["farmUpdated"] = 1000000
                self.native["seq"] += 1
            if n==5:
                d.time.time.return_value = 1000.05
                self.rows["p2"]["updated"] = 1000000
                self.crops[1]["water"] = False
                self.crops.append(dict(x=4,y=1,water=True,harvest=False))
        self.interrupt_monitor(resume)
        result = self.play(("p2",), limit=2)
        self.assertIn("已完成", result)
        self.assertEqual([j["args"]["tile"] for j in self.jobs], [[1,1],[4,1]])
        self.assertEqual(sum("暂缓派单" in line for line in self.report), 1)
        self.assertEqual(sum("读数已恢复" in line for line in self.report), 1)
        self.assertEqual(d.farm_ledger.latest()["uncertain"], [])

    def test_gap_recovery_rejects_f7_before_data_returns(self):
        self.interrupt_monitor(lambda n: self.frame["routine"].update(id="d"*32))
        self.assertIn("撤销", self.play(("p2",)))
        self.assertEqual(len(self.jobs), 1)
        self.assertEqual(d.farm_ledger.latest()["status"], "stopped")

    def test_gap_recovery_pending_receipt_is_queried_once_without_a_second_job(self):
        owner = get_ident()
        sent, poll_failed, monitor_failed = Event(), Event(), Event()
        self.after = lambda *args: sent.set()
        read = self.read.side_effect
        def offline():
            if not sent.is_set():
                return read()
            if get_ident() != owner and not poll_failed.is_set():
                poll_failed.set()
                raise TimeoutError("回执读取超时")
            if get_ident() == owner and not monitor_failed.is_set():
                monitor_failed.set()
                raise ConnectionResetError("日程读取中断")
            if not poll_failed.is_set():
                raise ConnectionError("还没有恢复")
            d.time.time.return_value = 1000.05
            self.native["farmUpdated"] = self.rows["p2"]["updated"] = 1000001
            return read()
        self.read.side_effect = offline
        self.assertIn("已完成", self.play(("p2",), limit=1))
        self.assertTrue(poll_failed.is_set() and monitor_failed.is_set())
        self.assertEqual([j["op"] for j in self.jobs], ["water"])
        state = d.farm_ledger.latest()
        self.assertEqual(state["uncertain"], [])
        self.assertEqual(state["recent"], [(4,"p2","water","[1, 1]","done")])

    def test_gap_recovery_manual_takeover_stops_the_whole_team(self):
        def takeover(n):
            self.frame["routine"]["manual"]["p3"] = self.rows["p3"]["manual"] = 1
        self.interrupt_monitor(takeover)
        self.crops[:] = self.crops[:2]
        self.assertIn("P3 已手动接管", self.play())
        self.assertEqual([j["seat"] for j in self.jobs], ["p2"])
        self.assertEqual(d.farm_ledger.latest()["status"], "stopped")

    def test_gap_recovery_rejects_screen_change(self):
        self.interrupt_monitor(lambda n: self.rows["p2"].update(screen=4,updated=1000000))
        self.assertIn("分屏已更换", self.play(("p2",)))
        self.assertEqual(len(self.jobs), 1)

    def test_gap_recovery_timeout_preserves_progress_for_explicit_resume(self):
        self.interrupt_monitor(lambda n: None)
        with patch.object(d, "READ_GRACE", .02, create=True):
            self.assertIn("重新预览", self.play(("p2",), limit=2))
        self.assertEqual(len(self.jobs), 1)
        self.assertEqual(d.farm_ledger.latest()["left"], {"p2":1})
        self.assertEqual([t["tile"] for t in d.resume_preview()["plans"]["p2"]], [[2,1]])

    def test_gate_thanks_after_new_survey_and_once_before_resuming(self):
        row = self.block_gate()
        r = self.begin(limit=1)
        with d.farm_ledger.recording(None) as r.book:
            self.step(r, 2)
            marker, = self.root.glob("*.advice")
            self.assertEqual(marker.read_bytes(), b"p2 gate")
            row["world"]["gateBlocks"] = []
            row["worldUpdated"] += 4
            self.step(r)
            self.assertEqual(marker.read_bytes(), b"p2 gate")
            self.assertFalse(self.jobs)
            self.native["farmUpdated"] = row["worldUpdated"] + 1
            self.step(r, 4)
            self.assertEqual(marker.read_bytes(), b"p2 gate_ok")
            self.assertEqual(sum("谢谢" in line for line in r.cooperation_log),1)
            self.assertEqual([j["op"] for j in self.jobs],["travel","water"])
            self.assertEqual(d.farm_journal.entries(4,r.grant["actors"]), [(4,"gate","-201","0")])
            self.assertEqual(r.left["p2"],0)
            self.ask.assert_not_called()

    def test_gate_wait_keeps_quota_and_replans_on_fresh_clearance(self):
        row = self.block_gate()
        r = self.begin(("p2", "p3"), limit=2)
        self.assertIn("树 (10,11)", r.grant["text"])
        self.assertEqual(r.grant["plans"]["p2"], [])
        self.assertEqual(len(r.grant["plans"]["p3"]), 2)
        with d.farm_ledger.recording(None) as r.book:
            self.step(r, 6)
            self.assertEqual([(j["seat"], j["op"]) for j in self.jobs], [("p3","water")]*2)
            self.assertEqual(r.left, dict(p2=2,p3=0))
            self.assertEqual(sum("先等候" in t for t in self.report), 1)
            self.assertIn("树 (10,11)", self.report[-1])
            self.assertIn("树 (10,11)", d.farm_ledger.describe(d.farm_ledger.latest()))
            row["world"].pop("gateBlocks")
            self.step(r)
            row["world"]["gateBlocks"] = []
            self.step(r)  # 同一时刻的空数组不能解锁。
            row["worldUpdated"] = 999600
            self.step(r)  # 田况尚未刷新。
            row["world"]["farmGate"] = [9, 9]
            self.native["farmUpdated"] = 999700
            self.step(r)
            self.assertEqual(len(self.jobs), 2)
            self.crops[0]["water"] = False
            row["world"]["farmGate"] = [10, 10]
            self.step(r, 4)
            self.assertNotIn("树 (10,11)", d.farm_ledger.describe(d.farm_ledger.latest()))
            self.assertEqual([j["op"] for j in self.jobs if j["seat"]=="p2"], ["travel","water"])
            self.assertEqual(self.jobs[-1]["args"]["tile"], [2,1])
            self.assertEqual(r.left["p2"], 1)

    def test_gate_relay_does_not_offer_a_waiting_owners_field(self):
        self.block_gate()
        r = self.begin(("p2","p3"), relay=True, limit=4)
        self.assertEqual([t["owner"] for t in r.grant["plans"]["p3"]], ["p3","p3"])
        self.step(r, 4)
        self.assertEqual([j["seat"] for j in self.jobs], ["p3","p3"])

    def test_gate_holds_targeted_help_until_clear(self):
        row = self.block_gate()
        row["map"] = self.views["p2"]["map"] = "Farm"
        row["tile"] = [10,10]
        r = self.begin()
        self.frame["help"] = call()
        self.step(r, 3)
        self.assertFalse(self.jobs)
        row["world"]["gateBlocks"].pop()
        row["worldUpdated"] += 1
        self.native["farmUpdated"] += 2
        self.step(r)
        self.assertFalse(self.jobs)
        row["world"]["gateBlocks"] = []
        row["worldUpdated"] += 1
        self.native["farmUpdated"] += 2
        self.step(r)
        self.assertEqual([j["op"] for j in self.jobs], ["walk","emote"])

    def test_gate_does_not_suspend_a_worker_already_in_the_field(self):
        row = self.block_gate()
        row["map"] = self.views["p2"]["map"] = "Farm"
        self.step(self.begin())
        self.assertEqual([j["op"] for j in self.jobs], ["water"])

    def test_gate_clearing_cannot_restore_revoked_grant(self):
        row = self.block_gate()
        def revoke(text):
            if "四面受阻" in text:
                row["world"]["gateBlocks"] = []
                row["worldUpdated"] += 1
                self.native["farmUpdated"] += 2
                self.frame["routine"]["id"] = "c"*32
        self.assertIn("撤销", d.run(("p2",), report=revoke, stop=self.stop))
        self.assertFalse(self.jobs)

    def test_targeted_help_returns_and_resumes_only_remaining_farm_work(self):
        self.crops.append(dict(x=3, y=1, water=True, harvest=False))
        original = d._Round.work
        stale = []
        def refresh(r, pool, frame, models):
            if "p2" not in r.active and any(j["op"]=="emote" for j in self.jobs):
                if not stale:
                    stale.append(frame["control"]["native"]["farmUpdated"])
                else:
                    self.crops[1]["water"] = False
                    self.native["farmUpdated"] += 1
                    frame = self.read()
            original(r, pool, frame, models)
        def change(job, receipt):
            if job["op"] == "water" and job["args"]["tile"] == [1, 1]:
                self.frame["help"] = call(place="Beach")
        self.after = change
        with patch.object(d._Round, "work", refresh):
            self.play(limit=2)
        self.assertEqual([(j["op"],j["args"]["map"]) for j in self.jobs if j["seat"]=="p2"],
                         [("water","Farm"),("travel","Beach"),("emote","Beach"),
                          ("travel","Farm"),("water","Farm")])
        self.assertEqual([j["args"]["tile"] for j in self.jobs if j["seat"]=="p2" and j["op"]=="water"],
                         [[1,1],[3,1]])
        self.assertTrue(all(j.get("team")==dict(p2=0,p3=0) for j in self.jobs))
        self.assertEqual([j["op"] for j in self.jobs if j["seat"]=="p3"], ["water","water"])
        self.ask.assert_not_called()

    def test_other_seat_continues_while_p2_is_busy(self):
        p3_second = Event()
        original = d._Round.perform
        def delayed(r, seat, task):
            if seat=="p2" and task["tile"]==[1,1]:
                if not p3_second.wait(1):
                    raise AssertionError("P3 仍被 P2 的任务挡住")
            result = original(r, seat, task)
            if seat=="p3" and task["tile"]==[8,1]:
                p3_second.set()
            return result
        with patch.object(d._Round, "perform", delayed):
            self.play()
        self.assertTrue(p3_second.is_set())

    def test_free_mode_rechecks_the_help_call_independently_of_pot_orders(self):
        calls = d.farm_arrival.Calls(self.frame)
        self.frame["help"] = call("p2")
        def respond(seat, ticket, current, *args, **kwargs):
            self.frame["orders"] = [pot("p3")]
            self.assertTrue(current())
            self.frame["orders"][0]["receipt"] = dict(seat="p3",id="2"*32)
            self.assertTrue(current())
            self.frame["help"] = call("p2", key="3")
            self.assertFalse(current())
            self.stop.set()
            return dict(status="cancelled",text="已换单")
        with patch.object(d.farm_arrival, "respond", side_effect=respond) as response, \
                patch.object(d.crew, "decide", side_effect=AssertionError("不应问模型")), patch.object(d.crew,"log"):
            d.crew.play("p2", calls)
        response.assert_called_once()

    def test_f6_and_f5_reach_different_helpers_no_double_dispatch(self):
        self.crops.clear()
        r = self.begin(("p2","p3"), pots=True)
        self.frame.update(help=call("p2"), orders=[pot("p3")])
        def tend(seat, ticket, current, read):
            self.assertEqual(seat, "p3")
            self.assertTrue(current())
            return dict(status="reported", text="已照料")
        with patch("farm_pot_order.tend", side_effect=tend) as delivery:
            self.step(r, 3)
        delivery.assert_called_once()
        self.assertEqual([j["op"] for j in self.jobs if j["seat"] == "p2"], ["walk", "emote"])
        self.assertEqual(r.left, {"p2":8, "p3":8})

    def test_free_mode_answers_before_old_model_reply_and_discards_it(self):
        greeted = Event()
        calls = d.farm_arrival.Calls(self.frame)
        owner = get_ident()
        def decide(seat, context):
            self.assertNotEqual(get_ident(), owner)
            if not greeted.is_set():
                self.frame["help"] = call("auto")
                if not greeted.wait(2):
                    self.stop.set()
                return dict(actions=[], say="过时回答", memory=""), ""
            self.stop.set()
            return dict(actions=[], say="", memory=""), ""
        def after(job, receipt):
            if job["op"] == "emote":
                greeted.set()
        self.after = after
        with patch.object(d.crew, "decide", side_effect=decide), patch.object(d.crew, "log"), \
                patch.object(d.crew, "FREE_POLL", .005):
            d.crew.play("p2", calls)
        self.assertTrue(greeted.is_set())
        self.assertEqual([j["op"] for j in self.jobs], ["walk","emote"])
        self.assertIsNone(calls.claim(self.frame, ("p3",)))

    def test_precommit_survives_loss_of_worker_before_buy_receipt(self):
        self.shop()
        grant = d.preview(["p2"], sow=True, gold=60)
        r = d._Round(grant, self.stop, self.report.append)
        with d.farm_ledger.recording(None) as r.book:
            r.begin_day(self.frame)
            with patch.object(d.ThreadPoolExecutor,"submit",side_effect=RuntimeError("模拟中断")), \
                    d.ThreadPoolExecutor() as pool, self.assertRaisesRegex(RuntimeError,"模拟中断"):
                r.work(pool, self.frame, False)
        state = d.farm_ledger.latest()
        self.assertEqual(state["uncertain"][0][2], "buy")
        self.assertEqual((state["gold"],state["left"]["p2"]), (40,7))
        self.assertEqual(d.resume_preview()["options"]["gold"], 0)
        self.assertFalse(self.jobs)

    def test_next_day_refreshes_daily_limit_but_not_round_spending(self):
        self.shop()
        def receipt_with_balance(job, receipt):
            if job["op"] == "buy":
                receipt["evidence"]["remaining"] = 40
        self.after = receipt_with_balance
        original = d._Round.perform
        def buy_then_stop(r, seat, task):
            result = original(r, seat, task)
            self.stop.set()
            return result
        with patch.object(d._Round, "perform", buy_then_stop):
            self.play(("p2",), days=3, limit=3, sow=True, gold=60)
        self.assertEqual([j["op"] for j in self.jobs], ["travel","seed_quote","buy","travel"])
        self.stop.clear()
        self.control.update(day=5, session="7"*32)
        self.night.update(day=5)
        for k, row in self.rows.items():
            row.update(day=5,map="Farm",nextSeq=1,receipts=[])
            self.views[k]["map"] = "Farm"
        self.frame["routine"]["id"]="f"*32
        self.crops.extend(dict(x=i,y=2,water=True,harvest=False) for i in (1,2,3,4))
        draft = d.resume_preview()
        self.assertEqual((draft["days"], len(draft["plans"]["p2"])), (2,3))
        self.assertEqual(draft["options"]["gold"], 40)

    def test_other_seat_can_work_during_purchase_without_second_purchase(self):
        self.shop()
        grant = d.preview(["p2","p3"], sow=True, gold=60)
        r = d._Round(grant, self.stop, self.report.append)
        r.begin_day(self.frame)
        with d.ThreadPoolExecutor(2) as pool, patch.object(r,"perform",return_value="done") as send:
            r.work(pool,self.frame,False)
            self.assertEqual(list(r.active), ["p2"])
            r.work(pool,self.frame,False)
            self.assertEqual(list(r.active), ["p2"])
            self.crops.append(dict(x=8, y=1, water=True, harvest=False))
            r.work(pool,self.frame,False)
            self.assertEqual(r.active["p3"][1]["action"],"water")
        self.assertEqual(send.call_count,2)

    def test_ignore_previous_ticket_and_unselected_seat(self):
        self.frame["help"] = call()
        self.after = lambda *args: self.frame.update(help=call("p3",key="2"))
        self.play(("p2",))
        self.assertEqual([j["op"] for j in self.jobs], ["water","water"])

    def test_f7_during_help_prevents_greeting_and_resume(self):
        def revoke(job, receipt):
            if job["op"]=="water":
                self.frame["help"] = call()
            if job["op"]=="walk":
                self.frame["routine"]["id"]="f"*32
        self.after = revoke
        self.play(("p2",))
        self.assertEqual([j["op"] for j in self.jobs], ["water","walk"])

    def interrupt(self, **options):
        self.after = lambda *_: self.stop.set()
        self.play(("p2",), **options)
        self.assertEqual(len(self.jobs), 1)
        self.stop.clear()
        self.after = lambda *_: None

    def test_restart_after_rebind_keeps_limits_and_uses_fresh_authority(self):
        self.interrupt(limit=2)
        self.control.update(session="7"*32)
        self.frame["routine"]["id"] = "8"*32
        self.rows["p2"].update(screen=4, nextSeq=1, receipts=[])
        self.rows["p2"]["grants"]["water"] = "9"*32
        self.crops.append(dict(x=3,y=1,water=True,harvest=False))
        resume = d.resume_preview()
        self.assertEqual([p["tile"] for p in resume["plans"]["p2"]], [[2,1]])
        self.assertEqual(len(self.jobs),1)
        self.after = lambda *_: self.stop.set()
        d.resume(resume, stop=self.stop, report=self.report.append)
        self.assertEqual(len(self.jobs), 2)
        job = self.jobs[-1]
        self.assertEqual((job["session"],job["grant"],job["args"]["tile"]), ("7"*32,"9"*32,[2,1]))
        self.stop.clear()
        with self.assertRaises(RuntimeError):
            d.resume(resume, stop=self.stop)
        self.assertEqual(len(self.jobs), 2)

    def test_ledger_readable_from_another_process_without_game(self):
        self.interrupt()
        out = subprocess.run([sys.executable, "-B", "-X", "utf8", "-c",
            "import sys,json,pathlib,farm_crew as c,farm_ledger as book;"
            "c.ROOT=pathlib.Path(sys.argv[1]);c.SAVE='farm';c.HOST='H';"
            "print(json.dumps(book.latest()))", str(self.root)],capture_output=True, check=True)
        saved = json.loads(out.stdout)
        self.assertEqual(saved["counts"]["p2"]["water"], 1)
        self.assertEqual(saved["left"]["p2"], 7)
        self.assertNotIn(b'"grant"',out.stdout)
        self.assertNotIn(b'"session"',out.stdout)
        self.assertNotIn(b'"routine"',out.stdout)

    def test_no_resume_on_foreign_actor_expired_or_finished_round(self):
        self.interrupt()
        with patch.dict(self.rows["p2"],farmer="-999"),self.assertRaises(RuntimeError):
            d.resume_preview()
        with patch.object(d.crew,"HOST","another"),self.assertRaises(RuntimeError):
            d.resume_preview()
        with patch.dict(self.control,day=5), self.assertRaises(RuntimeError):
            d.resume_preview()
        self.play(("p2",))
        with self.assertRaises(RuntimeError):
            d.resume_preview()

    def test_cli_ledger_and_resume_preview_do_not_dispatch(self):
        self.interrupt(limit=2)
        with patch("builtins.print") as output:
            d.main(["--ledger"])
            self.assertIn("P2", str(output.call_args_list))
            self.assertIn("浇水 [1, 1]  已核实", str(output.call_args_list))
            d.main(["--resume"])
            self.assertIn("今日剩 1 项", str(output.call_args_list))
        self.assertEqual(len(self.jobs), 1)

    def test_editing_previous_limits_cannot_expand_a_resumed_plan(self):
        self.interrupt(limit=2)
        previous = deepcopy(d.resume_preview())
        previous["options"].update(sow=True, gold=800)
        with self.assertRaises(RuntimeError):
            d.resume(previous, stop=self.stop, report=self.report.append)
        self.assertEqual(len(self.jobs),1)
