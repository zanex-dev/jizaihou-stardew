"""从日程已经核实的同一帧判断助手为什么做不了剩余农活。"""

import math

import farm_schedule


def reason(frame, seat, crops, plots, worker, *, gate=None, refill=False) -> str | None:
    """仅供日程分配完任务后调用。crops 已排除已派格，worker 带本轮通路信息。"""
    control = frame["control"]
    native = control["native"]
    night = native["night"]
    host, panel = control["players"]["p1"], control["players"][seat]
    row = native["seats"][seat]
    world = row.get("world") or {}
    if (frame.get("paused") is not False or not 600 <= frame["time"] < 2200
            or night.get("day") != control["day"] or row.get("day") != control["day"]
            or any(night.get(k) is not False for k in ("due","changingDay","readyCheck","blocked"))
            or any(p.get("focused") is not True or p.get("menu") or p.get("festival") or p.get("minigame")
                   for p in (host, panel))
            or panel.get("busy") or panel.get("name") != row.get("name") or panel.get("map") != row.get("map")
            or not row.get("map") or row["map"] not in ("Farm", world.get("home"))
            or row.get("phase") != "ready" or row.get("sleep") != "awake"
            or row.get("active") or row.get("menu") or row.get("dialogue")
            or seat not in plots or row.get("plot") != list(plots[seat])):
        return None

    own = {tile:op for tile,(owner,op) in farm_schedule._tiles(crops, plots).items() if owner == seat}
    if not own:
        return None
    if gate:
        # gate_wait 在通路刚恢复、等待新田况期间仍保留上一条记录。
        blocks = world.get("gateBlocks")
        if (gate.get("reason") and isinstance(blocks, list) and len(blocks) == 4
                and gate["stamp"] == row.get("worldUpdated")
                and gate["gate"] == world.get("farmGate")
                and (row["map"] != "Farm" or row.get("tile") == gate["gate"])):
            return "gate"
        return None
    if not worker:
        return None
    actions = {op for tile,op in own.items() if farm_schedule.can_work(worker, tile)}
    if not actions:
        return "path"
    capacity = farm_schedule._capacity(worker)
    if any(capacity.get(op, 0) > 0 for op in actions):
        return None

    energy = row.get("energy")
    if type(energy) not in (int, float) or not math.isfinite(energy) or energy != worker.get("energy"):
        return None
    if energy <= 2:
        return "energy"
    # 桥接也会把没带水壶的水量报成 0，须同时核对工具。
    water, size, slot = worker.get("water"), worker.get("capacity"), worker.get("canSlot")
    empty_can = ("water" in actions and type(water) is int and water == 0 and type(size) is int and size > 0
                 and type(slot) is int and slot >= 0 and bool(worker.get("canStamp")))
    if empty_can and refill and energy >= 4:
        return None
    if ("harvest" in actions and type(worker.get("space")) is int
            and type(row.get("space")) is int and worker["space"] == row["space"] == 0 and row.get("emptySlots") == []):
        return "bag"
    if "water" in actions and energy < 4:
        return "energy"
    return "water" if empty_can else None
