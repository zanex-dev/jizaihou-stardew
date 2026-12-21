"""原生日历、赶路和就寝回执。各席使用游戏看到的本人房间与床位。"""
from copy import deepcopy
from threading import Event, Thread
import unittest
from unittest.mock import patch

import farm_night as night


def frame(day=0, *, late=True):
    local = dict(name="Lin", phase="ready", sleep="awake", map="Farm", screen=1, manual=0,
                 day=day, farmer="-4", active=None, grants={"bedtime": "d"*32},
                 world={"home": "FarmHouseHelper", "bed": [10, 9]}, menu=None)
    players = {"p1": dict(name="Host", focused=True),
               "p2": dict(name="Lin", focused=True), "p3": dict(name="Pat", focused=True)}
    helpers = {"p2": local, "p3": dict(local, name="Pat", screen=2, farmer="25")}
    evening = dict(day=day, due=late, changingDay=False, blocked=False, waiting=False, readyCheck=False)
    return dict(save="sample", time=2200 if late else 600, paused=False, routine=dict(id="a", manual={}),
                control=dict(day=day, session=str(day).zfill(32), players=players,
                             native=dict(seats=helpers, night=evening)))


class NightTest(unittest.TestCase):
    def setUp(self):
        self.live = frame()
        self.enterContext(patch.multiple(night.crew, SAVE="sample", HOST="Host", SEATS={"p2": "Lin", "p3": "Pat"}))
        self.stop = self.enterContext(patch.object(night.crew, "STOP"))
        self.stop.exists.return_value = False
        self.calls = []
        self.client = self.enterContext(patch.object(night, "Gateway")).return_value
        self.client.view.side_effect = self.view
        self.client.submit.side_effect = self.submit
        self.client.wait.return_value = dict(status="completed", evidence=dict(phase="waiting", inBed=True))

    def view(self, seat):
        control = self.live["control"]
        return dict(deepcopy(control["native"]["seats"][seat]), save=self.live["save"],
                    session=control["session"], routine=self.live["routine"]["id"], paused=self.live["paused"],
                    hostNight=control["native"]["night"], seatConflict=False)

    def submit(self, seat, op, tile, **args):
        self.assertEqual(op, "bedtime")
        self.assertEqual(tile, [10, 9])
        self.assertEqual(args["destination"], "FarmHouseHelper")
        self.assertEqual(args["expected"]["farmer"], self.view(seat)["farmer"])
        self.calls.append(seat)
        return {"seat":seat, "day":self.live["control"]["day"]}

    def finish(self, obj):
        for worker in obj._workers:
            worker.join(2)
        self.assertFalse(obj.busy)

    def confirmed_night(self, obj, *, status="completed", tied=False):
        seats = self.live["control"]["native"]["seats"]
        for row in seats.values():
            row.update(nextSeq=4, sample=10)
        def wait(job, **kw):
            sample = 46 if tied or job["seat"] == "p2" else 41
            return dict(status=status if job["seat"] == "p3" else "completed", outcome="done",
                        evidence=dict(map="FarmHouseHelper", tile=[10,9], beforeSample=20,
                                      answerSample=sample-1, afterSample=sample,
                                      phase="waiting", actorConfirmed=True, inBed=True))
        self.client.wait.side_effect = wait
        obj.handle(self.live)
        self.finish(obj)
        for seat in obj.results:
            seats[seat].update(map="FarmHouseHelper", tile=[10,9], nextSeq=5,
                               sleep="waiting", sample=53, phase="unavailable", grants={})

    def test_last_confirmed_sleeper_only_once_per_day_using_game_order(self):
        heard = []
        obj = night.Night(allowed=["p2","p3"], on_goodnight=heard.append)
        for day in range(2):
            self.live = frame(day)
            self.confirmed_night(obj)
            self.assertEqual(heard, ["p2"]*day)
            self.assertTrue(obj.handle(self.live))
            self.assertTrue(obj.handle(self.live))
            self.assertEqual(heard, ["p2"]*(day+1))
        self.assertEqual(len(self.calls),4)

    def test_only_selected_sleeper_and_no_repeat_under_parallel_polls(self):
        heard = []
        obj = night.Night(allowed=["p3"], on_goodnight=heard.append)
        self.confirmed_night(obj)
        calls = [Thread(target=obj.handle,args=(self.live,)) for _ in range(6)]
        for t in calls:
            t.start()
        for t in calls:
            t.join(1)
        self.assertEqual(heard,["p3"])
        self.assertEqual(self.calls,["p3"])

    def test_native_bedtime_evidence_and_notification_failure_are_one_shot(self):
        from farm_gateway import Gateway
        from farm_receipts import classify
        heard = []
        def notify(seat):
            heard.append(seat)
            raise OSError("notification unavailable")
        obj = night.Night(allowed=["p2"], on_goodnight=notify)
        self.confirmed_night(obj)
        control = self.live["control"]
        row = control["native"]["seats"]["p2"]
        control["native"].update(v=1,seq=80)
        row.update(updated=999900)
        terms = dict(save="sample",session=control["session"],routine="a",day=0,seat="p2",
                     farmer="-4",manual=0,request="1"*32,seq=4,op="bedtime")
        task = dict(terms,args=dict(owner="p2",map="FarmHouseHelper",tile=[10,9]))
        receipt = dict(terms,status="completed",outcome="done",reason="waiting",done=[],skipped=[],remaining=[],
                       unknown=[],evidence=obj.results["p2"]["evidence"])
        obj.results["p2"] = classify(task,receipt)
        self.assertEqual(obj.results["p2"]["status"],"completed")
        with patch.object(night,"Gateway",Gateway), patch("time.time",return_value=1000), patch("builtins.print") as report:
            self.assertTrue(obj.handle(self.live))
            self.assertTrue(obj.handle(self.live))
            self.assertEqual(heard,["p2"])
            report.assert_called_once()
        self.assertEqual(self.calls,["p2"])

    def test_no_delayed_goodnight_after_host_was_waiting(self):
        heard = []
        obj = night.Night(allowed=["p3"], on_goodnight=heard.append)
        self.confirmed_night(obj)
        phase = self.live["control"]["native"]["night"]
        with patch.dict(phase,dict(readyCheck=True,waiting=True)):
            obj.handle(self.live)
        obj.handle(self.live)
        self.assertFalse(heard)

    def test_no_goodnight_for_unverified_last_sleeper(self):
        for fields in (dict(tied=True),dict(status="unknown"),dict(status="cancelled")):
            with self.subTest(fields=fields):
                self.live = frame()
                heard = []
                obj = night.Night(allowed=["p2","p3"], on_goodnight=heard.append)
                self.confirmed_night(obj, **fields)
                obj.handle(self.live)
                self.assertFalse(heard)
        self.live = frame()
        self.live["control"]["native"]["seats"]["p3"]["grants"] = {}
        obj = night.Night(allowed=["p2","p3"], on_goodnight=heard.append)
        self.confirmed_night(obj)
        obj.handle(self.live)
        self.assertFalse(heard)

    def test_no_goodnight_after_cancelled_early_bedtime_or_change_of_scope(self):
        heard = []
        self.live = frame(late=False)
        phase = self.live["control"]["native"]["night"]
        phase.update(waiting=True,readyCheck=True,due=True)
        obj = night.Night(allowed=["p2"], on_goodnight=heard.append)
        self.confirmed_night(obj)
        obj.handle(self.live)
        phase.update(waiting=False,readyCheck=False,due=False)
        obj.handle(self.live)
        self.live["time"] = 2200
        phase.update(due=True)
        obj.handle(self.live)
        self.assertFalse(heard)
        self.live = frame()
        obj = night.Night(allowed=["p2"], on_goodnight=heard.append)
        self.confirmed_night(obj)
        control = self.live["control"]
        row = control["native"]["seats"]["p2"]
        for state, values in ((self.live,dict(paused=True)),(control,dict(session="other")),
                              (self.live["routine"],dict(id="new")), (row,dict(manual=1)), (row,dict(farmer="2")),
                              (row,dict(screen=3)),(row,dict(sleep="got_up")),(row,dict(tile=[9,9])),
                              (row,dict(sample=30)),(row,dict(nextSeq=6)),(row,dict(map="Farm"))):
            with self.subTest(values=values), patch.dict(state,values):
                obj.handle(self.live)
                self.assertFalse(heard)
        obj.close()
        obj.handle(self.live)
        self.assertFalse(heard)

    def test_first_day_one_job_per_seat_under_race(self):
        obj = night.Night(allowed=["p2"], summaries={"p2": "收获两格"})
        callers = [Thread(target=obj.handle, args=(self.live,)) for _ in range(10)]
        for t in callers:
            t.start()
        for t in callers:
            t.join(1)
        self.finish(obj)
        self.assertEqual(self.calls, ["p2"])
        self.assertIn("收获两格", obj.notes["p2"])
        self.assertEqual(obj.results["p2"]["status"], "completed")

    def test_expiring_grant_does_not_use_the_evenings_one_attempt(self):
        obj = night.Night(allowed=["p2"])
        row = self.live["control"]["native"]["seats"]["p2"]
        with patch("time.time",return_value=1000):
            row["grantUntil"] = 1000020
            obj.handle(self.live)
            self.finish(obj)
            self.assertFalse(self.calls)
            row["grantUntil"] = 1030000
            obj.handle(self.live)
            self.finish(obj)
            self.assertEqual(self.calls, ["p2"])

    def test_renewal_or_menu_between_reservation_and_submit_keeps_one_attempt(self):
        row = self.live["control"]["native"]["seats"]["p2"]
        for change in (dict(grantUntil=1000950), dict(phase="unavailable", grants={}),
                       dict(hostNight=dict(due=False, blocked=True)), dict(menu="GameMenu")):
            with self.subTest(change=change), patch("time.time", return_value=1000):
                self.calls.clear()
                obj = night.Night(allowed=["p2"])
                row["grantUntil"] = 1001150
                self.client.view.side_effect = lambda seat: dict(self.view(seat), **change)
                obj.handle(self.live)
                self.finish(obj)
                self.assertFalse(self.calls)
                self.assertFalse(obj.results)
                row["grantUntil"] = 1028500
                self.client.view.side_effect = self.view
                for _ in range(2):
                    obj.handle(self.live)
                    self.finish(obj)
                self.assertEqual(self.calls, ["p2"])

    def test_grant_loss_with_takeover_cannot_restore_the_attempt(self):
        for change in (dict(manual=1), dict(session="other"), dict(routine="other"), dict(screen=3),
                       dict(farmer="other"), dict(teamManual={"p3":1}), dict(seatConflict=True)):
            with self.subTest(change=change):
                obj = night.Night(allowed=["p2","p3"])
                self.live["control"]["native"]["seats"]["p3"]["grants"] = {}
                self.client.view.side_effect = lambda seat: dict(self.view(seat), grants={}, **change)
                obj.handle(self.live)
                self.finish(obj)
                self.client.view.side_effect = self.view
                obj.handle(self.live)
                self.finish(obj)
                self.assertFalse(self.calls)

    def test_host_menu_while_checking_daily_authorization(self):
        permitted = False
        obj = night.Night(allowed=["p2"], authorized=lambda seat, day: permitted)
        self.client.view.side_effect = lambda seat: dict(self.view(seat), hostNight=dict(due=False, blocked=True))
        obj.handle(self.live)
        self.finish(obj)
        self.assertFalse(self.calls)
        permitted = True
        self.client.view.side_effect = self.view
        obj.handle(self.live)
        self.finish(obj)
        self.assertEqual(self.calls, ["p2"])

    def test_submit_error_may_have_delivered_and_must_not_be_retried(self):
        obj = night.Night(allowed=["p2"])
        self.client.submit.side_effect = OSError("delivery uncertain")
        for _ in range(2):
            obj.handle(self.live)
            self.finish(obj)
        self.assertEqual(self.client.submit.call_count, 1)
        self.assertEqual(obj.results["p2"]["status"], "unknown")

    def test_online_allowlist_empty_or_missing(self):
        for allowed in ([], ["p4"]):
            obj = night.Night(allowed=allowed)
            obj.handle(self.live)
            self.finish(obj)
        self.assertEqual(self.calls, [])

    def test_early_sleep_requires_real_waiting(self):
        self.live = frame(late=False)
        phase = self.live["control"]["native"]["night"]
        phase.update(readyCheck=True, blocked=True)
        obj = night.Night()
        self.assertFalse(night.due(self.live))
        obj.handle(self.live)
        self.assertFalse(self.calls)
        phase.update(blocked=False, due=True, waiting=True)
        self.assertTrue(night.due(self.live))
        obj.handle(self.live)
        self.finish(obj)
        self.assertCountEqual(self.calls, ["p2","p3"])

    def test_morning_bed_does_not_consume_evening(self):
        morning = frame(late=False)
        morning["control"]["native"]["seats"]["p2"]["sleep"] = "in_bed"
        obj = night.Night(allowed=["p2"])
        self.assertFalse(obj.handle(morning))
        self.assertTrue(obj.handle(self.live))
        self.finish(obj)
        self.assertEqual(self.calls, ["p2"])

    def test_different_save_malformed_day_or_missing_player(self):
        for target, key, value in ((self.live,"save","other"),(self.live,"paused",True),
            (self.live["control"],"day",True),(self.live["control"],"day",-1),
            (self.live["control"]["players"]["p1"],"name","other"),
            (self.live["control"]["players"]["p1"],"focused",False),
            (self.live["control"]["native"]["night"],"changingDay",True)):
            with self.subTest(key=key),patch.dict(target, {key:value}):
                obj=night.Night()
                obj.handle(self.live)
                self.finish(obj)
        self.assertFalse(self.calls)

    def test_never_close_or_automate_dangerous_location(self):
        for fields in ({"menu":"DialogueBox","dialogue":True}, {"menu":"ReadyCheckDialog"}, {"active":{"request":"x"}},
                       {"sleep":"day_sync"}, {"sleep":"waiting"}, {"sleep":"asleep"}, {"sleep":"got_up"},
                       {"world":{}}, {"grants":{}}, {"map":"SkullCave"}, {"map":"UndergroundMine131"},
                       {"map":"VolcanoDungeon2"}, {"phase":"busy"}, {"name":"Other"}):
            with self.subTest(fields=fields),patch.dict(self.live["control"]["native"]["seats"]["p2"], fields):
                obj=night.Night(allowed=["p2"])
                obj.handle(self.live)
                self.finish(obj)
        self.assertFalse(self.calls)

    def test_own_bed_question_grant_is_enough(self):
        self.live["control"]["native"]["seats"]["p2"].update(
            menu="DialogueBox", map="FarmHouseHelper", sleep="in_bed", dialogue=True)
        obj=night.Night(allowed=["p2"])
        obj.handle(self.live)
        self.finish(obj)
        self.assertEqual(self.calls,["p2"])

    def test_failed_or_unknown_not_reissued(self):
        for status in ("blocked","unknown","interrupted","cancelled"):
            self.calls.clear()
            obj=night.Night(allowed=["p2"])
            self.client.wait.return_value=dict(status=status,reason="arbitrary text")
            obj.handle(self.live)
            self.finish(obj)
            obj.handle(self.live)
            self.finish(obj)
            self.assertEqual(self.calls,["p2"])

    def test_slow_worker_never_blocks_others(self):
        joined,go,done=Event(),Event(),Event()
        def wait(job, **options):
            if job["seat"]=="p2":
                joined.set()
                go.wait(2)
            else:
                done.set()
            return dict(status="completed")
        self.client.wait.side_effect=wait
        obj=night.Night()
        obj.handle(self.live)
        try:
            self.assertTrue(joined.wait(1))
            self.assertTrue(done.wait(1))
            self.assertTrue(obj.busy)
        finally:
            go.set()
        self.finish(obj)

    def test_advance_day_rejects_stale_dispatch_and_late_result(self):
        go,joined=Event(),Event()
        def authorize(seat,day):
            if day==0:
                joined.set()
                go.wait(2)
            return True
        obj=night.Night(allowed=["p2"],authorized=authorize)
        obj.handle(self.live)
        self.assertTrue(joined.wait(1))
        self.live=frame(1,late=False)
        obj.handle(self.live)
        go.set()
        self.finish(obj)
        self.assertFalse(self.calls)
        self.live=frame(1)
        obj.handle(self.live)
        self.finish(obj)
        self.assertEqual(self.calls,["p2"])
        obj.handle(frame(0))
        self.finish(obj)
        self.assertEqual(self.calls,["p2"])

    def test_close_stop_and_manual_during_read(self):
        for reason in ("stop","close","day","seat","session","menu","grant","routine"):
            self.live=frame()
            obj=night.Night(allowed=["p2"])
            self.stop.exists.return_value=False
            def view(seat):
                row=self.view(seat)
                if reason=="stop": self.stop.exists.return_value=True
                elif reason=="close": obj.close()
                elif reason=="seat": row["manual"]=1
                elif reason=="day": row["day"]=1
                elif reason=="menu": row["menu"]="ShippingMenu"
                elif reason=="grant": row["grants"]={}
                else: row[reason]="other"
                return row
            self.client.view.side_effect=view
            obj.handle(self.live)
            self.finish(obj)
        self.assertFalse(self.calls)

    def test_external_authorization_refused(self):
        obj=night.Night(authorized=lambda seat,day:False)
        obj.handle(self.live)
        self.finish(obj)
        self.assertFalse(self.calls)

    def test_stopped_while_waiting_requests_cancel(self):
        obj=night.Night(allowed=["p2"])
        cancelled=[]
        def wait(job,*,timeout,stop):
            obj.close()
            cancelled.append(stop())
            return dict(status="cancelled")
        self.client.wait.side_effect=wait
        obj.handle(self.live)
        self.finish(obj)
        self.assertEqual(cancelled,[True])
