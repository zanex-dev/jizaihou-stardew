"""多人日程的额外授权、任务选择与背包核验。每个额度覆盖整轮所有助手。"""

from collections import Counter
from itertools import product
import re
import time

import farm_crew as crew
from farm_gateway import Gateway
import farm_outfit
from farm_tasks import inventory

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


_GIFT_KEYS = ("id", "slot", "quality", "count", "stamp")


def _seat(frame, view):
    players = frame["control"]["players"]
    seat = view.get("seat") or next((s for s, v in players.items() if v is view), None)
    if seat not in crew.SEATS or (players.get(seat) or {}).get("name") != crew.SEATS[seat]:
        raise RuntimeError("请使用同一帧的助手席位。")
    row = Gateway(read=lambda: frame).view(seat)
    if row["seatConflict"] or view.get("name") != row["name"] or view.get("map") != row["map"]:
        raise RuntimeError("不确定本席角色或地图，请核对分屏。")
    return row


def _ordinary(row):
    return (row.get("safe") is True and row.get("plain") is True
            and type(row.get("quality")) is int and row["quality"] == 0
            and type(row.get("slot")) is int and row["slot"] >= 0
            and isinstance(row.get("stamp"), str) and row["stamp"]
            and type(row.get("count")) is int and 1 <= row["count"] <= 999)


def stack(frame, view, ident):
    if ident not in PRODUCE | GIFTS:
        return None
    found = [r for r in inventory(_seat(frame, view)) if r["id"] == ident]
    if len(found) == 1 and _ordinary(found[0]):
        return found[0].copy()


def harvest_stack(frame, view, ident):
    """出货保留唯一普通堆的限制。实例来自本席此次采样，不再读取房主侧副本。"""
    return stack(frame, view, ident) if ident in PRODUCE else None


def credit(before, after):
    """只记一次采收可以解释的正增量，不从整包数量推算。"""
    if not after or after.get("id") not in PRODUCE or not _ordinary(after):
        return 0
    if before is not None and (not _ordinary(before) or
                               any(before.get(k) != after[k] for k in ("id", "slot", "quality", "stamp"))):
        return 0
    diff = after["count"] - (before["count"] if before else 0)
    return diff if 1 <= diff <= 4 else 0


def _allowed(frame, ident):
    native = frame["control"]["native"]
    board = (native.get("host") or {}).get("community") or {}
    stamp = native.get("hostUpdated")
    needs = board.get("needs")
    return (type(stamp) is int and 0 <= int(time.time()*1000) - stamp <= 3000
            and board.get("state") in ("ready", "closed", "complete", "joja") and board.get("partial") is False
            and isinstance(needs, list) and all(isinstance(n, dict) and isinstance(n.get("id"), str)
                                               and n["id"] and n["id"] != ident for n in needs))


def _tile(value):
    return isinstance(value, list) and len(value) == 2 and all(type(x) is int and 0 <= x <= 300 for x in value)


def _scope(frame, seat):
    control = frame["control"]
    row = control["native"]["seats"][seat]
    return dict(save=frame["save"], session=control["session"], day=control["day"], routine=frame["routine"]["id"],
                seat=seat, farmer=row["farmer"], screen=row["screen"], manual=row["manual"])


def _closing(row):
    night = row.get("hostNight") or {}
    return (night.get("day") != row["day"] or night.get("due") is not False or night.get("changingDay") is not False
            or night.get("readyCheck") is not False or row.get("hostMenu") == "ReadyCheckDialog"
            or type(row.get("time")) is not int or row["time"] >= 2200)


def neighbor(frame, view, give, *, name=None):
    row = _seat(frame, view)
    host = frame["control"]["players"]["p1"]
    if (type(give) is not bool or _closing(row) or not 900 <= row["time"] < 1530
            or row.get("phase") != "ready" or row.get("active")
            or row["paused"] is not False or view.get("focused") is not True or host.get("focused") is not True
            or row.get("menu") or row.get("dialogue") or row.get("sleep") != "awake"
            or any(view.get(k) for k in ("busy", "menu", "festival", "minigame"))
            or not (row.get("grants") or {}).get("visit")):
        return None
    bag = {i["slot"]: i for i in inventory(row)} if give else {}
    people = (row.get("options") or {}).get("visits") or []
    counts = Counter(p.get("name") for p in people)
    choices = []
    for p in people:
        who, place = p.get("name"), p.get("map")
        if (not isinstance(who, str) or not who.strip() or counts[who] != 1 or name is not None and who != name
                or p.get("talked") or place not in PUBLIC or not _tile(p.get("tile"))
                or place == "Saloon" and row["time"] < 1200):
            continue
        gift = None
        g = p.get("gift")
        if (give and isinstance(g, dict) and g.get("id") in GIFTS and type(g.get("slot")) is int
                and type(p.get("given")) is int and p["given"] == 0 and _allowed(frame, g["id"])):
            item = bag.get(g["slot"])
            if (item and _ordinary(item)
                    and all(type(g.get(k)) is type(item[k]) and item[k] == g[k] for k in _GIFT_KEYS)):
                gift = {k: item[k] for k in _GIFT_KEYS}
        score = (
            not p["birthday"],
            gift is None,
            not (gift and p.get("loved") is True),
            place != COUNTER.get(who) and place not in ("Town", "Beach", "Forest", "Mountain"),
            p["points"],
            who,
        )
        choices.append((score, dict(name=who, label=p.get("label") or who, map=place, tile=p["tile"].copy(),
                                    gift=gift, scope=_scope(frame, row["seat"]))))
    return min(choices, key=lambda pair: pair[0])[1] if choices else None


def choose(offers, preferences, busy, goal, rotation, *, load=None):
    """最多三席三种任务。整体匹配，避免让唯一可下矿的助手占掉大家都能做的差事。"""
    seats = sorted(offers)
    if not seats:
        return {}
    n = rotation % len(seats)
    order = seats[n:] + seats[:n]
    first = {"mining": "mine", "friends": "visit", "income": "ship"}.get(goal)
    roles = tuple(dict.fromkeys(r for r in (first, "ship", "mine", "visit") if r))
    choices = [[s for s in order if role in offers[s] and
                (s not in busy or first == role or preferences.get(s) == role)] + [None] for role in roles]
    best, chosen = None, {}
    for assignment in product(*choices):
        jobs = {s: role for s, role in zip(assignment, roles) if s}
        if len(jobs) != sum(bool(s) for s in assignment):
            continue
        score = (first in jobs.values(), len(jobs),
                 sum(preferences.get(s) == role for s, role in jobs.items()),
                 tuple(bool(s) for s in assignment),
                 -sum((load or {}).get(s, 0) for s in jobs), -sum(len(offers[s]) for s in jobs))
        if best is None or score > best:
            best, chosen = score, jobs
    return chosen


def _permit(plan, team, seat, day, gift):
    fields = ("day", "days", "gold", "visits", "gifts")
    if (not isinstance(plan, dict) or not isinstance(plan.get("id"), str)
            or not re.fullmatch("[0-9a-f]{32}", plan["id"]) or any(type(plan.get(k)) is not int for k in fields)
            or not 0 <= plan["day"] <= day < plan["day"] + plan["days"] or not 1 <= plan["days"] <= 28
            or not 0 <= plan["gold"] <= 9999 or not 1 <= plan["visits"] <= 28
            or not int(gift is not None) <= plan["gifts"] <= plan["visits"]
            or not isinstance(team, dict) or seat not in team
            or any(s not in crew.SEATS or type(m) is not int or m < 0 for s, m in team.items())):
        raise ValueError("走访须绑定当前团队确认的日程和有效额度。")


def _bag(row):
    return {i["slot"]: {k: i[k] for k in _GIFT_KEYS} for i in inventory(row)}


def visit(seat, target, check, stop, report, *, plan, team):
    """调用方已占整轮额度与当日名额。check 每次返回核过团队及项目预留的完整快照。"""
    gift = target["gift"]
    _permit(plan, team, seat, target["scope"]["day"], gift)
    plan, team = plan.copy(), team.copy()
    changed = False
    frame = None

    def read():
        nonlocal frame, changed
        try:
            frame = check()
            if (not frame or _scope(frame, seat) != target["scope"] or frame.get("paused") is not False
                    or any(frame["routine"]["manual"].get(s, 0) != n for s, n in team.items())):
                raise RuntimeError("日程、角色或团队接管记录已变化。")
        except (OSError, RuntimeError, ValueError, KeyError):
            changed = True
            raise
        return frame

    def stopped():
        return changed or stop.is_set()

    def stop_visit():
        return (stopped() or (frame["control"]["native"].get("night") or {}).get("due") is not False
                or gift is not None and not _allowed(frame, gift["id"]))

    client = Gateway(read=read)
    origin = client.view(seat)
    if stopped() or _closing(origin):
        return None
    candidate = neighbor(frame, frame["control"]["players"][seat], gift is not None, name=target["name"])
    if not candidate or any(candidate[k] != target[k] for k in ("name", "map", "tile", "gift")):
        return None
    # 不接受调用方捏造的槽位或数量，只投递本席当前样本中那份目标。
    target, gift = candidate, candidate["gift"]
    home = (origin.get("world") or {}).get("home")
    if origin["map"] not in ("Farm", "FarmHouse", home) or not _tile(origin.get("tile")):
        raise RuntimeError("未核实走访的出发位置。")
    expected = _bag(origin)
    if gift:
        if gift["count"] == 1:
            del expected[gift["slot"]]
        else:
            expected[gift["slot"]]["count"] -= 1

    # 一次投递只使用刚刚复核的采样。游戏端每帧检查目标与原堆，失败不换人或补送。
    job = Gateway(read=lambda: frame).submit(
        seat, "visit", target["tile"], expected=origin, destination=target["map"],
        data=dict(name=target["name"], gift=gift), team=team, plan=plan)
    result = client.wait(job, timeout=155, stop=stop_visit)
    done = result["status"] == "completed" and result.get("outcome") == "done"
    missed = result["status"] == "blocked" and result.get("reason") in (
        "absent", "target_changed", "already_visited", "gift_changed", "late_travel", "outside_window")
    if not (done or missed) or stopped():
        if result.get("outcome") == "done":
            report(seat.upper() + (" 本次赠礼已核实。" if gift else " 本次交谈已核实。"))
        raise RuntimeError("走访中断或效果待核对，请接管本席，勿重复送礼。")
    current = client.view(seat)
    if done:
        facts = result["evidence"]
        if (current["sample"] < facts["afterSample"] or current["sample"] <= origin["sample"]
                or current["map"] != target["map"] or current.get("tile") != facts["stand"]
                or _bag(current) != expected):
            raise RuntimeError("未核实走访后的本席站位或背包，请接管，不再重试。")
        report(f"{seat.upper()} 已拜访 {target['label']}" + ("，已核实送出一份礼物。" if gift else "。"))
    outcome = ("gift" if gift else "visit") if done else None

    # 换日准备交给 Night。正常回程只走回本次出发时亲自站过的格子。
    deadline = time.monotonic()+3
    while True:
        if _closing(current):
            return outcome
        if (stopped() or current.get("menu") or current.get("dialogue") or current.get("active")
                or current.get("seatConflict") or current["map"] != target["map"] and not missed):
            raise RuntimeError("回程前本席状态已变化，请接管。")
        if current["map"] == origin["map"]:
            return outcome
        if current["phase"] == "ready" and current["grants"].get("travel"):
            break
        if time.monotonic() >= deadline:
            raise RuntimeError("等待本席返程许可超时，请接管。")
        time.sleep(.1)
        current = client.view(seat)

    back = Gateway(read=lambda: frame).submit(seat, "travel", origin["tile"], destination=origin["map"],
                                             expected=current, team=team)
    result = client.wait(back, timeout=155, stop=stopped)
    if stopped() or result["status"] != "completed" or result.get("outcome") != "done":
        raise RuntimeError("走访返程未核实，请接管本席。")
    arrived = client.view(seat)
    if (arrived["sample"] < result["evidence"]["afterSample"] or arrived["sample"] <= current["sample"]
            or arrived["map"] != origin["map"] or arrived.get("tile") != origin["tile"]):
        raise RuntimeError("走访返程落点不符，请接管本席。")
    return outcome
