"""田地、购买、普通种子和水壶边界。不连接玩家游戏。"""

from unittest import TestCase
from unittest.mock import patch

import farm_growing as g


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
        self.stock = dict(id="472", name="Parsnip Seeds", quality=0, slot=3, stack=4)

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
        self.worker["seeds"] = [peppers, dict(self.stock, id="481", name="Blueberry Seeds", quality=2)]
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
        self.worker["blockedSeeds"] = ["482"]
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
        for key, value in (("price", 50), ("name", "Corn"), ("qty", True), ("regrow", 3),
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
        header = "Shop SeedShop — you have 400g\n"
        self.assertTrue(g.matches(task, header + "Sunflower Seeds: 200g"))
        self.assertFalse(g.matches(task, header + "Sunflower Seeds: 40g"))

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
                           ("name", "Rare Seed"), ("id", "499"), ("id", "473"), ("id", "479")):
            with patch.dict(berry, {key:value}):
                self.assertIsNone(self.extra())
        self.worker["blockedSeeds"] = ["481"]
        self.assertIsNone(self.extra())
        self.worker["blockedSeeds"] = []
        self.worker["seeds"].insert(0, dict(self.stock, id="499", name="BLUEBERRY SEEDS"))
        self.assertIsNone(self.extra())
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

    def test_native_hoe_sends_exactly_one_cell_and_validates_receipt(self):
        task = dict(action="till", owner="p2",tile=[4,13])
        with patch.dict(g.crew.PLOTS, {"p2":(3,10,6,15)}), patch.object(g.crew, "call") as call:
            for bad in (dict(task,owner="p1"), dict(task,tile=[2,12]), dict(task,tile=[4,13,5]),
                        dict(task,action="buy"), dict(task,tile=[True,13])):
                self.assertEqual(g.till("p2",bad,{}), "blocked")
            call.assert_not_called()
            call.return_value = ("(4,13) tilled",True)
            self.assertEqual(g.till("p2",task,{}), "done")
            call.assert_called_once()
            self.assertEqual(call.call_args.args, ("p2","use_tool"))
            args = call.call_args.kwargs
            self.assertEqual((args["tool"],args["tiles"],args["max_hits"]), ("Hoe",[[4,13]],1))
            for bad in ("(4,13) already tilled", "(4,12) tilled", "(4,13) could not till", "(4,13) tilled?"):
                call.return_value = (bad,True)
                self.assertNotEqual(g.till("p2",task,{}), "done")
            call.return_value = ("Interrupted: your use_tool was stopped at Farm (4,12) before it finished, because P4 came into view.",True)
            self.assertEqual(g.till("p2",task,{}), "sighting")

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
        self.worker["seeds"] = [dict(self.stock, name="Rare Seed")]
        self.assertIsNone(self.extra())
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

    def test_shop_rejects_prices_trades_and_duplicate_titles(self):
        t = self.extra()
        header = "Shop SeedShop — you have 400g\n"
        row = "  Parsnip Seeds: 20g\n"
        self.assertTrue(g.matches(t, header + row + "  Kale Seeds: 70g"))
        for other in (
            "Shop JojaMart — you have 400g\n" + row,
            header + row + row,
            header + row.lower() + row,
            header + row.replace("20g", "21g"),
            header + row.strip() + " + 1x Coal",
            header + "  Rare Seed: 20g",
        ):
            self.assertFalse(g.matches(t, other))

    def test_blocked_before_buying_and_foreign_crop(self):
        self.worker["blockedSeeds"] = ["472"]
        self.assertIsNone(self.extra())
        self.worker["seeds"] = [self.stock]
        self.assertIsNone(self.extra())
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

    def test_counter_and_price_are_mandatory(self):
        task = self.extra()

        def run(counter=True, price=20, before=400, reply=None):
            self.trace = []
            self.checked = []

            def call(seat, op, **args):
                self.assertEqual(seat, "p2")
                self.trace.append(op)
                if op == "travel_to":
                    return "Arrived in " + args["location"] + " at (6,29).", True
                if op == "look":
                    return "  A Buy General x2: (5,18) (4,18)" if counter else "Something else", True
                if op == "interact":
                    return "Interacted with (4,18).", True
                if op == "shop_list":
                    return f"Shop SeedShop — you have 400g\n  Parsnip Seeds: {price}g\n", True
                if op == "close_menu":
                    return "Menu closed.", True
                if op == "buy":
                    self.assertEqual((args["item"], args["quantity"]), ("Parsnip Seeds", 3))
                    return reply or "Bought 3x Parsnip Seeds for 60g. Money left 340g.", True
                self.assertEqual(op, "think")
                return "ok", True

            def check(menu, **kw):
                self.checked.append((menu, kw))
                if kw.get("buying"):
                    return before

            with patch.object(g.crew, "call", side_effect=call):
                return g.purchase("p2", task, {}, check, lambda t: None)

        self.assertEqual(run(), "done")
        self.assertEqual(self.trace.count("buy"), 1)
        self.assertIn(("ShopMenu", {"balance": 340}), self.checked)
        self.assertEqual(run(counter=False), "blocked")
        self.assertNotIn("interact", self.trace)
        self.assertNotIn("close_menu", self.trace)
        self.assertEqual(run(price=21), "blocked")
        self.assertNotIn("buy", self.trace)
        self.assertEqual(run(before=None), "blocked")
        self.assertNotIn("buy", self.trace)
        with self.assertRaises(RuntimeError):
            run(reply="Unknown")
        self.assertEqual(self.trace.count("buy"), 1)
        self.assertNotIn("close_menu", self.trace)

    def test_interrupted_before_leaving_farm_only(self):
        task = self.extra()
        for location in ("Farm", "Town"):
            message = f"Interrupted: your travel_to was stopped at {location} (21,11) before it finished, because P4 came into view."
            with patch.object(g.crew, "call", return_value=(message, True)) as call:
                if location == "Farm":
                    self.assertEqual(g.purchase("p2", task, {}, None, lambda t: None), "sighting")
                else:
                    with self.assertRaises(RuntimeError):
                        g.purchase("p2", task, {}, None, lambda t: None)
                call.assert_called_once()
                self.assertEqual(call.call_args.kwargs["location"], "SeedShop")
