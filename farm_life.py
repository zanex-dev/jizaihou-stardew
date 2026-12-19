"""多人日程的额外授权、任务选择与背包核验。每个额度覆盖整轮所有助手。"""

import farm_outfit

GOALS = {"balanced": "农活优先", "income": "优先出货", "mining": "优先下矿", "friends": "优先走访"}
DEFAULTS = dict(goal="balanced", miner="auto", tickets=0, store=False, meal=False, visits=0, gifts=0, ship=0)
# 防风草、土豆、夏萝卜、番茄、蓝莓、辣椒、小白菜、茄子、山药、蔓越莓。花卉和特殊品质不自动出货。
PRODUCE = {"(O)" + str(i) for i in (24, 192, 264, 256, 258, 260, 278, 272, 280, 282)}
GIFTS = {"(O)" + str(i) for i in (18, 24, 192, 256, 260, 266, 272, 278, 591)}
PUBLIC = {
    "Town",
    "Beach",
    "Forest",
    "Mountain",
    "SeedShop",
    "Blacksmith",
    "Saloon",
    "FishShop",
    "ScienceHouse",
    "AnimalShop",
}
COUNTER = {
    "Pierre": "SeedShop",
    "Clint": "Blacksmith",
    "Willy": "FishShop",
    "Marnie": "AnimalShop",
    "Robin": "ScienceHouse",
    "Gus": "Saloon",
}


def settings(raw, team):
    if raw is None or raw == {}:
        return {}
    if type(raw) is not dict or raw.keys() - DEFAULTS.keys():
        raise ValueError("未知的生活安排。")
    v = DEFAULTS | raw
    if (
        type(v["goal"]) is not str
        or v["goal"] not in GOALS
        or v["miner"] not in ("auto", *team)
        or any(
            type(v[k]) is not int or not 0 <= v[k] <= cap
            for k, cap in (("ship", 999), ("tickets", 14000), ("visits", 28), ("gifts", 28))
        )
        or v["gifts"] > v["visits"]
        or type(v["store"]) is not bool
        or type(v["meal"]) is not bool
        or not v["tickets"]
        and (v["store"] or v["meal"] or v["miner"] != "auto")
    ):
        raise ValueError(
            "核对生活安排。出货 0–999 份，走访 0–28 次，送礼不超过走访次数。下矿须单设车费 1–14000 金并指定可参与的助手。"
        )
    return v if any(v[k] for k in ("ship", "visits", "tickets")) else {}


def describe(opts, frame):
    if not opts:
        return [], None
    key = None
    lines = [GOALS[opts["goal"]] + "。下列上限为全队整轮合计，每次走访、出货或出行占一项。"]
    if opts["ship"]:
        lines.append(f"只出货本轮当天亲手采收并核实的普通蔬果，最多 {opts['ship']} 份，保留原库存。")
    if opts["visits"]:
        lines.append(
            f"每天最多一席走访一人，生日优先。共 {opts['visits']} 次，最多送 {opts['gifts']} 份已知对方喜欢的普通物品，不代答问题。"
        )
    if opts["tickets"]:
        who = "所选助手轮换" if opts["miner"] == "auto" else opts["miner"].upper()
        lines.append(
            f"{who}，车费共 {opts['tickets']} 金。每天最多一席短程下矿至第 4 层，120 秒、36 镐、24 剑，不放梯。分屏停手后仍可能遇袭。"
        )
        if opts["store"]:
            key = farm_outfit._depot(frame)
            lines.append(f"物资箱 Farm ({key['x']},{key['y']})，出发前和返回后可存普通矿材。")
        if opts["meal"]:
            lines.append(
                "每次最多吃两份普通沙拉或野外零食。" + ("可从指定箱补普通沙拉。" if key else "只用工具栏。")
            )
    return lines, key


def stack(frame, view, ident):
    if ident not in PRODUCE | GIFTS:
        return None
    bag = farm_outfit._bag(frame, view)
    found = [r for r in bag if r["id"] == ident]
    if len(found) != 1:
        return None
    r = found[0]
    if (
        r.get("safe") is not True
        or r["quality"] != 0
        or not r.get("stamp")
        or not r.get("name")
        or type(r["count"]) is not int
        or not 1 <= r["count"] <= 999
    ):
        return None
    labels = {r["name"], r["displayName"]}
    if any(i is not r and labels.intersection((i["name"], i["displayName"])) for i in bag):
        return None
    return r


def harvest_stack(frame, view, ident):
    row = stack(frame, view, ident)
    local = ((view.get("panels") or {}).get("ship") or {}).get("lots", ())
    lots = [r for r in local if r["id"] == ident]
    if not row or len(lots) != 1 or not lots[0].get("stamp"):
        return None
    lot = lots[0]
    if (row["slot"], row["count"]) != (lot["slot"], lot["count"]):
        return None
    return dict(row, local_stamp=lot["stamp"])


def credit(before, after):
    """只记一次采收可以解释的正增量，不从整包数量推算。"""
    if not after or after.get("id") not in PRODUCE:
        return 0
    if before and any(before.get(k) != after.get(k) for k in ("id", "slot", "stamp", "local_stamp")):
        return 0
    diff = after["count"] - (before["count"] if before else 0)
    return diff if 1 <= diff <= 4 else 0


def neighbor(frame, view, give, *, name=None):
    choices = []
    for p in (view.get("neighbors") or {}).get("people", []):
        who, place = p["name"], p["map"]
        if (
            name
            and who != name
            or p["talked"]
            or place not in PUBLIC
            or not who.isascii()
            or place == "Saloon"
            and frame["time"] < 1200
        ):
            continue
        gift = None
        g = p.get("gift")
        if give and g and g["id"] in GIFTS and p["given"] == 0:
            row = stack(frame, view, g["id"])
            if row and all(row[k] == g[k] for k in ("slot", "id", "count", "name")):
                gift = row
        # 先找寿星、已知喜好和公开店面，少打扰私人卧室里的村民。
        score = (
            not p["birthday"],
            gift is None,
            not (gift and g["loved"]),
            place != COUNTER.get(who) and place not in ("Town", "Beach", "Forest", "Mountain"),
            p["points"],
            who,
        )
        choices.append((score, dict(name=who, label=p["label"], map=place, gift=gift)))
    return min(choices, key=lambda pair: pair[0])[1] if choices else None


def choose(offers, preferences, busy, goal, rotation):
    """同一席只接一项，先给选择更少的席位分配。农活未完时仅让优先目标或主动认领者外出。"""
    seats = sorted(offers)
    if not seats:
        return {}
    n = rotation % len(seats)
    order = seats[n:] + seats[:n]
    first = {"mining": "mine", "friends": "visit", "income": "ship"}.get(goal)
    chosen = {}
    for role in dict.fromkeys((first, "ship", "mine", "visit")):
        if not role:
            continue
        people = [
            s
            for s in order
            if role in offers[s]
            and s not in chosen
            and (s not in busy or first == role or preferences.get(s) == role)
        ]
        if people:
            best = min(people, key=lambda s: (preferences.get(s) != role, len(offers[s])))
            chosen[best] = role
    return chosen


def visit(seat, target, check, stop, report):
    """check() 复核本局和手动接管计数。只继续同一位村民的普通台词。"""
    import farm_crew as crew
    from farm_daily import _location
    import farm_tasks

    name, place, gift = target["name"], target["map"], target["gift"]
    catalog = crew.list_tools(seat)

    def call(tool, **kw):
        return crew.call(seat, tool, catalog=catalog, **kw)

    def live(*, dialogue=False):
        for _ in range(22):
            sample = check()
            if sample:
                frame, view, me, day = sample
                if (_location(me, view) or view.get("map") == me.get("location")) and view.get("menu") == me.get(
                    "menu"
                ):
                    if view.get("menu") or me.get("dialogue"):
                        n = view.get("neighbors") or {}
                        if not (
                            dialogue
                            and view["menu"] == "DialogueBox"
                            and n.get("speaker") == name
                            and n.get("plain") is True
                        ):
                            raise RuntimeError("遇到选项、剧情或其他菜单，请接管。")
                    return frame, view, me, day
            if stop.wait(0.2):
                break
        raise RuntimeError("未读到一致的地图和对话，请核对本席。")

    def walk(dest):
        for _ in range(3):
            f, v, me, _ = live()
            if me["location"] == dest:
                return
            if dest != "Farm" and (f.get("closing") or f["time"] >= 1600):
                return
            if not call("think", text="I will follow the path and return to my farm before night.")[1]:
                break
            current = live()
            if current[2]["location"] != me["location"]:
                break
            if dest != "Farm" and current[0].get("closing"):
                return
            text, ok = call(
                "travel_to",
                location=dest,
                reason="Walk to visit a neighbor" if dest != "Farm" else "Walk back to my farm",
            )
            if ok and text.startswith(f"Arrived in {dest} "):
                if live()[2]["location"] == dest:
                    return
                break
            if not (
                text.startswith("Interrupted: your travel_to was stopped at ")
                and " came into view." in text.partition("\n")[0]
            ):
                break
            report(seat.upper() + " 遇见队友，核实当前位置后续走。")
            if stop.wait(1):
                break
        raise RuntimeError("走访路线受阻，请核对本席。")

    walk(place)
    f, v, me, day = live()
    if f.get("closing") and _location(me, v) == "Home":
        return None
    if (
        f.get("closing")
        or f["time"] >= 1700
        or me["location"] != place
        or neighbor(f, v, bool(gift), name=name) != target
    ):
        walk("Farm")
        return None
    if not call("think", text="I will greet my neighbor and respect their schedule.")[1]:
        raise RuntimeError("走访准备未完成。")
    args = {}
    if gift:
        bag = farm_tasks._bag(seat, catalog, day)
        rows = [r for r in bag if r["stamp"] == gift["stamp"] and r["slot"] == gift["slot"]]
        if len(rows) != 1 or rows[0]["count"] != gift["count"] or rows[0]["safe"] is not True:
            raise RuntimeError("礼物已变化，请重新确认。")
        args["gift_item"] = rows[0]["mcpName"]
    f, v, me, _ = live()
    if (
        f.get("closing")
        or f["time"] >= 1700
        or me["location"] != place
        or neighbor(f, v, bool(gift), name=name) != target
    ):
        walk("Farm")
        return None
    text, ok = call("talk_to", name=name, go=False, reason="Greet a neighbor", **args)
    if not ok and text.startswith("Couldn't start a conversation with ") and not gift:
        walk("Farm")
        return None
    if not ok or not text.startswith(f"Talking to {name} (friendship ") or gift and "Gift: " not in text:
        raise RuntimeError("走访回执不明确，请核对对话与背包。")
    for i in range(9):
        if stop.wait(1.0):
            raise RuntimeError("走访已中断。")
        f, v, me, _ = live(dialogue=True)
        if not me.get("menu"):
            break
        if i == 8 or not call("respond", reason="Listen to my neighbor")[1]:
            raise RuntimeError("请接管未结束的对话。")
    rows = [p for p in v["neighbors"]["people"] if p["name"] == name]
    if len(rows) != 1 or not (rows[0]["given"] == 1 if gift else rows[0]["talked"] is True):
        raise RuntimeError("未核实村民的当天记录。")
    if gift:
        items = [r for r in farm_outfit._bag(f, v) if r["id"] == gift["id"]]
        if gift["count"] == 1 and items or gift["count"] > 1 and items != [dict(gift, count=gift["count"] - 1)]:
            raise RuntimeError("礼物数量未核实，请核对背包。")
    report(f"{seat.upper()} 已拜访 {target['label']}" + ("，已核实送出一份礼物。" if gift else "。"))
    walk("Farm")
    return "gift" if gift else "visit"
