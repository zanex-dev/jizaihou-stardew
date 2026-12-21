"""自主分工、跨席库存、原版收集包和任务保护。"""
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from unittest import TestCase
from unittest.mock import patch
import farm_autonomy as a
import farm_daily as d
from farm_schedule import prefer
import test_farm_daily as base

def need(n=24, qty=1, bundle=1, choose=1, quality=0):
    return dict(id=f"(O){n}",count=qty,bundle=bundle,choose=choose,quality=quality)

def item(n=24,count=1):
    return dict(id=f"(O){n}",count=count,quality=0,safe=True,slot=2,name="Parsnip",displayName="防风草",stamp="A")

class TestAutonomy(TestCase):
    def setUp(self):
        base.DailyTest.setUp(self)
        base.DailyTest.season(self)
        self.farm=self.frame["routine"]["farm"]
        self.farm.update(planted={},community=dict(state="ready",needs=[need()],partial=False))
        self.farm["catalog"]=[dict(self.farm["seed"],qty=1,regrow=0,value=35)]
        self.frame.update(bags=[dict(name=n,items=[]) for n in ("A","B","H")])
        self.team=("p2","p3")
        self.opts=dict(project="community", roles={"p2":"grower","p3":"neighbor"})
        self.req=dict(autonomy=self.opts,sow=True,strategy="community",gold=100)
        self.p2=self.views["p2"]["worker"]
        self.p3=self.views["p3"]["worker"]

    do=base.DailyTest.do

    def board(self, project="community"):
        return a.plan(self.frame,self.team,project)

    def test_whole_farm_crops_and_team_bags_count_once(self):
        self.assertEqual(self.board().crops,{"(O)24":1})
        self.farm["planted"]["(O)24"]=2
        self.assertFalse(self.board().crops)
        self.farm["planted"].clear()
        self.frame["bags"][1]["items"].append(item())
        b=self.board()
        self.assertEqual(b.reserved,{"p3":{"(O)24":1}})
        self.assertFalse(b.crops)
        self.assertTrue(b.protects("(O)24"))
        self.assertFalse(b.protects("(O)192"))
        self.frame["bags"][1]["items"][0]["safe"]=False
        self.assertEqual(self.board().crops,{"(O)24":1})

    def test_choose_one_prefers_held_or_in_ground_then_available_crop(self):
        self.farm["community"]["needs"]=[need(192),need()]
        self.assertEqual(self.board().crops,{"(O)24":1})
        self.farm["planted"]["(O)192"]=1
        self.assertFalse(self.board().crops)
        self.assertTrue(self.board().protects("(O)24"))
        self.farm["community"]["needs"]=[need(24,5,2,1,2)]
        self.assertFalse(self.board().crops)
        self.assertFalse(self.board().protects("(O)24"))

    def test_missing_visibility_does_not_spend(self):
        for c in (None,{},dict(state="ready",needs="bad"),dict(state="unknown"),
                  dict(state="ready",needs=[need(qty=True)]),dict(state="ready",needs=[need()],partial=True)):
            self.farm["community"]=c
            b=self.board()
            self.assertTrue(b.protects("(O)24"))
            if not (c and c.get("partial")):self.assertFalse(b.crops)
        for state in ("closed","joja","complete"):
            self.farm["community"]=dict(state=state,needs=[])
            b=self.board()
            self.assertFalse(b.crops)
            self.assertFalse(b.protects("(O)24"))

    def test_missing_stock_blocks_plants(self):
        self.frame["bags"].pop(1)
        self.assertFalse(self.board().crops)
        self.assertTrue(self.board().protects("(O)24"))

    def test_no_implicit_permission(self):
        p=d.preview(self.team,autonomy=self.opts)
        self.assertIn("社区中心",p["text"])
        self.assertFalse(p["options"]["life"])
        self.assertFalse(any(p["plans"].values()))
        self.call.assert_not_called()
        self.assertFalse(self.ask.called)
        with self.assertRaises(RuntimeError):
            d.run(self.team,expected=p,autonomy=dict(self.opts,roles={"p2":"miner"}))
        for wrong in ({"roles":{"p1":"rancher"}},{"roles":{"p4":"general"}},{"roles":{"p2":"bogus"}},
                      {"project":"xxx"},{"project":"community","ship":3}, True):
            with self.assertRaises(ValueError):
                d.preview(self.team,autonomy=wrong)
        with self.assertRaises(ValueError):d.preview(self.team,sow=True,strategy="community")

    def test_one_planner_reserves_one_seed_across_seats(self):
        p=d.preview(self.team,**self.req)
        self.assertEqual(len([v for v in p["plans"].values() if v]),1)
        self.assertEqual(p["plans"]["p2"][0]["qty"],1)
        self.p3["seeds"]=[dict(id="472",name="Parsnip Seeds",quality=0,stack=1,slot=1,stamp="a"*32)]
        p=d.preview(self.team,**self.req)
        self.assertFalse(p["plans"]["p2"])
        self.assertEqual(p["plans"]["p3"][0]["action"],"sow")
        for w in (self.p2,self.p3):w.update(seeds=self.p3["seeds"])
        r=d._Round(d.preview(self.team,**self.req),self.stop,self.report.append)
        r.begin_day(self.frame)
        with patch.object(r,"perform",return_value="done") as perform,ThreadPoolExecutor(2) as pool,patch.object(self.stop,"wait"):
            r.work(pool,self.frame,False)
            perform.assert_called_once()
            self.farm["planted"]["(O)24"]=1
            r.work(pool,self.frame,False)
            perform.assert_called_once()

    def test_lost_target_cancels_purchase_and_changed_preview(self):
        p=d.preview(self.team,**self.req)
        r=d._Round(p,self.stop,self.report.append)
        r.begin_day(self.frame)
        task=p["plans"]["p2"][0]
        r.left["p2"]-=1
        self.farm["community"]["state"]="complete"
        self.assertFalse(r.valid("p2",task))
        with self.assertRaises(RuntimeError):d.run(self.team,**self.req,expected=p)
        self.call.assert_not_called()

    def test_community_seed_prefers_clear_soil_to_closer_weeds(self):
        self.p2["seeds"]=[dict(id="472",name="Parsnip Seeds",quality=0,stack=1,slot=1,stamp="b"*32)]
        self.farm["empty"]=[dict(x=1,y=1,wet=True,weeds=1),dict(x=3,y=2,wet=False,weeds=0)]
        g=d.preview(self.team,**self.req)
        self.assertEqual(g["plans"]["p2"][0]["tile"],[3,2])
        self.p2["water"]=0
        self.assertEqual(d.preview(self.team,**self.req)["plans"]["p2"][0]["tile"],[1,1])
        self.p2["water"]=10
        plain=d.preview(self.team,sow=True)
        self.assertEqual(plain["plans"]["p2"][0]["tile"],[1,1])

    def test_quota_does_not_imply_sale_or_gift(self):
        v=self.views["p2"]
        self.frame["bags"][0]["items"].append(item())
        v["panels"]=dict(ship=dict(lots=[dict(id="(O)24",slot=2,count=1,stamp="B")]))
        member=self.rows["p2"]
        stack=dict(item(),plain=True,stamp="c"*32)
        member.update(items=[stack],emptySlots=[0,1,3,4,5],space=5)
        member["options"]["visits"]=[dict(name="Pierre",label="皮埃尔",map="Town",tile=[8,9],
                            given=0,talked=False,birthday=True,points=5,gift=stack,loved=True)]
        grant=d.preview(self.team,autonomy=self.opts,life=dict(visits=1,gifts=1,ship=1))
        r=d._Round(grant,self.stop,self.report.append)
        r.begin_day(self.frame)
        r.earned["p2"]["(O)24"]=(stack,1)
        choices=r.offers(self.frame,{"p2":self.p2})
        self.assertNotIn("ship",choices["p2"])
        self.assertIsNone(choices["p2"]["visit"]["gift"])
        self.assertEqual(r.remaining["ship"],1)
        self.assertEqual(r.remaining["gifts"],1)

    def test_age_and_roles(self):
        self.assertTrue(self.board("copper").minerals)
        self.frame["bags"][0]["items"].append(item(334,5))
        self.assertFalse(self.board("copper").minerals)
        self.assertIn("1,600",self.board("copper").detail)
        p=d.preview(self.team,autonomy=self.opts,life=dict(visits=2))
        r=d._Round(p,self.stop,self.report.append)
        r.begin_day(self.frame)
        offers={s:{"visit":{}} for s in self.team}
        self.assertEqual(r.local_preferences(offers,False).get("p3"),"visit")
        self.assertTrue(any("早" in t for t in self.report))
        self.assertEqual(r.local_preferences({},False)["p2"],"water")

    def test_fair_sharing_between_days(self):
        p=d.preview(self.team,autonomy=dict(project="team"),life=dict(visits=2))
        r=d._Round(p,self.stop,self.report.append)
        r.begin_day(self.frame)
        offers={s:{"visit":{}} for s in self.team}
        r.counts["p2"]["visit"]=1
        self.assertIn("走访",r.bulletin(self.frame))
        r.day+=1
        r.begin_day(self.frame)
        self.assertEqual(r.local_preferences(offers,False).get("p3"),"visit")

    def test_copper_shifts_from_ore_to_smelting_including_the_authorized_depot(self):
        seal=dict(map="Farm",x=9,y=3,stamp="v1")
        self.frame["depot"]=dict(**seal,locked=False,stock={"(O)378":25,"(O)382":5})
        self.assertTrue(self.board("copper").minerals)
        b=a.plan(self.frame,self.team,"copper",depot=seal)
        self.assertFalse(b.minerals)
        self.assertIn("熔炼",b.detail)
        self.frame["depot"]["stamp"]="v2"
        self.assertTrue(a.plan(self.frame,self.team,"copper",depot=seal).uncertain)

    def test_project_materials_do_not_grant_travel_or_construction(self):
        for goal in ("house","coop","copper"):
            preview=d.preview(self.team,autonomy=dict(project=goal))
            self.assertFalse(preview["options"]["life"])
            self.assertFalse(any(preview["plans"].values()))
            self.assertIn("原版筹备",preview["text"])
        self.assertIn("木材×450",self.board("house").detail)
        self.assertIn("石头×100",self.board("coop").detail)
        self.call.assert_not_called()

    def test_no_duplicate_miners_after_material_target_met(self):
        import farm_expedition
        import farm_outfit
        self.views["p2"]["route"]=dict(driver=True,ready=True)
        p=d.preview(self.team,autonomy=dict(project="copper"),life=dict(tickets=500))
        r=d._Round(p,self.stop,self.report.append)
        r.begin_day(self.frame)
        workers={"p2":self.p2}
        with (patch.object(farm_expedition,"_safe"),patch.object(farm_expedition,"_fare"),
              patch.object(farm_outfit,"plan",return_value={"depot":None})):
            self.assertIn("mine",r.offers(self.frame,workers)["p2"])
            self.frame["bags"][1]["items"].append(item(334,5))
            r.board=r.current_plan(self.frame)
            self.assertFalse(r.offers(self.frame,workers))
            self.assertEqual(r.remaining["tickets"],500)

    def test_overnight_crop_and_duplicate_material_rows(self):
        self.farm["community"]["needs"]=[need(388,99,17,2),need(388,99,17,2)]
        self.frame["bags"][0]["items"].append(item(388,120))
        b=self.board()
        self.assertIn("木材×78",b.detail)
        self.assertEqual(b.reserved,{"p2":{"(O)388":120}})
        self.farm["community"].update(needs=[],currency=True)
        b=self.board()
        self.assertIn("金库",b.detail)
        self.assertFalse(b.protects("(O)24"))

    def test_prompt_does_not_leak_inventory_or_roles_to_models(self):
        import json
        def ask(seat,prompt,schema):
            meta=json.loads(prompt.splitlines()[-1])
            self.assertEqual(set(meta),{"workers","tasks","goal"})
            self.assertNotIn("Pierre",prompt)
            self.assertNotIn("(O)24",prompt)
            return {"choice":"auto","text":""},None
        self.assertEqual(prefer({"p2":dict(self.p2,energy=100,space=1)},[],plots=d.crew.PLOTS,ask=ask,
                          outings={"p2":{"visit":{"name":"Pierre","gift":item()}}}),{"p2":"auto"})

    def test_project_change_during_walk_revokes_gift_or_sale(self):
        from unittest.mock import Mock
        import farm_tasks
        g=d.preview(self.team,autonomy=self.opts,life=dict(ship=1,visits=1,gifts=1))
        r=d._Round(g,self.stop,self.report.append)
        r.begin_day(self.frame)
        with self.assertRaises(d._Stopped):r.visit_state("p2",item())
        with patch.object(farm_tasks,"ship_locked",new=Mock()) as sell:
            with self.assertRaises(d._Stopped):r.sell("p2",item(),1)
            sell.assert_not_called()
        self.call.assert_not_called()
