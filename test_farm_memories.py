"""用临时日程账本、模拟原生回执和固定答复核对结伴记忆。"""

from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import farm_crew as crew
import farm_ledger
from farm_memories import Memories, rain, walk_recall
from farm_outing import Invitation
import test_farm_cooperation as coop


def weather(kind="Rain", clock=1200):
    host = dict(weather=kind, season="spring", name="private-name", people=["private-people"],
                dayOfMonth=4, calendar=[], money=34567)
    return dict(time=clock, control=dict(native=dict(host=host)), save="private-save")


class MemoryTest(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.multiple(crew, SAVE="private-save", HOST="private-name", ROOT=root))
        self.actors = {"p2":["-201",1], "p3":["-202",2], "p4":["-203",3]}

    def trip(self, day, pair=("p2","p3"), place="森林", result="done", other=None):
        state = dict(day=day, farmers={s:a[0] for s,a in self.actors.items()}, note="private-note")
        with farm_ledger.recording(None) as book:
            for seat in pair:
                target = other if seat == pair[-1] and other else place
                book.save(state, start=(seat, dict(action="outing", target=target)))
            for seat in pair:
                if seat != pair[-1] or result:
                    book.save(state, finish=(seat, result if seat == pair[-1] else "done"))

    def test_shared_return_only_in_current_farm_host_and_seats(self):
        self.trip(10)
        self.assertEqual(Memories(11, self.actors).recall(), "昨天 P2 和 P3 一起去过森林。")
        for scope in (dict(SAVE="other"), dict(HOST="other")):
            with patch.multiple(crew, **scope):
                self.assertFalse(Memories(11, self.actors).recall())
        self.assertFalse(Memories(11, dict(self.actors, p2=["-210",1])).recall())
        self.assertFalse(Memories(11, {"p3":self.actors["p3"], "p4":self.actors["p4"]}).recall())

    def test_partial_and_mismatched_trips_never_form_a_pair(self):
        for i, result in enumerate((None, "cancelled", "returned", "unknown", "blocked")):
            self.trip(i, result=result)
        self.trip(5, other="小镇")
        self.trip(6, place="private-value")
        self.trip(7, pair=("p2",))
        self.trip(7, pair=("p3",))
        self.trip(8, pair=("p2","p3","p4"))
        self.assertFalse(Memories(9, self.actors).recall())

    def test_current_future_and_old_days_do_not_leak(self):
        self.trip(1)
        self.trip(30, place="小镇")
        self.trip(31, place="巴士站")
        self.assertIn("森林", Memories(29, self.actors).recall())
        self.assertFalse(Memories(30, self.actors).recall())
        self.assertIn("小镇", Memories(31, self.actors).recall())

    def test_missing_or_damaged_ledger_does_not_create_or_overwrite_it(self):
        path = farm_ledger._path()
        self.assertFalse(Memories(4, self.actors).recall())
        self.assertFalse(path.exists())
        path.write_bytes(b"damaged")
        self.assertFalse(Memories(4, self.actors).recall())
        self.assertIsNone(walk_recall(4, self.actors))
        self.assertEqual(path.read_bytes(), b"damaged")

    def walks(self, day, *walks):
        state = dict(day=day, farmers={s:a[0] for s,a in self.actors.items()})
        with farm_ledger.recording(None) as book:
            for seat, place, result in walks:
                book.save(state, start=(seat, dict(action="follow", target="同行")))
                book.save(state, finish=(seat, result), visited=place)

    def test_walk_only_latest_verified_public_destination_with_host(self):
        self.walks(4, ("p2","Mountain","done"), ("p3","Beach","done"), ("p4","Farm","done"),
                   ("p4","Saloon","returned"), ("p2","Town","unknown"), ("p3","private-map","done"))
        self.walks(5, ("p2","Forest","done"))
        self.assertIsNone(walk_recall(4, self.actors))
        self.assertEqual(walk_recall(5, self.actors), ("p3","昨天你们一起去过海滩。"))
        self.assertEqual(walk_recall(6, self.actors), ("p2","昨天你们一起去过森林。"))
        self.assertEqual(walk_recall(5, dict(self.actors, p3=["-299",2])), ("p2","昨天你们一起去过山区。"))
        self.assertIsNone(walk_recall(34, self.actors))
        for scope in (dict(SAVE="elsewhere"), dict(HOST="other-host")):
            with patch.multiple(crew, **scope):
                self.assertIsNone(walk_recall(6, self.actors))

    def test_follow_does_not_enter_model_or_pair_history(self):
        self.walks(4, ("p2","Beach","done"), ("p3","Beach","done"))
        mem = Memories(5, self.actors)
        self.assertFalse(mem.recall())
        invite = Invitation({"p2":None,"p3":None}, 90)
        mem.prepare(invite, weather())
        self.assertNotIn("海滩", invite.question()[2])
        self.assertNotIn("Beach", invite.question()[2])

    def test_daily_rotation_and_familiar_pair_after_break(self):
        seats = list(self.actors)
        self.assertEqual(Memories(1, self.actors).choose(seats, 1), ("p3","p4"))
        self.trip(1)
        self.trip(2, pair=("p3","p4"))
        memories = Memories(3, self.actors)
        self.assertEqual(set(memories.choose(seats, 0)), {"p2","p4"})
        self.assertEqual(memories.choose(seats[1:], 1), ("p4","p3"))
        self.trip(3, pair=("p2","p4"))
        self.trip(4, pair=("p2","p4"))
        self.assertEqual(set(Memories(7, self.actors).choose(seats, 0)), {"p2","p4"})

    def test_questions_only_recall_shared_places_and_public_weather(self):
        self.trip(0, place="private-value")
        self.trip(1, place="森林")
        self.trip(2, pair=("p2","p4"), place="小镇")
        self.trip(3, place="巴士站")
        invite = Invitation({"p2":None,"p3":None}, 90)
        memory = Memories(4, self.actors)
        memory.prepare(invite, weather())
        for destination in ("", "Saloon"):
            invite.destination = destination
            _, _, text = invite.question()
            self.assertIn("春", text)
            self.assertIn("雨", text)
            self.assertIn("一起去过巴士站、森林", text)
            for private in ("private", "34567", "-201", "p2", "P3", "一起去过小镇"):
                self.assertNotIn(private, text)
        self.assertNotIn("小镇", text)

    def test_only_ordinary_rain_at_opening_time(self):
        memory = Memories(4, self.actors)
        invite = Invitation({"p2":None,"p3":None}, 90)
        self.assertNotIn("invite:Saloon", invite.question()[1])
        for kind, clock, eligible in [
                ("Rain",1150,False), ("Rain",1200,True), ("Storm",1750,True), ("Storm",1800,False),
                ("GreenRain",1200,False), ("Sun",1200,False), ("private-weather",1300,False)]:
            frame = weather(kind, clock)
            self.assertEqual(rain(frame), kind in ("Rain", "Storm"))
            memory.prepare(invite, frame)
            self.assertEqual("invite:Saloon" in invite.question()[1], eligible)
            self.assertNotIn("private", invite.question()[2])
        frame = weather()
        frame["control"]["native"]["host"]["calendar"] = [dict(day=4,festival=True)]
        memory.prepare(invite, frame)
        self.assertNotIn("invite:Saloon", invite.question()[1])

    def test_stale_forecast_cannot_offer_indoor_trip(self):
        invite = Invitation({"p2":None,"p3":None}, 90)
        memory = Memories(4, self.actors)
        frame = weather()
        with patch("time.time", return_value=1000):
            for stamp, fresh in [(997000,True),(996999,False),(1000001,False),("999999",False)]:
                frame["control"]["native"]["hostUpdated"] = stamp
                self.assertEqual(rain(frame), fresh)
                memory.prepare(invite, frame)
                self.assertEqual("invite:Saloon" in invite.question()[1], fresh)
                self.assertEqual("下雨" in invite.question()[2], fresh)

    def test_malformed_context_cannot_add_destination_or_custom_prompt(self):
        invite = Invitation({"p2":None,"p3":None}, 90)
        frame = weather()
        host = frame["control"]["native"]["host"]
        host.update(season={"private":"spring"}, weather=["private-Rain"])
        memory = Memories(4, self.actors)
        memory.prepare(invite, frame)
        self.assertNotIn("invite:Saloon", invite.question()[1])
        self.assertNotIn("private", invite.question()[2])
        host.update(weather="Rain", calendar=["private"])
        memory.prepare(invite, frame)
        self.assertNotIn("invite:Saloon", invite.question()[1])


class RainTripTest(unittest.TestCase):
    def setUp(self):
        game = self.game = coop.Cooperation()
        self.addCleanup(game.doCleanups)
        game.setUp()
        game.native["host"].update(season="spring", weather="Rain")
        game.frame.update(time=1200)

    def test_follow_memory_shows_only_with_player_permission(self):
        game = self.game
        state = dict(day=3, farmers={"p2":game.rows["p2"]["farmer"]})
        with farm_ledger.recording(None) as book:
            book.save(state, start=("p2", dict(action="follow", target="同行")))
            book.save(state, finish=("p2", "done"), visited="Mountain")
        self.assertFalse(game.begin().cooperation_log)
        today = game.begin(together=True)
        self.assertIn("昨天你们一起去过山区。", today.cooperation_log[0])
        self.assertFalse(today.outing_log)

    def test_rain_round_trip_needs_two_answers_and_no_extra_calls(self):
        game = self.game
        r = game.outing("invite:Saloon", "join:Saloon")
        with farm_ledger.recording(None) as r.book:
            game.invite_pair(r)
            game.step(r, 2)
        self.assertEqual(game.outing_ask.call_count, 2)
        self.assertEqual(r.free_left, {"p2":0, "p3":0})
        self.assertEqual([job["op"] for job in game.jobs],
                         ["travel","walk","travel","emote","emote","travel","travel"])
        self.assertEqual(Memories(5, r.grant["actors"]).recall(), "昨天 P2 和 P3 一起去过酒吧。")
        game.frame["time"] = 2200
        game.night["due"] = True
        game.wake(game.frame)
        self.assertFalse(game.begin(("p2","p3"), free=1).outing_log)
        again = game.begin(("p2","p3"), free=1, explore=True)
        self.assertEqual(again.outing_log, ["昨天 P2 和 P3 一起去过酒吧。"])
        self.assertEqual(game.outing_ask.call_count, 2)

    def test_weather_change_while_leader_is_away_only_brings_leader_back(self):
        game = self.game
        r = game.outing("invite:Saloon", "join:Saloon")

        def change_weather(job, receipt):
            game.landing(job, receipt)
            if job["outing"]["step"] == "lead":
                game.native["host"]["weather"] = "Sun"

        game.after = change_weather
        with farm_ledger.recording(None) as r.book:
            game.invite_pair(r)
            game.step(r, 2)
        self.assertEqual({job["seat"] for job in game.jobs}, {"p2"})
        self.assertEqual(game.jobs[-1]["args"]["map"], "Farm")
        self.assertFalse(Memories(5, r.grant["actors"]).recall())

    def test_weather_change_before_departure_cancels_without_jobs(self):
        game = self.game
        r = game.outing("invite:Saloon", "join:Saloon")
        game.invite_pair(r)
        game.native["host"]["weather"] = "Sun"
        game.step(r, 2)
        self.assertFalse(game.jobs)
        self.assertEqual(r.left, {"p2":2, "p3":2})

    def test_weather_expires_before_invitation_does_not_charge_guest(self):
        game = self.game
        r = game.outing("invite:Saloon")
        game.step(r)
        r.invite.reply.result(timeout=1)
        game.native["hostUpdated"] = 996999
        game.step(r)
        self.assertFalse(game.jobs)
        self.assertIsNone(r.invite)
        self.assertEqual(game.outing_ask.call_count, 1)
        self.assertEqual(r.free_left, {"p2":0, "p3":1})
