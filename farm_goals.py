"""按需核对一席的长线进度。只读当前联机，不写本地记录或自动执行建议。"""

from collections import Counter
from http.client import HTTPException
import re

import farm_actions as actions
import farm_crew as crew


_ROOMS = {"Pantry": "茶水间", "Crafts Room": "工艺室", "Fish Tank": "鱼缸",
          "Boiler Room": "锅炉房", "Vault": "金库", "Bulletin Board": "布告栏"}
_CLOSED = {"This farm took a Joja membership": "农场已加入 Joja，社区中心收集包已关闭。",
           "The Community Center is not open yet": "社区中心未开放。先触发社区中心剧情，再找巫师学习阅读祝尼魔文字。"}
_BUILDINGS = {"Coop": "鸡舍", "Big Coop": "大鸡舍", "Deluxe Coop": "豪华鸡舍",
              "Barn": "畜棚", "Big Barn": "大畜棚", "Deluxe Barn": "豪华畜棚",
              "Silo": "筒仓", "Shed": "小屋", "Big Shed": "大屋", "Well": "水井", "Mill": "磨坊",
              "Shipping Bin": "出货箱", "Fish Pond": "鱼塘", "Pet Bowl": "宠物碗",
              "Stable": "马厩", "Slime Hutch": "史莱姆屋"}
_MATERIALS = {"Wood": "木材", "Hardwood": "硬木", "Stone": "石头", "Clay": "黏土", "Cloth": "布料",
              "Copper Bar": "铜锭", "Iron Bar": "铁锭", "Iridium Bar": "铱锭", "Refined Quartz": "精炼石英",
              "Seaweed": "海草", "Green Algae": "绿藻"}
_OBJECTS = {"(O)388": "木材", "(O)390": "石头", "(O)709": "硬木",
            "(O)334": "铜锭", "(O)335": "铁锭", "(O)336": "金锭", "(O)337": "铱锭"}
# 本机 1.6.15 Data/Tools 和 ShopBuilder 的普通工具用料，住宅对应 StardewMCP 0.8.0 HouseUpgradeCost。
_HOUSE = ((10000, "(O)388", 450), (65000, "(O)709", 100), (100000, None, 0))
_TOOLS = {"Axe": "斧头", "Hoe": "锄头", "Pickaxe": "镐", "Watering Can": "水壶"}
_METALS = ("", "Copper", "Steel", "Gold", "Iridium")
_RANKS = ("", "铜", "钢", "金", "铱")
_PRICES = (2000, 5000, 10000, 25000)
_ERRORS = (OSError, HTTPException, KeyError, ValueError, RuntimeError)


def _same_seat(seat, day):
    state = crew.request("/api/state")
    online = crew._players(state)
    host, player = online.get("p1", {}), online.get(seat, {})
    return (state.get("ready") is True and not state.get("stopNow") and state.get("saveFolder") == crew.SAVE
            and host.get("name") == crew.HOST and player.get("name") == crew.SEATS[seat] != crew.HOST
            and state.get("day") == day and all(p.get("day") == day and not p.get("night") for p in (host, player)))


def _read(seat, day):
    # crew.call 会将部分响应写入 crew.log。这里仅允许固定的即时查询，逐项核对实际 schema。
    # 0.8.0 的 build(list) 在读取报价后直接返回，绝不带 x/y 或具体建筑名。
    queries = {"bundles": {}, "inventory": {}, "status": {},
               "build": {"building": "list", "reason": "Check Robin's building prices"}}
    if not _same_seat(seat, day):
        return {}
    catalog = crew.list_tools(seat)
    result = {}
    for name, args in queries.items():
        if not crew.supports(catalog, name, args):
            continue
        try:
            packet = crew.request("/mcp/" + seat, {"jsonrpc": "2.0", "method": "tools/call", "id": 1,
                                                   "params": {"name": name, "arguments": args}})
            reply = packet.get("result") or {}
            if "error" in packet:
                continue
            text = "\n".join(row["text"] for row in reply.get("content") or ()
                             if row.get("type", "text") == "text" and isinstance(row.get("text"), str))
            # 未解锁和 Joja 路线的明确说明也会带 isError，其他错误不作为进度。
            if not reply.get("isError") or (name == "bundles" and text.startswith(tuple(_CLOSED))):
                result[name] = text.replace("\r", "")
        except _ERRORS:
            continue
    try:
        brief = crew.request("/api/briefing?seat=" + seat)
    except _ERRORS:
        brief = {}
    if brief.get("seat") == seat and brief.get("day") == day and brief.get("ready") is True:
        result["farm"] = next((s["text"] for s in brief.get("sections") or ()
                               if s.get("name") == "farm" and isinstance(s.get("text"), str)), "")
    return result if _same_seat(seat, day) else {}


def _bundles(text):
    for prefix, message in _CLOSED.items():
        if text.startswith(prefix):
            return [message]
    total = re.match(r"Community Center: (\d+)/(\d+) bundles complete\.", text)
    if not total:
        return ["未核实收集包进度。请用已入场的助手查询。"]
    rows = [f"已完成 {total[1]}/{total[2]} 个收集包"]
    if "can't read Junimo script yet" in text:
        rows.append("先找巫师学习阅读祝尼魔文字。")
    rooms, todo = [], []
    for line in text.splitlines():
        room = re.match(r"== (.+?): (\d+/\d+) bundles complete", line.strip())
        if room and room[1] in _ROOMS:
            rooms.append(_ROOMS[room[1]] + " " + room[2])
        bundle = re.match(r"\s*\[\d+\] ([^|]+?) (\d+/\d+) → ", line)
        need = re.search(r"\| needs(?: (\d+) more of)?: ([^|]+)", line)
        if not bundle or not need:
            continue
        items = need[2].strip()
        ready = "(you have it)" in items
        items = items.replace("(you have it)", "（已带齐）").replace("(you can pay it)", "（余额足够）")
        items = re.sub(r"\(you hold (\d+) of (\d+)\)", r"（持有 \1/\2）", items)
        for key, label in (("silver or better", "至少银星"), ("gold or better", "至少金星"), ("iridium", "铱星")):
            items = items.replace(f"({key})", f"（{label}）")
        hint = f"还需从中选 {need[1]} 项" if need[1] else "还需"
        todo.append((ready, f"{bundle[1]} {bundle[2]} · {hint} {items}"))
    if rooms:
        rows.append(" · ".join(rooms))
    rows.extend(line for _, line in sorted(todo, key=lambda row: not row[0])[:4])
    if todo:
        rows.append("先留好本席已带齐的材料，到社区中心亲自核对数量和品质。")
    return rows


def _materials(frame, name):
    bags = [b["items"] for b in frame.get("bags", ()) if b.get("name") == name]
    if len(bags) != 1:
        return None
    stock = Counter()
    for item in bags[0]:
        if (item.get("safe") is True and item.get("quality") == 0 and type(item.get("count")) is int
                and item["count"] > 0 and item.get("id") in _OBJECTS):
            stock[item["id"]] += item["count"]
    return stock


def _cost(price, needs, money, stock):
    total, missing = [f"{price:,} 金"], []
    if type(money) is int and money < price:
        missing.append(f"{price-money:,} 金")
    for item, qty in needs.items():
        material = _OBJECTS.get(item, item)
        total.append(f"{material}×{qty}")
        if stock is not None and item in _OBJECTS and stock[item] < qty:
            missing.append(f"{material}×{qty-stock[item]}")
    return " + ".join(total) + (" · 还差 " + "、".join(missing) if missing else "")


def _tool(name):
    for tier, metal in enumerate(_METALS):
        base = name.removeprefix(metal + " ") if metal else name
        if base in _TOOLS and (not metal or base != name):
            return tier, _RANKS[tier] + _TOOLS[base], _TOOLS[base]


def _tools(info, money, stock):
    rows = []
    for line in info.get("farm", "").splitlines():
        ready = re.match(r"Tool upgrade(?: finished overnight)?: (.+?) is ready\.", line)
        working = re.match(r"Tool upgrade: (.+?) is being upgraded at Clint's, (\d+) day\(s\) left\.", line)
        if ready or working:
            item = _tool((ready or working)[1])
            title = item[1] if item else "工具"
            rows.append(f"{title}已升级，请到铁匠铺找克林特领取。" if ready else
                        f"克林特正在升级{title}，还需 {working[2]} 天。")
    pending = bool(rows)
    for name, tags in re.findall(r"^  slot \d+: (.+?) x1 \[([^\]]+)\]", info.get("inventory", ""), re.M):
        tool = _tool(name)
        if not tool or "tool" not in tags.split(", "):
            continue
        tier, title, base = tool
        if tier == 4:
            rows.append(title + "已达铱级")
        else:
            cost = _cost(_PRICES[tier], {f"(O){334+tier}": 5}, money, stock)
            rows.append(f"{title} → {_RANKS[tier+1]}{base} · {cost}")
    if not pending and any("→" in row for row in rows):
        rows.append("先选一件暂时用不到的工具，带齐金属锭去铁匠铺核价。")
    return rows or ["未读到本席常规工具。先核对背包和铁匠铺。"]


def _buildings(info, panels, preview, money, stock):
    rows = []
    status = info.get("status", "")
    home = re.search(r"^House upgrade: (\d+) days? left \(level (\d+) to (\d+)\)\.", status, re.M)
    level = (panels.get("house") or {}).get("level")
    if home:
        rows.append(f"住宅 {home[2]} → {home[3]} 级施工中，还需 {home[1]} 天。")
    elif type(level) is int and 0 <= level < 3:
        price, item, qty = _HOUSE[level]
        cost = _cost(price, {item: qty} if item else {}, money, stock)
        rows.append(f"住宅 {level} → {level+1} 级 · {cost}")
    elif level == 3:
        rows.append("住宅已达 3 级。")
    else:
        rows.append("当前未核实住宅等级。")
    build = panels.get("build") or {}
    progress = {}
    for kind, name, x, y, days in re.findall(
            r"^(Under construction|Being upgraded): (.+?) at \((\d+),(\d+)\), (\d+) days? left", status, re.M):
        if name in _BUILDINGS:
            step = "施工" if kind == "Under construction" else "升级"
            progress[f"({x},{y})"] = (name, f"{step}还需 {days} 天")
    positions = {}
    for building in build.get("buildings", ()):
        name = _BUILDINGS.get(building["type"], building["type"])
        pos = f"({building['x']},{building['y']})"
        positions[building["id"]] = pos
        detail = {"constructing": "施工中", "completed": "已完工", "idle": "已建成"}.get(building["state"])
        if pos in progress and progress[pos][0] == building["type"]:
            detail = progress.pop(pos)[1]
        if building["state"] == "started":
            detail = f"正在升级至{_BUILDINGS.get(building.get('to'), '下一等级')}，还需 {building['days']} 天"
        rows.append(f"{name} {pos} · {detail or '待核实'}")
    for pos, (name, detail) in progress.items():
        rows.append(f"{_BUILDINGS[name]} {pos} · {detail}")
    quoted = set()
    for q in build.get("quotes", ()):
        cost = _cost(q["cost"], q["materials"], money, stock)
        cap = " · 超出本席单笔上限" if q.get("denied") else ""
        rows.append(f"{positions.get(q['id'], '')} 升至{_BUILDINGS.get(q['to'], q['to'])} · {q['days']} 天 · {cost}{cap}")
        quoted.add((q["id"], q["to"]))
    # 地图上的默认图纸仅供筹备。本席木匠菜单优先，房主选中的外观不能代替本席报价。
    for b in preview.get("buildings", ()):
        if b["underConstruction"]:
            continue
        for plan in b.get("upgrades", ()):
            target = plan["type"]
            if plan.get("skin") or (b["id"], target) in quoted or target not in _BUILDINGS:
                continue
            needs = {"(O)" + m["id"].removeprefix("(O)"): m["amount"] for m in plan["materials"]}
            if not needs.keys() <= _OBJECTS.keys():
                continue
            cost = _cost(plan["cost"], needs, money, stock)
            rows.append(f"图纸 ({b['x']},{b['y']}) 升至{_BUILDINGS[target]} · {plan['days']} 天 · {cost}")
    if build.get("busy"):
        rows.append("罗宾当前不能开工。请稍后再核对。")
    elif not quoted:
        rows.append("请到罗宾处打开建筑菜单，核对本席的升级报价。")
    return rows


def _prices(text):
    rows = []
    if text.startswith("Robin builds these "):
        for name, price, days, state in re.findall(
                r"^  ([^:\n]+): (.+?) · (\d+) day\(s\) · \d+x\d+ tiles · (you lack .+|you can afford it)$", text, re.M):
            if name not in _BUILDINGS:
                continue
            details = price + (f" · 还差 {state[9:]}" if state.startswith("you lack") else " · 金币和材料已够")
            details = re.sub(r"(\d)g(?: more gold)?", r"\1 金", details).replace(" more ", " ")
            for token, label in _MATERIALS.items():
                details = details.replace(token, label)
            rows.append(f"{_BUILDINGS[name]} · {days} 天 · {details.replace(', ', '、')}")
    return rows or ["未读到本席新建报价。请在罗宾处核对。"]


def report(seat):
    """返回中文进度，房主只使用桥接数据，绝不借用别的席位读取个人状态。"""
    if seat != "p1" and seat not in crew.SEATS:
        raise ValueError("请选择房主或已配置的助手。")
    frame = actions._host()
    view = actions.list_actions(seat, read=lambda: frame)
    info = {}
    if seat != "p1" and not view.get("paused") and not view.get("busy"):
        try:
            info = _read(seat, frame["control"]["day"] + 1)
        except _ERRORS:
            info = {}
        if actions.list_actions(seat).get("session") != view.get("session"):
            raise RuntimeError("联机或日期已变化，请重新查询。")
    panels = dict(view.get("panels") or {})
    if (panels.get("house") or {}).get("owner") != view["name"]:
        panels.pop("house", None)
    money = (panels.get("house") or {}).get("money")
    stock = _materials(frame, view["name"])
    rows = [f"{seat.upper()} · 长线目标 · 只读"]
    if not info:
        rows.append("当前只显示桥接进度。请选已入场且空闲的助手，核对 StardewMCP 连接。")
    rows.extend(["", "社区中心", *_bundles(info.get("bundles", "")),
                 "", "铁匠铺 · 随身工具", *_tools(info, money, stock),
                 "", "住宅和在建项目", *_buildings(info, panels, frame.get("preview") or {}, money, stock),
                 "", "罗宾的新建报价", *_prices(info.get("build", "")),
                 "", "工具和住宅按原版基础价格估算。升级缺料只核对本席背包里的普通材料，新建缺料取自游戏报价。"])
    return "\n".join(rows)
