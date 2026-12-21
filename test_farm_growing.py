"""田地、购买、普通种子和水壶边界。不连接玩家游戏。"""

from copy import deepcopy
import json
from pathlib import Path
import tempfile
from threading import Event
import time
from unittest import TestCase
from unittest.mock import patch

import farm_growing as g
import farm_gateway as gateway
from farm_receipts import classify


class Growing(TestCase):
    def setUp(self):
        self.worker = dict(
            water=3,
            capacity=40,
            space=1,
            energy=35,
            limit=100,
            gold=400,
            x=4,
            y=12,
            seeds=[],
            refill=dict(x=2, y=3, distance=1),
        )
        self.farm = dict(
            day=5,
            season="spring",
            seed=dict(id="472", name="Parsnip Seeds", days=4, price=20),
            empty=[dict(x=x, y=12, wet=False) for x in (4, 5, 6, 13)],
            crops=[],
        )
        self.cfg = dict(sow=True, refill=True)
        self.stock = dict(id="472", name="Parsnip Seeds", quality=0, slot=3, stamp="plain", stack=4)

    def extra(self, now=920, budget=100, left=8, seen=()):
        return g.extra("p2", self.worker, self.farm, (3, 10, 6, 15), self.cfg, now, left, seen, budget)

    def season(self, season, day, rows):
        self.farm.update(
            day=day, season=season,
            catalog=[dict(id=i, name=n, days=d, price=p, regrow=r, qty=q, value=v) for i, n, d, p, r, q, v in rows],
        )
        self.farm["seed"] = {k:self.farm["catalog"][0][k] for k in ("id", "name", "days", "price")}

    def summer(self, day):
        self.season("summer", day, (
            ("484", "Radish Seeds", 6, 40, 0, 1, 90),
            ("480", "Tomato Seeds", 11, 50, 4, 1, 60),
            ("481", "Blueberry Seeds", 13, 80, 4, 3, 50),
            ("482", "Pepper Seeds", 5, 40, 3, 1, 40),
        ))

    def test_profit_resets_on_season_and_counts_complete_harvest_cycles(self):
        self.cfg.update(strategy="profit")
        self.season("spring", 5, (
            ("472", "Parsnip Seeds", 4, 20, 0, 1, 35),
            ("475", "Potato Seeds", 6, 50, 0, 1, 80),
            ("429", "Jazz Seeds", 7, 30, 0, 1, 50),
        ))
        self.assertEqual(self.extra()["id"], "475")
        self.assertEqual(self.extra(budget=39)["id"], "429")
        self.summer(1)
        self.assertEqual(self.extra()["id"], "481")
        self.assertEqual(self.extra(budget=60)["id"], "482")
        self.summer(15)
        self.assertEqual(self.extra()["id"], "482")
        self.summer(22)
        self.assertEqual(self.extra()["id"], "484")
        self.summer(25)
        self.assertIsNone(self.extra())
        self.season("fall", 1, (
            ("491", "Bok Choy Seeds", 4, 50, 0, 1, 80),
            ("488", "Eggplant Seeds", 5, 20, 5, 1, 60),
            ("492", "Yam Seeds", 10, 60, 0, 1, 160),
            ("493", "Cranberry Seeds", 7, 240, 5, 2, 75),
        ))
        self.assertEqual(self.extra(budget=500)["id"], "488")  # seat cap is 100
        self.worker["limit"] = 500
        self.assertEqual(self.extra(budget=500)["id"], "493")
        self.farm["day"] = 18
        # 两收茄子和一收山药都净得 100 金，先选便宜的茄子。
        self.assertEqual(self.extra(budget=500)["id"], "488")
        self.worker["blockedSeeds"] = ["488"]
        self.assertEqual(self.extra(budget=500)["id"], "492")
        self.farm.update(season="winter", day=1)
        self.assertIsNone(self.extra(budget=500))

    def test_stock_uses_current_ordinary_inventory_before_spending(self):
        self.summer(1)
        peppers = dict(self.stock, id="482", name="Pepper Seeds")
        self.worker["seeds"] = [peppers, dict(self.stock, id="481", name="Blueberry Seeds", quality=2, slot=4, stamp="other")]
        self.assertEqual(self.extra()["id"], "484")  # basic stays unchanged
        self.cfg.update(strategy="stock")
        task = self.extra()
        self.assertEqual((task["action"], task["id"], task["stock"]), ("sow", "482", 4))
        self.assertEqual(self.extra(budget=0)["id"], "482")
        self.cfg["strategy"] = "profit"
        self.assertEqual(self.extra()["id"], "482")
        self.worker["seeds"] = [peppers]
        self.assertEqual(self.extra()["id"], "481")
        self.assertEqual(self.extra(left=2)["id"], "482")
        self.worker["seeds"] = []
        self.cfg["strategy"] = "stock"
        self.assertEqual(self.extra()["id"], "481")
        self.assertIsNone(self.extra(budget=0))

    def test_community_only_uses_requested_products_and_prefers_owned_seeds(self):
        self.summer(1)
        self.cfg.update(strategy="community", priority_crops={"(O)258": 1, "(O)260": 1})
        self.worker["seeds"] = [dict(self.stock, id="482", name="Pepper Seeds", stack=6)]
        task = self.extra()
        self.assertEqual((task["action"], task["id"], task["stock"]), ("sow", "482", 6))
        self.assertEqual(self.extra(budget=0), task)
        self.assertEqual(self.cfg["priority_crops"]["(O)260"], 1)
        self.cfg["priority_crops"] = {"(O)258": 1}
        self.assertIsNone(self.extra(budget=0))
        self.assertEqual(self.extra(), dict(action="buy", tile=None, qty=1, price=80,
                                           owner="p2", id="481", name="Blueberry Seeds"))
        self.cfg["priority_crops"] = {"(O)264": 2}
        self.assertEqual(self.extra()["qty"], 2)
        self.assertEqual(self.extra(left=3)["qty"], 1)
        self.assertEqual(self.extra(budget=45)["qty"], 1)
        self.assertIsNone(self.extra(seen={("buy", "p2")}))
        self.assertIsNone(self.extra(now=1400))
        self.worker["blockedSeeds"] = ["484"]
        self.assertIsNone(self.extra())

    def test_community_unmatched_targets_never_expand_the_field(self):
        self.summer(1)
        self.cfg.update(strategy="community", till=True)
        self.worker.update(hoe=True, seeds=[dict(self.stock, id="482", name="Pepper Seeds")])
        self.farm["tillable"] = [[13, 3, 6]]
        self.assertIsNone(self.extra())
        for targets in (None, [], {}, {"482":1}, {"(O)24":1}, {"(O)260":True}, {"(O)260":"1"},
                        {"(O)260":-1}, {"(O)260":0}, {"(O)260":1.5}):
            with self.subTest(targets=targets), patch.dict(self.cfg, priority_crops=targets):
                self.assertIsNone(self.extra())
        self.cfg["priority_crops"] = {"(O)260":1}
        self.farm["day"] = 24
        self.assertIsNone(self.extra())
        self.farm["day"] = 1
        self.worker.update(blockedSeeds=["482"],seeds=[])
        self.assertIsNone(self.extra())
        self.worker["blockedSeeds"] = []
        self.cfg["sow"] = False
        self.assertIsNone(self.extra())

    def test_community_till_reserves_enough_work_for_the_requested_plant(self):
        self.summer(1)
        self.cfg.update(strategy="community", till=True, priority_crops={"(O)260": 1})
        self.farm.update(empty=[], tillable=[[13, 3, 6]])
        self.worker["hoe"] = True
        self.assertIsNone(self.extra(budget=0))
        self.assertIsNone(self.extra(now=1500))
        self.assertIsNone(self.extra(left=3))
        self.assertEqual(self.extra(left=4), dict(action="till", owner="p2", tile=[4, 13]))
        self.worker["seeds"] = [dict(self.stock, id="482", name="Pepper Seeds")]
        self.assertEqual(self.extra(left=3, budget=0)["action"], "till")
        self.assertIsNone(self.extra(left=2))
        self.worker["water"] = 0
        self.assertIsNone(self.extra(left=3))
        self.assertEqual(self.extra(left=4)["action"], "refill")
        self.cfg["refill"] = False
        self.assertIsNone(self.extra())
        self.worker.update(water=2, energy=5)
        self.assertIsNone(self.extra())

    def test_community_crop_window_is_seasonal_and_does_not_require_a_profit(self):
        corn = ("487", "Corn Seeds", 14, 150, 4, 1, 50)
        self.cfg.update(strategy="community", priority_crops={"(O)270": 1})
        self.worker["limit"] = 500
        self.assertEqual(g.PRODUCTS["472"], "(O)24")
        for season in ("summer", "fall"):
            self.season(season, 14, [corn])
            self.assertEqual(g.eligible(self.farm), {"(O)270"})
            self.assertEqual(self.extra(budget=500)["qty"], 1)
            self.farm["day"] = 15
            self.assertFalse(g.eligible(self.farm))
            self.assertIsNone(self.extra(budget=500))
        for season in ("spring", "winter"):
            self.season(season, 1, [corn])
            self.assertFalse(g.eligible(self.farm))
        self.season("summer", 1, [corn])
        for key, value in (("price", 50), ("qty", True), ("regrow", 3),
                           ("days", 13), ("value", 80), ("id", "473")):
            with patch.dict(self.farm["catalog"][0], {key: value}):
                self.assertFalse(g.eligible(self.farm))
                self.assertIsNone(self.extra(budget=500))
        self.farm["catalog"] *= 2
        self.assertFalse(g.eligible(self.farm))

    def test_community_cabbage_year_and_pierre_sunflower_price(self):
        self.cfg.update(strategy="community", priority_crops={"(O)266":1})
        self.worker["limit"] = 400
        self.season("summer", 1, [
            ("485", "Red Cabbage Seeds", 9, 100, 0, 1, 260),
            ("453", "Poppy Seeds", 7, 100, 0, 1, 140),
            ("431", "Sunflower Seeds", 8, 40, 0, 1, 80),
        ])
        self.assertEqual(g.eligible(self.farm), {"(O)266", "(O)376", "(O)421"})
        for year in (1, "2", True, None):
            self.farm["year"] = year
            self.assertIsNone(self.extra())
        self.worker["seeds"] = [dict(self.stock, id="485", name="Red Cabbage Seeds")]
        self.assertEqual(self.extra(budget=0)["action"], "sow")
        self.worker["seeds"] = []
        self.farm["year"] = 2
        self.assertEqual(self.extra()["id"], "485")
        self.cfg["priority_crops"] = {"(O)376":1}
        self.assertEqual(self.extra()["id"], "453")
        self.cfg["priority_crops"] = {"(O)421":2}
        self.assertIsNone(self.extra(budget=199))
        task = self.extra(budget=400)
        self.assertEqual((task["price"], task["qty"]), (200, 2))
        self.assertEqual(self.farm["catalog"][2]["price"], 40)
    def test_community_remixed_garden_only_uses_original_ordinary_flowers(self):
        self.cfg.update(strategy="community", priority_crops={"(O)593": 1, "(O)595": 1})
        self.worker["limit"] = 400
        for season, row in (
            ("summer", ("455", "Spangle Seeds", 8, 50, 0, 1, 90)),
            ("fall", ("425", "Fairy Seeds", 12, 200, 0, 1, 290)),
        ):
            self.season(season, 1, [row])
            self.assertEqual(self.extra(budget=400)["id"], row[0])
            with patch.dict(self.cfg, strategy="profit"):
                self.assertIsNone(self.extra(budget=400))
            self.farm["catalog"] = None
            self.assertFalse(g.eligible(self.farm))
            self.assertIsNone(self.extra(budget=400))

    def test_community_giant_guard_and_original_strategies(self):
        self.cfg.update(strategy="community", till=True)
        self.worker.update(hoe=True, limit=400)
        self.farm["tillable"] = [[13, 3, 6]]
        for season, product, row in (
            ("spring", "(O)190", ("474", "Cauliflower Seeds", 12, 80, 0, 1, 175)),
            ("summer", "(O)254", ("479", "Melon Seeds", 12, 80, 0, 1, 250)),
            ("fall", "(O)276", ("490", "Pumpkin Seeds", 13, 100, 0, 1, 320)),
        ):
            self.season(season, 1, [row])
            self.cfg["priority_crops"] = {product:5}
            seed = self.farm["catalog"][0]
            self.assertIsNone(self.extra(budget=400))
            for safe in (False, 1, "true"):
                seed["giantSafe"] = safe
                self.assertFalse(g.eligible(self.farm))
            seed["giantSafe"] = True
            self.assertEqual(g.eligible(self.farm), {product})
            self.assertEqual(self.extra(budget=400)["qty"], 1)
            with patch.dict(self.worker, seeds=[dict(self.stock, id=row[0], name=row[1])]):
                self.assertEqual(self.extra()["action"], "sow")
                for old in ("basic", "stock", "profit"):
                    with patch.dict(self.cfg, strategy=old, till=False):
                        self.assertIsNone(self.extra(budget=400))
        self.season("spring", 1, [("473", "Bean Starter", 10, 60, 3, 1, 40)])
        self.assertFalse(g.eligible(self.farm))
        self.season("summer", 1, [("487", "Corn Seeds", 14, 150, 4, 1, 50)])
        for old in ("basic", "stock", "profit"):
            with patch.dict(self.cfg, strategy=old, till=False):
                self.assertIsNone(self.extra(budget=400))

    def test_profit_rejects_unknown_or_tampered_prototypes_and_protected_stacks(self):
        self.summer(1)
        self.cfg["strategy"] = "profit"
        berry = self.farm["catalog"][2]
        self.farm["catalog"] = [berry]
        self.worker["seeds"] = [dict(self.stock,id="481",name="Blueberry Seeds")]
        for key, value in (("days", 2), ("price", 2), ("value", 1000), ("qty", 20), ("regrow", 1),
                           ("id", "499"), ("id", "473"), ("id", "479")):
            with patch.dict(berry, {key:value}):
                self.assertIsNone(self.extra())
        self.worker["blockedSeeds"] = ["481"]
        self.assertEqual(self.extra()["stamp"],"plain")
        self.worker["blockedSeeds"] = []
        self.worker["seeds"].insert(0, dict(self.stock,id="499",name="BLUEBERRY SEEDS",slot=4,stamp="other"))
        self.assertEqual(self.extra()["stamp"],"plain")
        self.worker["seeds"].pop(0)
        self.farm["catalog"].append(dict(berry))
        self.assertIsNone(self.extra())
        self.cfg["strategy"] = "profitably"
        self.assertIsNone(self.extra())

    def test_till_explicit_and_limited_to_own_clear_cells(self):
        self.cfg = {"sow":False, "till":False}
        self.farm["tillable"] = [[8,3,7], [13,1,8], [20,3,7]]
        self.worker["hoe"] = True
        self.assertIsNone(self.extra())
        self.cfg["till"] = True
        self.assertEqual(self.extra(), dict(action="till", owner="p2", tile=[4,13]))
        self.assertEqual(self.extra(seen={("till",(4,13))})["tile"], [3,13])
        self.assertIsNone(self.extra(seen={("till",(x,13)) for x in range(3,7)}))
        for key, value in (("hoe",False), ("energy",3)):
            with patch.dict(self.worker, {key:value}):
                self.assertIsNone(self.extra())
        self.assertIsNone(self.extra(left=0))
        self.farm["tillable"] = [[13,7,8], [10,-10,8], [12,7,2], [12,2,True], [301,1,8], None]
        self.assertIsNone(self.extra())

    def test_till_waits_for_existing_soil_and_refill(self):
        self.worker.update(hoe=True, seeds=[self.stock])
        self.farm["tillable"] = [[13,3,6]]
        self.cfg["till"] = True
        self.assertEqual(self.extra()["action"], "sow")
        self.worker["water"] = 0
        self.assertEqual(self.extra()["action"], "refill")
        self.farm["empty"].clear()
        self.assertEqual(self.extra()["action"], "till")

    def test_seed_and_plot_and_season(self):
        self.worker["seeds"] = [self.stock]
        self.assertEqual(self.extra()["action"], "sow")
        self.assertEqual(self.extra()["tile"], [4, 12])
        self.assertIsNone(self.extra(left=1))
        self.assertIsNone(self.extra(seen={("sow", (x, 12)) for x in (4, 5, 6)}))
        self.farm["day"] = 24
        self.assertIsNotNone(self.extra())
        self.farm["day"] = 25
        self.assertIsNone(self.extra())
        self.farm.update(day=2, season="winter")
        self.assertIsNone(self.extra())
        self.farm.update(season="spring", seed=dict(self.farm["seed"], id="499"))
        self.assertIsNone(self.extra())

    def test_cannot_spend_or_sow_other_stack(self):
        self.worker["seeds"] = [dict(self.stock, quality=2), self.stock]
        self.assertIsNone(self.extra())
        self.worker["seeds"] = [dict(self.stock, name="别的语言")]
        self.assertEqual(self.extra()["slot"],3)
        self.worker["seeds"] = [self.stock]
        self.cfg["sow"] = False
        self.assertIsNone(self.extra())

    def test_buy_counts_budget_remaining_actions_and_time(self):
        self.assertEqual(self.extra()["qty"], 3)
        self.assertEqual(self.extra(budget=39)["qty"], 1)
        self.assertEqual(self.extra(left=5)["qty"], 2)
        for wait in (600, 1500, 1930):
            self.assertIsNone(self.extra(now=wait))
        for key in ("space", "gold", "limit"):
            with patch.dict(self.worker, {key: 0}):
                self.assertIsNone(self.extra())
        self.assertIsNone(self.extra(budget=0))
        self.assertIsNone(self.extra(seen={("buy", "p2")}))
        self.farm["day"] = 3
        self.assertIsNone(self.extra())

    def test_refill_requires_own_work_and_real_point(self):
        self.worker["water"] = 0
        self.farm["empty"].clear()
        self.farm["crops"] = [dict(x=8, y=12, water=True, harvest=False)]
        self.assertIsNone(self.extra())
        self.farm["crops"][0]["x"] = 6
        self.assertEqual(self.extra()["tile"], [2, 3])
        self.assertIsNone(self.extra(seen={("refill", "p2")}))
        self.assertIsNone(self.extra(left=1))
        with patch.dict(self.worker, refill=None):
            self.assertIsNone(self.extra())
        self.cfg["refill"] = False
        self.assertIsNone(self.extra())

    def test_blocked_before_buying_and_foreign_crop(self):
        self.worker["blockedSeeds"] = ["472"]
        self.assertIsNone(self.extra())
        self.worker["seeds"] = [self.stock]
        self.assertEqual(self.extra()["action"],"sow")
        self.worker["blockedSeeds"] = []
        self.farm["empty"] = [dict(x=7, y=12, wet=True)]
        self.assertIsNone(self.extra())

    def test_summer_fall_and_reserve_water(self):
        for season, ident, name, days, price in (
            ("summer", "484", "Radish Seeds", 6, 40),
            ("fall", "491", "Bok Choy Seeds", 4, 50),
        ):
            self.farm.update(day=28 - days, season=season, seed=dict(id=ident, name=name, days=days, price=price))
            self.farm["day"] = 21
            self.worker["water"] = 1
            self.assertEqual(self.extra()["qty"], 1)
            self.worker["water"] = 0
            self.assertEqual(self.extra()["action"], "refill")
            self.farm["day"] = 28 - days
            self.worker["seeds"] = [dict(self.stock, id=ident, name=name)]
            self.worker["water"] = 1
            self.assertEqual(self.extra()["action"], "sow")
            self.farm["day"] += 1
            self.assertIsNone(self.extra())
            self.worker["seeds"] = []

    def test_ordinary_seed_is_bound_to_one_slot_stamp_and_count(self):
        self.farm["seed"]["name"] = "防风草种子"
        self.worker["seeds"] = [dict(self.stock,id="499",slot=1,stamp="other"),
                                dict(self.stock,name="タネ",slot=6,stamp="picked",stack=3), self.stock]
        task = self.extra()
        self.assertEqual((task["id"],task["slot"],task["stamp"],task["stock"]),("472",6,"picked",3))
        self.worker["seeds"][1]["stamp"] = "replaced"
        self.assertNotEqual(self.extra(),task)
        self.worker["seeds"] = [self.stock]
        for key,bad in (("slot",True),("slot",-1),("stamp",""),("stamp",None),("quality",2),
                        ("stack",False),("stack",0)):
            with self.subTest(key=key),patch.dict(self.stock,{key:bad}):
                self.assertIsNone(self.extra())

    def test_no_fallback_to_an_unknown_water_source(self):
        self.worker.update(refill=None,water=0,x=None)
        self.assertIsNone(self.extra())


class Purchase(TestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(tempfile, "tempdir", str(root)))
        self.enterContext(patch.multiple(gateway.crew, SAVE="farm", HOST="host", STOP=root/"stop",
                                         SEATS={"p2":"甲","p3":"乙"},PLOTS={"p2":(3,10,6,15)}))
        self.enterContext(patch("http.client.HTTPConnection.request",side_effect=AssertionError("禁用旧服务")))
        now = int(time.time()*1000)
        self.team = {"p2":0,"p3":3}
        self.plan = dict(id="a"*32,day=0,days=28,gold=100,visits=0,gifts=0)
        self.task = dict(action="buy",owner="p2",id="472",name="防风草种子",qty=3,price=20,remaining=80,tile=None)
        self.shop = dict(counters=[dict(tile=[9,8],stand=[9,9])],offers=None,money=400,limit=100,separate=False)
        self.offers = [dict(id="472",price=20,stock=30)]
        grants = {op:"b"*32 for op in ("travel","seed_quote","buy","till")}
        self.row = dict(name="甲",farmer="-9070000000000000300",screen=1,day=0,manual=0,phase="ready",
                        map="Farm",tile=[4,12],sample=50,updated=now,options=dict(shop=self.shop),
                        plot=[3,10,6,15],sleep="awake",menu=None,dialogue=False,active=None,receipts=[],
                        nextSeq=3,capabilities=list(grants),grants=grants,space=12,items=[])
        self.native = dict(v=1,seq=8,seats=dict(p2=self.row),farmUpdated=now,
                           night=dict(day=0,due=False,changingDay=False,readyCheck=False))
        self.farm = dict(day=1,season="spring",seed=dict(id="472",name="防风草种子",price=20,days=4))
        self.frame = dict(save="farm",time=930,paused=False,
                          control=dict(day=0,session="c"*32,players=dict(p1=dict(name="host",focused=True)),
                                       native=self.native),
                          routine=dict(id="r",manual=self.team.copy(),farm=self.farm))
        self.logs, self.jobs, self.checks = [], [], []
        self.stop = Event()
        self.after = lambda job,receipt:None
        self.approved = True
        self.send = gateway._send
        self.enterContext(patch.object(gateway,"_send",side_effect=self.post))

    def post(self, message):
        self.send(message)
        path = gateway._slot(message)
        job = json.loads(path.read_text("utf8"))
        path.unlink()
        self.jobs.append(job)
        self.assertEqual(job["team"], self.team)
        self.assertEqual(job["seat"],"p2")
        op, args = job["op"], job["args"]
        tile, target = args["tile"], args["map"]
        sample = self.row["sample"]
        self.native["seq"] += 1
        self.row.update(nextSeq=job["seq"]+1,sample=sample+2)
        facts = dict(beforeSample=sample,afterSample=sample+2,map=target,tile=tile,
                     attempted=True,actorConfirmed=True)
        if op == "travel":
            self.assertIn((target,tile), (("SeedShop",[9,9]),("Farm",[4,12])))
            self.row.update(map=target,tile=tile.copy())
            facts["ready"] = True
        elif op == "seed_quote":
            self.assertEqual((target,tile),("SeedShop",[9,8]))
            self.assertNotIn("data",args)
            facts.update(offers=self.offers,money=self.shop["money"],limit=self.shop["limit"],
                         separate=self.shop["separate"],menuClosed=True)
        elif op == "buy":
            self.assertEqual((target,tile),("SeedShop",[9,8]))
            self.assertEqual(job["plan"],self.plan)
            data = args["data"]
            self.assertEqual(data,dict(id=self.task["id"],quantity=self.task["qty"],price=self.task["price"],
                                       stock=self.offers[0]["stock"],money=self.shop["money"],
                                       remaining=self.task["remaining"],separate=self.shop["separate"]))
            n = data["quantity"]
            cost = n*data["price"]
            self.shop["money"] -= cost
            self.row.update(space=11,items=[dict(id="(O)"+data["id"],count=n,slot=4,stamp="fresh",safe=True,quality=0)])
            facts.update(order=data,moneyBefore=data["money"],moneyAfter=self.shop["money"],
                         bagBefore=0,bagAfter=n,stockBefore=data["stock"],
                         stockAfter=data["stock"] if data["stock"]==2147483647 else data["stock"]-n,
                         stamp="fresh",slot=4,remaining=data["remaining"]-cost,menuClosed=True)
        else:
            self.fail(op)
        receipt = dict(job,status="completed",outcome="done",reason="语言无关的回执",done=[],skipped=[],
                       remaining=[],unknown=[],evidence=facts)
        self.row.update(receipts=[receipt])
        self.after(job,receipt)

    def execute(self):
        def recheck(frame):
            self.checks.append((frame["control"]["native"]["seats"]["p2"]["map"],len(self.jobs)))
            return self.approved
        return g.purchase("p2",self.task,team=self.team,plan=self.plan,authorize=lambda:deepcopy(self.frame),
                          recheck=recheck,stop=self.stop,report=self.logs.append)

    def ops(self):
        return [job["op"] for job in self.jobs]

    def test_cross_map_quote_charge_one_purchase_and_return(self):
        self.assertEqual(self.execute(),"done")
        self.assertEqual(self.ops(),["travel","seed_quote","buy","travel"])
        self.assertIn(("SeedShop",2),self.checks)
        self.assertEqual(self.shop["money"],340)
        self.assertEqual(self.row["map"],"Farm")
        self.assertEqual(self.plan["gold"],100)
        self.assertIn("60", "".join(self.logs))

    def test_separate_wallet_infinite_stock_and_full_round_last_day(self):
        self.offers[0]["stock"] = 2147483647
        self.shop["separate"] = True
        self.native["night"]["day"] = self.frame["control"]["day"] = self.row["day"] = 27
        self.assertEqual(self.execute(),"done")
        self.assertEqual(self.ops().count("buy"),1)

    def test_no_orders_when_counter_budget_capacity_or_seed_are_invalid(self):
        for data,change in ((self.shop,dict(counters=[])),(self.shop,dict(counters=[dict(tile=[9,8],stand=[8,7])])),
                            (self.shop,dict(counters=[None])),(self.plan,dict(days=29)),(self.plan,dict(day=False)),
                            (self.shop,dict(limit=59)),(self.shop,dict(money=59)),(self.row,dict(space=0)),
                            (self.task,dict(remaining=59)),(self.task,dict(remaining=101)),(self.task,dict(qty=True)),
                            (self.task,dict(owner="p3")),(self.task,dict(id="499")),(self.frame,dict(time=1400)),
                            (self.row,dict(items=[dict(id="(O)472",quality=2,safe=False)]))):
            with self.subTest(change=change),patch.dict(data,change):
                self.assertEqual(self.execute(),"blocked")
                self.assertFalse(self.jobs)

    def test_wrong_price_stock_or_identity_returns_without_purchase(self):
        for change in (dict(price=21),dict(stock=2),dict(id="499")):
            with self.subTest(change=change),patch.dict(self.offers[0],change):
                self.jobs.clear()
                self.assertEqual(self.execute(),"blocked")
                self.assertEqual(self.ops(),["travel","seed_quote","travel"])
        self.approved = False
        self.jobs.clear()
        self.assertEqual(self.execute(),"blocked")
        self.assertNotIn("buy",self.ops())

    def test_duplicate_offers_or_incomplete_quote_cannot_be_used(self):
        self.offers *= 2
        with self.assertRaises(RuntimeError):
            self.execute()
        self.assertNotIn("buy",self.ops())

    def test_sunflower_requires_actual_pierre_quote(self):
        self.task.update(id="431",price=200,qty=1,remaining=400)
        self.farm.update(day=2,season="summer",catalog=[dict(id="431",name="向日葵",days=8,price=40,
                                                          regrow=0,qty=1,value=80)])
        self.plan["gold"] = self.shop["limit"] = 400
        self.offers[0].update(id="431",price=40)
        self.assertEqual(self.execute(),"blocked")
        self.assertNotIn("buy",self.ops())
        self.offers[0]["price"] = 200
        self.assertEqual(self.execute(),"done")
        self.assertEqual(self.ops().count("buy"),1)

    def test_no_purchase_if_team_ownership_expired_or_menu_changed(self):
        def takeover(job,receipt):
            if job["op"] == "seed_quote":
                self.frame["routine"]["manual"]["p3"] = 4
        self.after = takeover
        with self.assertRaises(RuntimeError):
            self.execute()
        self.assertNotIn("buy",self.ops())

    def test_player_menu_after_quote_stays_open(self):
        def opened(job,receipt):
            if job["op"] == "seed_quote":
                self.row.update(menu="ShopMenu")
        self.after = opened
        with self.assertRaises(RuntimeError):
            self.execute()
        self.assertEqual(self.ops(),["travel","seed_quote"])

    def test_stop_targets_only_the_pending_quote(self):
        cancelled = []

        def post(message):
            if message["kind"] == "cancel":
                self.send(message)
                gateway._slot(message).unlink()
                cancelled.append(message["target"])
                active = self.row["active"]
                self.row.update(phase="ready",active=None,receipts=[dict(active,status="cancelled")])
                return
            self.post(message)
            if message["op"] == "seed_quote":
                self.row.update(phase="busy",active=dict(message,status="running"),receipts=[])
                self.stop.set()

        with patch.object(gateway,"_send",side_effect=post),self.assertRaises(RuntimeError):
            self.execute()
        self.assertEqual(self.ops(),["travel","seed_quote"])
        self.assertEqual(cancelled,[self.jobs[-1]["request"]])

    def test_changes_after_quote_cannot_be_spent(self):
        def wallet(job,receipt):
            if job["op"] == "seed_quote":
                self.shop.update(money=500)
        self.after = wallet
        self.assertEqual(self.execute(),"blocked")
        self.assertNotIn("buy",self.ops())

    def test_unknown_purchase_prevents_second_charge_and_return(self):
        def changed(job,receipt):
            if job["op"] == "buy":
                receipt["evidence"]["stockAfter"] += 1
        self.after = changed
        with self.assertRaises(RuntimeError):
            self.execute()
        self.assertEqual(self.ops(),["travel","seed_quote","buy"])

    def test_replaced_stack_or_missing_wallet_delta_is_unsettled(self):
        def changed(job,receipt):
            if job["op"] == "buy":
                self.row["items"][0]["stamp"]="different"
        self.after = changed
        with self.assertRaises(RuntimeError):
            self.execute()
        self.assertEqual(self.ops().count("buy"),1)

    def test_missing_bag_after_charge_stops_the_round(self):
        def changed(job,receipt):
            if job["op"] == "buy":
                self.row.pop("items")
        self.after = changed
        with self.assertRaises(RuntimeError):
            self.execute()
        self.assertEqual(self.ops(),["travel","seed_quote","buy"])

    def test_failed_return_raises_after_charge(self):
        def changed(job,receipt):
            if job["args"]["map"] == "Farm":
                receipt.update(status="blocked")
        self.after = changed
        with self.assertRaises(RuntimeError):
            self.execute()
        self.assertEqual(self.ops(),["travel","seed_quote","buy","travel"])

    def test_wrong_approach_cannot_open_shop(self):
        def misplaced(job,receipt):
            if job["op"] == "travel":
                self.row.update(tile=[10,9])
        self.after = misplaced
        with self.assertRaises(RuntimeError):
            self.execute()
        self.assertEqual(self.ops(),["travel"])

    def test_single_tile_hoe_rejects_wrong_plot_and_unproven_effect(self):
        client = gateway.Gateway(lambda:deepcopy(self.frame))
        data = dict(slot=1,stamp="hoe")
        for tile in ([2,12],[4,13,5],[True,13]):
            with self.assertRaises(ValueError):
                client.submit("p2","till",tile,team=self.team,data=data)
        self.assertFalse(self.jobs)
        with patch.object(gateway,"_send") as sent:
            job = client.submit("p2","till",[4,13],team=self.team,data=data)
            sent.assert_called_once_with(job)
        facts = dict(map="Farm",tile=[4,13],slot=1,stamp="hoe",actorConfirmed=True,beforeSample=4,afterSample=5,
                     attempted=True,tilledBefore=False,tilledAfter=True,hoedDelta=1)
        receipt = dict(job,status="completed",outcome="done",done=[[4,13]],skipped=[],unknown=[],remaining=[],evidence=facts)
        self.assertEqual(classify(job,receipt)["done"],[[4,13]])
        for change in (dict(tile=[4,12]),dict(tilledBefore=True),dict(stamp="swapped"),dict(hoedDelta=0)):
            with patch.dict(facts,change):
                self.assertNotEqual(classify(job,receipt)["status"],"completed")
