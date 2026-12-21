"""本次联机的有限期日常派工。只使用玩家选定的席位、责任田及原生工具。"""

import argparse
import sys
from uuid import uuid4
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from functools import partial
from http.client import HTTPException
from queue import SimpleQueue
from subprocess import TimeoutExpired
from threading import Event

import farm_actions
import farm_advice
import farm_arrival
import farm_autonomy as autonomy_plan
from farm_story import Story
from farm_gateway import Gateway, grant_ready, show_advice
import farm_tasks
import farm_crew as crew
import farm_events
import farm_reunion
import farm_follow
import farm_growing
import farm_ledger
import farm_journal
import farm_life
import farm_memories
import farm_outing
import farm_schedule
import farm_together
from farm_night import Night, due as daily_due

POLL = 0.5
READ_GRACE = 15
LABEL = farm_ledger.LABEL
SOCIAL = {"help":"求助", "pot":"蟹笼", "follow":"同行", "greet":"碰头招呼", "rain_fish":"雨天钓鱼"}


def _options(seats, limit, relay, pets, refill, sow, gold, strategy, till, life, autonomy, pots, free, explore,
             together, fish_along, reserve_walk, recall):
    seats = tuple(seats)
    if (
        not seats
        or len(set(seats)) != len(seats)
        or not set(seats) <= crew.SEATS.keys()
        or type(limit) is not int
        or not 1 <= limit <= 64
        or type(relay) is not bool
        or type(pets) is not bool
    ):
        raise ValueError("请选择已配置的助手，每席每天 1 至 64 项。接力和抚摸须明确选择。")
    if (
        type(refill) is not bool
        or type(sow) is not bool
        or type(gold) is not int
        or not 0 <= gold <= 9999
        or (gold and not sow)
    ):
        raise ValueError("补水和播种须明确选择。只有允许播种时才可设置整轮买种预算（0 至 9999 金）。")
    if type(pots) is not bool or type(free) is not int or not 0 <= free <= 64:
        raise ValueError("请确认是否接蟹笼委托，空闲时每席整轮可问模型 0 至 64 次。")
    if type(recall) is not bool or recall and not free:
        raise ValueError("允许模型提起共同回忆需要至少一次空闲询问额度。")
    if type(explore) is not bool or explore and (len(seats) < 2 or free < 1):
        raise ValueError("结伴出游需要至少两名助手，每席至少一次空闲模型额度。")
    if type(together) is not bool or type(fish_along) is not bool or fish_along and not together:
        raise ValueError("请先开启一起浇水和 F4 同行，再选择是否允许同行和雨天钓鱼。")
    if type(reserve_walk) is not bool or reserve_walk and not together:
        raise ValueError("请先开启 F4 同行，再选择是否每天预留一次。")
    autonomy = autonomy_plan.settings(autonomy, seats)
    if strategy == "community" and (not autonomy or autonomy["project"] != "community"):
        raise ValueError("按收集包播种需选择社区中心目标。")
    if type(till) is not bool or strategy not in ("basic", "profit", "stock", "community") or (not sow and strategy != "basic"):
        raise ValueError("请单独确认锄地，启用播种后再选择种植策略。")
    return dict(
        seats=tuple(sorted(seats)),
        limit=limit,
        relay=relay,
        pets=pets,
        pots=pots,
        free=free,
        recall=recall,
        explore=explore,
        together=together,
        fish_along=fish_along,
        reserve_walk=reserve_walk,
        refill=refill,
        sow=sow,
        gold=gold,
        strategy=strategy,
        till=till,
        life=farm_life.settings(life, seats),
        autonomy=autonomy,
    )


class _Unavailable(RuntimeError):
    """短时没有可用的游戏读数，禁止用上一帧派工。"""


def _host():
    frame = farm_actions._host()
    if frame is None:
        raise _Unavailable("尚未收到游戏快照。")
    if not crew.SAVE or not crew.HOST or not frame or frame.get("save") != crew.SAVE:
        raise RuntimeError("未连接到指定农场。")
    routine = frame.get("routine") or {}
    updated = routine.get("updated")
    if frame.get("paused"):
        raise RuntimeError("已暂停派单。")
    if not routine.get("id") or not routine.get("farm") or type(updated) is not int:
        raise RuntimeError("农场读数缺失，请检查桥接版本与游戏状态。")
    if not -1000 <= time.time() * 1000 - updated <= 5500:
        raise _Unavailable("农场读数过期，请检查游戏状态。")
    return frame


def _view(frame, seat):
    view = frame["control"]["players"].get(seat)
    if not view or view.get("name") != (crew.HOST if seat == "p1" else crew.SEATS[seat]):
        raise RuntimeError(seat.upper() + " 已离线或角色不符。")
    return view


def _night(frame):
    control = frame["control"]
    night = (control.get("native") or {}).get("night") or {}
    if (type(control.get("day")) is not int or control["day"] < 0
            or night.get("day") != control["day"] or night.get("changingDay") is not False):
        raise _Unavailable("换日中，等待新一天的席位和田况。")
    return night


def _available(frame, *, background=False):
    night = _night(frame)
    host = _view(frame, "p1")
    updated = frame["control"]["native"].get("farmUpdated")
    return (night.get("due") is False and night.get("readyCheck") is False
            and (night.get("blocked") is False or background and night.get("blocked") is True)
            and type(frame.get("time")) is int and frame["time"] < 2200
            and host.get("menu") != "ReadyCheckDialog" and not host.get("festival") and not host.get("minigame")
            and type(updated) is int and 0 <= int(time.time() * 1000) - updated <= 3000)


def _seat(frame, seat):
    row = Gateway(read=lambda: frame).view(seat)
    if row["seatConflict"] or row.get("plot") != list(crew.PLOTS[seat]):
        raise RuntimeError("角色或责任田与本机配置不符。")
    return row


def _renewing(frame, seat):
    row = _seat(frame, seat)
    until = row.get("grantUntil")
    return (type(until) is int and until > 0 and -3000 <= until - int(time.time()*1000) <= 1000
            and crew._ready(frame, row) and not row.get("menu") and bool(row.get("grants")))


def _gate(row):
    """仅在本人的小屋或门外落点使用出口信息。旧桥接和不完整采样不能确认开路。"""
    world = row.get("world") or {}
    gate, blocks = world.get("farmGate"), world.get("gateBlocks")
    stamp = row.get("worldUpdated")
    if (not isinstance(gate, list) or len(gate) != 2 or not all(type(i) is int for i in gate)
            or not isinstance(blocks, list) or type(stamp) is not int
            or not 0 <= int(time.time()*1000) - stamp <= 3000):
        return None
    if row.get("map") == "Farm":
        if row.get("tile") != gate:
            return None
    elif not world.get("home") or row.get("map") != world["home"]:
        return None
    x, y = gate
    reason = ""
    if blocks:
        adjacent = {(x+1,y), (x-1,y), (x,y+1), (x,y-1)}
        obstacles = []
        for b in blocks:
            if not isinstance(b, dict) or type(b.get("x")) is not int or type(b.get("y")) is not int:
                return None
            tile = b["x"], b["y"]
            if tile not in adjacent:
                return None
            adjacent.remove(tile)
            name = "树" if b.get("terrain") in ("Tree", "FruitTree") else "物品" if b.get("id") else "障碍"
            obstacles.append(f"{name} ({tile[0]},{tile[1]})")
        if adjacent:
            return None
        reason = f"{row['seat'].upper()} 小屋出口 ({x},{y}) 四面受阻，" + "、".join(obstacles)
    return dict(gate=gate, stamp=stamp, farm=row["farmUpdated"], reason=reason)


def _workers(frame, seats, *, background=False):
    result = {}
    for seat in seats:
        view = _view(frame, seat)
        row = _seat(frame, seat)
        home = (row.get("world") or {}).get("home")
        idle = row.get("phase") == "ready" or background and row.get("phase") == "unavailable"
        if (not idle or row.get("active") or row.get("sleep") != "awake"
                or row.get("menu") or row.get("dialogue") or row.get("map") != view.get("map")
                or not row.get("map") or row["map"] not in ("Farm", "FarmHouse", home)
                or any(view.get(k) for k in ("menu", "busy", "minigame", "festival"))):
            continue
        result[seat] = dict(view["worker"], energy=row.get("energy"))
        if frame["routine"].get("paths"):
            result[seat]["region"] = farm_schedule.region(frame, row)
        if row["map"] != "Farm":
            result[seat].update(x=None, y=None)
    return result


def _pets(frame, pets):
    return pets and frame["time"] < 1900 and frame["routine"]["farm"]["pets"] > 0


def _summary(count):
    return (
        "、".join(
            f"{LABEL[k]} {count[k]}"
            for k in ("harvest", "water", "pet", "refill", "buy", "sow", "till", "ship", "visit", "gift", "mine")
            if count[k]
        )
        or "暂无可做的农活"
    )


def _targets(frame, options, seat, board):
    """同队有可用种子时不重复购买。保留已有任务和预算的全部限制。"""
    if options["strategy"] != "community":
        return options
    crops = dict(board.crops)
    own = _view(frame, seat)["worker"]
    available = {farm_growing.PRODUCTS.get(stack["id"]) for stack in own.get("seeds", ())
                 if stack["quality"] == 0}
    for s in options["seats"]:
        if s == seat:
            continue
        other = _view(frame, s)["worker"]
        for stack in other.get("seeds", ()):
            ident = farm_growing.PRODUCTS.get(stack["id"])
            if ident in crops and ident not in available and stack["quality"] == 0:
                crops[ident] -= stack["stack"]
    return dict(options, priority_crops={i:n for i,n in crops.items() if n>0})


def _one_grower(plans, options, *, busy=False):
    """全队一次只执行一项定向种植，下一次读取最新余量。其他农活仍能并行。"""
    if options["strategy"] != "community":
        return
    roles = options["autonomy"]["roles"]
    phase = {"sow":0,"buy":1,"till":2}
    proposals = [(phase[jobs[0]["action"]], roles[s]!="grower", s)
                 for s,jobs in plans.items() if jobs and jobs[0]["action"] in phase]
    for _,_,s in sorted(proposals)[0 if busy else 1:]:
        plans[s].clear()


def _keys(saved):
    return {(op, tuple(pos) if isinstance(pos, list) else pos) for op, pos in saved}


def resume_preview():
    """从剩余额度生成新预览，不携带上次的令牌、屏号或模型许可。"""
    return _remaining_preview(farm_ledger.latest())


def _remaining_preview(state):
    if state["status"] == "completed":
        raise RuntimeError("最近一轮日程已经完成。")
    life = dict(state["remaining"])
    if life:
        life["gifts"] = min(life["visits"], life["gifts"])
        if not life["tickets"]:
            life.update(miner="auto", meal=False, store=False)
    gold = 0 if any(op == "buy" for _,_,op,_ in state["uncertain"]) else state["gold"]
    # 旧日程的模型许可不延续，蟹笼需新一轮明确授权。
    options = dict(state["options"], gold=gold, life=life, free=0, pots=False, explore=False, recall=False,
                   together=False, fish_along=False, reserve_walk=False)
    return preview(**options, _previous=state)


def resume(expected, *, stop=None, report=print, report_event=None, models=False):
    if not expected or not expected.get("resume"):
        raise RuntimeError("请先预览要继续的日程。")
    return run(**expected["options"], days=expected["days"], expected=expected, stop=stop,
               report=report, report_event=report_event, models=models)


def preview(
    seats,
    *,
    limit=8,
    relay=False,
    pets=False,
    pots=False,
    free=0,
    recall=False,
    explore=False,
    together=False,
    fish_along=False,
    reserve_walk=False,
    refill=False,
    sow=False,
    gold=0,
    strategy="basic",
    till=False,
    life=None,
    autonomy=None,
    _previous=None,
):
    options = _options(seats, limit, relay, pets, refill, sow, gold, strategy, till, life, autonomy, pots, free,
                       explore, together, fish_along, reserve_walk, recall)
    frame = _host()
    # 点击派单台会让游戏失焦。此时桥接仍发布田况，但会收回所有动作授权。
    host = _view(frame, "p1")
    background = host.get("focused") is False and not host.get("menu")
    if not _available(frame, background=background):
        raise RuntimeError("游戏暂停或正在换日，请稍后再看。")
    if not farm_schedule.paths_current(frame):
        raise RuntimeError("正在读取农场通路，请稍后重新预览。")
    team = options["seats"]
    # 房主和各分屏分别采样。最后一席恢复前只允许预览。
    focused = all(_view(frame, s).get("focused") is True for s in ("p1", *team))
    workers = _workers(frame, team, background=not focused)
    if len(workers) != len(team):
        raise RuntimeError("请让所选助手在小屋或农场空闲，先结束对话、菜单或其他操作。")
    board = frame["routine"]
    plots = {s: crew.PLOTS[s] for s in team}
    day = frame["control"]["day"]
    left = dict.fromkeys(team, limit - int(reserve_walk))
    seen = set()
    if _previous:
        if not _previous["day"] <= day < _previous["end"]:
            raise RuntimeError("当前日期已超出原日程，或存档已回退，请新建日程。")
        for seat in team:
            if (_seat(frame, seat)["farmer"] != _previous["farmers"][seat]
                    or list(plots[seat]) != _previous["plots"][seat]):
                raise RuntimeError("角色或责任田已变化，不能恢复旧进度。")
        seen = _keys(_previous["blocked"])
        if day == _previous["day"]:
            seen.update(_keys(_previous["seen"]))
            left = _previous["left"]
        if any(type(left[s]) is not int or not 0 <= left[s] <= limit for s in team):
            raise RuntimeError("账本中的次数异常，停止恢复。")
    gates = {s:g["reason"] for s in team if (g := _gate(_seat(frame, s))) and g["reason"]}
    obstacles = farm_schedule.obstacles(_todo(frame, seen), workers, plots)
    tasks = farm_schedule.plan(
        _todo(frame, seen), workers, plots=plots, limit=left, relay=relay, waiting=gates,
        pets=_pets(frame, pets) and ("pet", ()) not in seen
    )
    prefs = options["autonomy"]
    extra_lines, depot = farm_life.describe(options["life"], frame)
    project = autonomy_plan.plan(frame, team, prefs["project"], depot=depot) if prefs else None
    remaining = gold
    for s, choices in tasks.items():
        if not choices and left[s] and s not in gates:
            extra = farm_growing.extra(
                s, workers[s], board["farm"], plots[s], _targets(frame,options,s,project),
                frame["time"], left[s], seen, gold if strategy=="community" else remaining
            )
            if extra:
                choices.append(extra)
                if extra["action"] == "buy":
                    remaining -= extra["price"] * extra["qty"]
    _one_grower(tasks, options)
    lines = [f"第 {frame['control']['day']+1} 天 · 每席每天最多 {limit} 项"]
    if _previous:
        lines.insert(0, f"继续上次日程 · 含今天剩 {_previous['end']-day} 天 · "
                     + "、".join(f"{s.upper()} 今日剩 {left[s]} 项" for s in team))
        if _previous["uncertain"]:
            lines.append("有未核实的在途任务，已预扣。确认前请核对游戏。")
            lines.extend(f"第 {n+1} 天 {s.upper()} {LABEL.get(op, op)} {target}"
                         for n,s,op,target in _previous["uncertain"])
    if prefs:
        lines.append("自主生活 · " + autonomy_plan.PROJECTS[prefs["project"]] + "。仅在本轮已允许的任务内调配。")
        lines.append(project.detail)
        lines.append("  ".join(f"{s.upper()} · {autonomy_plan.ROLES[prefs['roles'][s]]}" for s in team))
        if prefs["project"] != "team" and options["life"].get("tickets"):
            lines.append("仅在有矿材缺口时派矿工。选择下矿优先可独立安排出行。")
        if prefs["project"] == "community":
            lines.append("收集包涉及的普通物品整类保留，不出货、不送礼。仅筹备，不提交。")
        if project.reserved:
            lines.append("  ".join(s.upper()+" 留用 "+autonomy_plan.describe(q) for s,q in project.reserved.items()))
    for s in team:
        x, y, r, b = plots[s]
        lines.append(
            f"{s.upper()} {crew.SEATS[s]}  ({x},{y}) 至 ({r},{b})  "
            + _summary(Counter(t["action"] for t in tasks[s]))
        )
        if s in gates:
            lines.append(gates[s] + "。请留出一条路，该席会等候。")
        elif s in obstacles:
            lines.append(obstacles[s])
    lines.append(
        ("限所选责任田间接力" if relay else "各做自己的田")
        + "，"
        + ("全队每天最多抚摸一批本席或无主的室外畜禽" if pets else "不摸畜禽")
    )
    if refill:
        lines.append("空壶时可按需到水边补水，每席每天最多一次。")
    if till:
        lines.append("允许用锄头逐格开垦本席责任田内的空地，不清障。")
    if sow:
        wording = {
            "basic": "春防风草、夏萝卜、秋小白菜",
            "profit": "按本季剩余收成估算收益",
            "stock": "优先用手里能成熟的种子",
            "community": "只补种可见收集包所缺的普通作物",
        }[strategy]
        lines.append(
            f"只在自己的空锄地播普通种子（{wording}）。"
            f"所选席位整轮合计买种上限 {gold} 金，另受本席单笔限额约束。0 金不买。"
        )
    lines.extend(extra_lines)
    if options["life"].get("tickets"):
        for s in team:
            if options["life"]["miner"] in ("auto", s):
                route = _view(frame, s).get("route") or {}
                lines.append(
                    f"{s.upper()} 当前去程票价 {route.get('fare', '？')} 金，单笔限额 {route.get('limit', '？')} 金。天数和实际出发次数可能不同。"
                )
    lines.append("本轮新发的 F6 求助由所选助手在当前动作结束后响应，到场后按最新田况续作。")
    if pots:
        lines.append("接本轮新发和次日续发的 F5 蟹笼委托，可使用随身鱼饵和已授权鱼饵箱。")
    if together:
        lines.append("本地同行 · 你浇水，助手从自己田里同一行或列的另一头帮忙，碰头时可做表情。"
                     "按 F4 邀请一位空闲助手，再按结束。每段同行占一项，浇水按格计，不问模型。"
                     "次日可在队友动态回看最近 28 天内一次已核实的同行。")
        if not isinstance(frame.get("company"), dict):
            lines.append("当前未读到房主动作，请确认已使用带同行功能的桥接。")
        lines.append("同一垄成熟时会短暂给你留出 12 秒先摘，仍按原田地和次数采收。"
                     "久别重逢时同伴可走近挥手（最多四步，全队每天一次，占欢迎者一项）。")
        lines.append("你走近刚忙完的助手时，偶尔会收到一声招呼（全队每天最多一次）。"
                     "你还醒着时，最后躺下的助手会道晚安。")
        if reserve_walk:
            lines.append(f"每席每天从上限里给 F4 预留一次，其余最多 {limit-1} 项。"
                         "当天第一次同行先用预留项，没用的预留项不会转成农活。")
    if fish_along:
        lines.append("曾和你跟钓的助手可在雨天邀你再钓。20 秒内按 F4 可一起出发，点名优先。")
        lines.append("允许每段同行跟钓一竿，雨天每席空闲时还可出门到农场水边钓一竿（占一项）。可能消耗体力、鱼饵和钓具。")
        if len(team) > 1:
            lines.append("同伴拉鱼时，碰巧在岸边的空闲队友可以挥手。全队每天最多一次，占挥手者一项，不问模型。")
    if free:
        lines.append(f"空闲时每席整轮最多问模型 {free} 次，可能计费。发言、表情、短距离散步或钓一次鱼均占一项。")
    if recall:
        lines.append("允许提起共同回忆。每席每天至多在一次普通空闲询问中附一句已核实的经历，不发姓名、日期、坐标或日记原文。")
    if explore:
        lines.append("结伴出游每天最多提议一次。邀请和答复各扣本席一次空闲额度，双方同意后各占一项，"
                     "步行到巴士站、森林或小镇。普通雨天下午可先走出小屋再提议，也可去酒吧，会合后各自返回出发格。"
                     "邀请会附上季节、天气和近 28 天两人已核实的共同去处。")
    if _previous:
        lines.append("续作不接 F5 委托，也不沿用同行、钓鱼和空闲模型额度。")
    lines.append("每日按实况重排。22 点或房主就寝时尝试回屋就寝。小结只留在本轮记录中。")
    return dict(
        id=board["id"],
        resume=(_previous["id"], _previous["revision"]) if _previous else None,
        days=_previous["end"]-day if _previous else None,
        focused=focused,
        company=frame["company"] if isinstance(frame.get("company"), dict) else {},
        help=frame.get("help"),
        orders=frame.get("orders") or [],
        day=frame["control"]["day"],
        session=frame["control"]["session"],
        survey="paths" in board,
        actors={s: [_seat(frame,s)[k] for k in ("farmer", "screen")] for s in team},
        manual={s: board["manual"].get(s, 0) for s in team},
        options=options,
        text="\n".join(lines),
        plans=tasks,
        depot=depot,
        project=project.signature() if project else None,
    )


def _label(task):
    return LABEL[task["action"]] + (str(task["tile"]) if task["tile"] else "")


def _key(task):
    if task["action"] in ("buy", "refill"):
        return task["action"], task["owner"]
    return task["action"], tuple(task["tile"] or ())


def _todo(frame, seen):
    return [
        c
        for c in frame["routine"]["farm"]["crops"]
        if ("harvest" if c["harvest"] else "water", (c["x"], c["y"])) not in seen
    ]


class _Stopped(RuntimeError):
    pass


class _Round:
    def __init__(self, grant, stop, report, days=1, report_event=None):
        self.grant, self.stop, self.report = grant, stop, report
        self.report_event = report_event
        self.team = grant["options"]["seats"]
        self.budget = grant["options"]["gold"]
        self.plots = {s: crew.PLOTS[s] for s in self.team}
        self.blocked = set()
        self.day = grant["day"]
        self.session = None
        self.follow_notice = self.follow_marker = None
        self.advice_marker = None
        self.closed = False
        self.life = grant["options"].get("life", {})
        self.remaining = dict(self.life)
        self.manual = {s: grant["manual"].get(s, 0) for s in self.team}
        self.plan = dict(id=uuid4().hex, day=self.day, days=days, gold=self.budget,
                         visits=self.life.get("visits", 0), gifts=self.life.get("gifts", 0))
        self.book = self.previous = None
        self.complete = False
        self.lost_at = None
        self.reserved_gold = 0
        self.active = {}
        self.calls = farm_arrival.Calls(grant, pots=grant["options"]["pots"])
        self.free_left = dict.fromkeys(self.team, grant["options"]["free"])
        self.idle_pending = {}
        self.idle_after = {}
        self.total = Counter()
        prefs = grant["options"].get("autonomy")
        self.story = Story(self.team) if prefs else None
        self.project = prefs["project"] if prefs else None
        self.roles = prefs["roles"] if prefs else {}
        self.board = None
        self.sown = Counter()
        self.replants = Counter()

    def save(self, **event):
        if self.book is None:
            return
        memory = event.get("memory")
        if memory is not None and memory in self.recorded:
            event.pop("memory")
            memory = None
        self.book.save(dict(
            day=self.day, end=self.plan["day"] + self.plan["days"], options=self.grant["options"],
            farmers={s:self.grant["actors"][s][0] for s in self.team}, plots=self.plots,
            gold=self.budget - self.reserved_gold, remaining=self.remaining, left=self.left,
            counts=self.counts, total=self.prior_total, sown=self.sown, replants=self.replants,
            blocked=list(self.blocked), seen=list(self.seen), assigned=list(self.assigned),
            asked=self.preferences is not None, bin_blocked=list(self.bin_blocked),
            gate_wait={s:g["reason"] for s,g in self.gate_wait.items()},
            route_wait=self.route_wait,
            free_left=self.free_left, walk_held=sorted(self.walk_held),
        ), **event)
        if memory is not None:
            self.recorded.add(memory)
        if memory is not None or getattr(event.get("event"),"code",None) in ("picked","rainfish","welcome"):
            self.publish_journal(self.session, self.day)

    def publish_journal(self, session, day):
        if self.book is not None and not farm_journal.publish(session, day, self.grant["actors"]):
            if not self.journal_warned:
                self.report("游戏内日记暂未更新，农活照常继续。")
                self.journal_warned = True

    def check(self):
        if self.closed or self.stop.is_set() or crew.STOP.exists():
            raise _Stopped("已停止后续派单。")
        frame = _host()
        board = frame["routine"]
        if board["id"] != self.grant["id"]:
            raise _Stopped("已撤销、暂停、失焦或重新载入，旧授权失效。")
        for s in self.team:
            if board["manual"].get(s, 0) != self.manual[s]:
                raise _Stopped(s.upper() + " 已手动接管，停止本轮派工。")
        return frame

    def live(self, seat):
        frame = self.check()
        control = frame["control"]
        row = _seat(frame, seat)
        if (control["session"] != self.session or control["day"] != self.day
                or [row["farmer"], row["screen"]] != self.grant["actors"][seat]
                or not all(_view(frame, s).get("focused") is True for s in ("p1", seat))):
            raise _Stopped("本局、席位或游戏焦点已变化。")
        _night(frame)
        return frame

    def authorized(self, seat, day):
        return day == self.day and daily_due(self.live(seat))

    def valid(self, seat, task, frame=None):
        if frame is None:
            frame = self.live(seat)
        if not _available(frame) or not self.paths_ready(frame):
            return False
        source = self.handoffs.get(_key(task))
        if source and frame["control"]["native"]["farmUpdated"] <= source["farmUpdated"]:
            return False
        workers = _workers(frame, [seat])
        if seat not in workers:
            return False
        on_farm = _view(frame, seat)["map"] == "Farm"
        if task["action"] == "travel":
            return not on_farm
        if not on_farm:
            return False
        if task["action"] in ("refill", "sow", "buy", "till"):
            return self.extra(frame, seat, workers[seat], task) == task
        if task["action"] == "pet":
            return workers[seat].get("canPet") is True and _pets(frame, self.grant["options"]["pets"])
        crops = [c for c in frame["routine"]["farm"]["crops"] if [c["x"], c["y"]] == task["tile"]]
        expected = {key:task[key] for key in ("action","owner","tile")}
        return expected in farm_schedule.plan(crops, workers, limit=1, relay=self.grant["options"]["relay"],
                                          plots=self.plots)[seat]

    def extra(self, frame, seat, worker, task=None):
        return farm_growing.extra(
            seat,
            worker,
            frame["routine"]["farm"],
            self.plots[seat],
            _targets(frame, self.grant["options"], seat, self.current_plan(frame) if task else self.board),
            frame["time"],
            self.left[seat] + int(task is not None),
            self.seen - {_key(task)} if task else self.seen,
            self.budget,
        )

    def field_check(self, seat, task, frame):
        # 主屏打开背包或过门时，控制权仍属于同一局。只退回确认未投递的预扣。
        if _night(frame).get("blocked") and _available(frame, background=True):
            return "deferred"
        if task.get("plant") and farm_events.plants(frame).get(tuple(task["tile"])) != task["plant"]:
            return "deferred"
        if self.valid(seat, task, frame):
            return None
        if task["action"] in ("water", "harvest") and _available(frame):
            need = crew.tile_needs(_seat(frame, seat), task["action"])
            if need.get(tuple(task["tile"])) is False:
                return "superseded"
        return "blocked"

    def perform(self, seat, task):
        frame = self.live(seat)
        issue = self.field_check(seat, task, frame)
        if issue:
            return issue
        op, owner, tile = task["action"], task["owner"], task["tile"]
        view = _seat(frame, seat)
        if op == "buy":
            def recheck(latest):
                worker = dict(_view(latest, seat)["worker"], energy=_seat(latest, seat)["energy"])
                return _available(latest) and self.extra(latest, seat, worker, task) == task

            return farm_growing.purchase(
                seat, dict(task, remaining=self.budget), team=self.manual, plan=self.plan,
                authorize=lambda: self.live(seat), recheck=recheck, stop=self.stop, report=self.report,
            )
        if op == "pet":
            batch = farm_tasks.animals_locked(seat, op, team=self.manual, expected=view, stop=self.stop.is_set)
            if batch["status"] == "done" and batch["done"] > 0:
                return "done"
            return "unknown" if batch["status"] in ("partial", "unknown") else "blocked"
        if op in ("refill", "sow", "till", "travel"):
            worker = _view(frame, seat)["worker"]
            destination = data = None
            if op == "travel":
                tile = (view.get("world") or {}).get("farmGate")
                destination = "Farm"
            elif op == "sow":
                data = dict(seedId=task["id"], slot=task["slot"], stamp=task["stamp"])
            else:
                tool = "hoe" if op == "till" else "can"
                data = dict(slot=worker.get(tool+"Slot"), stamp=worker.get(tool+"Stamp"))
            if not tile or data and (type(data["slot"]) is not int or data["slot"] < 0 or not data["stamp"]):
                return "blocked"
            client = Gateway()
            job = client.submit(seat, op, tile, expected=view, team=self.manual, data=data, destination=destination)
            result = client.wait(job, timeout=155 if destination else 60, stop=self.stop.is_set)
            if op == "travel":
                return "done" if result.get("outcome") == "done" and result["status"] == "completed" else "blocked"
        else:
            handoff = None
            if owner != seat:
                handoff = self.handoffs.get(_key(task)) or dict(
                    seat=owner, action=op, remaining=[tile], session=self.session, routine=self.grant["id"])
            produce, before = None, None
            if op == "harvest" and self.remaining.get("ship"):
                produce = next((c.get("produce") for c in view["farm"]["crops"]
                                if [c["x"], c["y"]] == tile and c["harvest"]), None)
                if produce in farm_life.PRODUCE:
                    before = farm_life.harvest_stack(frame, _view(frame, seat), produce)
                    if before is None and any(i["id"] == produce for i in farm_tasks.inventory(view)):
                        produce = None
            def still_ready():
                nonlocal issue
                issue = self.field_check(seat, task, self.live(seat))
                return issue is None

            result = crew.work_tiles(seat, op, [tile], day=self.day, team=self.manual, handoff=handoff,
                                     authorized=still_ready, stop=self.stop.is_set)
            if task.get("plant") and result.get("done")==[tile]:
                task["actual_plant"] = (result.get("attempted") or [{}])[-1].get("plant")
            if issue in ("deferred", "superseded") and result.get("requests") == []:
                return issue
            if result["done"] == [tile] and produce in farm_life.PRODUCE:
                self.record_crop(seat, produce, before)
            if (owner == seat and result.get("remaining") == [tile] and not result.get("unknown")
                    and self.grant["options"]["relay"] and result["reason"] != "no_path"):
                self.handoffs[_key(task)] = dict(result, farmUpdated=result.get("farmUpdated") or view["farmUpdated"])
                return "remaining"
        if result["done"] == [tile]:
            return "done"
        if result.get("skipped") == [tile]:
            return "skipped"
        if result.get("unknown") or result.get("status") in ("unknown", "interrupted"):
            return "unknown"
        return "no_path" if result["reason"] == "no_path" else "blocked"

    def publish(self, kind, title, body, prefix=""):
        self.report(f"{prefix}{title}\n{body}")
        if self.report_event is not None:
            self.report_event(dict(kind=kind, day=self.day, title=title, body=body))

    def begin_day(self, frame):
        self.session = frame["control"]["session"]
        self.counts = {s: Counter() for s in self.team}
        self.missed = Counter()
        self.last_issue = {}
        self.no_trip = {}
        options = self.grant["options"]
        self.walk_held = set(self.team) if options["reserve_walk"] else set()
        self.left = dict.fromkeys(self.team, options["limit"] - int(options["reserve_walk"]))
        self.seen = set(self.blocked)
        self.handoffs = {}
        self.transferred = set()
        self.trips = set()
        self.await_farm = {}
        self.gate_wait = {}
        self.gate_requests = {}
        self.path_requests = {}
        self.recorded = set()
        self.journal_warned = False
        self.route_wait = {}
        self.paths = None
        self.warmup_until = time.monotonic() + READ_GRACE
        self.preferences = None
        self.thinking = {}
        self.assigned = set()
        self.invite = None
        self.outing_log = []
        self.cooperation_log = []
        self.clear_walk_notice()
        self.clear_advice()
        self.door_notes = SimpleQueue()
        self.next_advice = 0
        self.watered_together = {}
        self.last_host = None
        self.recent_work = {}
        self.pick_wait = self.picked_meeting = self.rain_offer = None
        self.await_plants = {}
        self.past = farm_events.History()
        self.roster = None
        self.reunions = []
        if self.grant["options"]["together"]:
            memory = farm_memories.walk_recall(self.day, self.grant["actors"])
            if memory:
                self.cooperation_note(memory[0], "follow", memory[1])
        if self.grant["options"]["explore"]:
            self.memories = farm_memories.Memories(self.day, self.grant["actors"])
            if note := self.memories.recall():
                self.outing_note(note)
        self.needs_review = set()
        self.earned = {s: {} for s in self.team}
        self.bin_blocked = set()
        self.idle = False
        self.replants.clear()
        saved, self.previous = self.previous, None
        if saved:
            self.blocked = _keys(saved["blocked"])
            self.seen.update(self.blocked)
            self.total.update(saved["total"])
            self.sown.update(saved["sown"])
            if saved["day"] == self.day:
                self.needs_review.update(s for day, s, op, _ in saved["uncertain"]
                                         if op in ("outing", "follow", "rain_fish", "greet") and day == self.day)
                self.left.update(saved["left"])
                self.seen.update(_keys(saved["seen"]))
                self.assigned.update(saved["assigned"])
                self.bin_blocked.update(saved["bin_blocked"])
                self.replants.update(saved["replants"])
                if saved["asked"]:
                    self.preferences = {}
                for seat in self.team:
                    self.counts[seat].update(saved["counts"][seat])
            else:
                for counts in saved["counts"].values():
                    self.total.update(counts)
        self.prior_total = self.total.copy()
        if options["together"]:
            self.roster = farm_reunion.roster(frame)
        self.save(roster=self.roster)
        if options["together"]:
            self.past = farm_events.load(self.day,self.grant["actors"])
            if self.roster:
                self.past.history.setdefault(self.day,set()).update(self.roster)
                self.reunions = farm_reunion.returning(self.day,self.past.history,self.grant["actors"])
        self.publish_journal(self.session, self.day)
        if self.story:
            self.board = self.current_plan(frame)
            self.story.update(self.day+1, self.counts, self.roles, reserved=self.board.reserved)
            self.publish("morning", f"早上分工 · 第 {self.day+1} 天 · {autonomy_plan.PROJECTS[self.project]}",
                         "  ".join(s.upper()+" "+autonomy_plan.ROLES[self.roles[s]] for s in self.team)
                         + "\n" + self.board.detail)

    def current_plan(self, frame):
        if self.story is None:
            return None
        return autonomy_plan.plan(frame, self.team, self.project, depot=self.grant.get("depot"))

    def local_preferences(self, offers, pets, workers=None):
        # 先保留玩家明确给出的目标，再按材料缺口、专长与此前已完成次数分派。
        workers = workers if workers is not None else dict.fromkeys(self.team, {})
        opts = self.life
        priority = {"mining":"mine","friends":"visit","income":"ship"}.get(opts.get("goal"))
        wanted = "mine" if self.board.minerals else "ship" if self.board.earn else None
        preferences = {}
        for action in dict.fromkeys((priority, wanted, "mine", "visit", "pet", "ship")):
            if not action:
                continue
            candidates = [s for s in workers if s not in preferences and self.left[s] and
                          (action in offers.get(s,{}) or action == "pet" and pets and workers[s].get("canPet"))]
            if not candidates:
                continue
            role = {"mine":"miner", "visit":"neighbor", "pet":"rancher", "ship":"grower"}[action]
            def rank(s):
                return (self.roles[s] != role, self.story.load(s,action), self.roles[s] != "general",
                        len(offers.get(s,{})), s)
            seat = min(candidates, key=rank)
            # 自由分工的种植者先照料田地，不会仅为赶出货离开待浇的地块。
            if action != "ship" or priority == action or wanted == action:
                preferences[seat] = action
        for seat in workers:
            if self.roles[seat] == "grower":
                preferences.setdefault(seat,"water")
        return preferences

    def bulletin(self, frame):
        board = self.current_plan(frame)
        self.story.update(self.day+1, self.counts, self.roles, reserved=board.reserved)
        lines = self.story.lines()
        if self.replants:
            lines.append("之前种过的作物已不在田里，按现有缺口补种 " + autonomy_plan.describe(self.replants) + "。")
        return "\n".join([*lines, board.detail])

    def record_crop(self, seat, ident, before):
        # 完成采收后等背包刷新。混合品质、堆叠被换、数量不符均不记入可出货量。
        for _ in range(8):
            if self.stop.wait(0.2):
                return
            frame = self.check()
            if frame["control"]["session"] != self.session:
                return
            row = farm_life.harvest_stack(frame, _view(frame, seat), ident)
            n = farm_life.credit(before, row)
            if not n:
                continue
            previous, qty = self.earned[seat].get(ident, (None, 0))
            self.earned[seat][ident] = (row, n + (qty if previous == before else 0))
            return

    def offers(self, frame, workers):
        if not self.life:
            return {}
        opts = self.life
        offers = {}
        for s in workers:
            if not self.left[s]:
                continue
            view = _view(frame, s)
            if not view.get("focused"):
                continue
            roles = {}
            route = view.get("route") or {}
            if (
                self.remaining["tickets"]
                and (not self.story or self.project == "team" or self.board.minerals or opts["goal"] == "mining")
                and "mine" not in self.assigned
                and frame["time"] < 1500
                and opts["miner"] in ("auto", s)
                and route.get("driver") is True
                and route.get("ready") is True
            ):
                import farm_expedition as trip
                import farm_outfit

                args = dict(
                    mode="delve",
                    fare=min(500, self.remaining["tickets"]),
                    store=opts["store"],
                    meal=opts["meal"],
                    stairs=False,
                )
                try:
                    trip._safe(route, "delve", unloading=opts["store"])
                    trip._fare(route, args["fare"])
                    packing = farm_outfit.plan(frame, view, args)
                except RuntimeError as exc:
                    reason = str(exc)
                    if self.no_trip.get(s) != reason:
                        self.no_trip[s] = reason
                        self.report(s.upper() + " 暂不下矿。" + reason)
                else:
                    if packing["depot"] != self.grant["depot"]:
                        raise _Stopped("物资箱已变化，须重新授权。")
                    roles["mine"] = args
            if self.remaining["visits"] and "visit" not in self.assigned and 900 <= frame["time"] < 1530:
                target = farm_life.neighbor(frame, view, self.remaining["gifts"] > 0)
                if target and target["gift"] and self.board and self.board.protects(target["gift"]["id"]):
                    target = farm_life.neighbor(frame, view, False)
                if target:
                    roles["visit"] = target
            if (
                self.remaining["ship"]
                and s not in self.bin_blocked
                and all(t["action"] != "ship" for _, t in self.active.values())
                and view["map"] == "Farm"
                and frame["time"] < 2000
            ):
                for ident, (row, n) in self.earned[s].items():
                    if self.board and self.board.protects(ident):
                        continue
                    if n and farm_life.harvest_stack(frame, view, ident) == row:
                        roles["ship"] = (row, min(n, self.remaining["ship"]))
                        break
            if roles:
                offers[s] = roles
        return offers

    def visit_state(self, seat, gift=None):
        frame = self.live(seat)
        if gift and self.story and self.current_plan(frame).protects(gift["id"]):
            raise _Stopped("礼物已列入目标或进度变化，请核对。")
        return frame

    def sell(self, seat, row, n):
        def authorized():
            frame = self.live(seat)
            v = _view(frame, seat)
            return (_available(frame) and v["map"] == "Farm" and not v.get("menu")
                    and (not v.get("busy") or v.get("shipping") is True)
                    and not (self.story and self.current_plan(frame).protects(row["id"])))

        if not authorized():
            raise _Stopped("目标预留、收成或出货条件已变化。")
        return farm_tasks.ship_locked(seat, row["id"], n, keep=row["count"] - n, day=self.day,
                                      local_stamp=row["stamp"], authorized=authorized, team=self.manual)

    def start_outings(self, pool, offers, plans, preferences=None):
        from farm_life import choose

        chosen = choose(
            offers,
            preferences or self.preferences or {},
            {s for s in plans if plans[s]},
            self.life["goal"],
            self.day - self.grant["day"],
            load={s: self.grant["options"]["limit"] - self.left[s] for s in offers},
        )
        for s, role in chosen.items():
            task = offers[s][role]
            self.check()
            if role == "mine":
                import farm_expedition as trip

                grant = trip.preview(s, **task)
                if (
                    grant["session"] != self.session
                    or grant["id"] != self.grant["id"]
                    or grant["manual"] != self.grant["manual"].get(s)
                    or grant["depot"] != self.grant["depot"]
                    or grant["day"] != self.day
                ):
                    raise _Stopped("出行授权已变化。")
                self.remaining["tickets"] -= grant["price"]
                run, args, kwargs = trip.run_locked, (), dict(
                    expected=grant,
                    stop=self.stop,
                    report=self.report,
                    team_manual={k: self.grant["manual"].get(k) for k in self.team},
                )
            elif role == "visit":
                self.remaining["visits"] -= 1
                self.remaining["gifts"] -= int(bool(task["gift"]))
                run, args, kwargs = farm_life.visit, (
                    s, task, lambda seat=s, gift=task["gift"]: self.visit_state(seat, gift), self.stop, self.report
                ), dict(plan=self.plan, team=self.manual)
            else:
                row, n = task
                self.remaining["ship"] -= n
                self.shipping = n
                del self.earned[s][row["id"]]
                run, args, kwargs = self.sell, (s, row, n), {}
            self.assigned.add(role)
            self.left[s] -= 1
            if role == "mine":
                target = f"车费 {grant['price']} 金"
            elif role == "visit":
                target = task["label"] + ("（含送礼）" if task["gift"] else "")
            else:
                target = f"{row['displayName']} ×{n}"
            self.launch(pool, s, dict(action=role, target=target), run, *args, **kwargs)
            if role == "ship":
                self.report(f"{s.upper()} 准备出货 {row['displayName']} ×{n}。")
            elif role == "visit":
                self.report(f"{s.upper()} 开始走访 {task['label']}。")
            else:
                self.report(f"{s.upper()} 开始矿洞往返，本轮车费还可用 {self.remaining['tickets']} 金。")

    def launch(self, pool, seat, task, run, *args, **kwargs):
        if seat in self.active:
            raise _Stopped(seat.upper() + " 已有任务。")
        if task["action"] == "buy":
            self.reserved_gold = task["price"] * task["qty"]
        # 有新任务就作废旧建议。后台即使仍在等回复，也拿不到游戏控制权。
        if seat in self.idle_pending:
            self.idle_pending[seat] = (None, self.idle_pending[seat][1])
        self.save(start=(seat, task))
        self.active[seat] = pool.submit(run, *args, **kwargs), task

    def stop_seat(self, seat, *, review=False):
        self.left[seat] = 0
        self.walk_held.discard(seat)
        if review:
            self.needs_review.add(seat)

    def collect(self):
        for seat, (future, task) in list(self.active.items()):
            role = task["action"]
            if role == "outing":
                if seat == task["pair"][0]:
                    done = future.done()
                    while not task["updates"].empty():
                        self.outing_note(task["updates"].get_nowait())
                    if done:
                        self.finish_outing(future, task["pair"])
                continue
            if not future.done():
                continue
            del self.active[seat]
            if future.cancelled():
                self.save(finish=(seat, "unknown"))
                continue
            if role not in SOCIAL and role not in ("free", "mine", "visit", "ship"):
                result = future.result()
                self.finish_field(seat, task, result)
                if role == "buy" and result in ("done", "blocked", "deferred"):
                    self.reserved_gold = 0
                memory = None
                event = None
                if result == "done":
                    if task.get("plant"):
                        if task.get("actual_plant")==task["plant"]:
                            event = self.confirm_plant(seat,task)
                        elif task.get("actual_plant") is None:
                            self.await_plants[tuple(task["tile"])] = seat,task,time.monotonic()+5
                    if role == "water" and task.get("line"):
                        memory = ("water", seat, None)
                    elif role in ("water","harvest") and task["owner"] != seat:
                        memory = ("relay", seat, task["owner"])
                self.save(finish=(seat, result), memory=memory, event=event)
                continue
            try:
                result = future.result()
            except (OSError, HTTPException, ValueError, KeyError, RuntimeError) as exc:
                raise _Stopped(f"{seat.upper()} {LABEL[role]}已中断，请接管。{exc}") from exc
            if role in SOCIAL or role == "free":
                if (task.get("angler") or task.get("guest")) and result.get("unsent"):
                    self.left[seat] += 1
                if result["status"] == "unknown":
                    self.stop_seat(seat, review=True)
                if role not in ("free", "greet"):
                    self.await_farm[seat] = None
                memory = None
                if result["status"] == "done" and (role == "greet" and task.get("target")=="一起浇水"
                        or role == "follow" and result.get("visited") in farm_ledger.WALK_PLACES):
                    memory = (role, seat, None)
                event = None
                if result["status"] == "done" and role=="follow" and result.get("fished") is True:
                    since = task.get("rain_since")
                    event = farm_events.Event("rainfish" if since is not None else "cast",seat,since)
                    if memory is None:
                        memory = ("cast",seat,None)
                if result["status"]=="done" and role=="greet" and task.get("guest"):
                    event = farm_events.Event("welcome",seat,task["since"],other=task["guest"])
                self.save(finish=(seat, result["status"]), visited=result.get("visited"), memory=memory,event=event)
                if role == "free":
                    self.report(seat.upper() + " " + result["text"])
                elif event and event.code=="welcome":
                    self.moment(seat,"welcome",f"见到 {crew.SEATS[task['guest']]}，挥手欢迎老朋友回来。")
                elif role=="greet" and task.get("target")=="收获碰头" and result["status"]=="done":
                    self.cooperation_note(seat,role,"和浇水那天一样，又在这一垄碰头了。")
                elif role=="greet" and task.get("target")=="田边招呼" and result["status"]=="done":
                    self.cooperation_note(seat,role,"看见你路过，抬头打了个招呼。")
                elif role == "greet" and result["status"] == "done":
                    note = ("在岸边朝正在拉鱼的" + crew.SEATS[task["angler"]] + "挥了挥手。"
                            if task.get("angler") else "一起浇完了，在田里碰头打了个招呼。")
                    self.cooperation_note(seat, role, note)
                else:
                    self.cooperation_note(seat, role, result["text"])
                continue
            if role == "ship" and result == 0:
                self.remaining["ship"] += self.shipping
                self.bin_blocked.add(seat)
                self.save(finish=(seat, "no_path"))
                self.report(seat.upper() + " 无路到出货箱，背包已核对未变，今天该席不再尝试出货。可在停止农活后选该席查看「开路」。")
                continue
            if role == "visit" and not result:
                self.save(finish=(seat, "skipped"))
                self.report(f"{seat.upper()} 未遇到指定村民，今天不再走访。")
                continue
            if role == "mine":
                self.trips.discard(seat)
            self.counts[seat][role] += result if role == "ship" else 1
            if result == "gift":
                self.counts[seat]["gift"] += 1
            self.save(finish=(seat, "gift" if result=="gift" else "done"))
            self.report(f"{seat.upper()} 已核实" + _summary(self.counts[seat]))

    def finish_field(self, seat, task, result):
        op = task["action"]
        line = seat.upper() + " " + _label(task)
        if task["owner"] != seat:
            line += " 接力 " + task["owner"].upper()
        if result == "deferred":
            key = _key(task)
            if op == "travel":
                self.trips.discard(seat)
            else:
                self.left[seat] += 1
                if key in self.handoffs:
                    # 已有原单的格子继续保留原单，只释放尚未派出的接力。
                    self.transferred.discard(key)
                else:
                    self.seen.discard(key)
            self.report(line + " 尚未派出，等房主恢复操作后重新安排。")
            return
        if op == "harvest" and result != "done":
            self.seen.add(("sow", tuple(task["tile"])))
        if result == "superseded":
            self.left[seat] += 1
            self.report(line + " 派出前已无需处理，保留次数。")
            return
        if result == "skipped":
            self.report(line + " 无需处理，完成 0 格")
            return
        if result == "remaining":
            self.report(line + " 确认仍待处理，交由有余量的队友复核。")
            return
        if op == "sow" and result == "done" and self.grant["options"]["strategy"] == "community":
            product = farm_growing.PRODUCTS[task["id"]]
            if self.sown[product] and not task["planted"]:
                self.replants[product] += 1
            self.sown[product] += 1
        if op == "buy" and result == "done":
            self.budget -= task["price"] * task["qty"]
        if result == "done":
            if op == "water" and task.get("line"):
                if seat not in self.watered_together:
                    self.cooperation_note(seat, "water", "从另一头加入，已浇好第一格。")
                self.watered_together[seat] = task["line"], time.monotonic() + 12
            elif op in ("water", "sow", "harvest", "till") and not task.get("plant"):
                self.recent_work[seat] = time.monotonic() + 4
            if op != "travel":
                self.counts[seat][op] += 1
            self.report(line + " 已核实")
        else:
            self.missed[seat] += 1
            if result == "no_path":
                self.blocked.add(_key(task))
                self.last_issue[seat] = f"{_label(task)} 无路可走，本轮跳过"
            else:
                self.last_issue[seat] = _label(task) + " 未确认，今天跳过"
            self.report(seat.upper() + " " + self.last_issue[seat] + "，请核对游戏。")
            if result == "unknown" or op == "travel":
                self.stop_seat(seat, review=result == "unknown")

    def confirm_plant(self, seat, task):
        if task["action"]=="water":
            return farm_events.Event("row",seat,plants=task["plants"])
        since = task["since"]
        self.past.today.add("picked")
        self.picked_meeting = seat,task["plants"],time.monotonic()+15
        self.moment(seat,"picked",f"第 {since+1} 天一起浇的那一垄，今天又一起收了庄稼。")
        return farm_events.Event("picked",seat,since)

    def check_plants(self, frame):
        now = time.monotonic()
        for tile,(seat,task,deadline) in list(self.await_plants.items()):
            if now>=deadline:
                del self.await_plants[tile]
            elif frame["control"]["native"]["farmUpdated"]>task["survey"]:
                if farm_events.field_confirmed(frame,task):
                    del self.await_plants[tile]
                    self.save(event=self.confirm_plant(seat,task))
                elif farm_events.plants(frame).get(tile) not in (None,task["plant"]):
                    del self.await_plants[tile]

    def goodnight(self, seat):
        self.clear_advice()
        self.moment(seat, "night", "晚安，明天见。")

    def moment(self, seat, code, note):
        self.cooperation_note(seat,"memory",note)
        # 普通回忆不覆盖 F4、缺水、求助等即时反馈。
        if self.advice_marker and (code!="picked" or self.advice_marker[2] is not None):
            return
        try:
            path = show_advice(self.session,self.grant["id"],seat,code)
            self.advice_marker = path,time.monotonic()+6,None,None
        except (OSError,ValueError) as exc:
            self.report(f"主屏提示未送达，请看队友动态。{exc}")

    def gate_ready(self, frame, seat):
        previous = self.gate_wait.get(seat)
        current = _gate(_seat(frame, seat))
        if not current or previous and current["stamp"] <= previous["stamp"]:
            return previous is None
        if current["reason"]:
            self.gate_wait[seat] = current
            if not previous or previous["reason"] != current["reason"]:
                self.save()
                self.report(current["reason"] + "。先等候，请房主留出一条路。")
            return False
        if previous:
            # 通路和田况分别采样。等到开路后的田况再决定做什么，绝不重发旧任务。
            if (current["gate"] != previous["gate"] or current["farm"] <= previous["farm"]
                    or current["farm"] < current["stamp"]):
                return False
            del self.gate_wait[seat]
            if self.gate_requests.pop(seat, None) == tuple(current["gate"]):
                self.route_reply(seat, "gate")
            else:
                self.save()
            self.report(seat.upper() + " 小屋出口已通，按最新田况重新安排。")
        return True

    def paths_ready(self, frame):
        current = frame["routine"].get("paths")
        if not farm_schedule.paths_current(frame):
            return False
        if current is None:
            return not self.grant.get("survey") and self.paths is None
        return (self.paths is None or current == self.paths or current["updated"] > self.paths["updated"])

    def free_action(self, seat, key, choice, text, *, line=None, shore=None, meeting=None, check=None, face=None):
        from farm_permissions import execute

        frame = self.live(seat)
        row = _seat(frame, seat)
        moves = crew.idle_options(frame, row)
        if shore and (not self.rain_time(frame) or row["tile"] != list(shore)
                      or not self.paths_ready(frame) or farm_together.shore(frame, row, ()) != shore):
            return dict(status="cancelled", text="天气或岸边站位已变，没有下竿。")
        if (not _available(frame) or not self.paths_ready(frame) or not grant_ready(row)
                or key != crew._decision_key(frame, row) or choice not in moves
                or check and not check(frame,row)
                or line and not farm_together.meet(frame, row, line)
                or meeting and (not self.rain_time(frame) or not farm_together.shore_meeting(
                    frame, seat, meeting[0], meeting[1], self.grant["actors"], self.manual, meeting[2]))):
            return dict(status="cancelled", text="现场变化，已跳过空闲活动。", unsent=True)
        tool, args = moves[choice]
        if tool == "say":
            args = {"text": text}

        def current():
            # 已提交的一步等原单返回。新的呼叫由调度循环接手，避免撤销队友的动作。
            return _available(self.live(seat))

        receipt = {}
        _, ok = execute(seat, tool, args, expected=row, current=current, team=self.manual, receipt=receipt, face=face)
        if not ok:
            if receipt.get("status") in ("blocked", "rejected", "cancelled") and not receipt.get("unknown"):
                return dict(status=receipt["status"], text="未完成空闲活动，按最新田况继续。")
            return dict(status="unknown", text="空闲活动未核实，已停止该席今天的农活，请核对。")
        return dict(status="done", text="在农场水边钓完一竿。" if shore else "已完成空闲活动。")

    def ask_idle(self, seat, frame, choices, invitation=None):
        marker = "recall:"+seat
        if (invitation is None and self.grant["options"]["recall"] and marker not in self.assigned
                and "say" in choices):
            memory = farm_events.recall(self.day,self.grant["actors"],seat)
            if memory:
                self.assigned.add(marker)
                invitation = (f"你记得{memory}。可以用 say 随口跟房主聊一句这件往事，也可以选其他活动或等待。"
                              "不编造姓名、日期或其他经历，不许诺新的任务。")
        self.free_left[seat] -= 1
        self.idle_after[seat] = time.monotonic() + 30
        self.save()
        working = Counter(t["action"] for _, t in self.active.values())
        finished = sum(self.counts.values(), Counter())
        ask = partial(farm_schedule.idle_choice, choices=tuple(choices), clock=frame["time"],
                      working=working, finished=finished, invitation=invitation)
        return farm_schedule.propose(ask, seat)

    def outing_note(self, note):
        self.outing_log.append(note)
        self.publish("outing", f"第 {self.day+1} 天 · 结伴出游", "\n".join(self.outing_log))

    def cooperation_note(self, seat, role, note):
        kind = {"water":"一起浇水", "advice":"需要帮忙", "clear":"通路恢复", "memory":"共同回忆"}.get(role) or SOCIAL[role]
        who = f"{seat.upper()} {crew.SEATS[seat]}" if seat else "F4"
        line = f"{who} · {kind}  {note}"
        self.cooperation_log = [*self.cooperation_log[-5:], line]
        self.publish("cooperation", f"第 {self.day+1} 天 · 队友动态", "\n".join(self.cooperation_log))

    def finish_outing(self, future, pair):
        status = dict.fromkeys(pair, "unknown") if future.cancelled() else future.result()
        destination = self.active[pair[0]][1]["destination"]
        together = all(status[s] == "done" for s in pair)
        for s in pair:
            del self.active[s]
            if status[s] == "unknown":
                self.stop_seat(s, review=True)
            elif status[s] == "cancelled":
                self.left[s] += 1
            self.await_farm[s] = None
            self.save(finish=(s, status[s]), memory=(destination,*pair) if together and s == pair[-1] else None)
        if together:
            self.outing_note("两人已会合，都已回到农场的出发格。")
        else:
            labels = {"unknown":"行程未核实，请接管", "returned":"已独自返回农场",
                      "done":"已会合并返回农场", "blocked":"未能到达", "cancelled":"未出发"}
            self.outing_note("，".join(s.upper() + " " + labels[status[s]] for s in pair) + "。")

    def outing_time(self, pool, frame, idle, now):
        # 仅暂缓这两席的普通空闲建议。农活、求助和蟹笼在本轮已优先分配。
        invite = self.invite
        if not invite and "outing" in self.assigned:
            return ()
        keys = {s:crew._decision_key(frame, row) for s, row in idle.items()
                if s not in self.idle_pending and farm_outing.can_leave(frame, row)}
        if not invite:
            seats = [s for s in keys if self.free_left[s] and now >= self.idle_after.get(s, 0)]
            if farm_memories.rain(frame) and frame["time"] < 1800:
                # 雨天没活时也能在中午出门。先在农场集合，再决定双方是否愿意出游。
                available = [s for s,row in idle.items() if self.free_left[s] and s not in self.idle_pending
                             and (s in seats or self.can_step_out(s,row))]
                if frame["time"] < 1200 and len(available) >= 2:
                    return tuple(available)
                if len(seats) < 2 <= len(available) and frame["time"] >= 1200:
                    for s in [s for s in available if s not in seats][:2-len(seats)]:
                        self.step_out(pool, s)
                    return tuple(available)
            if len(seats) < 2:
                # 先干完活的一席保留最后一次询问，直到同伴有空或过了出发时间。
                possible = [s for s in self.team if self.free_left[s] and self.left[s]]
                if frame["time"] < 1800 and len(possible) >= 2:
                    return tuple(s for s in possible if self.free_left[s] == 1 and s not in self.idle_pending)
                return ()
            pair = self.memories.choose(seats, self.day - self.plan["day"])
            self.assigned.add("outing")
            self.invite = invite = farm_outing.Invitation({s:keys[s] for s in pair}, now + 90)
            self.memories.prepare(invite, frame)
            self.report(pair[0].upper() + " 正在考虑是否邀请同伴出游。")
        else:
            pair = tuple(invite.keys)
            leader, guest = (s.upper() for s in pair)
            # 短暂的令牌续签会使席位缺席一轮计划。只等原人原地的新授权，不延长邀约。
            renewing = [s for s in pair if s not in keys and s not in self.active
                        and _renewing(frame, s) and _seat(frame,s)["grants"].get("travel")]
            if (renewing and frame["time"] < 1800 and now < invite.deadline
                    and all((s in renewing or s in keys)
                            and crew._decision_key(frame, _seat(frame,s)) == invite.keys[s] for s in pair)):
                return pair
            if now >= invite.deadline or any(keys.get(s) != key for s, key in invite.keys.items()):
                self.invite = None
                self.outing_note(f"{leader} 和 {guest} 的出游条件已变化或回复超时，已取消。")
                return pair
            if not invite.reply.done():
                return pair
            self.invite = None
            try:
                answer = invite.reply.result()
            except (OSError, HTTPException, TimeoutExpired, ValueError, RuntimeError, TypeError, KeyError, SystemExit):
                self.outing_note("没有收到有效答复，已取消出游。")
                return pair
            if not answer:
                self.outing_note(f"{guest} 婉拒了邀请。" if invite.destination else f"{leader} 决定留在农场。")
                return pair
            if answer[0] not in invite.question()[1]:
                self.outing_note("答复与邀请不符，已取消出游。")
                return pair
            if answer[0] in ("invite:Saloon", "join:Saloon") and not farm_memories.saloon_open(frame):
                self.outing_note("酒吧避雨条件已变化，已取消出游。")
                return pair
            if invite.destination:
                target = farm_outing.PLACES[invite.destination]
                task = dict(action="outing", target=target, destination=invite.destination, pair=pair, updates=SimpleQueue())
                for s in pair:
                    self.left[s] -= 1
                for s in pair:
                    self.save(start=(s, task))
                # 两个席位共用一份行程，第三席仍可接单。
                future = pool.submit(farm_outing.travel, invite, self.live, self.manual, task["updates"].put)
                for s in pair:
                    self.active[s] = future, task
                self.outing_note(f"{guest} 应邀，两人准备出发。")
                return pair
            invite.destination = answer[0].split(":", 1)[1]
            self.invite = invite
            self.outing_note(f"{leader} 邀请 {guest} 一起去{farm_outing.PLACES[invite.destination]}。")
        seat, choices, question = invite.question()
        invite.reply = self.ask_idle(seat, frame, choices, question)
        return pair

    def rain_time(self, frame):
        return (self.grant["options"]["fish_along"] and 900 <= frame["time"] < 1800
                and farm_memories.rain(frame))

    def can_step_out(self, seat, row):
        world = row.get("world") or {}
        return (seat not in self.trips and row.get("map") == world.get("home")
                and row["grants"].get("travel") and farm_arrival._tile(world.get("farmGate")))

    def step_out(self, pool, seat, *, follow=False):
        self.trips.add(seat)
        task = dict(action="travel", owner=seat, tile=None)
        self.launch(pool, seat, dict(task, following=follow), self.perform, seat, task)

    def rain_fish(self, seat, origin, spot, requests):
        frame = self.live(seat)
        row = _seat(frame, seat)
        if (not _available(frame) or not self.rain_time(frame) or not self.paths_ready(frame)
                or crew.activity_key(row) != crew.activity_key(origin) or not grant_ready(row)
                or "fish" not in crew.idle_options(frame, row) or spot not in farm_schedule.region(frame,row)[0]
                or list(spot) not in frame["routine"]["paths"].get("shores", [])
                or (crew._tickets(frame), self.company(frame, "follow")) != requests):
            return dict(status="cancelled", text="岸边条件有变化，已留在原地。")
        if row["tile"] != list(spot):
            client = Gateway()
            job = client.submit(seat, "walk", list(spot), expected=row, team=self.manual)
            result = client.wait(job, timeout=65, stop=self.stop.is_set)
            if result["status"] != "completed":
                if result["status"] in ("blocked","cancelled","rejected") and not result.get("unknown"):
                    return dict(status=result["status"], text="这次没能走到水边。")
                return dict(status="unknown", text="去水边的路程未核实，请接管。")
            frame = self.live(seat)
            row = _seat(frame, seat)
            if (row["map"] != "Farm" or row["tile"] != list(spot) or row["sample"] <= origin["sample"]
                    or row["nextSeq"] != job["seq"] + 1):
                return dict(status="unknown", text="到岸位置未核实，请接管。")
            if (crew._tickets(frame), self.company(frame, "follow")) != requests:
                return dict(status="cancelled", text="收到新请求，没有下竿。")
        return self.free_action(seat, crew._decision_key(frame,row), "fish", "", shore=spot)

    def welcome(self, seat, guest, origin, spot):
        actors = self.grant["actors"]
        def together(frame,row):
            return farm_reunion.meeting(frame,seat,guest,actors,self.manual)

        frame = self.live(seat)
        row = _seat(frame,seat)
        if not _available(frame) or crew.activity_key(row)!=crew.activity_key(origin):
            return dict(status="cancelled",unsent=True,text="工作有变化，先不打招呼。")
        if spot:
            if not self.paths_ready(frame) or farm_reunion.approach(frame,seat,guest,actors,self.manual)!=spot:
                return dict(status="cancelled",unsent=True,text="站位有变化，留在原地。")
            client = Gateway()
            job = client.submit(seat,"walk",list(spot),expected=row,team=self.manual)
            result = client.wait(job,timeout=15,stop=self.stop.is_set)
            if result["status"]!="completed":
                if result["status"] in ("blocked","cancelled","rejected") and not result.get("unknown"):
                    return dict(status=result["status"],text="没能走到同伴身边。")
                return dict(status="unknown",text="走近同伴的结果未核实，请接管。")
            frame = self.live(seat)
            row = _seat(frame,seat)
            if (row["tile"]!=list(spot) or row["map"]!="Farm" or row["sample"]<=origin["sample"]
                    or row["nextSeq"]!=job["seq"]+1):
                return dict(status="unknown",text="碰头地点未核实，请接管。")
        result = self.free_action(seat,crew._decision_key(frame,row),"emote:hi","",check=together,face=guest)
        if spot:
            result.pop("unsent",None)
        return result

    def reunite(self, pool, frame, plans):
        if (not self.reunions or "welcome" in self.past.today or "welcome" in self.assigned
                or self.invite or self.pick_wait or self.rain_offer):
            return
        busy = {t.get("owner") for _,t in self.active.values()}
        for seat,guest,since in self.reunions:
            if self.left[seat]<=0 or any(s in busy or s in self.active or s in self.idle_pending or
                    s in self.route_wait or plans.get(s)!=[] for s in (seat,guest)):
                continue
            args = frame,seat,guest,self.grant["actors"],self.manual
            spot = None
            if not farm_reunion.meeting(*args):
                spot = farm_reunion.approach(*args)
                if not spot or any(t.get("tile")==list(spot) for _,t in self.active.values()):
                    continue
            self.assigned.add("welcome")
            self.left[seat] -= 1
            task = dict(action="greet",target="久别重逢",guest=guest,since=since)
            self.launch(pool,seat,task,self.welcome,seat,guest,_seat(frame,seat),spot)
            return

    def rain_invitation(self, frame, idle, now):
        if self.rain_offer:
            seat,since,until = self.rain_offer
            if now<until and seat in idle and self.rain_time(frame) and not farm_together._called(frame):
                idle.pop(seat)
            else:
                self.rain_offer = None
            return
        if (not self.past.casts or not self.rain_time(frame) or "rain" in self.past.today
                or self.advice_marker or self.invite or farm_together._called(frame)
                or (frame.get("host") or {}).get("map")!="Farm"):
            return
        for seat,since in self.past.casts.items():
            row = idle.get(seat)
            if (row and seat not in self.idle_pending and row["map"]=="Farm" and row["grants"].get("walk")
                    and row["grants"].get("travel") and farm_follow._rod(row)):
                self.rain_offer = seat,since,now+20
                idle.pop(seat)
                self.past.today.add("rain")
                self.save(event=farm_events.Event("rain",seat,since))
                self.moment(seat,"rain",f"还记得第 {since+1} 天吗？又下雨了，要不要一起钓鱼？按 F4 同行。")
                return

    def wave_at_angler(self, pool, frame, seat, row):
        if ("greet:shore" in self.assigned or not self.grant["options"]["together"]
                or not self.rain_time(frame) or self.left[seat] <= 0):
            return False
        for angler, (fishing, task) in self.active.items():
            if task["action"] != "rain_fish" or fishing.done():
                continue
            spot = task["tile"]
            request = farm_together.shore_meeting(frame, seat, angler, spot, self.grant["actors"], self.manual)
            if request:
                self.assigned.add("greet:shore")
                self.left[seat] -= 1
                self.launch(pool, seat, dict(action="greet", target="岸边碰头", angler=angler),
                            self.free_action, seat, crew._decision_key(frame, row), "emote:hi", "",
                            meeting=(angler, spot, request), face=angler)
                return True
        return False

    def free_time(self, pool, frame, plans):
        # 先排完当下能做的工作。模型等待不占用席位，也不占用游戏动作线程。
        now = time.monotonic()
        owners = {t.get("owner") for _, t in self.active.values()}
        owners.update(t["guest"] for _,t in self.active.values() if t.get("guest"))
        if self.pick_wait:
            owners.add(self.pick_wait[0])
        idle = {s:_seat(frame, s) for s in self.team if s in plans and not plans[s]
                and s not in self.active and s not in owners and self.left[s] > 0
                and s not in self.route_wait and s not in self.await_farm}
        self.rain_invitation(frame,idle,now)
        pair = self.outing_time(pool, frame, idle, now) if self.grant["options"]["explore"] else ()
        reserved = {tuple(t["tile"]) for _, t in self.active.values() if t.get("tile")}
        for _, task in self.active.values():
            if task["action"] == "pot" and task["ticket"]["at"]["map"] == "Farm":
                at = task["ticket"]["at"]
                reserved.add((at["x"], at["y"]))
        for seat in self.team:
            row = idle.get(seat)
            may_fish = (row and self.rain_time(frame) and "rain_fish:"+seat not in self.assigned
                        and (seat not in pair or frame["time"] < 1200 and self.left[seat] > 1)
                        and seat not in self.active and seat not in self.idle_pending)
            if (may_fish and self.can_step_out(seat, row) and farm_follow._rod(row)
                    and (frame["routine"].get("paths") or {}).get("shores")):
                self.step_out(pool, seat)
                continue
            if (may_fish and "fish" in crew.idle_options(frame, row)
                    and (spot := farm_together.shore(frame, row, reserved))
                    and (list(spot) == row["tile"] or row["grants"].get("walk"))):
                self.assigned.add("rain_fish:"+seat)
                reserved.add(spot)
                self.left[seat] -= 1
                task = dict(action="rain_fish", tile=list(spot))
                self.launch(pool, seat, task, self.rain_fish, seat, row, spot,
                            (crew._tickets(frame), self.company(frame,"follow")))
                self.cooperation_note(seat, "rain_fish", "农活忙完了，去农场水边钓一竿。")
                continue
            if seat in pair:
                continue
            pending = self.idle_pending.get(seat)
            if row and not pending and seat not in self.active and self.wave_at_angler(pool, frame, seat, row):
                continue
            if not pending and (not self.free_left[seat] or now < self.idle_after.get(seat, 0)):
                continue
            if pending and not row and seat not in self.active and _renewing(frame, seat):
                continue
            choices = crew.idle_options(frame, row) if row else {}
            # 等待期间按席处理改派。接单时再冻结当前工单，防止提交前发生变化。
            key = crew.activity_key(row) if choices else None
            if pending:
                before, reply = pending
                if not reply.done():
                    if before != key:
                        self.idle_pending[seat] = (None, reply)
                    continue
                del self.idle_pending[seat]
                if not key or key != before:
                    continue
                try:
                    result = reply.result()
                except (OSError, HTTPException, TimeoutExpired, ValueError, RuntimeError, TypeError, KeyError, SystemExit):
                    self.report(seat.upper() + " 空闲建议无效或模型不可用，继续待命。")
                    continue
                if not result or result[0] not in choices:
                    continue
                choice, text = result
                label = {"emote":"表情", "say":"发言", "fish":"钓鱼", "walk":"散步"}[choice.split(":")[0]]
                task = dict(action="free", target=label)
                if choices[choice][0] == "walk_to":
                    point = choices[choice][1]
                    tile = point["x"], point["y"]
                    if tile in reserved:
                        continue
                    task["tile"] = list(tile)
                    reserved.add(tile)
                self.left[seat] -= 1
                self.launch(pool, seat, task, self.free_action, seat, crew._decision_key(frame, row), choice, text)
                self.report(f"{seat.upper()} 空闲时{label}，本轮还可问模型 {self.free_left[seat]} 次。")
            elif key:
                self.idle_pending[seat] = (key, self.ask_idle(seat, frame, choices))
                self.report(f"{seat.upper()} 正在询问空闲活动，本轮剩 {self.free_left[seat]} 次。")

    def company(self, frame, kind):
        signals = frame.get("company")
        ticket = signals.get(kind) if isinstance(signals, dict) else None
        if farm_follow._valid(ticket) and ticket != self.grant["company"].get(kind):
            return ticket

    def clear_walk_notice(self):
        if self.follow_marker:
            try:
                self.follow_marker.unlink(missing_ok=True)
            except OSError as exc:
                self.report(f"未能清理已失效的同行提示。{exc}")
        self.follow_notice = self.follow_marker = None

    def waiting_for_walk(self, ticket, host):
        target = ticket.get("to")
        selected = [s for s in self.team if target in ("auto", s)]
        if not self.grant["options"]["together"]:
            code, reason = "off", "本轮未开启同行。请在新日程勾选「一起浇水和 F4 同行」。"
        elif not selected:
            who = target.upper() if target in ("p2","p3","p4") else "这个席位"
            code, reason = "seat", f"本轮未选择 {who}，请点名已选助手。"
        elif all(s in self.needs_review for s in selected):
            code, reason = "review", "有未核实的动作，请先核对助手位置和日程账本。"
        elif not any(self.left[s] or s in self.walk_held for s in selected if s not in self.needs_review):
            code, reason = "limit", "今天的行动次数已用完。新日程可以给 F4 预留一次。"
        elif host.get("map") not in farm_follow.PLACES:
            code, reason = "map", "这里暂不支持同行，回到农场或公共地图后再接单。"
        elif all(s in self.gate_wait for s in selected):
            code, reason = "gate", "小屋门口被挡住了，清出通路后再接单。"
        else:
            code, reason = "busy", "等助手空闲并回到农场后接单，再按 F4 可撤回。"
        if self.follow_notice == (ticket["id"], code):
            return
        self.clear_walk_notice()
        self.follow_notice = ticket["id"], code
        try:
            self.follow_marker = farm_follow.wait_hint(ticket, code)
        except OSError as exc:
            self.report(f"游戏内的同行提示未送达，请看队友动态。{exc}")
        self.cooperation_note(selected[0] if len(selected)==1 else None, "follow", reason)

    def clear_advice(self):
        if self.advice_marker:
            try:
                self.advice_marker[0].unlink(missing_ok=True)
            except OSError as exc:
                self.report(f"队友提示未清理，将自动过期。{exc}")
            self.advice_marker = None

    def advise(self, seat, code, ticket=None):
        reply = code in ("gate_ok", "path_ok")
        self.clear_advice()
        now = time.monotonic()
        self.next_advice = now + 20
        try:
            path = show_advice(self.session, self.grant["id"], seat, code, ticket)
            # 回话可伴随重新开工，原求助则在该席下一张单启动时撤回。
            self.advice_marker = path, now + 6, None if reply else seat, ticket
        except (ValueError, OSError) as exc:
            self.report(f"主屏提示未送达，请看队友动态。{exc}")
        if reply:
            self.cooperation_note(seat, "clear", "路通了，谢谢帮忙！" if code == "gate_ok" else "我又能走到田里了！")
            return
        if code == "door":
            self.cooperation_note(seat, "follow", "我在门外等你，90 秒内出来就继续走。")
            return
        messages = {"water":"我的水壶空了，还有地没浇完。", "energy":"我体力不够了，得歇一歇。",
                    "bag":"我的背包满了，还有作物没收。", "path":"剩下的地块我走不过去，能帮我留条路吗？",
                    "gate":"小屋门口堵住了，能帮我挪开吗？"}
        self.assigned.add(f"advice:{seat}:{code}")
        self.cooperation_note(seat, "advice", messages[code])
        self.save()

    def route_reply(self, seat, kind):
        self.save(memory=(kind, seat, None))
        self.advise(seat, kind + "_ok")

    def check_routes(self, frame, crops, workers):
        # 作物被别人处理、接力或原任务消失均不等于走得通。只认较新的测绘和同一格原需求。
        if not self.path_requests or not self.paths:
            return
        live = farm_schedule._tiles(crops, self.plots)
        for seat, (stamp, targets) in list(self.path_requests.items()):
            worker = workers.get(seat)
            if not worker or worker.get("region") is None or self.paths["updated"] <= stamp:
                continue
            pending = {tile:op for tile,op in targets.items() if live.get(tile) == (seat,op)}
            if any(farm_schedule.can_work(worker, tile) for tile in pending):
                del self.path_requests[seat]
                self.route_reply(seat, "path")
            elif pending:
                self.path_requests[seat] = self.paths["updated"], pending
            else:
                del self.path_requests[seat]

    def field_advice(self, frame, crops, workers, plans):
        if not crops or time.monotonic() < self.next_advice:
            return
        busy = {task.get("owner") for _,task in self.active.values()}
        for s in self.team:
            if (not self.left[s] or plans.get(s) or s in self.active or s in busy or s in self.await_farm
                    or s in self.needs_review or s in self.thinking or s in self.idle_pending):
                continue
            worker = workers.get(s)
            source = farm_growing._point((worker or {}).get("refill"))
            refill = (self.grant["options"]["refill"] and self.left[s] >= 2 and ("refill",s) not in self.seen
                      and source is not None and farm_schedule.can_work(worker, source))
            code = farm_advice.reason(frame, s, crops, self.plots, worker,
                                      gate=self.gate_wait.get(s), refill=refill)
            if code and f"advice:{s}:{code}" not in self.assigned:
                if code == "gate":
                    self.gate_requests[s] = tuple(self.gate_wait[s]["gate"])
                elif code == "path" and self.paths:
                    targets = {tile:op for tile,(owner,op) in farm_schedule._tiles(crops, self.plots).items()
                               if owner == s and not farm_schedule.can_work(worker, tile)}
                    self.path_requests[s] = self.paths["updated"], targets
                self.advise(s, code)
                return

    def companions(self, pool, frame, workers):
        ticket = self.company(frame, "follow")
        if self.follow_notice and (not ticket or ticket["id"] != self.follow_notice[0]):
            self.clear_walk_notice()
        host = frame.get("host") or {}
        inside = ticket["id"] if ticket and host.get("map") in farm_follow.OUTSIDE else None
        if self.advice_marker:
            _, until, sender, request = self.advice_marker
            if (time.monotonic() >= until or (request and (request != inside or sender not in self.active))
                    or (not request and sender in self.active)):
                self.clear_advice()
        while not self.door_notes.empty():
            sender, request = self.door_notes.get_nowait()
            if request == inside and sender in self.active:
                self.advise(sender, "door", request)
        if not self.grant["options"]["together"]:
            if ticket:
                self.waiting_for_walk(ticket, host)
            return
        point = host.get("x"), host.get("y")
        previous = self.last_host
        self.last_host = point if host.get("map") == "Farm" and farm_arrival._tile(point) else None
        busy = {t.get("owner") for _, t in self.active.values()}
        # 等原同行的返程回执，换人也不能让两个助手同时追同一个位置。
        pending = ticket and "follow:"+ticket["id"] not in self.assigned
        if (pending and not any(t["action"] == "follow" or t.get("following") for _, t in self.active.values())
                and host.get("map") in farm_follow.PLACES and farm_arrival._tile(point)):
            candidates = {}
            for s in workers:
                if (not self.left[s] and s not in self.walk_held) or ticket.get("to") not in (s,"auto") or s in busy:
                    continue
                row = _seat(frame,s)
                if (row["map"] == "Farm" and farm_arrival._tile(row["tile"])
                        and row["grants"].get("walk") and row["grants"].get("travel")):
                    x, y = row["tile"]
                    distance = abs(x-point[0])+abs(y-point[1]) if host["map"] == "Farm" else 0
                    candidates[s] = distance, -self.left[s], s
                elif self.can_step_out(s, row):
                    candidates[s] = 1000, -self.left[s], s
            if candidates:
                offer = self.rain_offer
                offered = offer and offer[0] in candidates and time.monotonic()<offer[2] and self.rain_time(frame)
                seat = offer[0] if offered else min(candidates,key=candidates.get)
                if _view(frame,seat)["map"] != "Farm":
                    self.step_out(pool, seat, follow=True)
                    del workers[seat]
                    self.cooperation_note(seat, "follow", "从小屋出来找你。")
                    return
                follow = farm_follow.Follow(seat, ticket, _seat(frame, seat))
                self.clear_walk_notice()
                self.assigned.add("follow:"+ticket["id"])
                if seat in self.walk_held:
                    self.walk_held.remove(seat)
                else:
                    self.left[seat] -= 1
                self.rain_offer = None
                self.launch(pool, seat, dict(action="follow", target="房主", rain_since=offer[1] if offered else None), follow.run,
                            partial(self.live,seat), self.manual,
                            on_wait=partial(self.door_notes.put,(seat,ticket["id"])),
                            fish=self.grant["options"]["fish_along"], report=self.report)
                self.cooperation_note(seat, "follow", "出发找你，按 F4 结束同行。")
                del workers[seat]
        if pending and "follow:"+ticket["id"] not in self.assigned:
            self.waiting_for_walk(ticket, host)
        if self.picked_meeting:
            seat,line,expires = self.picked_meeting
            if time.monotonic()>=expires:
                self.picked_meeting = None
            elif seat in workers and seat not in busy and not pending:
                row = _seat(frame,seat)
                check = partial(farm_together.picked_near,line)
                moves = crew.idle_options(frame,row)
                choice = next((v for v in ("emote:happy","emote:heart","emote:hi") if v in moves),None)
                if choice and check(frame,row):
                    self.picked_meeting = None
                    self.launch(pool,seat,dict(action="greet",target="收获碰头"),self.free_action,
                                seat,crew._decision_key(frame,row),choice,"",check=check,face="p1")
                    del workers[seat]
        for seat, (line, expires) in self.watered_together.items():
            if (seat not in workers or seat in busy or "greet:"+seat in self.assigned
                    or time.monotonic() > expires):
                continue
            row = _seat(frame, seat)
            if not farm_together.meet(frame, row, line):
                continue
            options = crew.idle_options(frame, row)
            choice = next((v for v in ("emote:happy","emote:heart","emote:hi") if v in options), None)
            if choice:
                self.assigned.add("greet:"+seat)
                self.launch(pool, seat, dict(action="greet", target="一起浇水"), self.free_action,
                            seat, crew._decision_key(frame, row), choice, "", line=line, face="p1")
                del workers[seat]
        if previous and previous != self.last_host and "greet:passing" not in self.assigned:
            for seat, until in self.recent_work.items():
                if seat not in workers or seat in busy or time.monotonic() >= until:
                    continue
                row = _seat(frame, seat)
                if (farm_together.passing(frame, row) and not farm_together._near(previous, row["tile"])
                        and "emote:hi" in crew.idle_options(frame, row)):
                    self.assigned.add("greet:passing")
                    self.launch(pool, seat, dict(action="greet", target="田边招呼"), self.free_action,
                                seat, crew._decision_key(frame, row), "emote:hi", "",
                                check=farm_together.passing, face="p1")
                    del workers[seat]
                    break

    def pick_together(self, frame, crops, workers):
        if (not self.past.rows or "picked" in self.past.today
                or any(t.get("since") is not None for _,t in self.active.values() if t["action"]=="harvest")
                or any(t["action"]=="harvest" for _,t,_ in self.await_plants.values())):
            return None
        signal = self.company(frame,"harvest")
        if signal:
            # 田况可能比主屏采摘慢一帧。房主已摘的格子不再发给任何人。
            crops[:] = [c for c in crops if (c["x"],c["y"])!=(signal.get("x"),signal.get("y"))]
        if farm_together._called(frame):
            self.pick_wait = None
            return None
        now = time.monotonic()
        if signal or not self.pick_wait and "ripe" not in self.past.today and not self.advice_marker:
            match = farm_events.shared_harvest(frame,self.past,crops,workers,self.plots,self.left,signal)
            if match:
                seat,since,line,target = match
                if signal:
                    self.pick_wait = None
                    return match
                self.pick_wait = seat,{(x,y) for x,y,_ in line},now+12
                self.past.today.add("ripe")
                self.save(event=farm_events.Event("ripe",seat,since))
                self.moment(seat,"ripe","你看，咱俩浇的那一垄，今天能收了！")
        if self.pick_wait:
            seat,tiles,until = self.pick_wait
            if now>=until or signal or (frame.get("host") or {}).get("map")!="Farm":
                self.pick_wait = None
            else:
                crops[:] = [c for c in crops if (c["x"],c["y"]) not in tiles]

    def work(self, pool, frame, models):
        if not self.paths_ready(frame):
            self.stop.wait(POLL)
            return
        self.paths = frame["routine"].get("paths")
        opts = self.grant["options"]
        self.check_plants(frame)
        seats = frame["control"]["native"]["seats"]
        if opts["together"] and (self.roster is None or set(self.roster)!={r.get("farmer") for r in seats.values()}):
            if roster:=farm_reunion.roster(frame):
                self.roster = roster
                self.save(roster=roster)
                self.past.history.setdefault(self.day,set()).update(roster)
                self.reunions = farm_reunion.returning(self.day,self.past.history,self.grant["actors"])
        free = [s for s in self.team if s not in self.active and s not in self.needs_review
                and grant_ready(seats[s]) and self.gate_ready(frame, s)]
        occupied = [task["ticket"] for _, task in self.active.values() if task["action"] == "pot"]
        load = {s: opts["limit"] - self.left[s] for s in free}
        for seat, ticket in self.calls.assign(frame, free, occupied=occupied, load=load):
            at = ticket["at"]
            point = ticket.get("pot", at)
            target = f"{at['map']} [{point['x']}, {point['y']}]"
            role = "pot" if "pot" in ticket else "help"
            self.launch(pool, seat, dict(action=role, target=target, ticket=ticket), farm_arrival.respond,
                        seat, ticket, lambda: not self.closed and not self.stop.is_set(),
                        farm_actions._host, frame, team=self.manual, return_to_farm=True)
            self.cooperation_note(seat, role, "前往蟹笼 " + target if role == "pot" else "前往房主求助点。")
            free.remove(seat)
        # 到场或返程回执可能比田况先到。以回执之后的第一次采样为界。
        updated = frame["control"]["native"]["farmUpdated"]
        for seat, stamp in list(self.await_farm.items()):
            if stamp is None:
                self.await_farm[seat] = updated
            elif updated > stamp:
                del self.await_farm[seat]
        workers = _workers(frame, [s for s in free if s not in self.await_farm])
        self.companions(pool, frame, workers)
        if opts["reserve_walk"]:
            workers = {s:w for s,w in workers.items() if self.left[s] > 0}
        ongoing = {t["action"] for _, t in self.active.values()}
        if self.story:
            self.board = self.current_plan(frame)
        offers = {} if "buy" in ongoing else self.offers(frame, workers)
        crops = _todo(frame, self.seen)
        signal = self.company(frame, "water") if opts["together"] else None
        poured = (signal.get("x"), signal.get("y")) if signal else None
        if poured:
            # 房主按帧上报，田况约每秒刷新。先让过刚浇的格子，不为旧读数预扣次数。
            crops = [c for c in crops if c["harvest"] or (c["x"],c["y"]) != poured]
        self.check_routes(frame, crops, workers)
        picking = self.pick_together(frame,crops,workers)
        obstacles = farm_schedule.obstacles(crops, workers, self.plots)
        for s in workers:
            if self.route_wait.get(s) == obstacles.get(s):
                continue
            if s in obstacles:
                self.route_wait[s] = obstacles[s]
                self.report(obstacles[s] + "通路恢复后会重排剩余农活。")
            else:
                del self.route_wait[s]
                self.report(s.upper() + " 已按最新通路和田况重新排活。")
            self.save()
        pets = _pets(frame, opts["pets"]) and ("pet", ()) not in self.seen
        if models and self.preferences is None and workers and (crops or pets or offers):
            self.preferences = {}
            self.save()
            self.preferences = farm_schedule.prefer(
                workers, crops, plots=self.plots, pets=pets, outings=offers, goal=self.life.get("goal", "balanced"),
                pending=self.thinking,
            )
            if self.thinking:
                self.report("正在询问今日优先项，已回复的助手会先开工。")
            return  # 模型回复后先核实存档、授权、时钟及田况。
        for seat, reply in list(self.thinking.items()):
            if not reply.done():
                workers.pop(seat, None)
                offers.pop(seat, None)
                continue
            del self.thinking[seat]
            self.preferences[seat] = reply.result()
            self.report(seat.upper() + " 今日优先项  " + LABEL.get(self.preferences[seat], "本地安排"))
        if self.thinking and not workers:
            self.stop.wait(POLL)
            return
        preferences = self.preferences
        if self.story:
            preferences = self.local_preferences(offers, pets, workers)
            preferences.update({s:v for s,v in (self.preferences or {}).items() if v != "auto"})
        plans = farm_schedule.plan(
            crops,
            workers,
            plots=self.plots,
            limit=self.left,
            relay=opts["relay"],
            waiting=self.gate_wait,
            pets=pets,
            preferences=preferences,
        )
        # 只转交原席已明确剩余的单格，每次都重新按当前需求、容量与余额选人。
        for key, source in list(self.handoffs.items()):
            if (source["seat"] in self.active or key in self.transferred or updated <= source["farmUpdated"]
                    or key == ("water", poured)):
                continue
            candidates = {s:w for s,w in workers.items() if s != source["seat"] and self.left[s] and not plans[s]}
            fresh = [c for c in frame["routine"]["farm"]["crops"] if (c["x"], c["y"]) == key[1]]
            choices = farm_schedule.plan(fresh, candidates, plots=self.plots, limit=1, relay=True)
            for helper, items in choices.items():
                if items and _key(items[0]) == key:
                    plans[helper] = items
                    break
        paired = None
        if picking and picking[0] in plans:
            owner,since,line,(x,y,plant) = picking
            for choices in plans.values():
                choices[:] = [t for t in choices if t["tile"] != [x,y]]
            plans[owner] = [dict(action="harvest",owner=owner,tile=[x,y],plant=plant,
                                 since=since,plants=line,survey=updated)]
            offers.pop(owner,None)
        if signal:
            paired = farm_together.other_end(frame, signal, crops, workers, self.plots, self.left)
            if paired:
                owner, line = paired
                tile = list(line[-1])
                for choices in plans.values():
                    choices[:] = [t for t in choices if t["tile"] != tile]
                plans[owner] = [dict(action="water", owner=owner, tile=tile)]
                offers.pop(owner, None)
        for seat, choices in plans.items():
            if not choices and (extra := self.extra(frame, seat, workers[seat])):
                choices.append(extra)
        if offers:
            if ((opts["together"] or opts["explore"]) and self.life["goal"] == "balanced"
                    and farm_memories.rain(frame)):
                preferences = dict(preferences or {})
                for seat, tasks in offers.items():
                    if "visit" in tasks and not plans[seat] and preferences.get(seat,"auto") == "auto":
                        preferences[seat] = "visit"
            self.start_outings(pool, offers, plans, preferences)
        _one_grower(plans, opts, busy=bool(ongoing & {"sow","buy","till"}))
        away = self.active
        market = None
        for seat, choices in plans.items():
            if seat in away:
                continue
            if not choices:
                continue
            task = choices[0]
            location = _view(frame, seat)["map"]
            if task["owner"] != seat and location == "Farm" and not self.handoffs.get(_key(task), {}).get("attempted"):
                # 首次代做须拿原席的空闲授权。原席本轮自己动手就会立即收回这份授权。
                owner = task["owner"]
                owner_jobs = plans.get(owner)
                if (owner in away or owner not in workers or _view(frame, owner)["map"] != "Farm"
                        or (owner_jobs and owner_jobs[0]["owner"] == owner)
                        or not _seat(frame, owner)["grants"].get(task["action"])):
                    continue
            if task["action"] == "buy" and location == "Farm":
                if market is None:
                    market = seat, task
                continue
            if location != "Farm":
                if seat in self.trips:
                    self.stop_seat(seat)
                    continue
                task = dict(action="travel", owner=seat, tile=None)
                self.trips.add(seat)
            else:
                self.seen.add(_key(task))
                if _key(task) in self.handoffs:
                    self.transferred.add(_key(task))
                self.left[seat] -= 1
            record = task
            if paired and seat == paired[0] and task["action"] == "water":
                record = dict(task, line=paired[1])
                plants = farm_events.bind_row(frame,paired[1],signal)
                if plants:
                    record.update(plants=plants,plant=plants[-1][2],survey=updated)
                    task = record
            if task["action"] == "sow" and opts["strategy"] == "community":
                product = farm_growing.PRODUCTS[task["id"]]
                record = dict(task, planted=bool(frame["routine"]["farm"]["planted"].get(product)))
            self.launch(pool, seat, record, self.perform, seat, task)
        # 共享钱包，同一轮只让一席进店。购买前按最新田况与余额复核。
        if market and not self.active:
            seat, task = market
            self.seen.add(_key(task))
            self.left[seat] -= 1
            self.launch(pool, seat, task, self.perform, seat, task)
        if not market:
            self.reunite(pool,frame,plans)
        if (opts["free"] or self.rain_time(frame)) and not market:
            self.free_time(pool, frame, plans)
        self.field_advice(frame, crops, workers, plans)
        if (self.await_farm or self.idle_pending or self.invite) and not self.active:
            self.stop.wait(POLL)
            return
        if not self.idle and not self.active:
            remaining = "、".join(
                f"{title} {self.remaining[k]}"
                for k, title in (("ship", "出货"), ("visits", "走访"), ("gifts", "送礼"), ("tickets", "车费"))
                if self.life.get(k)
            )
            self.report(
                "当下无可派任务，等待田况变化或收工。"
                + "  ".join(
                    s.upper()
                    + " "
                    + _summary(c)
                    + (f"（未核实 {self.missed[s]} 项，{self.last_issue[s]}）" if self.missed[s] else "")
                    for s, c in self.counts.items()
                )
                + (f"。整轮剩余额度 {remaining}。" if remaining else "")
                + "".join("\n" + g["reason"] for g in self.gate_wait.values())
                + "".join("\n" + note for note in self.route_wait.values())
                + ("\n"+self.bulletin(frame) if self.story else "")
            )
        self.idle = not self.active
        self.stop.wait(POLL)

    def wait_readings(self):
        if self.lost_at is None:
            self.lost_at = int(time.time()*1000)
            self.read_deadline = time.monotonic()+READ_GRACE
            self.report("农场读数中断，暂缓派单，等待本局的新田况和席位。")
        if time.monotonic() >= self.read_deadline:
            raise _Stopped("未及时收到新的农场读数，已停止派工。请核对账本后重新预览。")
        self.stop.wait(POLL)

    def play(self, days, models):
        totals = {}
        night = Night(allowed=self.team, authorized=self.authorized, summaries=totals,
                      on_goodnight=self.goodnight if self.grant["options"]["together"] else None)
        first = self.day
        prompt = ()
        waiting = None
        bedtime = False
        since_bed = None
        pool = ThreadPoolExecutor(max_workers=len(self.team))
        try:
            while True:
                self.collect()
                try:
                    frame = self.check()
                    control = frame["control"]
                    players = control["players"]
                    phase = (control.get("native") or {}).get("night") or {}
                    day = control.get("day")
                except (_Unavailable, OSError, HTTPException):
                    if not bedtime:
                        self.wait_readings()
                        continue
                    waiting = waiting or time.monotonic()
                    if time.monotonic() - waiting > 30:
                        raise _Stopped("换日时未收到新田况，请核对联机状态。")
                    self.stop.wait(POLL)
                    continue
                host = players.get("p1", {})
                # 换日时桥接收回助手操作权。副屏的提示单独上报，不把旧席位当作就绪。
                prompts = phase.get("prompts") if phase.get("changingDay") and phase.get("day") == day else None
                pending_menus = tuple(
                    s.upper()
                    for s in ("p1", *self.team)
                    if (isinstance(prompts, list) and s in prompts)
                    or players.get(s, {}).get("menu") in ("ShippingMenu", "LevelUpMenu")
                    or (day == self.day + 1 and players.get(s, {}).get("menu") == "DialogueBox")
                )
                if bedtime and pending_menus:
                    if pending_menus != prompt:
                        self.report(
                            "换日等待 "
                            + "、".join(pending_menus)
                            + "。请房主先处理主屏提示。副屏若仍有提示或结算，请逐席确认。"
                        )
                        prompt = pending_menus
                    waiting = waiting or time.monotonic()
                    if time.monotonic() - waiting >= 120:
                        raise _Stopped("仍有换日提示未处理，已停止。请逐席处理后重新预览。")
                    self.stop.wait(POLL)
                    continue
                if prompt:
                    waiting = None
                    prompt = ()
                if since_bed is not None and time.monotonic() - since_bed > 20 and self.day == day:
                    pending = [
                        s.upper()
                        for s in self.team
                        if players.get(s, {}).get("menu") != "ReadyCheckDialog"
                        and (control["native"]["seats"].get(s) or {}).get("sleep") not in ("waiting","day_sync","asleep")
                    ]
                    if pending:
                        self.report("、".join(pending) + " 尚未确认就寝，请核对游戏，必要时接管。")
                        since_bed = None
                if (type(day) is not int or phase.get("day") != day or phase.get("changingDay") is not False
                        or night.busy or not all(s in players for s in ("p1", *self.team))
                        or not all(s in control["native"]["seats"] for s in self.team)):
                    if not night.busy:
                        waiting = waiting or time.monotonic()
                        if time.monotonic() - waiting > 30:
                            raise _Stopped("联机暂停或过场时间过长，请重新核对。")
                    self.stop.wait(POLL)
                    continue
                waiting = None
                if not _view(frame, "p1").get("focused"):
                    raise _Stopped("游戏失去焦点，已停止派工。")
                for s in self.team:
                    actor = _seat(frame, s)
                    if [actor["farmer"], actor["screen"]] != self.grant["actors"][s]:
                        raise _Stopped("助手角色或分屏已更换，请重新授权。")
                if day != self.day:
                    if day != self.day + 1 or not bedtime or frame["control"]["session"] == self.session:
                        raise _Stopped("日期或联机状态异常，已停止派工。")
                    # 只有真的换日才汇总。房主可能在助手收到就寝单之前撤销提前就寝。
                    for count in self.counts.values():
                        self.total.update(count)
                    if day - first >= days:
                        self.complete = True
                        self.publish_journal(control["session"], day)
                        skipped = "、".join(f"{LABEL[op]}{list(pos)}" for op, pos in sorted(self.blocked)[:6])
                        note = f"有 {len(self.blocked)} 格无路可走，包括{skipped}。" if self.blocked else ""
                        return (
                            f"已完成 {day - first} 天，今天不再派工。"
                            + note
                            + (" 合计" + _summary(self.total) if self.total else "")
                            + ("\n" + "\n".join(self.story.lines()) if self.story else "")
                        )
                    self.day = day
                    self.session = None
                if self.session is None:
                    if day == first and control["session"] != self.grant["session"]:
                        raise _Stopped("首日联机已变化，请重新授权。")
                    self.begin_day(frame)
                    bedtime = False
                    since_bed = None
                    self.report(f"农场第 {day+1} 天 · 本轮第 {day - first + 1}/{days} 天")
                if frame["control"]["session"] != self.session:
                    raise _Stopped("本局已变化，旧授权失效。")
                if self.lost_at is not None:
                    # 只续接原日程。原单由回执线程按编号核实，这里从不补投。
                    native = control["native"]
                    if (time.monotonic() >= self.read_deadline
                            or type(native.get("farmUpdated")) is not int or native["farmUpdated"] < self.lost_at
                            or any(native["seats"][s]["updated"] < self.lost_at for s in self.team)
                            or not self.paths_ready(frame)
                            or (frame["routine"].get("paths") or {}).get("started", self.lost_at) < self.lost_at):
                        self.wait_readings()
                        continue
                    self.lost_at = None
                    self.report("农场读数已恢复，已核对授权和席位，按最新田况续作。")
                if bedtime or daily_due(frame):
                    if self.active:
                        self.stop.wait(POLL)
                        continue
                    if not bedtime:
                        totals.update(
                            {
                                s: ("完成" + _summary(self.counts[s]) if self.counts[s] else "今天没有已核实的农活")
                                for s in self.team
                            }
                        )
                        message = "收工，尝试回屋就寝。请房主自行决定就寝时间。"
                        if self.story:
                            self.publish("evening", f"第 {day+1} 天 · 收工小结", self.bulletin(frame), message+"\n")
                            totals.update({s: self.story.diary(s) for s in self.team})
                        else:
                            self.report(message)
                        bedtime = True
                        since_bed = time.monotonic()
                    if (night.handle(frame) is False and _available(frame)
                            and all(_seat(frame,s).get("sleep") == "awake" for s in self.team)):
                        # False 表示没有任何本日就寝预占或已投递单。已派出的收工不倒退。
                        bedtime = self.idle = False
                        since_bed = None
                        totals.clear()
                        message = "房主取消提前就寝，助手尚未接到就寝单，继续今天的日程。"
                        if self.story:
                            self.publish("evening", f"第 {day+1} 天 · 继续日程", message)
                        else:
                            self.report(message)
                    self.stop.wait(POLL)
                    continue
                if (not self.paths_ready(frame) or type(control["native"].get("farmUpdated")) is not int
                        or int(time.time()*1000) - control["native"]["farmUpdated"] > 3000):
                    # 新一天的席位可以先于第一张完整地图到达，等首帧即可。
                    if self.warmup_until is not None:
                        if time.monotonic() >= self.warmup_until:
                            raise _Stopped("未收到当日田况和通路，请核对桥接后重新预览。")
                        self.stop.wait(POLL)
                        continue
                    self.wait_readings()
                    continue
                self.warmup_until = None
                if not _available(frame):
                    self.stop.wait(POLL)
                    continue
                self.work(pool, frame, models)
        finally:
            self.closed = True
            self.clear_walk_notice()
            self.clear_advice()
            if self.active:
                self.stop.set()
                if any(task["action"] == "mine" for _, task in self.active.values()):
                    self.report("分屏停手后怪物仍会攻击，请立即核对矿中助手。")
            night.close()
            pool.shutdown(wait=True, cancel_futures=True)
            try:
                self.collect()
            finally:
                if self.session is not None:
                    self.save(status="completed" if self.complete else "stopped")


def run(
    seats,
    *,
    days=1,
    limit=8,
    relay=False,
    pets=False,
    pots=False,
    free=0,
    recall=False,
    explore=False,
    together=False,
    fish_along=False,
    reserve_walk=False,
    models=False,
    refill=False,
    sow=False,
    gold=0,
    strategy="basic",
    till=False,
    life=None,
    autonomy=None,
    expected=None,
    stop=None,
    report=print,
    report_event=None,
):
    """优先项与空闲活动分别授权。模型只能在本轮本席给出的候选项中选择。"""
    if type(days) is not int or not 1 <= days <= 28 or type(models) is not bool:
        raise ValueError("请选择 1 至 28 个农场日。")
    options = _options(seats, limit, relay, pets, refill, sow, gold, strategy, till, life, autonomy, pots, free,
                       explore, together, fish_along, reserve_walk, recall)
    stop = stop or Event()
    with crew.control_lock():
        previous = farm_ledger.latest() if expected and expected.get("resume") else None
        if previous and (expected["resume"] != (previous["id"], previous["revision"])
                         or previous["status"] == "completed"):
            raise RuntimeError("日程记录已变化，请重新预览。")
        focus_by = time.monotonic() + 7
        while True:
            if stop.is_set() or crew.STOP.exists():
                return "已停止后续派单。"
            grant = _remaining_preview(previous) if previous else preview(**options)
            if previous and (days != grant["days"] or options != grant["options"]):
                raise RuntimeError("日程日期或额度已变化，请重新预览。")
            if expected is not None and any(
                grant[k] != expected.get(k) for k in ("id", "day", "session", "actors", "manual", "options", "depot", "project")
            ):
                raise RuntimeError("场景、助手或授权参数已变化，请重新预览。")
            left = focus_by - time.monotonic()
            if left <= 0:
                return "7 秒内未恢复游戏焦点，已取消派工。"
            if grant["focused"]:
                break
            expected = grant
            stop.wait(min(POLL, left))
        try:
            with farm_ledger.recording(previous) as book:
                assignment = _Round(grant, stop, report, days, report_event)
                assignment.book, assignment.previous = book, previous
                return assignment.play(days, models)
        except _Stopped as exc:
            caution = " 请核对矿中助手，分屏停手后怪物仍会攻击。" if options["life"].get("tickets") else ""
            return str(exc) + caution
        except SystemExit:
            return "已停止，或存档、角色发生变化。"


def main(argv=None):
    cli = argparse.ArgumentParser(description="查看本日农活。明确确认后才在本次联机派工。", allow_abbrev=False)
    cli.add_argument("seats", nargs="*", choices=tuple(crew.SEATS), help="参与的助手席号，同时授权这些责任田")
    cli.add_argument("--ledger", action="store_true", help="只读当前农场最近的日程账本")
    cli.add_argument("--resume", action="store_true", help="预览上次日程的剩余工作，加 --confirm 后继续")
    cli.add_argument("--days", type=int, default=1, help="农场日数，含今天，1–28")
    cli.add_argument("--limit", type=int, default=8, help="每席每天最多 1–64 项")
    cli.add_argument("--relay", action="store_true", help="允许在所选责任田之间接力")
    cli.add_argument("--pets", action="store_true", help="允许每日最多一次抚摸农场室外畜禽")
    cli.add_argument("--pots", action="store_true", help="接新 F5 蟹笼委托和次日续单，可能消耗鱼饵")
    cli.add_argument("--free", type=int, default=0, help="空闲时每席整轮最多问模型几次（0–64，默认 0，可能计费）")
    cli.add_argument("--explore", action="store_true", help="允许两名助手邀请和应答后结伴往返，每席使用一次 --free 额度")
    cli.add_argument("--recall", action="store_true", help="允许普通空闲模型询问附一句本席已核实的共同经历，需 --free")
    cli.add_argument("--together", action="store_true", help="按房主的浇水方向协作，接受 F4 同行请求，不问模型")
    cli.add_argument("--reserve-walk", action="store_true", help="每席每天从上限里预留一次 F4 同行，需 --together")
    cli.add_argument("--fish-along", action="store_true", help="允许同行跟钓、雨天空闲垂钓和岸边挥手，需 --together")
    cli.add_argument("--refill", action="store_true", help="允许空壶按需在水边补水")
    cli.add_argument("--sow", action="store_true", help="允许在自己的空锄地播当季普通种子")
    cli.add_argument(
        "--strategy", choices=("basic", "profit", "stock", "community"), default="basic", help="基本、收益、库存或补种收集包"
    )
    cli.add_argument("--till", action="store_true", help="逐格开垦本席责任田的空地")
    cli.add_argument("--project", choices=tuple(autonomy_plan.PROJECTS), help="开启自主生活，设置本轮筹备目标")
    for s in crew.SEATS:
        cli.add_argument("--role-"+s, choices=tuple(autonomy_plan.ROLES), help="该席优先分工")
    cli.add_argument("--goal", choices=tuple(farm_life.GOALS), default="balanced")
    cli.add_argument("--miner", choices=("auto", *crew.SEATS), default="auto")
    for key, title in (
        ("tickets", "下矿车费上限"),
        ("ship", "出货份数"),
        ("visits", "走访次数"),
        ("gifts", "送礼份数"),
    ):
        cli.add_argument("--" + key, type=int, default=0, help="整轮全队" + title)
    cli.add_argument("--store", action="store_true", help="允许下矿时存取指定物资箱")
    cli.add_argument("--meal", action="store_true", help="允许下矿时按需进食")
    cli.add_argument("--gold", type=int, default=0, help="整轮全队合计买种上限 0–9999 金，需要 --sow，默认不买")
    cli.add_argument("--models", action="store_true", help="每天最多询问各席模型一次优先项，可能计费")
    cli.add_argument("--confirm", action="store_true", help="确认自动派工及晚间回屋、记录日记和请求就寝")
    argv = list(sys.argv[1:] if argv is None else argv)
    args = cli.parse_args(argv)
    if not 1 <= args.days <= 28:
        cli.error("请选择 1 至 28 个农场日。")
    try:
        if args.ledger:
            if argv != ["--ledger"]:
                cli.error("--ledger 单独使用，仅查看账本。")
            print(farm_ledger.describe(farm_ledger.latest()))
            return
        if args.resume:
            if set(argv) - {"--resume", "--confirm", "--models"}:
                cli.error("续作沿用账本中的席位和额度，不可附加其他设置。")
            grant = resume_preview()
            print(grant["text"], flush=True)
            if args.models:
                print("允许询问模型优先项，可能计费。", flush=True)
            if not args.confirm:
                print("仅预览。确认继续时添加 --confirm。")
                return
            print("7 秒内切回游戏。F7 或 Ctrl+C 停止后续派单。", flush=True)
            print(resume(grant, models=args.models, report=lambda t: print(t, flush=True)))
            return
        roles = {s:v for s in crew.SEATS if (v:=getattr(args,"role_"+s))}
        if roles and not args.project:
            cli.error("分工需要选择 --project")
        grant = preview(
            args.seats,
            autonomy=dict(project=args.project,roles=roles) if args.project else None,
            limit=args.limit,
            relay=args.relay,
            pets=args.pets,
            pots=args.pots,
            free=args.free,
            recall=args.recall,
            explore=args.explore,
            together=args.together,
            fish_along=args.fish_along,
            reserve_walk=args.reserve_walk,
            refill=args.refill,
            sow=args.sow,
            gold=args.gold,
            strategy=args.strategy,
            till=args.till,
            life={k: getattr(args, k) for k in farm_life.DEFAULTS},
        )
        mode = "每天询问各席模型优先项，可能计费" if args.models else "本地分工"
        if args.free:
            mode += "，空闲时另问模型，可能计费"
        print(f"共 {args.days} 天（含今天），{mode}。", flush=True)
        print(grant["text"], flush=True)
        if not args.confirm:
            print("仅预览。确认时添加 --confirm。")
            return
        print("7 秒内切回游戏。F7 或 Ctrl+C 停止后续派单，已发出的动作可能继续。", flush=True)
        print(
            run(
                **grant["options"],
                days=args.days,
                models=args.models,
                expected=grant,
                report=lambda t: print(t, flush=True),
            )
        )
    except (OSError, HTTPException, KeyError, ValueError, RuntimeError) as exc:
        cli.error(str(exc))
    except KeyboardInterrupt:
        print("停止派单。请核对已提交的动作。")


if __name__ == "__main__":
    main()
