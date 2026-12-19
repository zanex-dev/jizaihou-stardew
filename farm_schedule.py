"""按当前农田和各席余量分配一轮工作，不移动角色或提交操作。"""

import json
import math
from collections import Counter
from collections.abc import Mapping
from concurrent.futures import ThreadPoolExecutor
from subprocess import TimeoutExpired

_HELPERS = ("p2", "p3", "p4")
_ACTIONS = ("harvest", "water", "pet")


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


def plan(crops, workers, *, plots, limit, relay=False, pets=False, preferences=None):
    """各席先做本人责任田。只有明确允许接力时，才安排其他已授权田地的余格。"""
    jobs = _tiles(crops, plots)
    if pets is True:
        jobs[None] = None, "pet"
    result = {s: [] for s in _HELPERS if s in workers}
    capacity = {s: _capacity(workers[s]) for s in result}
    energy = {s: workers[s].get("energy") for s in result}
    positions = {s: (workers[s].get("x"), workers[s].get("y")) for s in result}

    def candidates():
        for s, tasks in result.items():
            cap = limit.get(s, 0) if isinstance(limit, Mapping) else limit
            if type(cap) is not int or len(tasks) >= cap or not capacity[s]:
                continue
            x, y = positions[s]
            preference = (preferences or {}).get(s)
            for tile, (owner, action) in jobs.items():
                handoff = owner is not None and owner != s
                if capacity[s][action] <= 0 or (handoff and relay is not True):
                    continue
                distance = math.inf
                if tile and type(x) is int and type(y) is int:
                    distance = abs(tile[0] - x) + abs(tile[1] - y)
                # 默认先做本人田，再接力，最后用剩余名额摸一次全场畜禽。
                phase = 2 if action == "pet" and action != preference else int(handoff)
                yield phase, action != preference, _ACTIONS.index(action), distance, len(tasks), s, tile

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


def prefer(workers, crops, *, plots, pets=False, ask=None, outings=None, goal="balanced"):
    """显式询问各席模型一次。只传本席可做的任务计数，不传坐标、玩家或存档信息。"""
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

    with ThreadPoolExecutor(max_workers=len(offers)) as pool:
        result.update(zip(offers, pool.map(choose, offers)))
    return result
