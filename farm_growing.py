"""在本席责任田按需补水、播种，核对皮埃尔报价并限制整轮购买量。"""

import math
import re

import farm_crew as crew

# 每季首项保留原默认。与本机游戏原型逐项核对，未知或改价品种不下单。
_FIELDS = ("id", "name", "days", "price", "regrow", "qty", "value")
_SEEDS = {
    "spring": (
        ("472", "Parsnip Seeds", 4, 20, 0, 1, 35),
        ("475", "Potato Seeds", 6, 50, 0, 1, 80),
        ("429", "Jazz Seeds", 7, 30, 0, 1, 50),
        ("427", "Tulip Bulb", 6, 20, 0, 1, 30),
    ),
    "summer": (
        ("484", "Radish Seeds", 6, 40, 0, 1, 90),
        ("480", "Tomato Seeds", 11, 50, 4, 1, 60),
        ("481", "Blueberry Seeds", 13, 80, 4, 3, 50),
        ("482", "Pepper Seeds", 5, 40, 3, 1, 40),
    ),
    "fall": (
        ("491", "Bok Choy Seeds", 4, 50, 0, 1, 80),
        ("488", "Eggplant Seeds", 5, 20, 5, 1, 60),
        ("492", "Yam Seeds", 10, 60, 0, 1, 160),
        ("493", "Cranberry Seeds", 7, 240, 5, 2, 75),
    ),
}

# 收集包专用。价格字段与桥接快照一致，为种子物品原价的两倍。
_CORN = ("487", "Corn Seeds", 14, 150, 4, 1, 50)
_SUNFLOWER = ("431", "Sunflower Seeds", 8, 40, 0, 1, 80)
_COMMUNITY = {
    "spring": (("474", "Cauliflower Seeds", 12, 80, 0, 1, 175),),
    "summer": (
        ("479", "Melon Seeds", 12, 80, 0, 1, 250),
        ("485", "Red Cabbage Seeds", 9, 100, 0, 1, 260),
        ("453", "Poppy Seeds", 7, 100, 0, 1, 140),
        ("455", "Spangle Seeds", 8, 50, 0, 1, 90),
        _CORN, _SUNFLOWER,
    ),
    "fall": (
        ("490", "Pumpkin Seeds", 13, 100, 0, 1, 320),
        ("425", "Fairy Seeds", 12, 200, 0, 1, 290),
        _CORN, _SUNFLOWER,
    ),
}
_GIANTS = {"474", "479", "490"}
PRODUCTS = {
    "472": "(O)24", "475": "(O)192", "429": "(O)597", "427": "(O)591",
    "484": "(O)264", "480": "(O)256", "481": "(O)258", "482": "(O)260",
    "491": "(O)278", "488": "(O)272", "492": "(O)280", "493": "(O)282",
    "474": "(O)190", "479": "(O)254", "490": "(O)276", "487": "(O)270",
    "485": "(O)266", "453": "(O)376", "431": "(O)421", "455": "(O)593", "425": "(O)595",
}


def _point(data):
    if isinstance(data, dict) and all(type(data.get(k)) is int and 0 <= data[k] <= 300 for k in ("x", "y")):
        return data["x"], data["y"]
    return None


def _stock(worker, seed):
    if seed["id"] in worker.get("blockedSeeds", ()):
        return None
    for stack in worker.get("seeds", ()):
        if stack.get("id") == seed["id"] or str(stack.get("name")).casefold() == seed["name"].casefold():
            if (
                stack.get("id") != seed["id"]
                or stack.get("name") != seed["name"]
                or type(stack.get("quality")) is not int
                or stack.get("quality") != 0
                or type(stack.get("stack")) is not int
                or stack["stack"] < 1
            ):
                return None
            return stack["stack"]
    return 0


def _varieties(farm, strategy):
    season, day = _SEEDS.get(farm.get("season")), farm.get("day")
    if not season or type(day) is not int or not 1 <= day <= 28:
        return
    if strategy == "basic":
        seed = farm.get("seed") or {}
        if tuple(seed.get(k) for k in _FIELDS[:4]) == season[0][:4] and day + seed["days"] <= 28:
            yield seed, 0
        return
    if strategy == "community":
        season += _COMMUNITY[farm["season"]]
    elif strategy not in ("profit", "stock"):
        return
    catalog = farm.get("catalog")
    if not isinstance(catalog, (list, tuple)):
        return
    entries = [s for s in catalog if isinstance(s, dict)]
    for seed in entries:
        if (tuple(seed.get(k) for k in _FIELDS) not in season
                or any(type(seed[k]) is not int for k in _FIELDS[2:])
                or sum(s.get("id") == seed["id"] for s in entries) != 1):
            continue
        remaining = 28 - day - seed["days"]
        if remaining < 0:
            continue
        # 只有桥接核实完整农场没有同类植株（含枯株），才准播一株有巨型风险的作物。
        if seed["id"] in _GIANTS and seed.get("giantSafe") is not True:
            continue
        if seed["id"] == "431":
            # 皮埃尔覆盖向日葵的基础价为 100，店铺倍率 2。到店仍须核对实价。
            seed = dict(seed, price=200)
        # 一粒种子至季末的普通收成。只数完整复收，不算加速、随机增产、星级或追加补种。
        harvests = 1 + (remaining // seed["regrow"] if seed["regrow"] else 0)
        margin = harvests * seed["qty"] * seed["value"] - seed["price"]
        if margin >= 0 or strategy == "community":
            yield seed, margin


def eligible(farm):
    """社区策略当季还来得及收成的物品 ID。是否有库存或能买需另查本席。"""
    return {PRODUCTS[seed["id"]] for seed, _ in _varieties(farm, "community")}


def _select(worker, farm, strategy, now, left, seen, seat, budget, wet, targets=None):
    funds = min(budget, worker.get("gold", 0), worker.get("limit", 0))
    can_buy = (funds > 0 and left >= (2 if wet else 3) and worker.get("space", 0) > 0
               and ("buy", seat) not in seen and 900 <= now < 1400
               and type(farm.get("day")) is int and farm["day"] % 7 != 3)
    best, rank = None, None
    for seed, margin in _varieties(farm, strategy):
        cap = 8
        if strategy == "community":
            need = targets.get(PRODUCTS[seed["id"]]) if isinstance(targets, dict) else None
            if type(need) is not int or need <= 0:
                continue
            cap = min(need, 1 if seed["id"] in _GIANTS else 8)
            if seed["id"] == "485" and (type(farm.get("year")) is not int or farm["year"] < 2):
                cap = 0  # 第一年可用已有的红叶卷心菜种子，皮埃尔第二年才上架。
        count = _stock(worker, seed)
        if count is None:
            continue
        buy = min(cap, funds // seed["price"]) if can_buy and not count else 0
        if not count and not buy:
            continue
        priority = (strategy in ("stock", "community") and count > 0, margin, count > 0, -seed["price"])
        if best is None or priority > rank:
            best, rank = (seed, count, buy), priority
    return best


def _till_next(seat, worker, farm, plot, seen):
    if worker.get("hoe") is not True or worker["energy"] < 4:
        return None
    x, y, r, b = plot
    here = _point(worker) or (x, y)
    best = None
    # 农场快照只传连续空地的行号、起点和终点。先与本席责任田相交，再选最近一格。
    for row in farm.get("tillable", ()):
        if not (isinstance(row, list) and len(row) == 3 and all(type(n) is int and 0 <= n <= 300 for n in row)):
            continue
        py, start, end = row
        if not y <= py <= b:
            continue
        for px in range(max(x, start), min(r, end) + 1):
            if ("till", (px, py)) in seen:
                continue
            candidate = (abs(px - here[0]) + abs(py - here[1]), px, py)
            if best is None or candidate < best:
                best = candidate
    if best:
        return dict(action="till", owner=seat, tile=list(best[1:]))


def extra(seat, worker, farm, plot, opts, now, left, seen, budget):
    """只选下一步。每次执行前用最新水量、背包、土壤、日期及价格再选一次。"""
    energy, water = worker.get("energy"), worker.get("water")
    if (
        left < 1
        or type(energy) not in (int, float)
        or not math.isfinite(energy)
        or energy <= 2
        or type(water) is not int
        or water < 0
    ):
        return None
    x, y, r, b = plot

    def own(p):
        return p and x <= p[0] <= r and y <= p[1] <= b

    empty, weeds = {}, {}
    if opts.get("sow") is True:
        for cell in farm.get("empty", ()):
            p = _point(cell)
            if own(p) and ("sow", p) not in seen and type(cell.get("wet")) is bool:
                empty[p] = cell["wet"]
                if opts.get("strategy") == "community":
                    weeds[p] = cell.get("weeds",0)
    strategy = opts.get("strategy", "basic")
    # 定向种植先看空锄地。新开一格要为锄地、播种、浇水留足余量，缺种时还要能买。
    prepare = None
    if (strategy == "community" and not empty and opts.get("sow") is True and opts.get("till") is True
            and left >= 3 and energy >= 6):
        prepare = _till_next(seat, worker, farm, plot, seen)
    remaining = left - int(bool(prepare))
    choice = (empty or prepare) and _select(
        worker, farm, strategy, now, remaining, seen, seat, budget, any(empty.values()), opts.get("priority_crops")
    )
    seed, available, buy = choice or (None, 0, 0)

    if (
        water == 0
        and opts.get("refill") is True
        and left >= 2
        and worker.get("capacity", 0) > 0
        and energy >= 4
        and ("refill", seat) not in seen
    ):
        dry = any(
            c.get("water") and not c.get("harvest") and own(_point(c)) and ("water", _point(c)) not in seen
            for c in farm["crops"]
        )
        if dry or ((prepare or False in empty.values()) and choice and remaining >= (3 if available else 4)):
            point = _point(worker.get("refill"))
            if point or worker.get("x") is None:
                return dict(action="refill", owner=seat, tile=list(point) if point else None)

    if not available and not buy:
        if opts.get("till") is True and strategy != "community":
            return _till_next(seat, worker, farm, plot, seen)
        return None
    if prepare:
        return prepare if water else None
    common = dict(owner=seat, id=seed["id"], name=seed["name"])
    here = _point(worker)

    def priority(p):
        distance = abs(p[0] - here[0]) + abs(p[1] - here[1]) if here else 0
        dry = not empty[p]
        return dry and (actions < 2 or not fills), weeds.get(p,0), dry, distance, p

    actions, fills = left - int(bool(buy)), min(water, int((energy - 2) // 2))
    qty = 0
    for p in sorted(empty, key=priority):
        dry = int(not empty[p])
        if actions < 1 + dry or fills < dry:
            continue
        if available:
            return dict(action="sow", tile=list(p), stock=available, **common)
        actions -= 1 + dry
        fills -= dry
        qty += 1
    if qty:
        return dict(action="buy", tile=None, price=seed["price"], qty=min(qty, buy), **common)
    return None


def matches(task, text):
    lines = text.splitlines()
    if not lines or not re.fullmatch(r"Shop SeedShop — you have [0-9]+g", lines[0].strip()):
        return False
    name = task["name"]
    rows = [line.strip() for line in lines[1:] if line.strip().partition(":")[0].casefold() == name.casefold()]
    return rows == [f"{name}: {task['price']}g"]


def interrupted_on_farm(tool, text):
    reason = text.partition("\n")[0]
    return reason.startswith(f"Interrupted: your {tool} was stopped at Farm ") and " came into view." in reason


def till(seat, task, catalog):
    """调用前由日程控制器再次核对当日田况。till_area 会先清障，这里只用原版锄头一格。"""
    tile = task.get("tile")
    if (seat not in crew.PLOTS or seat == "p1" or task.get("owner") != seat or task.get("action") != "till"
            or not isinstance(tile, list) or len(tile) != 2 or any(type(n) is not int for n in tile)):
        return "blocked"
    x, y = tile
    left, top, right, bottom = crew.PLOTS[seat]
    if not left <= x <= right or not top <= y <= bottom:
        return "blocked"
    text, ok = crew.call(seat, "use_tool", catalog=catalog, tool="Hoe", tiles=[tile], max_hits=1,
                         reason="Till one empty tile in my own field")
    if ok and text.partition("\n")[0].strip() == f"({x},{y}) tilled":
        return "done"
    if ok and interrupted_on_farm("use_tool", text):
        return "sighting"
    if text.startswith("[partial · no_path]") and "skipped: No reachable tile" in text:
        return "no_path"
    return "unknown"


def purchase(seat, task, catalog, check, report):
    """只处理本次主动打开的商店。每一步先核对席位和菜单，交易回执不明时不重发。"""

    def call(op, **args):
        return crew.call(seat, op, catalog=catalog, **args)

    def act(op, menu, thought, **args):
        check(menu)
        if not call("think", text=thought)[1]:
            raise RuntimeError("助手未能确认下一步，已停止购买。")
        check(menu)
        return call(op, **args)

    report(f"{seat.upper()} 去皮埃尔核对 {task['name']} 报价，计划买 {task['qty']} 粒。")
    text, ok = call("travel_to", location="SeedShop", reason="Visit Pierre to buy seeds for my field")
    # 只在离开农场前允许复核并重走。交易之后永远不重发购买请求。
    if ok and interrupted_on_farm("travel_to", text):
        return "sighting"
    if not ok or not text.startswith("Arrived in SeedShop "):
        raise RuntimeError("未确认到达皮埃尔商店，请核对位置。")
    check(None)
    text, ok = call("look", radius=15, kinds=["npcs", "doors", "other"])
    bought = False
    if ok and any(
        re.fullmatch(r"A Buy General x2: (?:\(5,18\) \(4,18\)|\(4,18\) \(5,18\))", s.strip())
        for s in text.splitlines()
    ):
        text, ok = act(
            "interact",
            None,
            "I found the shop counter. I will check the seed prices.",
            x=4,
            y=18,
            reason="Check the seeds at the counter",
        )
        if not ok or not text.startswith("Interacted with (4,18)."):
            raise RuntimeError("未确认打开商店，已停止，请核对游戏。")
        check("ShopMenu")
        text, ok = call("shop_list")
        if ok and matches(task, text):
            n, price = task["qty"], task["price"]
            cost = n * price
            if not call("think", text="These seeds match my planting plan. I will keep to the agreed budget.")[1]:
                raise RuntimeError("未能确认购买，已停止。")
            before = check("ShopMenu", buying=True)
            if before is not None:
                text, ok = call("buy", item=task["name"], quantity=n, reason="Grow seasonal crops in my plot")
                receipt = f"Bought {n}x {task['name']} for {cost}g. Money left {before - cost}g."
                if not ok or text.split("\n", 1)[0] != receipt:
                    raise RuntimeError("购买回执不明，已停止，请核对背包和余额。")
                check("ShopMenu", balance=before - cost)
                report(f"{seat.upper()} 已买 {n} 粒，花费 {cost} 金，余额 {before - cost} 金。")
                bought = True
        check("ShopMenu")
        text, ok = call("close_menu")
        if not ok or not text.startswith("Menu closed."):
            raise RuntimeError("未确认退出商店，请核对本席菜单。")
    if not bought:
        report(seat.upper() + " 商品、报价或农田条件不符，未下单。")
    text, ok = act(
        "travel_to",
        None,
        "I have finished at the shop. I will return to the farm.",
        location="Farm",
        reason="Return to the farm to tend my plot",
    )
    if not ok or not (text.startswith("Arrived in Farm ") or interrupted_on_farm("travel_to", text)):
        raise RuntimeError("未确认从商店返回农场，请核对本席位置。")
    check(None, returned=True)
    return "done" if bought else "blocked"
