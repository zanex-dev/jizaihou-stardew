"""助手作业的授权、体力、身份、逐格归属和互斥回归。"""
from concurrent.futures import ThreadPoolExecutor
from contextlib import redirect_stderr
from copy import deepcopy
from io import StringIO
import json
from threading import Event, Lock, get_ident
from unittest.mock import patch

import farm_crew as crew
import farm_permissions as cli
from test_native_loop import NativeCase, SAMPLE


class PermissionsTest(NativeCase):
    def test_water_only_named_tiles_and_stop_on_energy_drop(self):
        def first(job):
            self.seats["p2"]["energy"] = 2
            return SAMPLE["receipts"][0]

        self.replies = [first]
        result = crew.work_tiles("p2", "water", [[3, 7], [4, 7]])
        self.assertEqual(result["done"], [[3, 7]])
        self.assertEqual(result["remaining"], [[4, 7]])
        self.assertFalse(result["unknown"])
        self.assertEqual([(job["seat"], job["op"], job["args"]) for job in self.actions],
                         [("p2", "water", dict(owner="p2", map="Farm", tile=[3, 7]))])

    def test_cli_harvest_and_unfinished(self):
        harvested = deepcopy(SAMPLE["cases"]["harvested"]["receipt"])
        harvested["done"] = [[8, 47]]
        harvested["evidence"]["tile"] = [8, 47]
        empty = dict(SAMPLE["cases"]["nothing_to_harvest"]["receipt"], skipped=[[9, 47]])
        blocked = dict(status="blocked", reason="bag_full", done=[], skipped=[], unknown=[], remaining=[[10, 47]],
                       evidence=dict(map="Farm", beforeSample=61, attempted=False, readyBefore=True))
        self.replies = [harvested, empty, blocked]
        code, result = self.cli("harvest", "p3", "8,47", "9,47", "10,47")
        self.assertEqual(code, 1)
        self.assertEqual(result["done"], [[8, 47]])
        self.assertEqual(result["skipped"], [[9, 47]])
        self.assertEqual(result["remaining"], [[10, 47]])
        self.assertEqual([job["args"]["tile"] for job in self.actions], [[8, 47], [9, 47], [10, 47]])
        self.assertTrue(all((job["seat"], job["op"]) == ("p3", "harvest") for job in self.actions))

    def test_refuse_entire_batch_if_invalid(self):
        for tiles in ([[3, 7], [3, 43]], [[39, 7]], [[True, 7]], [[10, 7], [10, 7]], [], [[i, 7] for i in range(3, 12)]):
            with self.subTest(tiles=tiles), self.assertRaises(ValueError):
                crew.work_tiles("p2", "water", tiles)
        with self.assertRaises(ValueError):
            crew.work_tiles("p1", "harvest", [[3, 7]])
        self.host.assert_not_called()
        self.assertFalse(list(self.root.glob("*.action")))

    def test_unknown_result_is_not_requeued(self):
        wrong = dict(SAMPLE["receipts"][0], done=[[5, 7]])
        interrupted = SAMPLE["cases"]["water_interrupted"]["receipt"]
        for i, reply in enumerate((wrong, interrupted, dict(interrupted, status="unknown", reason="timeout"))):
            with self.subTest(reply=reply):
                self.frame["control"]["session"] = str(i)*32
                self.replies = [reply]
                result = crew.work_tiles("p2", "water", [[3, 7], [4, 7]])
                self.assertEqual(result["remaining"], [[4, 7]])
                self.assertEqual(result["unknown"], [[3, 7]])
                self.assertFalse(result["done"])
                self.assertEqual(len(self.actions), i+1)

    def test_change_of_day_after_first_tile(self):
        def next_day():
            frame = self.read()
            if self.actions:
                self.frame["control"]["day"] = self.seats["p2"]["day"] = 1
            return frame

        self.host.side_effect = next_day
        self.replies = [SAMPLE["receipts"][0]]
        result = crew.work_tiles("p2", "water", [[3, 7], [4, 7]])
        self.assertEqual(result["done"], [[3, 7]])
        self.assertEqual(result["unknown"], [[4, 7]])
        self.assertFalse(result["remaining"])
        self.assertEqual(len(self.actions), 1)

    def test_wrong_save_role_location_stop_and_menu(self):
        for target, key, value in ((self.frame, "save", "other"), (self.frame, "time", 2200),
                                   (self.frame, "paused", True), (self.native, "seats", {}),
                                   (self.frame["control"]["players"]["p1"], "menu", "ReadyCheckDialog"),
                                   (self.seats["p3"], "name", "wrong"),
                                   (self.seats["p2"], "menu", "LetterViewerMenu"),
                                   (self.seats["p2"], "dialogue", True),
                                   (self.seats["p2"], "map", "Town")):
            with self.subTest(key=key), patch.dict(target, {key: value}):
                result = crew.work_tiles("p2", "harvest", [[3, 7]])
                self.assertTrue(result["reason"])
                self.assertEqual(result["unknown"], [[3, 7]])
                self.assertFalse(result["remaining"])
        self.assertFalse(self.actions)
        self.assertFalse(list(self.root.glob("*.action")))

    def test_tool_mismatch_blocks_before_call(self):
        self.assertTrue(cli.capabilities("p3")["water"])
        self.seats["p2"]["capabilities"].remove("harvest")
        self.seats["p2"]["grants"]["water"] = "invalid"
        for action in ("water", "harvest"):
            self.assertFalse(cli.capabilities("p2")[action])
            self.assertTrue(crew.work_tiles("p2", action, [[3, 7]])["reason"])
        self.assertFalse(self.actions)
        self.assertFalse(list(self.root.glob("*.action")))

    def test_stop_while_reading_state(self):
        def stop():
            crew.STOP.touch()
            return self.read()

        self.host.side_effect = stop
        result = crew.work_tiles("p2", "water", [[3, 7]])
        self.assertEqual(result["unknown"], [[3, 7]])
        self.assertFalse(self.actions)

    def test_control_lock_excludes_other_controllers(self):
        with crew.control_lock(), redirect_stderr(StringIO()), self.assertRaises(SystemExit):
            cli.main(["water", "p2", "3,7"])
        self.host.assert_not_called()
        self.replies = [SAMPLE["receipts"][0]]
        self.assertEqual(self.cli("water", "p2", "3,7")[0], 0)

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

    def test_reject_wrong_seat_names_extra_parameters_and_invalid_coordinates(self):
        for seat in ("p1", "p4", "B", "auto"):
            with self.subTest(seat=seat), self.assertRaises(ValueError):
                crew.validate(seat, move("harvest", tiles=[[3, 7]]), "Farm")
        for action in (
            move("talk_to", name=""), move("talk_to", name=True), move("talk_to", name="Pierre\nRobin"),
            move("talk_to", name="Pierre", gift_item="(O)24"), move("emote", name="/help"),
            move("walk_to", x=0, y=True), move("walk_to", x=301, y=9),
            move("walk_to", x=10, y=10, map="SeedShop"),
            move("travel_to", location="Town", tile=[9, 10]), move("look", radius=8, action="claim"),
            move("fish", tries=2), move("rest", minutes=600),
            move("clear_area", x=3, y=7, w=6, h=5), move("till_area", x=3, y=6, w=1, h=1),
            move("plant", item="472", area=[38, 37, 1, 2]),
            move("harvest", tiles=[[3, 7]], owner="p3"), move("harvest", tiles=[[3, 7], [3, 43]]),
            move("use_tool", tool="Watering Can", tiles=[[3, 7]], seat="p3"),
            dict(move("harvest", tiles=[[3, 7]]), seat="p3"),
        ):
            with self.subTest(action=action), self.assertRaises(ValueError):
                crew.validate("p2", action, "Farm")
        with self.assertRaises(ValueError):
            crew.validate("p2", move("harvest", tiles=[[3, 7]]), "Town")
        self.assertEqual(crew.validate("p2", move("harvest", tiles=[[3, 7]]), "Farm"),
                         ("harvest", dict(tiles=[[3, 7]])))
        self.host.assert_not_called()


def move(op, **fields):
    return dict(tool=op, args=json.dumps(fields, ensure_ascii=False))


def water():
    return move("use_tool", tool="Watering Can", tiles=[[3, 7], [4, 7]])


class FreePlayTest(NativeCase):
    def setUp(self):
        super().setUp()
        self.enterContext(patch.multiple(crew, FREE_POLL=.005, FREE_COOLDOWN=(0, 0)))
        self.players = self.frame["control"]["players"]
        self.players["p1"].update(focused=True, map="Farm", menu=None)
        self.frame.update(help=None, orders=[])
        self.frame["routine"]["updated"] = self.now()
        self.native.update(
            night=dict(day=0, due=False, blocked=False, waiting=False, readyCheck=False, changingDay=False),
            host=dict(name="host", season="spring", dayOfMonth=1, weather="sunny"), hostUpdated=self.now(),
        )
        for seat, row in self.seats.items():
            self.players[seat] = dict(name=row["name"], focused=True, busy=False, menu=None, map="Farm",
                                      activeRequest=None, minigame=None, festival=None)
            row.update(world=dict(name=row["name"], season="spring", dayOfMonth=1, weather="sunny",
                                  nearby=[], people=[], calendar=[], quests=[], home="Cabin_"+seat,
                                  bed=[5, 6], entry=[3, 9], farmGate=[11, 20]), worldUpdated=self.now(),
                       options=dict(visits=[], social=dict(messages=[], menuStamp=None, emotes=["love"])),
                       sleep="awake", selectedSlot=0, capacity=6, space=6, emptySlots=list(range(6)), items=[])
            for op in ("say", "emote", "close_menu", "talk"):
                row["capabilities"].append(op)
                row["grants"][op] = f"{len(row['grants']):032x}"
        self.me = self.seats["p2"]
        self.me["farmer"] = "-202"
        self.social = self.me["options"]["social"]
        self.me["world"].update(year=1, nearby=[dict(x=6, y=5, terrain="HoeDirt")])
        self.me["options"]["visits"] = [dict(name="Pierre", label="皮埃尔", map="Farm", tile=[6, 5])]
        self.ticket = dict(id="b"*32, to="p2", at=dict(map="Farm", x=5, y=5))

    def play(self, *actions, say="", change=None):
        # 让模型等到控制器在后台推理期间确实读取下一帧。下一次决策只负责结束单测。
        waiting, release, returned = Event(), Event(), Event()
        contexts = []
        owner = get_ident()
        guard = Lock()
        reads = 0

        def decide(seat, context):
            self.assertNotEqual(get_ident(), owner)
            self.assertEqual(seat, "p2")
            contexts.append(deepcopy(context))
            if len(contexts) == 1:
                waiting.set()
                self.assertTrue(release.wait(2))
                returned.set()
                return dict(say=say, actions=list(actions), memory="原计划"), ""
            crew.STOP.touch()
            return dict(say="", actions=[], memory=""), ""

        def poll():
            with guard:
                return snapshot()

        def snapshot():
            nonlocal reads
            reads += 1
            if waiting.is_set() and not release.is_set():
                if change:
                    change()
                release.set()
            if reads > 40:
                crew.STOP.touch()
            for row in self.seats.values():
                row["updated"] = self.now()
            return self.read()

        crew.STOP.unlink(missing_ok=True)
        self.host.side_effect = poll
        with patch.object(crew, "decide", side_effect=decide):
            try:
                crew.play("p2")
                self.assertTrue(release.is_set(), "推理期间控制器未再读帧")
            finally:
                release.set()
        self.assertTrue(returned.wait(1), "模型未收到本席上下文或控制器在推理中停止读帧")
        self.assertFalse(list(self.root.glob("*.action")))
        return contexts

    def test_capabilities_do_not_advertise_field_work_behind_a_menu_or_at_night(self):
        self.assertTrue(cli.capabilities("p2")["water"])
        for obj, change in (
            (self.me, dict(menu="LetterViewerMenu")), (self.me, dict(dialogue=True)),
            (self.me, dict(sleep="waiting")), (self.frame, dict(time=2200)),
            (self.native["night"], dict(due=True)), (self.native["night"], dict(changingDay=True)),
        ):
            with self.subTest(change=change), patch.dict(obj, change):
                info = cli.capabilities("p2")
                self.assertFalse(info["water"] or info["harvest"])
        self.assertFalse(self.actions)

    def test_model_controller_uses_the_same_tile_checks(self):
        self.replies = SAMPLE["receipts"][:2]
        self.play(water())
        self.assertEqual([(j["seat"], j["op"], j["args"]["tile"]) for j in self.actions],
                         [("p2", "water", [3, 7]), ("p2", "water", [4, 7])])
        self.assertEqual([j["seq"] for j in self.actions], [7, 8])
        self.assertEqual([j["farmer"] for j in self.actions], ["-202", "-202"])
        self.assertFalse(list(self.root.glob("*.pending")))

    def test_takeover_and_f7_cannot_use_old_model_answers(self):
        for obj, change in (
            (self.frame["routine"], dict(id="f"*32)),
            (self.frame["control"], dict(session="e"*32)),
            (self.me, dict(farmer="333")), (self.me, dict(screen=3)),
            (self.me, dict(nextSeq=8)), (self.me, dict(tile=[6, 5])),
            (self.me, dict(name="B")), (self.players["p2"], dict(name="B")),
            (self.frame, dict(save="elsewhere")), (self.frame, dict(paused=True)),
            (self.players["p1"], dict(focused=False)), (self.players["p2"], dict(focused=False)),
            (self.players["p2"], dict(map="Town")), (self.native["night"], dict(readyCheck=True)),
        ):
            with self.subTest(change=change), patch.dict(obj):
                self.play(water(), say="我来浇水", change=lambda: obj.update(change))
                self.assertFalse(self.actions)

    def test_late_decision_after_manual_control(self):
        def manual():
            self.frame["routine"]["manual"]["p2"] = self.me["manual"] = 1
        self.play(water(), say="我来浇水", change=manual)
        self.assertFalse(self.actions)

    def test_no_work_after_day_change(self):
        def next_day():
            self.frame["control"]["day"] = self.native["night"]["day"] = 1
            for row in self.seats.values():
                row["day"] = 1
        contexts = self.play(water(), say="原来的消息", change=next_day)
        self.assertFalse(self.actions)
        self.assertNotIn("原计划", json.dumps(contexts[1:], ensure_ascii=False))

    def test_menu_appearing_during_decision_prevents_even_chat(self):
        def notice():
            self.players["p2"]["menu"] = self.me["menu"] = "LetterViewerMenu"
        self.play(water(), say="原来的消息", change=notice)
        self.assertFalse(self.actions)

    def test_bedtime_wins_over_a_pending_model_answer(self):
        self.me["capabilities"].append("bedtime")
        self.me["grants"]["bedtime"] = "d"*32

        def late():
            self.frame["time"] = 2200
            self.native["night"]["due"] = True

        def slept(job):
            self.assertEqual((job["op"], job["seat"]), ("bedtime", "p2"))
            self.assertEqual(job["args"]["map"], self.me["world"]["home"])
            self.assertEqual(job["args"]["tile"], self.me["world"]["bed"])
            self.me.update(map=job["args"]["map"], tile=job["args"]["tile"], sleep="waiting")
            return dict(status="completed", outcome="done", reason="waiting",
                        done=[], skipped=[], remaining=[], unknown=[],
                        evidence=dict(beforeSample=41, answerSample=42, afterSample=43,
                                      attempted=True, actorConfirmed=True, inBed=True, phase="waiting",
                                      map=job["args"]["map"], tile=job["args"]["tile"]))
        self.replies = [slept]
        self.play(water(), say="不要执行", change=late)
        self.assertEqual([j["op"] for j in self.actions], ["bedtime"])
        self.assertFalse(list(self.root.glob("*.pending")))

    def test_close_only_current_safe_menu_once(self):
        self.players["p2"]["menu"] = self.me["menu"] = "GameMenu"
        self.social["menuStamp"] = stamp = "9"*32

        def close(job):
            self.assertEqual(job["args"]["data"], dict(menu=stamp))
            self.players["p2"]["menu"] = self.me["menu"] = None
            self.social["menuStamp"] = None
            return dict(status="completed", outcome="done", reason="closed",
                        done=[], skipped=[], remaining=[], unknown=[],
                        evidence=dict(beforeSample=41, afterSample=42, map="Farm", tile=[5, 5],
                                      actorConfirmed=True, attempted=True, menu=stamp))
        self.replies = [close]
        self.play(move("close_menu"))
        self.assertEqual([j["op"] for j in self.actions], ["close_menu"])

    def test_changed_page_of_same_game_menu_is_not_closed(self):
        self.players["p2"]["menu"] = self.me["menu"] = "GameMenu"
        self.social["menuStamp"] = "9"*32
        self.play(move("close_menu"), change=lambda: self.social.update(menuStamp="8"*32))
        self.assertFalse(self.actions)

    def test_reassigned_help_and_pot_orders_invalidate_old_answer(self):
        for key in ("help", "orders"):
            with self.subTest(key=key), patch.dict(self.frame):
                ticket = deepcopy(self.ticket)
                if key == "help":
                    self.frame["help"] = ticket
                else:
                    ticket["pot"] = dict(x=5, y=6)
                    self.frame["orders"] = [dict(ticket=ticket, receipt=None)]
                self.play(water(), say="马上到", change=lambda:ticket.update(to="p3", id="c"*32))
                self.assertFalse(self.actions)

    def test_same_ticket_id_with_changed_spot_drops_all_actions(self):
        self.frame["help"] = self.ticket
        self.play(water(), say="原处见", change=lambda: self.ticket["at"].update(x=6))
        self.assertFalse(self.actions)

    def test_stop_does_not_wait_for_model_or_dispatch_the_answer(self):
        waiting, release, finished = Event(), Event(), Event()

        def decide(*args):
            waiting.set()
            release.wait(4)
            finished.set()
            return dict(say="不应发出", actions=[water()], memory=""), ""

        with patch.object(crew, "decide", side_effect=decide), ThreadPoolExecutor(1) as pool:
            future = pool.submit(crew.play, "p2")
            try:
                self.assertTrue(waiting.wait(1))
                crew.STOP.touch()
                future.result(timeout=1)
                self.assertFalse(finished.is_set())
            finally:
                crew.STOP.touch()
                release.set()
                self.assertTrue(finished.wait(1))
        self.assertFalse(self.actions)
        self.assertFalse(list(self.root.glob("*.action")))

    def test_valid_speech_and_duplicate_chat_cursor(self):
        self.social["messages"] = [
            dict(day=1, seq=1, text="其他日消息"),
            dict(day=0, seq=2, text="问候甲"),
            dict(day=0, seq=3, text="问候乙"),
            dict(day=0, seq=4, text="问候乙"),
        ]

        def spoken(job):
            self.assertEqual((job["seat"], job["op"], job["args"]["data"]["text"]), ("p2", "say", "你好"))
            return dict(status="completed", outcome="done", reason="游戏内已发送",
                        done=[], skipped=[], remaining=[], unknown=[],
                        evidence=dict(beforeSample=41, afterSample=42, map="Farm", tile=[5, 5],
                                      actorConfirmed=True, attempted=True))
        self.replies = [spoken]
        contexts = self.play(say="你好")
        self.assertEqual(len(self.actions), 1)
        self.assertEqual(len(contexts), 2)
        first, second = (json.dumps(c, ensure_ascii=False) for c in contexts)
        for word, count in (("问候甲", 1), ("问候乙", 2)):
            self.assertEqual(first.count(word), count)
            self.assertNotIn(word, second)
        self.assertNotIn("其他日消息", first)
        self.assertNotIn(self.me["grants"]["water"], first)

    def test_speech_without_local_confirmation_does_not_authorize_later_actions(self):
        self.replies = [dict(status="completed", outcome="done", reason="sent",
                        done=[], skipped=[], remaining=[], unknown=[],
                        evidence=dict(beforeSample=41, afterSample=42, map="Farm", tile=[5, 5],
                                      actorConfirmed=False, attempted=True))]
        self.play(water(), say="你好")
        self.assertEqual([j["op"] for j in self.actions], ["say"])
        self.assertTrue(list(self.root.glob("*.pending")))

    def test_chat_commands_and_multiline_input_are_not_sent(self):
        for line in ("/help", "  /kick A", "普通文字\n/help", "消息\x00"):
            with self.subTest(line=line):
                self.play(say=line)
                self.assertFalse(self.actions)

    def test_unseen_menu_after_speaking_must_not_be_closed_by_the_old_plan(self):
        def spoken(job):
            self.players["p2"]["menu"] = self.me["menu"] = "GameMenu"
            self.social["menuStamp"] = "7"*32
            return dict(status="completed", outcome="done", reason="said",
                        done=[], skipped=[], remaining=[], unknown=[],
                        evidence=dict(beforeSample=41, afterSample=42, map="Farm", tile=[5, 5],
                                      actorConfirmed=True, attempted=True))
        self.replies = [spoken]
        self.play(move("close_menu"), say="你好")
        self.assertEqual([j["op"] for j in self.actions], ["say"])

    def test_ambiguous_display_name_is_not_assigned_to_either_villager(self):
        self.me["options"]["visits"].append(dict(name="Sam", label="皮埃尔", map="Town", tile=[7, 2]))
        self.play(move("talk_to", name="皮埃尔"))
        self.assertFalse(self.actions)

    def test_model_context_only_includes_own_public_fields(self):
        self.farm["crops"].append(dict(x=3, y=43, water=False, harvest=True))
        self.me.update(items=[dict(id="(O)24", slot=1, displayName="防风草", count=1, quality=0,
                                   stamp="local-private-instance")], emptySlots=[0, 2, 3, 4, 5], space=5)
        self.frame["help"] = self.ticket
        context = self.play()[0]
        self.assertEqual(context["责任田左上右下"], crew.PLOTS["p2"])
        self.assertEqual([c["y"] for c in context["农场"]], [7, 7, 7, 7])
        data = json.dumps(context, ensure_ascii=False)
        self.assertIn("防风草", data)
        for private in ("local-private-instance", self.ticket["id"], self.frame["control"]["session"],
                        self.frame["routine"]["id"], self.me["grants"]["water"]):
            self.assertNotIn(private, data)

    def test_model_cannot_assign_extra_parameters_or_foreign_cells(self):
        for invalid in (move("harvest", owner="p3", tiles=[[3, 7]]),
                        move("use_tool", tool="Watering Can", tiles=[[3, 7], [3, 43]])):
            with self.subTest(invalid=invalid):
                self.play(invalid)
                self.assertFalse(self.actions)
