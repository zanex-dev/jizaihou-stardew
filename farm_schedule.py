"""按当前农田和各席余量分配一轮工作，不移动角色或提交操作。"""

import json
import math
import time
from collections import Counter
from collections.abc import Mapping
from concurrent.futures import Future
from functools import lru_cache
from subprocess import TimeoutExpired
from threading import Thread

_HELPERS = ("p2", "p3", "p4")
_ACTIONS = ("harvest", "water", "pet")


def paths_current(frame):
    """新桥接只接受伴随同日田况发布的完整测绘结果。老桥接没有此字段。"""
    routine = frame.get("routine") or {}
    if "paths" not in routine:
        return True
    data = routine["paths"]
    if not isinstance(data, dict):
        return False
    width, height, cells = data.get("width"), data.get("height"), data.get("cells")
    start, end = data.get("started"), data.get("updated")
    control = frame.get("control") or {}
    farm = (control.get("native") or {}).get("farmUpdated")
    return (type(data.get("day")) is int and data["day"] == control.get("day")
            and all(type(n) is int for n in (start,end,farm,width,height))
            and 0 <= end-start <= 5000 and end <= farm <= int(time.time()*1000) <= end+3000
            and 0 < width <= 301 and 0 < height <= 301 and isinstance(cells,str)
            and len(cells) == width*height and not cells.strip(".#OT"))


@lru_cache(maxsize=6)
def _region(width, height, cells, start):
    # 和 SeatWalk 一样，允许离开当前站位。农活必须站在相邻格，不能隔角操作。
    walk, work, edge = {start}, set(), {}
    todo = [start]
    while todo:
        x, y = todo.pop()
        for i, j in ((x-1,y), (x+1,y), (x,y-1), (x,y+1)):
            if not (0 <= i < width and 0 <= j < height):
                continue
            tile = i, j
            work.add(tile)
            if tile in walk:
                continue
            kind = cells[j*width+i]
            if kind == ".":
                walk.add(tile)
                todo.append(tile)
            else:
                edge[tile] = kind
    return walk, work, edge


def region(frame, row):
    data = (frame.get("routine") or {}).get("paths")
    if not data:
        return None
    world = row.get("world") or {}
    if row.get("map") == "Farm":
        start = row.get("tile")
    elif row.get("map") == world.get("home"):
        start = world.get("farmGate")
    else:
        return None
    if (not isinstance(start, list) or len(start) != 2 or not all(type(n) is int for n in start)
            or not (0 <= start[0] < data["width"] and 0 <= start[1] < data["height"])):
        raise RuntimeError("无法核实助手在农场的站位或小屋出口，请重新预览。")
    return _region(data["width"], data["height"], data["cells"], tuple(start))


def can_work(worker, tile):
    area = worker.get("region")
    return area is None or tile in area[1]


def obstacles(crops, workers, plots):
    """报告离目标近的可达边界，不能据此认定移除一个物件就能打通。"""
    blocked = {}
    for tile, (seat, _) in _tiles(crops, plots).items():
        worker = workers.get(seat)
        if worker and not can_work(worker, tile):
            blocked.setdefault(seat, []).append(tile)
    notes = {}
    for seat, targets in blocked.items():
        x, y = min(targets)
        note = f"{seat.upper()} 有 {len(targets)} 格暂时走不到，含 ({x},{y})"
        edge = workers[seat]["region"][2]
        if edge:
            p = min(edge, key=lambda t: (abs(t[0]-x)+abs(t[1]-y), t))
            kind = {"T":"树", "O":"物品", "#":"障碍"}[edge[p]]
            note += f"，可达区域边缘有{kind} ({p[0]},{p[1]})"
        notes[seat] = note + "。"
    return notes


def _tiles(crops, plots):
    jobs = {}
    for crop in crops:
        x, y = crop.get("x"), crop.get("y")
        if not all(type(n) is int and 0 <= n <= 300 for n in (x, y)):
            continue
        owners = [
            s
            for s, (left, top, right, bottom) in plots.items()
            if s in _HELPERS and left <= x <= right and top <= y <= bottom
        ]
        if len(owners) != 1:
            continue
        # 同一格可能有两条记录。成熟作物只安排采收，即使暂时没人能收。
        if crop.get("harvest") is True:
            jobs[x, y] = owners[0], "harvest"
        elif crop.get("water") is True:
            jobs.setdefault((x, y), (owners[0], "water"))
    return jobs


def _capacity(me):
    energy = me.get("energy")
    if type(energy) not in (int, float) or not math.isfinite(energy) or energy <= 2:
        return {}
    space, water = me.get("space"), me.get("water")
    # 采收按每格占一格背包估算。每次浇水预留两点消耗，另留两点体力。
    return {
        "harvest": space if type(space) is int else 0,
        "water": min(water, int((energy - 2) // 2)) if type(water) is int else 0,
        "pet": int(me.get("canPet") is True),
    }


def plan(crops, workers, *, plots, limit, relay=False, pets=False, preferences=None, waiting=()):
    """各席先做本人责任田。只有明确允许接力时，才安排其他已授权田地的余格。"""
    jobs = _tiles(crops, plots)
    if pets is True:
        jobs[None] = None, "pet"
    result = {s: [] for s in _HELPERS if s in workers}
    capacity = {s: _capacity(workers[s]) for s in result}
    energy = {s: workers[s].get("energy") for s in result}
    positions = {s: (workers[s].get("x"), workers[s].get("y")) for s in result}

    def candidates():
        options = []
        coverage = Counter()
        for s, tasks in result.items():
            cap = limit.get(s, 0) if isinstance(limit, Mapping) else limit
            if s in waiting or type(cap) is not int or len(tasks) >= cap or not capacity[s]:
                continue
            x, y = positions[s]
            preference = (preferences or {}).get(s)
            for tile, (owner, action) in jobs.items():
                handoff = owner is not None and owner != s
                if owner in waiting or capacity[s][action] <= 0 or (handoff and relay is not True):
                    continue
                if tile is not None and not can_work(workers[s], tile):
                    continue
                distance = math.inf
                if tile and type(x) is int and type(y) is int:
                    distance = abs(tile[0] - x) + abs(tile[1] - y)
                # 默认先做本人田，再接力，最后用剩余名额摸一次全场畜禽。
                phase = 2 if action == "pet" and action != preference else int(handoff)
                if handoff:
                    coverage[tile] += 1
                options.append((phase, action != preference, _ACTIONS.index(action), distance, len(tasks), s, tile))
        # 只有一席能抵达的接力格先分给它。每次分配后按最新水量、背包和次数重算。
        for phase, preference, action, distance, count, s, tile in options:
            yield phase, coverage[tile] if phase == 1 else 0, preference, action, distance, count, s, tile

    while (best := min(candidates(), default=None)) is not None:
        seat, tile = best[-2:]
        owner, action = jobs.pop(tile)
        result[seat].append(dict(action=action, owner=owner or seat, tile=list(tile) if tile else None))
        capacity[seat][action] -= 1
        if tile:
            positions[seat] = tile
        if action == "water":
            energy[seat] -= 2
            if energy[seat] <= 2:
                capacity[seat].clear()
    return result


def propose(choose, seat):
    """后台线程只产生建议，调度线程重新检查现场后才有权派单。"""
    reply = Future()

    def respond():
        try:
            reply.set_result(choose(seat))
        except (Exception, SystemExit) as exc:
            reply.set_exception(exc)

    Thread(target=respond, daemon=True).start()
    return reply


def idle_choice(seat, choices, clock, working, finished, *, invitation=None):
    from farm_models import ask

    schema = {
        "type": "object", "additionalProperties": False, "required": ["choice","text"],
        "properties": {"choice": {"type": "string", "enum": ["wait", *choices]}, "text": {"type": "string"}},
    }
    activity = invitation or "可以等待、用表情、向指定方向散步、钓一次鱼或在游戏里说一句简短的中文。"
    prompt = (
        "你是星露谷农场的助手，手上暂时没有工作。结合全队正在做和今天已完成的任务数量，选一项空闲活动。"
        f"{activity}"
        "只返回候选中的 choice。仅 say 可在 text 写普通发言，其他选择填空字符串。禁止调用工具。\n"
        + json.dumps(dict(time=clock, working=working, finished=finished, choices=list(choices))))
    answer, _ = ask(seat, prompt, schema)
    name, text = answer["choice"], answer["text"]
    if name == "wait":
        return None
    if name not in choices or not isinstance(text, str) or (name != "say" and text):
        raise ValueError("未提供的空闲活动")
    if name == "say" and (not text.strip() or not text.isprintable() or text.lstrip().startswith("/")
                          or len(text.encode("utf-16-le")) > 224):
        raise ValueError("仅允许简短的普通发言")
    return name, text


def prefer(workers, crops, *, plots, pets=False, ask=None, outings=None, goal="balanced", pending=None):
    """各席只收到自己的任务计数。提供 pending 时交给日程逐席收取回复。"""
    counts = Counter(_tiles(crops, plots).values())
    result = {s: "auto" for s in _HELPERS if s in workers}
    offers = {}
    for seat in result:
        capacity = _capacity(workers[seat])
        tasks = {op: min(counts[seat, op], cap) for op, cap in capacity.items() if cap > 0 and counts[seat, op]}
        if pets is True and capacity.get("pet"):
            tasks["pet"] = 1
        for op in ("mine", "visit", "ship"):
            if op in (outings or {}).get(seat, ()):
                tasks[op] = 1
        if tasks:
            offers[seat] = tasks
    if not offers:
        return result
    if ask is None:
        from farm_models import ask

    def choose(seat):
        tasks = offers[seat]
        schema = {
            "type": "object",
            "properties": {
                "choice": {"type": "string", "enum": [*tasks, "auto"]},
                "text": {"type": "string", "enum": [""]},
            },
            "required": ["choice", "text"],
            "additionalProperties": False,
        }
        prompt = (
            "按当前助手人数和本席可做的农活数量，选一项优先任务或 auto。"
            "pet 指照顾畜禽，mine 是短程下矿，visit 是拜访邻居，ship 是出货。"
            "只返回 JSON，choice 填任务代号，text 留空。禁止执行操作或调用工具。\n"
            + json.dumps(dict(workers=len(result), tasks=tasks, **({"goal": goal} if outings else {})))
        )
        try:
            answer, _ = ask(seat, prompt, schema)
            choice = answer["choice"]
            return choice if choice in tasks else "auto"
        except (OSError, TimeoutExpired, RuntimeError, ValueError, TypeError, KeyError, IndexError, AttributeError):
            return "auto"

    replies = {s: propose(choose, s) for s in offers}
    if pending is None:
        result.update((s, reply.result()) for s, reply in replies.items())
    else:
        pending.update(replies)
    return result
