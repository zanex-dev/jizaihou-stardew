"""按需核对本局一席的长线进度。只读一份游戏快照。"""
from collections import Counter, defaultdict
import time

import farm_actions as actions
import farm_crew as crew
from farm_gateway import Gateway


_BUILDINGS = {"Coop": "鸡舍", "Big Coop": "大鸡舍", "Deluxe Coop": "豪华鸡舍",
              "Barn": "畜棚", "Big Barn": "大畜棚", "Deluxe Barn": "豪华畜棚",
              "Silo": "筒仓", "Shed": "小屋", "Big Shed": "大屋", "Well": "水井", "Mill": "磨坊",
              "Shipping Bin": "出货箱", "Fish Pond": "鱼塘", "Pet Bowl": "宠物碗",
              "Stable": "马厩", "Slime Hutch": "史莱姆屋"}
_OBJECTS = {"(O)388": "木材", "(O)390": "石头", "(O)709": "硬木", "(O)330": "黏土", "(O)428": "布料",
            "(O)334": "铜锭", "(O)335": "铁锭", "(O)336": "金锭", "(O)337": "铱锭", "(O)338": "精炼石英",
            "(O)152": "海草", "(O)153": "绿藻"}
_TOOLS = {"Axe": "斧头", "Hoe": "锄头", "Pickaxe": "镐", "WateringCan": "水壶"}
_RANKS = ("", "铜", "钢", "金", "铱")
_QUALITY = {0:"", 1:"至少银星", 2:"至少金星", 4:"铱星"}


def snapshot(frame):
    """保留同局、同日且本机能核对身份和采样时间的席位。查询无需领单。"""
    control = (frame or {}).get("control") or {}
    native = control.get("native") or {}
    host = native.get("host") or {}
    players = control.get("players") or {}
    screen = players.get("p1") or {}
    night = native.get("night") or {}
    session, day = control.get("session"), control.get("day")
    now = int(time.time()*1000)

    def fresh(stamp):
        return type(stamp) is int and 0 <= now - stamp <= 3000

    if (not crew.SAVE or not crew.HOST or not frame or frame.get("save") != crew.SAVE
            or screen.get("name") != crew.HOST or host.get("name") != crew.HOST
            or type(native.get("v")) is not int or native["v"] != 1 or not fresh(native.get("hostUpdated"))
            or type(day) is not int or day < 0 or night.get("changingDay") or night.get("day", day) != day
            or not isinstance(session, str) or len(session) != 32 or set(session) - set("0123456789abcdef")):
        return {}
    pos = frame.get("host") or {}
    tile = [pos["x"], pos["y"]] if "x" in pos and "y" in pos else None
    bags = [b.get("items") for b in frame.get("bags") or () if b.get("name") == crew.HOST]
    result = {"p1": dict(name=crew.HOST, world=host, map=pos.get("map"), tile=tile, menu=screen.get("menu"),
                         items=bags[0] if len(bags) == 1 else None)}
    gateway = Gateway(read=lambda: frame)
    for seat, name in crew.SEATS.items():
        if (players.get(seat) or {}).get("name") != name:
            continue
        try:
            local = gateway.view(seat)
        except RuntimeError:
            continue
        world = local.get("world") or {}
        if (local["seatConflict"] or local.get("sleep") in ("day_sync", "next_day")
                or world.get("name") != name or not fresh(local.get("worldUpdated"))
                or any(world.get(k) != host.get(k) for k in ("year","season","dayOfMonth"))):
            continue
        result[seat] = local
    return result


def _number(value):
    return type(value) is int and value >= 0


def _stock(items):
    if not isinstance(items, list):
        return None
    stock = Counter()
    for item in items:
        if (item.get("safe") is True and type(item.get("quality")) is int and item["quality"] == 0
                and _number(item.get("count"))
                and isinstance(item.get("id"), str)):
            stock[item["id"]] += item["count"]
    return stock


def _bundles(board, items, stock):
    state = (board or {}).get("state")
    if state == "closed":
        if board.get("reason") == "unread":
            return ["收集包未解锁。先找巫师学习阅读祝尼魔文字。"]
        if board.get("reason") == "door":
            return ["社区中心未开放。先触发剧情，再找巫师学习阅读祝尼魔文字。"]
        return ["收集包未解锁，具体原因未知。"]
    if state == "joja":
        return ["农场已加入 Joja，社区中心收集包已关闭。"]
    if state == "complete":
        return ["社区中心已完成。"]
    if state != "ready" or not isinstance(board.get("needs"), list):
        return ["收集包进度未知。"]
    names = {item["id"]: item["displayName"] for item in items or () if item.get("id") and item.get("displayName")}
    groups = defaultdict(list)
    partial = board.get("partial") is not False or type(board.get("currency")) is not bool
    for need in board["needs"]:
        key, qty, quality = need.get("id"), need.get("count"), need.get("quality")
        if (not key or not _number(quality) or quality not in _QUALITY or not _number(qty) or not qty
                or not _number(need.get("bundle")) or not _number(need.get("choose")) or not need["choose"]):
            partial = True
            continue
        label = f"{names.get(key, _OBJECTS.get(key,key))}×{qty}{_QUALITY[quality]}"
        if quality == 0 and stock is not None and stock[key]:
            label += "（已带齐）" if stock[key] >= qty else f"（持有 {stock[key]}/{qty}）"
        groups[need["bundle"], need["choose"]].append(label)
    rows = [f"可见收集包 #{index} · 还需选 {choose} 项 · " + "、".join(labels)
            for (index, choose), labels in groups.items()]
    if board.get("currency") is True:
        rows.append("金库还有待付金额。")
    if partial:
        rows.append("部分材料缺口未知。")
    if groups:
        rows.append("按单项核对本席普通材料。同一份物品只能交一次，星级材料请到社区中心核对。")
    return rows or ["可见收集包的物品缺口为 0。"]


def _cost(price, materials, money, stock):
    if not _number(price) or not isinstance(materials, (list, dict)):
        return "报价未知"
    needs = Counter()
    if isinstance(materials, dict):
        materials = [dict(id=key, amount=n) for key, n in materials.items()]
    for material in materials:
        key, amount = material.get("id"), material.get("amount")
        if not isinstance(key, str) or not key or not _number(amount) or not amount:
            return "报价未知"
        needs["(O)"+key if key.isdecimal() else key] += amount
    total, missing = [f"{price:,} 金"], []
    if _number(money) and money < price:
        missing.append(f"{price-money:,} 金")
    for key, qty in needs.items():
        title = _OBJECTS.get(key, key)
        total.append(f"{title}×{qty}")
        if stock is not None and stock[key] < qty:
            missing.append(f"{title}×{qty-stock[key]}")
    return " + ".join(total) + (" · 还差 " + "、".join(missing) if missing else "")


def _estimate(offer, money, stock):
    key, qty = offer.get("material"), offer.get("quantity")
    needs = {key:qty} if key else [] if _number(qty) and qty == 0 else None
    return "估算 · " + _cost(offer.get("price"), needs, money, stock)


def _tool(tool):
    level, base = tool.get("level"), _TOOLS.get(tool.get("type"))
    if base and _number(level) and level < len(_RANKS):
        return _RANKS[level]+base


def _tools(world, money, stock):
    rows = []
    pending = world.get("toolUpgrade")
    if pending:
        title, days = _tool(pending) or "工具", pending.get("days")
        if pending.get("ready") is True:
            rows.append(f"{title}已升级，请到铁匠铺找克林特领取。")
        elif _number(days) and days > 0:
            rows.append(f"克林特正在升级{title}，还需 {days} 天。")
        else:
            rows.append(f"{title}升级进度未知。")
    for tool in world.get("tools") or ():
        title = _tool(tool)
        if not title:
            continue
        if not tool.get("upgrades"):
            rows.append(title + ("已达铱级" if tool["level"] == 4 else " · 升级报价未知"))
        for offer in tool.get("upgrades") or ():
            to = _tool(dict(type=tool["type"], level=offer.get("level"))) or "下一等级"
            cost = "报价未知"
            if offer.get("unlocked") is False:
                cost = "未解锁"
            elif offer.get("unlocked") is True and offer.get("source") == "estimate":
                cost = _estimate(offer, money, stock)
            rows.append(f"{title} → {to} · {cost}")
    return rows or ["常规工具进度未知。" if world.get("tools") is None else "未读到本席常规工具。"]


def _house(home, money, stock):
    level, days = home.get("level"), home.get("days")
    if not _number(level) or level > 3:
        return "住宅等级未知。"
    if level == 3:
        return "住宅已达 3 级。"
    title = f"住宅 {level} → {level+1} 级"
    if _number(days):
        return f"{title}施工中，还需 {days} 天。"
    return title + " · " + _estimate(home.get("estimate") or {}, money, stock)


def _plan(plan, money, stock):
    days = plan.get("days")
    duration = f"{days} 天" if _number(days) else "工期未知"
    return duration + " · " + _cost(plan.get("cost"), plan.get("materials"), money, stock)


def _buildings(world, build, preview, menu, money, stock):
    rows = [_house(world.get("house") or {}, money, stock)]
    if world.get("construction") is None:
        rows.append("在建项目未知。")
    for b in world.get("construction") or ():
        kind, days = b.get("state"), b.get("days")
        detail = "已建成" if kind == "idle" else "进度未知"
        if kind in ("building","upgrading") and _number(days):
            step = "施工" if kind == "building" else "升级"
            detail = f"{step}还需 {days} 天"
            if kind == "upgrading" and b.get("to"):
                detail += " · 升至" + _BUILDINGS.get(b["to"], b["to"])
        rows.append(f"{_BUILDINGS.get(b['type'], b['type'])} ({b['x']},{b['y']}) · {detail}")
    quoted = set()
    if menu and build.get("open") is True:
        positions = {b["id"]: f"({b['x']},{b['y']})" for b in build.get("buildings") or ()}
        for q in build.get("quotes") or ():
            if q["id"] not in positions:
                continue
            cap = " · 超出本席单笔上限" if q.get("denied") else ""
            rows.append(f"菜单 {positions[q['id']]} 升至{_BUILDINGS.get(q['to'], q['to'])} · {_plan(q,money,stock)}{cap}")
            quoted.add((q["id"], q["to"]))
    for b in preview.get("buildings") or ():
        if b.get("underConstruction") is not False:
            continue
        for plan in b.get("upgrades") or ():
            target = plan.get("type")
            if plan.get("skin") or (b["id"], target) in quoted or target not in _BUILDINGS:
                continue
            rows.append(f"图纸估算 ({b['x']},{b['y']}) 升至{_BUILDINGS[target]} · {_plan(plan,money,stock)}")
    if build.get("busy"):
        rows.append("罗宾当前不能开工。请稍后再核对。")
    rows.extend(["", "罗宾的新建报价"])
    if not world.get("builds"):
        rows.append("可见新建图纸为 0。" if world.get("builds") == [] else "新建报价未知。")
    for plan in world.get("builds") or ():
        info = "报价未知"
        if plan.get("unlocked") is False:
            info = "未解锁"
        elif plan.get("unlocked") is True:
            if plan.get("source") == "estimate":
                info = "估算 · " + _plan(plan, money, stock)
            elif plan.get("source") == "menu" and menu:
                info = "菜单报价 · " + _plan(plan, money, stock)
        rows.append(f"{_BUILDINGS.get(plan['id'], plan['id'])} · {info}")
    return rows


def report(seat):
    if seat != "p1" and seat not in crew.SEATS:
        raise ValueError("请选择房主或已配置的助手。")
    frame = actions._host()
    view = actions.list_actions(seat, read=lambda: frame)
    seats = snapshot(frame)
    rows = [f"{seat.upper()} · 长线目标 · 只读"]
    if seat not in seats:
        return "\n".join([*rows, "本席快照已过期或身份、日期未核实，进度未知。请重新查询。"])
    local = seats[seat]
    world = local["world"]
    items, money = local.get("items"), world.get("money")
    stock = _stock(items)
    build = (view.get("panels") or {}).get("build") or {}
    preview = frame.get("preview") or {}
    current = (preview.get("tailoring") or {}).get("menu") if seat == "p1" else local.get("menu")
    menu = (view.get("menu") == current == "CarpenterMenu" and local.get("map") is not None
            and local["map"] == view.get("map"))
    rows.extend(["", "社区中心", *_bundles(seats["p1"]["world"].get("community"), items, stock),
                 "", "铁匠铺 · 随身工具", *_tools(world, money, stock),
                 "", "住宅和在建项目", *_buildings(world, build, preview, menu, money, stock),
                 "", "缺料只核对本席随身的普通材料。实际价格以本席当前菜单为准。"])
    if not _number(money) or stock is None:
        rows.append("余额或背包未知，无法核对全部缺口。")
    return "\n".join(rows)
