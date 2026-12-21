"""在本席责任田按需补水、播种，核对皮埃尔报价并限制整轮购买量。"""

import math

import farm_crew as crew
from farm_schedule import can_work
from farm_gateway import Gateway

# 每季首项保留原默认。与本机游戏原型逐项核对，未知或改价品种不下单。
_FIELDS = ("id", "days", "price", "regrow", "qty", "value")
_SEEDS = {
    "spring": (
        ("472", 4, 20, 0, 1, 35),
        ("475", 6, 50, 0, 1, 80),
        ("429", 7, 30, 0, 1, 50),
        ("427", 6, 20, 0, 1, 30),
    ),
    "summer": (
        ("484", 6, 40, 0, 1, 90),
        ("480", 11, 50, 4, 1, 60),
        ("481", 13, 80, 4, 3, 50),
        ("482", 5, 40, 3, 1, 40),
    ),
    "fall": (
        ("491", 4, 50, 0, 1, 80),
        ("488", 5, 20, 5, 1, 60),
        ("492", 10, 60, 0, 1, 160),
        ("493", 7, 240, 5, 2, 75),
    ),
}

# 收集包专用。价格字段与桥接快照一致，为种子物品原价的两倍。
_CORN = ("487", 14, 150, 4, 1, 50)
_SUNFLOWER = ("431", 8, 40, 0, 1, 80)
_COMMUNITY = {
    "spring": (("474", 12, 80, 0, 1, 175),),
    "summer": (
        ("479", 12, 80, 0, 1, 250),
        ("485", 9, 100, 0, 1, 260),
        ("453", 7, 100, 0, 1, 140),
        ("455", 8, 50, 0, 1, 90),
        _CORN, _SUNFLOWER,
    ),
    "fall": (
        ("490", 13, 100, 0, 1, 320),
        ("425", 12, 200, 0, 1, 290),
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


def _varieties(farm, strategy):
    season, day = _SEEDS.get(farm.get("season")), farm.get("day")
    if not season or type(day) is not int or not 1 <= day <= 28:
        return
    if strategy == "basic":
        seed = farm.get("seed") or {}
        if (tuple(seed.get(k) for k in _FIELDS[:3]) == season[0][:3] and type(seed["days"]) is int
                and type(seed["price"]) is int and day + seed["days"] <= 28):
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
                or any(type(seed[k]) is not int for k in _FIELDS[1:])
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
    # 农田快照只给出可播种的普通堆。另有受保护的同种物品时禁止买入合并。
    stacks = worker.get("seeds")
    if not isinstance(stacks, list) or not all(isinstance(s, dict) for s in stacks):
        return None
    amounts = (budget, worker.get("gold"), worker.get("limit"))
    funds = min(amounts) if all(type(n) is int for n in amounts) else 0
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
        stack = next((s for s in stacks if s.get("id") == seed["id"]), None)
        if stack and (type(stack.get("slot")) is not int or stack["slot"] < 0
                      or not isinstance(stack.get("stamp"),str) or not stack["stamp"]
                      or type(stack.get("quality")) is not int or stack["quality"] != 0
                      or type(stack.get("stack")) is not int or stack["stack"] < 1
                      or sum(s.get("slot") == stack["slot"] or s.get("stamp") == stack["stamp"]
                             for s in stacks) != 1):
            continue
        if not stack and seed["id"] in worker.get("blockedSeeds", ()):
            continue
        buy = min(cap, funds // seed["price"]) if can_buy and not stack else 0
        if not stack and not buy:
            continue
        priority = (strategy in ("stock", "community") and bool(stack), margin, bool(stack), -seed["price"])
        if best is None or priority > rank:
            best, rank = (seed, stack, buy), priority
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
            if ("till", (px, py)) in seen or not can_work(worker, (px, py)):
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
        return p and x <= p[0] <= r and y <= p[1] <= b and can_work(worker, p)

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
            if point and can_work(worker, point):
                return dict(action="refill", owner=seat, tile=list(point))

    if not available and not buy:
        if opts.get("till") is True and strategy != "community":
            return _till_next(seat, worker, farm, plot, seen)
        return None
    if prepare:
        return prepare if water else None
    common = dict(owner=seat, id=seed["id"], name=seed.get("name") or seed["id"])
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
            return dict(action="sow", tile=list(p), stock=available["stack"], slot=available["slot"],
                        stamp=available["stamp"], **common)
        actions -= 1 + dry
        fills -= dry
        qty += 1
    if qty:
        return dict(action="buy", tile=None, price=seed["price"], qty=min(qty, buy), **common)
    return None


def _tile(value):
    return isinstance(value, list) and len(value) == 2 and all(type(n) is int and 0 <= n <= 300 for n in value)


def _counter(shop):
    for pair in shop.get("counters") or ():
        if not isinstance(pair, dict):
            continue
        tile, stand = pair.get("tile"), pair.get("stand")
        if _tile(tile) and _tile(stand) and sum(abs(x-y) for x,y in zip(tile,stand)) == 1:
            return pair


def _stacks(view, key):
    items = view.get("items")
    if isinstance(items, list) and all(isinstance(item, dict) and item.get("id") for item in items):
        return [item for item in items if item["id"] == "(O)" + key]


def _can_buy(view, key, cost):
    shop = (view.get("options") or {}).get("shop") or {}
    farm = view.get("farm") or {}
    return (900 <= view["time"] < 1400 and type(farm.get("day")) is int and farm["day"]%7 != 3
            and type(shop.get("separate")) is bool
            and all(type(shop.get(k)) is int and shop[k] >= cost for k in ("money","limit"))
            and type(view.get("space")) is int and view["space"] > 0 and _stacks(view, key) == [])


def purchase(seat, task, *, team, plan, authorize, recheck, stop, report):
    """只提交一次购买。交易不明时中止本轮，游戏端负责核对并关闭本次打开的菜单。"""
    key, price, n, remaining = (task.get(k) for k in ("id","price","qty","remaining"))
    if (seat not in crew.SEATS or seat not in team or task.get("action") != "buy" or task.get("owner") != seat
            or not isinstance(key, str) or key not in PRODUCTS or type(price) is not int or not 1 <= price <= 9999
            or type(n) is not int or not 1 <= n <= (1 if key in _GIANTS else 8)
            or type(plan.get("day")) is not int or plan["day"] < 0
            or type(plan.get("days")) is not int or not 1 <= plan["days"] <= 28
            or type(remaining) is not int or type(plan.get("gold")) is not int
            or not n*price <= remaining <= plan["gold"] <= 9999):
        return "blocked"
    cost = n*price
    frame = None

    def read():
        nonlocal frame
        frame = None
        frame = authorize()
        return frame

    client = Gateway(read)

    def stopped():
        if not frame or stop.is_set() or crew.STOP.exists() or frame.get("paused") is not False:
            return True
        manual = (frame.get("routine") or {}).get("manual") or {}
        return any(manual.get(s,0) != value for s,value in team.items())

    def ready(after=None):
        # 只等结单后的新采样与下次授权。过门和本次交易的临时菜单由游戏端自行处理。
        for _ in range(20):
            row = client.view(seat)
            night = row.get("hostNight") or {}
            if (stopped() or row["seatConflict"] or row.get("menu") or row.get("dialogue")
                    or row.get("sleep") != "awake" or row.get("active") or row.get("hostMenu") == "ReadyCheckDialog"
                    or night.get("day") != row["day"] or night.get("due") is not False
                    or night.get("changingDay") is not False or night.get("readyCheck") is not False
                    or type(row.get("time")) is not int or row["time"] >= 2200
                    or after and any(row[k] != after[k] for k in ("save","session","day","farmer","screen","routine"))):
                raise RuntimeError("席位、日期或授权已变化，已停止买种。")
            if row.get("phase") == "ready" and (not after or row["sample"] > after["sample"]):
                return row
            if row.get("phase") not in ("ready","unavailable") or stop.wait(.1):
                break
        raise RuntimeError("未读到操作后的本席状态，已停止买种。")

    def step(row, op, tile, *, destination=None, data=None):
        if stopped():
            raise RuntimeError("买种授权已撤销。")
        # 使用刚核实的那一帧投递，后续只按原请求查询和撤销。
        job = Gateway(read=lambda:frame).submit(seat,op,tile,expected=row,destination=destination,data=data,
                                               team=team,plan=plan if op=="buy" else None)
        result = client.wait(job,timeout=155 if destination else 65,stop=stopped)
        facts = result.get("evidence") or {}
        if result["status"] != "completed" and (result["status"] not in ("blocked","rejected")
                or op == "buy" and result["status"] != "rejected" and facts.get("attempted") is not False):
            raise RuntimeError("买种行程未核实，已停整轮。请核对背包和余额，勿重复购买。")
        current = ready(row)
        if current["sample"] < facts.get("afterSample",0):
            raise RuntimeError("本席仍是交易前的状态，已停止买种。")
        return current, facts if result["status"] == "completed" else None

    row = ready()
    origin = row.get("tile")
    farm = row.get("farm") or {}
    if (row["map"] != "Farm" or not _tile(origin) or not _can_buy(row,key,cost)
            or not plan["day"] <= row["day"] < plan["day"] + plan["days"]
            or not any(seed["id"] == key and seed["price"] == price
                       for category in ("basic","community") for seed,_ in _varieties(farm, category))):
        return "blocked"
    pair = _counter(row["options"]["shop"])
    if not pair:
        return "blocked"
    counter, stand = pair["tile"], pair["stand"]
    report(f"{seat.upper()} 去皮埃尔核对 {task.get('name') or key} 报价，计划买 {n} 粒。")
    row, reached = step(row,"travel",stand,destination="SeedShop")
    if not reached and row["map"] == "Farm":
        return "blocked"
    if not reached or row["map"] != "SeedShop" or row["tile"] != stand:
        raise RuntimeError("未确认到达皮埃尔柜台，已停止买种。")

    bought = False
    quote = None
    if _can_buy(row,key,cost) and pair in (row["options"]["shop"].get("counters") or ()):
        row, quote = step(row,"seed_quote",counter)
    shop = (row.get("options") or {}).get("shop") or {}
    if row["map"] != "SeedShop" or row["tile"] != stand:
        raise RuntimeError("询价后已离开柜台，停止交易。")
    if (quote and _can_buy(row,key,cost) and pair in (shop.get("counters") or ())
            and all(quote[k] == shop[k] for k in ("money","separate","limit"))):
        offer = next((o for o in quote["offers"] if o["id"] == key),None)
        if offer and offer["price"] == price and offer["stock"] >= n and recheck(frame) is True:
            data = dict(id=key,quantity=n,price=price,stock=offer["stock"],money=quote["money"],
                        remaining=remaining,separate=quote["separate"])
            row, paid = step(row,"buy",counter,data=data)
            shop = (row.get("options") or {}).get("shop") or {}
            stacks = _stacks(row, key)
            if (row["map"] != "SeedShop" or row["tile"] != stand or shop.get("separate") is not data["separate"]
                    or type(shop.get("money")) is not int or shop["money"] != data["money"] - (cost if paid else 0)
                    or stacks is None or len(stacks) != int(bool(paid))
                    or paid and (not all(type(stacks[0].get(k)) is int for k in ("slot", "count", "quality"))
                                 or stacks[0].get("safe") is not True or stacks[0]["quality"] != 0
                                 or stacks[0].get("count") != n or stacks[0].get("slot") != paid["slot"]
                                 or stacks[0].get("stamp") != paid["stamp"])):
                raise RuntimeError("实际种子堆或余额与购买回执不符，已停止本轮，勿重复购买。")
            if paid:
                bought = True
                report(f"{seat.upper()} 已买 {n} 粒，花费 {cost} 金，余额 {paid['moneyAfter']} 金。")
    if not bought:
        report(seat.upper() + " 商品、报价或农田条件不符，未成交。")
    row, returned = step(row,"travel",origin,destination="Farm")
    if not returned or row["map"] != "Farm" or row["tile"] != origin:
        raise RuntimeError("未确认从商店返回农场，已停止本轮。请核对背包和余额。")
    return "done" if bought else "blocked"
