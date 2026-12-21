"""自由模式用临时投递槽和仿真本席帧，不启动模型、游戏或聊天服务。"""
import json
from unittest.mock import patch

from farm_gateway import Gateway
from farm_permissions import capabilities, execute, observe
from test_native_loop import NativeCase, SAMPLE


class FreeMoves(NativeCase):
    def setUp(self):
        super().setUp()
        self.row = self.seats["p2"]
        self.world = dict(name="A", home="Cabin_1", entry=[4, 8], farmGate=[9, 11], bed=[5, 3],
                          year=1, season="spring", dayOfMonth=1, weather="Rain", calendar=[dict(day=13)],
                          quests=[dict(id="2", done=True)], nearby=[dict(x=4, y=5, id="(O)784")],
                          people=[dict(name="Sam", birthday=True, map="Town", x=4, y=8)])
        self.social = dict(emotes=["happy"], messages=[], menuStamp=None)
        self.options = dict(social=self.social, visits=[dict(name="Sam", label="山姆", map="Town",
                            tile=[4, 8], gift=dict(id="(O)24", stamp="private"))])
        self.seed = dict(id="(O)472", name="Seeds", displayName="防风草种子", plain=True, safe=True,
                         quality=0, count=2, slot=1, stamp="fresh", type="StardewValley.Object")
        rod = dict(id="(T)BambooPole", name="竿", type="StardewValley.Tools.FishingRod", quality=0,
                   count=1, slot=0, stamp="rod", safe=False)
        self.row.update(world=self.world, worldUpdated=self.now(), options=self.options, sleep="awake",
                        items=[rod,self.seed], emptySlots=[2], capacity=3, space=1, selectedSlot=0)
        self.native.update(night=dict(day=0, due=False, blocked=False, readyCheck=False, changingDay=False))
        self.farm.update(day=1, year=1, season="spring", pets=0, planted={}, tillable=[[8,3,6]],
                         catalog=[dict(id="472", name="Seeds", days=4, price=20, regrow=0, qty=1,
                                       value=35, giantSafe=False)],
                         empty=[dict(x=x, y=8, wet=True) for x in (3, 4, 5)])
        for op in ("sow","travel","talk","emote","say","close_menu","clear_area","till_area","fish","rest"):
            self.row["grants"][op] = "a"*32
            self.row["capabilities"].append(op)

    def run_move(self, tool, /, *, expected=None, current=lambda:True, **args):
        view = expected or Gateway().view("p2")
        return execute("p2", tool, args, expected=view, current=current)

    def complete(self, job):
        op, args = job["op"], job["args"]
        tile, data = args["tile"], args.get("data", {})
        facts = dict(map=args["map"], tile=tile, beforeSample=self.row["sample"],
                     afterSample=self.row["sample"]+2, actorConfirmed=True, attempted=True)
        result = dict(status="completed", outcome="done", reason="无需读这行", evidence=facts,
                      done=[], skipped=[], remaining=[], unknown=[])
        if op == "sow":
            seed = next(i for i in self.row["items"] if i["slot"] == data["slot"])
            count = seed["count"]
            facts.update(data, cropBefore=None, cropAfter="472", itemId="(O)472", itemDelta=-1,
                         stackBefore=count, stackAfter=count-1)
            seed["count"] -= 1
            if seed["count"] == 0:
                self.row["items"].remove(seed)
                self.row["emptySlots"].append(seed["slot"])
                self.row["space"] += 1
            result["done"] = [tile]
        if op == "emote":
            facts.update(emote=data["text"])
        if op == "close_menu":
            facts.update(menu=self.social["menuStamp"])
        if op == "fish":
            facts.update(casts=1, itemId="(O)130", itemDelta=1)
        if op == "rest":
            facts.update(minutes=30, energyBefore=10, energyAfter=15)
        if op == "talk":
            facts.update(target=dict(name="Sam",gift=None), stand=[4,9], accepted=True,
                         otherSlotsUnchanged=True, talked=True, bagBefore=None, bagAfter=0,
                         givenBefore=0, givenAfter=0, weekBefore=1, weekAfter=1, itemBefore=0, itemAfter=0)
        if op in ("clear_area", "till_area"):
            facts.update(cleared=[tile], tilled=[tile] if op=="till_area" else [], skipped=[[4,8]])
        if op in ("walk","travel"):
            self.row.update(map=args["map"], tile=tile)
            facts.update(ready=True)
            if data.get("enterOnly"):
                self.row.update(tile=[11,12])
                facts.update(enterOnly=True, actualTile=self.row["tile"])
        return result

    def test_queries_are_read_only_and_do_not_expose_internal_ids(self):
        view = Gateway().view("p2")
        for name, value, args in (("inventory","防风草种子",{}), ("calendar","13",{}),
                                  ("quests","done",{}), ("villagers","Sam",{}),
                                  ("look","(O)784",dict(radius=8)), ("farm_summary","water",{})):
            with self.subTest(tool=name):
                text, ok = self.run_move(name, **args)
                self.assertTrue(ok, text)
                self.assertIn(value, text)
                self.assertNotIn("fresh", text)
                self.assertNotIn("private", text)
                self.assertNotIn("a"*32, text)
                self.assertEqual(json.loads(text), json.loads(observe(view,name,args)))
        self.assertEqual(self.actions, [])

    def test_missing_or_stale_facts_are_unknown(self):
        for tool, obj, change in (("inventory", self.row, dict(items=None)), ("calendar",self.world,dict(calendar=None)),
                                  ("villagers",self.world,dict(people=[{}])), ("quests",self.row,dict(world={})),
                                  ("look",self.world,dict(nearby=None)), ("farm_summary",self.farm,dict(crops=None))):
            with self.subTest(tool=tool),patch.dict(obj,change):
                text, ok = self.run_move(tool)
                self.assertFalse(ok)
                self.assertIn("不可读",text)
        self.row["worldUpdated"] = self.native["farmUpdated"] = self.now()-5000
        for tool,args in (("farm_summary",{}),("quests",{}),("travel_to",dict(location="Home")),
                          ("plant",dict(item="472",area=[3,8,1,1]))):
            self.assertFalse(self.run_move(tool,**args)[1])
        self.assertFalse(self.actions)

    def test_old_grants_fail_closed_when_a_seat_is_no_longer_available(self):
        for obj, change in ((self.row, dict(menu="GameMenu")), (self.row, dict(dialogue=True)),
                           (self.row, dict(sleep="day_sync")), (self.native,dict(night=None)),
                           (self.native["night"],dict(blocked=True)), (self.native["night"],dict(readyCheck=True)),
                           (self.native["night"],dict(day=1)), (self.native["night"],dict(due=True))):
            with self.subTest(change=change),patch.dict(obj,change):
                info = capabilities("p2")
                self.assertFalse(any(info[k] for k in ("walk","water","harvest")))
                self.assertFalse(self.run_move("walk_to",x=3,y=7)[1])
        self.assertFalse(self.actions)

    def test_revoked_pending_move_cancels_only_that_request(self):
        sent = []
        def receive():
            for path in self.root.glob("*.action"):
                job = json.loads(path.read_text("utf8"))
                path.unlink()
                sent.append(job)
                if job["kind"] == "job":
                    self.row.update(phase="busy",active=dict(job,status="running"))
                else:
                    self.row.update(phase="ready",active=None)
                    self.publish(sent[0],dict(status="cancelled"))
            return self.read()
        self.host.side_effect = receive
        self.assertFalse(self.run_move("walk_to",x=3,y=7,current=lambda:not sent)[1])
        self.assertEqual([m["kind"] for m in sent],["job","cancel"])
        self.assertEqual(sent[-1]["target"],sent[0]["request"])
        self.assertFalse(list(self.root.glob("*.pending")))

    def test_chat_has_no_slash_commands_extra_authority_or_controls(self):
        for text in ("  /money", "一\n二", "坏\u2029行", " ", "x"*113, "😀"*57):
            self.assertFalse(self.run_move("say",text=text)[1])
        self.assertFalse(self.run_move("say",text="你好",ticket="假的")[1])
        self.assertFalse(self.run_move("emote",name="missing")[1])
        self.replies = [self.complete,self.complete]
        self.assertTrue(self.run_move("say",text="你好")[1])
        self.assertTrue(self.run_move("emote",name="happy")[1])
        self.assertEqual([job["args"]["data"] for job in self.actions], [dict(text="你好"),dict(text="happy")])

    def test_menu_must_be_safe_same_instance_and_page(self):
        self.row.update(menu="LetterViewerMenu")
        self.social.update(menuStamp="a"*32)
        self.assertFalse(self.run_move("close_menu")[1])
        self.row.update(menu="GameMenu")
        self.assertFalse(self.run_move("say",text="你好")[1])
        old = Gateway().view("p2")
        self.social.update(menuStamp="b"*32)
        self.assertFalse(self.run_move("close_menu",expected=old)[1])
        self.assertFalse(self.actions)
        self.replies = [self.complete]
        self.assertTrue(self.run_move("close_menu")[1])
        self.assertEqual(self.actions[0]["args"]["data"],dict(menu="b"*32))

    def test_focused_grant_and_actor_are_required(self):
        old = Gateway().view("p2")
        self.assertFalse(self.run_move("walk_to",x=3,y=7,current=lambda:False)[1])
        with patch.dict(self.row["grants"],walk="9"*32):
            self.assertFalse(self.run_move("walk_to",x=3,y=7,expected=old)[1])
        with patch.dict(self.row,farmer="678"):
            self.assertFalse(self.run_move("walk_to",x=3,y=7,expected=old)[1])
        self.assertFalse(self.actions)
        self.replies = [self.complete]
        self.assertTrue(self.run_move("walk_to",x=3,y=7)[1])
        self.assertEqual(self.actions[0]["args"],dict(owner="p2",map="Farm",tile=[3,7]))

    def test_personal_home_farm_gate_and_public_map(self):
        self.replies = [self.complete]*3
        for name,goal,tile in (("Home","Cabin_1",[4,8]),("Farm","Farm",[9,11]),("Town","Town",[9,11])):
            text, ok = self.run_move("travel_to",location=name)
            self.assertTrue(ok,text)
            args = self.actions[-1]["args"]
            self.assertEqual((args["map"],args["tile"]),(goal,tile))
        self.assertEqual(args["data"],dict(enterOnly=True))
        self.assertIn("11",text)

    def test_missing_home_does_not_reuse_the_current_map(self):
        self.world["home"] = None
        self.assertFalse(self.run_move("travel_to",location="Home")[1])
        self.assertFalse(self.run_move("rest",minutes=30)[1])
        self.assertFalse(self.actions)

    def test_npc_choice_never_spends_the_candidate_gift(self):
        self.assertFalse(self.run_move("talk_to",name="absent")[1])
        self.assertFalse(self.run_move("talk_to",name="Sam",gift_item="花")[1])
        self.replies = [self.complete]
        text, ok = self.run_move("talk_to",name="山姆")
        self.assertTrue(ok,text)
        self.assertEqual(self.actions[0]["op"],"talk")
        self.assertEqual(self.actions[0]["args"],dict(owner="p2",map="Town",tile=[4,8],data=dict(name="Sam")))

    def test_fishing_uses_actual_rod_once_and_rest_uses_personal_bed(self):
        self.replies = [self.complete,self.complete]
        self.assertTrue(self.run_move("fish",tries=1)[1])
        self.assertEqual(self.actions[0]["args"]["data"],dict(slot=0,stamp="rod",amount=1))
        self.assertTrue(self.run_move("rest",minutes=30)[1])
        self.assertEqual(self.actions[1]["args"],dict(owner="p2",map="Cabin_1",tile=[5,3],data=dict(amount=30)))

    def test_area_stays_inside_own_field(self):
        for op in ("clear_area","till_area"):
            self.assertFalse(self.run_move(op,x=38,y=8,w=2,h=1)[1])
            self.assertFalse(self.run_move(op,x=3,y=8,w=6,h=5)[1])
            self.replies = [self.complete]
            text, ok = self.run_move(op,x=3,y=8,w=2,h=1)
            self.assertTrue(ok,text)
            self.assertEqual(self.actions[-1]["args"],dict(owner="p2",map="Farm",tile=[3,8],data=dict(width=2,height=1)))

    def test_water_uses_the_proven_four_groups(self):
        self.replies = SAMPLE["receipts"][:3]
        text, ok = self.run_move("use_tool", **dict(tool="Watering Can", tiles=[[x,7] for x in range(3,7)]))
        self.assertFalse(ok)
        self.assertEqual({k:json.loads(text)[k] for k in SAMPLE["expected"]}, SAMPLE["expected"])

    def test_plant_has_one_order_per_cell_and_renews_the_grant(self):
        def first(job):
            self.row["grants"]["sow"] = "f"*32
            return self.complete(job)
        self.replies = [first,self.complete]
        text, ok = self.run_move("plant",item="防风草种子",area=[3,8,2,1])
        self.assertTrue(ok,text)
        self.assertEqual(json.loads(text)["done"], [[3,8],[4,8]])
        self.assertEqual([j["grant"] for j in self.actions], ["a"*32,"f"*32])
        self.assertEqual([j["args"]["data"] for j in self.actions], [dict(slot=1,stamp="fresh",seedId="472")]*2)

    def test_plant_can_finish_from_two_original_stacks_without_touching_protected_seeds(self):
        other = dict(self.seed,slot=2,stamp="last",count=1)
        self.row.update(items=[dict(self.seed,slot=0,safe=False,stamp="protected"), self.seed, other],
                        space=0, emptySlots=[])
        self.replies = [self.complete]*3
        text, ok = self.run_move("plant",item="(O)472",area=[3,8,3,1])
        self.assertTrue(ok,text)
        self.assertEqual([j["args"]["data"]["stamp"] for j in self.actions],["fresh","fresh","last"])
        self.assertEqual([i["stamp"] for i in self.row["items"]],["protected"])

    def test_no_plant_when_protected_out_of_season_too_late_or_wrong_field(self):
        for data,change in ((self.seed,dict(safe=False)),(self.seed,dict(plain=False)),(self.seed,dict(quality=1)),
                            (self.farm,dict(catalog=[])),(self.farm,dict(day=25)),(self.farm,dict(empty=[]))):
            with self.subTest(change=change),patch.dict(data,change):
                self.assertFalse(self.run_move("plant",item="472",area=[3,8,1,1])[1])
        self.assertFalse(self.run_move("plant",item="Seeds",area=[2,8,2,1])[1])
        self.assertFalse(self.actions)

    def test_replaced_seed_stack_after_first_tile_stops_the_batch(self):
        def replaced(job):
            result = self.complete(job)
            self.seed["stamp"] = "other"
            return result
        self.replies = [replaced]
        text, ok = self.run_move("plant",item="(O)472",area=[3,8,2,1])
        self.assertFalse(ok)
        self.assertEqual(json.loads(text)["done"], [[3,8]])
        self.assertEqual(len(self.actions),1)

    def test_mixed_seed_names_and_mismatched_initial_bag_are_rejected(self):
        original = Gateway().view("p2")
        self.seed["stamp"] = "moved"
        self.assertFalse(self.run_move("plant",item="472",area=[3,8,1,1],expected=original)[1])
        self.row["items"][0] = dict(self.seed,id="(O)475",slot=0,stamp="other")
        self.assertFalse(self.run_move("plant",item="Seeds",area=[3,8,1,1])[1])
        self.assertFalse(self.actions)

    def test_unverified_fish_receipt_cannot_succeed_by_text(self):
        def fake(job):
            reply = self.complete(job)
            reply.update(reason="success")
            reply["evidence"]["itemDelta"] = 0
            return reply
        self.replies = [fake]
        self.assertFalse(self.run_move("fish",tries=1)[1])
        self.assertEqual(len(self.actions),1)
