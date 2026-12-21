"""农场工日常任务。每次调用只执行明示的一项工作，读回游戏结果。"""
import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import json
import re
import time

import farm_crew as crew
from farm_gateway import Gateway
from farm_permissions import tile


QUALITIES = {0: "normal", 1: "silver", 2: "gold", 4: "iridium"}


def _counts(items):
    counts = Counter()
    for item in items:
        counts[item["id"], QUALITIES[item["quality"]]] += item["count"]
    return counts


def _reserve(items, needs, keep):
    counts = _counts(items)
    for key, n in needs.items():
        if type(n) is not int or n <= 0 or n > counts[key]:
            raise ValueError("指定品质库存不足或份数无效")
    for item, quality, n in keep:
        key = item, quality
        if not item or quality not in QUALITIES.values() or type(n) is not int or n < 0:
            raise ValueError("保留规则应为物品 ID、品质和非负数量")
        if counts[key] - needs.get(key, 0) < n:
            raise ValueError(f"{item} {quality} 需保留 {n} 份")


def _distance(a, b):
    return max(abs(a[0] - b[0]), abs(a[1] - b[1]))


def _ready(view, *, original=None, observing=False, settling=False):
    night = view.get("hostNight") or {}
    # 仅允许核对已有完成回执的物品变化。等下一单许可仍须满足白天派工条件。
    closed = (settling and night.get("due") is True and night.get("blocked") is False
              and (night.get("waiting") is True and night.get("readyCheck") is True
                   or night.get("readyCheck") is False and type(view.get("time")) is int and 2200 <= view["time"] < 2600))
    if (crew.STOP.exists() or view.get("seatConflict") or view.get("paused") is not False
            or view.get("menu") or view.get("dialogue") or view.get("sleep") != "awake"
            or type(view.get("time")) is not int or night.get("day") != view["day"] or night.get("changingDay") is not False
            or not closed and (view.get("hostMenu") == "ReadyCheckDialog" or view["time"] >= 2200 or night.get("due") is not False)
            or view.get("active") is not None
            or not (view.get("phase") == "ready" or observing and view.get("phase") == "unavailable")):
        raise RuntimeError("已暂停、收工或本席忙碌，请先核对菜单和控制权")
    if original and any(view[key] != original[key] for key in
                        ("save", "session", "day", "routine", "seat", "farmer", "screen", "manual", "map")):
        raise RuntimeError("存档、本席、日期、地图或授权已变化")
    return view


def _resume(client, original):
    deadline = time.monotonic()+3
    while True:
        view = _ready(client.view(original["seat"]), original=original, observing=True)
        if view["phase"] == "ready":
            return view
        if time.monotonic() >= deadline:
            raise RuntimeError("本席尚未重新获得下一单许可")
        time.sleep(.1)


def _after(client, original, proof):
    # 结单帧会先发布已核实的结果，下一帧才可能发放下一单许可。
    view = _ready(client.view(original["seat"]), original=original, observing=True, settling=True)
    if view["sample"] < proof["afterSample"] or view["sample"] <= original["sample"]:
        raise RuntimeError("尚未读到动作后的本席状态")
    return view


def _items(container, *, bag):
    rows = container.get("items")
    capacity = container.get("capacity")
    if not isinstance(rows, list) or type(capacity) is not int or capacity <= 0:
        raise RuntimeError("缺少库存和槽位信息")
    used, marks = set(), set()
    for entry in rows:
        if not isinstance(entry, dict):
            raise RuntimeError("库存记录无法核实")
        slot, q, mark = entry.get("slot"), entry.get("quality"), entry.get("stamp")
        if (type(slot) is not int or not 0 <= slot < capacity or slot in used
                or not isinstance(mark, str) or not mark or mark in marks
                or not isinstance(entry.get("id"), str) or not entry["id"]
                or type(q) is not int or q not in QUALITIES
                or type(entry.get("count")) is not int or entry["count"] <= 0):
            raise RuntimeError("物品槽位、实例、品质或份数无法核实")
        used.add(slot)
        marks.add(mark)
    if "emptySlots" in container or bag:
        empty = container.get("emptySlots")
        if (not isinstance(empty, list) or any(type(i) is not int or not 0 <= i < capacity for i in empty)
                or len(set(empty)) != len(empty) or used.intersection(empty)
                or bag and len(used)+len(empty) != capacity
                or type(container.get("space")) is not int or container["space"] != capacity - len(used)):
            raise RuntimeError("物品槽位与空位不符")
    return rows


def inventory(view):
    """从 Gateway.view 同一席的当前采样读取背包，包含工具和不可交易物品。"""
    return _items(view, bag=True)


def stock(seat):
    with crew.control_lock():
        view = _ready(Gateway().view(seat))
        return dict(seat=seat, items=inventory(view), emptySlots=view["emptySlots"], space=view["space"])


def _identity(row):
    return row["id"], row["quality"], row["count"], row["stamp"]


def _slots(rows):
    return {i["slot"]: _identity(i) for i in rows}


def _usable(row):
    return row.get("plain") is True and (row["quality"] != 0 or row.get("safe") is True)


def chest_at(view, tile):
    """只选本席当前地图相邻的原版普通箱，取自 InventoryWork.Nearby。"""
    if (not isinstance(tile, list) or len(tile) != 2 or any(type(i) is not int or i < 0 for i in tile)
            or _distance(view["tile"], tile) != 1):
        raise ValueError("请明确指定本席身边的箱子")
    boxes = [box for box in view.get("chests") or [] if box["map"] == view["map"] and
             [box["x"], box["y"]] == tile]
    if len(boxes) != 1:
        raise ValueError("未找到唯一的相邻普通箱")
    box = boxes[0]
    if box.get("locked") is not False or not box.get("stamp"):
        raise RuntimeError("箱子正被使用或实例无法核实")
    _items(box, bag=False)
    return box


def _destination(container, source, quantity, dest_slot, toolbar):
    def eligible(i):
        return (not toolbar or i < 12) and (dest_slot is None or dest_slot == i)

    if dest_slot is not None and (type(dest_slot) is not int or dest_slot < 0):
        raise ValueError("目标槽位无效")
    for row in container["items"]:
        if (eligible(row["slot"]) and row["id"] == source["id"] and row["quality"] == source["quality"]
                and _usable(row) and type(row.get("maxStack")) is int and row["count"]+quantity <= row["maxStack"]):
            return row["slot"], row
    for slot in container["emptySlots"]:
        if eligible(slot):
            return slot, None
    raise ValueError("没有可用的目标槽位或合堆空间")


def _depot_move(view, box, data, taking):
    depot = view.get("depot") or {}
    if (depot.get("locked") is not False or depot.get("syncing") is not False or not depot.get("stamp")
            or view["map"] != "Farm" or any(depot.get(k) != box[k] for k in ("map", "x", "y"))):
        raise RuntimeError("补给箱授权已变化或仍在同步")
    host = _items(depot, bag=False)
    slot = data["slot"] if taking else data["destSlot"]
    stock = next((i for i in host if i["slot"] == slot), None)
    count = data["count"] if taking else data["destCount"]
    if (data["quality"] != 0 or (taking and (data["id"] != "(O)196" or data["quantity"] > 4))
            or _counts(host)[data["id"], "normal"] != _counts(box["items"])[data["id"], "normal"]
            or (count == 0) != (stock is None)
            or stock and (stock["id"] != data["id"] or stock["count"] != count or stock["safe"] is not True)):
        raise RuntimeError("房主和本席的补给箱物品或槽位不符")
    data.update(depot=depot["stamp"], depotItem=stock["stamp"] if stock else None)


def _verified_move(client, view, box, data, taking, proof):
    current = _after(client, view, proof)
    chest = chest_at(current, [box["x"], box["y"]])
    key = data["id"], QUALITIES[data["quality"]]
    if (chest["stamp"] != data["chest"] or _counts(view["items"])[key] != proof["bagBefore"]
            or _counts(box["items"])[key] != proof["chestBefore"]):
        return False
    bag, stored = _slots(view["items"]), _slots(box["items"])
    source, target = (stored, bag) if taking else (bag, stored)
    if proof["sourceAfter"] is None:
        del source[data["slot"]]
    else:
        source[data["slot"]] = data["id"], data["quality"], data["count"]-data["quantity"], data["stamp"]
    dest = proof["destAfter"]
    target[data["destSlot"]] = data["id"], data["quality"], dest["count"], dest["stamp"]
    return _slots(inventory(current)) == bag and _slots(chest["items"]) == stored


def move_locked(client, view, op, tile, stack, quantity, *, dest_slot=None, team=None, stop=None):
    """调用者持控制器锁。单笔移动一堆，补给任务必须使用 depot_take 或 depot_store。"""
    if op not in ("take", "store", "depot_take", "depot_store") or type(quantity) is not int or quantity <= 0:
        raise ValueError("无效的存取操作或份数")
    _ready(view)
    bag = inventory(view)
    box = chest_at(view, tile)
    taking = op in ("take", "depot_take")
    if stack not in (box["items"] if taking else bag) or not _usable(stack) or quantity > stack["count"]:
        raise ValueError("原堆已变化、数量不足或不允许存取")
    slot, dest = _destination(view if taking else box, stack, quantity, dest_slot, op == "depot_take")
    if taking and view["space"] < (2 if op == "depot_take" and not dest else 1):
        raise ValueError("背包空位不足")
    data = {k: stack[k] for k in ("id", "slot", "count", "stamp", "quality")}
    data.update(chest=box["stamp"], quantity=quantity, destSlot=slot, destCount=dest["count"] if dest else 0,
                destStamp=dest["stamp"] if dest else None)
    if op in ("depot_take", "depot_store"):
        _depot_move(view, box, data, taking)
    if stop and stop():
        raise RuntimeError("存取已撤销")
    seat = view["seat"]
    job = client.submit(seat, op, tile, expected=view, data=data, team=team)
    result = client.wait(job, stop=stop)
    proof = result.get("evidence", {})
    receipt = dict(status=result["status"], seat=seat, id=data["id"], quality=QUALITIES[data["quality"]],
                   request=job["request"], reason=result["reason"], evidence=proof)
    if result["status"] == "completed":
        receipt.update(status="unknown", reason="inventory_changed")
        try:
            if _verified_move(client, view, box, data, taking, proof):
                receipt.update(status="done", reason=result["reason"], delta=quantity, remaining=proof["bagAfter"])
        except (OSError, RuntimeError, ValueError, KeyError) as exc:
            receipt["reason"] = str(exc)
    return receipt


def store(seat, item_id, quality, quantity, location, tile, keep=0):
    with crew.control_lock():
        client = Gateway()
        view = _ready(client.view(seat))
        if location != view["map"]:
            raise ValueError("箱子与本席不在同一地图")
        rows = inventory(view)
        _reserve(rows, {(item_id, quality): quantity}, [(item_id, quality, keep)])
        source = next((i for i in rows if i["id"] == item_id and QUALITIES[i["quality"]] == quality
                       and i["count"] >= quantity and _usable(i)), None)
        if not source:
            raise ValueError("未找到可单笔存入的安全物品堆")
        return move_locked(client, view, "store", tile, source, quantity)


def take(seat, item, quality, quantity, location, tile):
    if (not item or item != item.strip() or quality not in QUALITIES.values()
            or type(quantity) is not int or quantity <= 0):
        raise ValueError("请指定完整显示名、品质和正整数份数")
    with crew.control_lock():
        client = Gateway()
        view = _ready(client.view(seat))
        if location != view["map"]:
            raise ValueError("箱子与本席不在同一地图")
        box = chest_at(view, tile)
        rows = [i for i in box["items"] if i["displayName"] == item and QUALITIES[i["quality"]] == quality]
        if len(rows) != 1:
            raise ValueError("未找到唯一匹配显示名和品质的箱内物品")
        return move_locked(client, view, "take", tile, rows[0], quantity)


def _stop_walk(seat, session, request):
    import farm_actions
    # 出发回执可能先于停止按钮发布。按钮和正在走路的请求必须同时指向本单。
    deadline = time.monotonic() + 1.5
    while time.monotonic() < deadline:
        live = farm_actions.list_actions(seat)
        if (live["session"] != session or live.get("shipping") is not True or live.get("activeRequest") != request
                or (live.get("receipt") or {}).get("request") != request):
            return
        button = next((b for b in live["buttons"] if b["op"] == "play.stop" and b.get("target") == request), None)
        if button:
            farm_actions.submit(seat, button["id"])
            return
        time.sleep(.1)


def _ship(client, original, stack, quantity, *, authorized, daily, team=None):
    import farm_actions

    seat, session = original["seat"], original["session"]
    before = _slots(inventory(original))
    slot, quality = stack["slot"], stack["quality"]
    lot = {k: stack[k] for k in ("id", "slot", "quality", "stamp", "count")}
    receipt = dict(status="unknown", seat=seat, id=stack["id"], quality=QUALITIES[quality], delta=0)

    def check(*, walking=False):
        if authorized() is not True:
            raise RuntimeError("出货授权已变化，已停止")
        return _ready(client.view(seat), original=original, observing=walking)

    def options(*, walk=None, last=None):
        deadline = time.monotonic() + (95 if walk else 4)
        while True:
            current = check(walking=bool(walk))
            view = farm_actions.list_actions(seat)
            if (view["session"] != session or view.get("map") != "Farm" or view.get("focused") is not True
                    or view.get("paused") or view.get("menu") or view.get("minigame") or view.get("festival")
                    or _slots(inventory(current)) != before):
                raise RuntimeError("出货途中场景或背包变化，未投放")
            order = view.get("receipt") or {}
            if (walk or last) and order.get("request") != (walk or last):
                raise RuntimeError("本次出货已被其他操作替换")
            if view.get("busy"):
                if not walk or not view.get("shipping") or view.get("activeRequest") != walk:
                    raise RuntimeError("本席正在执行其他操作")
            else:
                if walk:
                    if order.get("op") != "ship.walk":
                        raise RuntimeError("行走回执不符")
                    if order["phase"] == "blocked" and order["reason"] == "no_path":
                        return None
                    if order["phase"] != "completed" or order["reason"] != "arrived":
                        raise RuntimeError("到达出货箱未核实")
                panel = view["panels"].get("ship") or {}
                # 按钮刚执行的那一帧会清空按钮，面板仍可能是投放前的余量。
                if panel.get("lots") and view.get("buttons"):
                    matches = [r for r in panel["lots"] if all(r.get(k) == v and type(r[k]) is type(v)
                                                                for k, v in lot.items())]
                    if len(matches) != 1 or daily and matches[0].get("daily") is not True:
                        raise RuntimeError("本席出货堆叠或日程授权不符")
                    adjacent = panel.get("adjacent")
                    if (adjacent is True and current["phase"] == "ready"
                            and any(b["op"] == "ship.send" for b in view["buttons"])):
                        return view
                    if adjacent is False and not walk and not last and any(b["op"] == "ship.walk" for b in view["buttons"]):
                        return view
            if time.monotonic() >= deadline:
                raise RuntimeError("未确认本席位置和可用出货按钮")
            time.sleep(.15)

    def press(view, op, shipment=None):
        rows = [b for b in view["buttons"] if b["op"] == op and b["confirm"] is True
                and b.get("shipment") == shipment and (shipment is None or
                all(type(b["shipment"][k]) is int for k in ("slot", "quality", "count", "quantity")))]
        if len(rows) != 1:
            raise RuntimeError("未找到唯一的本席出货操作")
        current = check()
        if _slots(inventory(current)) != before:
            raise RuntimeError("选定的物品或背包已变化")
        answer = farm_actions.submit(seat, rows[0]["id"], confirmed=True, team=team)
        receipt["request"] = answer["request"]
        if answer.get("op") != op or not answer.get("request"):
            raise RuntimeError("本次出货回执不符")
        return answer, current["sample"]

    def approach(view):
        if view["panels"]["ship"]["adjacent"]:
            return view
        answer, _ = press(view, "ship.walk")
        if answer["phase"] == "blocked" and answer["reason"] == "no_path":
            if _slots(inventory(check())) != before:
                raise RuntimeError("行走中背包发生变化")
            return None
        if (answer["phase"], answer["reason"]) not in (("started", "walking"), ("completed", "arrived")):
            raise RuntimeError("出货行走未受理")
        request = answer["request"]
        try:
            result = options(walk=request)
            request = None
            return result
        finally:
            if request:
                _stop_walk(seat, session, request)

    client.ensure_clear(original)
    view = options()
    try:
        view = approach(view)
        if view is None:
            return dict(receipt, status="blocked", reason="no_path")
        while receipt["delta"] < quantity:
            # 原版只允许左键交整堆或右键交一份。每一份都要重新确认。
            remaining = quantity - receipt["delta"]
            n = remaining if remaining == lot["count"] else 1
            answer, sample = press(view, "ship.send", dict(lot, quantity=n))
            if (answer["phase"] != "completed" or answer["reason"] != "shipped"
                    or type(answer.get("quantity")) is not int or answer["quantity"] != n):
                raise RuntimeError("本次投放数量未确认，请核对出货箱")
            after = before.copy()
            lot["count"] -= n
            if lot["count"]:
                after[slot] = lot["id"], quality, lot["count"], lot["stamp"]
            else:
                del after[slot]
            deadline = time.monotonic() + 4
            while True:
                current = check()
                seen = _slots(inventory(current))
                if current["sample"] > sample and seen == after:
                    break
                if seen != before or time.monotonic() >= deadline:
                    raise RuntimeError("投放后背包余量或实例未核实，请勿重发")
                time.sleep(.15)
            before = after
            receipt["delta"] += n
            if receipt["delta"] < quantity:
                view = options(last=answer["request"])
        return dict(receipt, status="done", remaining=lot["count"])
    except (OSError, RuntimeError, ValueError, KeyError) as exc:
        return dict(receipt, reason=str(exc))


def _ship_stack(view, item_id, quality, quantity, keep):
    if view["map"] != "Farm":
        raise ValueError("出货须先到 Farm")
    rows = inventory(view)
    _reserve(rows, {(item_id, quality): quantity}, [(item_id, quality, keep)])
    stacks = [i for i in rows if i["id"] == item_id]
    if len(stacks) != 1 or not _usable(stacks[0]):
        raise ValueError("未核实唯一的安全出货堆叠，请先分开物品")
    return stacks[0]


def ship_locked(seat, item_id, quantity, *, keep, day, local_stamp, authorized, team=None):
    """限日程本席确认的普通收成，控制器持锁并持续复核整队授权。"""
    from farm_life import PRODUCE
    try:
        if (type(day) is not int or not local_stamp
                or item_id not in PRODUCE or authorized() is not True):
            raise RuntimeError("农场日期、作物或出货授权未核实")
        client = Gateway()
        view = _ready(client.view(seat))
        stack = _ship_stack(view, item_id, "normal", quantity, keep)
        if (view["day"] != day or stack["stamp"] != local_stamp or stack["count"] != keep+quantity
                or stack.get("safe") is not True):
            raise RuntimeError("收获堆叠或日期变化，停止出货")
        result = _ship(client, view, stack, quantity, authorized=authorized, daily=True, team=team)
        if result["status"] == "done" or result["status"] == "blocked" and result["reason"] == "no_path":
            return result["delta"]
        raise RuntimeError(result["reason"])
    except (SystemExit, OSError, ValueError, KeyError) as exc:
        raise RuntimeError("出货停止，未重试，请核对存档和物品。" + str(exc)) from exc


def ship(seat, item_id, quality, quantity, *, keep, confirm=False):
    if confirm is not True:
        raise ValueError("出货须明确确认 --confirm")
    with crew.control_lock():
        client = Gateway()
        view = _ready(client.view(seat))
        stack = _ship_stack(view, item_id, quality, quantity, keep)
        return _ship(client, view, stack, quantity, authorized=lambda:True, daily=False)


def _options(view, key):
    rows = (view.get("options") or {}).get(key)
    if not isinstance(rows, list):
        raise RuntimeError("缺少本席当前可用操作")
    return rows


def _bag_changed(before, after, changes):
    counts = _counts(inventory(after))
    counts.subtract(_counts(inventory(before)))
    return counts == changes


def craft(seat, recipe=None, quantity=1, keep=()):
    with crew.control_lock():
        client = Gateway()
        view = _ready(client.view(seat))
        recipes = _options(view, "recipes")
        if recipe is None:
            return dict(seat=seat, recipes=recipes)
        rows = [row for row in recipes if recipe in (row["recipe"], row["label"])]
        if (len(rows) != 1 or not rows[0].get("key") or type(quantity) is not int
                or type(rows[0].get("available")) is not int or not 1 <= quantity <= min(99, rows[0]["available"])):
            raise ValueError("请指定当前可制作的完整配方名与可用次数")
        plan, bag = rows[0], inventory(view)
        if (not plan.get("ingredients") or not plan.get("output")
                or type(plan.get("perCraft")) is not int or plan["perCraft"] <= 0):
            raise ValueError("配方实耗或产量无法核实")
        needs = Counter()
        for part in plan["ingredients"]:
            ident, q = part["id"], part["quality"]
            materials = [i for i in bag if i["id"] == ident]
            if (type(q) is not int or q not in QUALITIES or type(part["count"]) is not int or part["count"] <= 0
                    or ident == plan["output"] or any(i["quality"] != q or not _usable(i) for i in materials)
                    or sum(i["count"] for i in materials) != part["stock"]):
                raise ValueError("配方存在混合品质或实际库存不符")
            needs[ident, QUALITIES[q]] += part["count"] * quantity
        _reserve(bag, needs, keep)
        data = dict(recipe=plan["recipe"], key=plan["key"], quantity=quantity)
        job = client.submit(seat, "craft", view["tile"], expected=view, data=data)
        result = client.wait(job)
        proof = result.get("evidence", {})
        receipt = dict(seat=seat, request=job["request"], status=result["status"], reason=result["reason"],
                       evidence=proof, completed=0, produced=0)
        # 只保留已经核实的制作次数。第二次点击失败时，第一件仍可对账。
        count = proof.get("completed")
        if (type(count) is not int or not 1 <= count <= quantity or proof.get("actorConfirmed") is not True
                or result["status"] != "completed" and count == quantity
                or type(proof.get("beforeSample")) is not int or type(proof.get("afterSample")) is not int
                or not view["sample"] <= proof["beforeSample"] < proof["afterSample"]
                or proof.get("recipe") != plan["recipe"] or proof.get("quantity") != quantity
                or proof.get("output") != plan["output"] or proof.get("perCraft") != plan["perCraft"]
                or proof.get("produced") != count*plan["perCraft"]
                or proof.get("spent") != [dict(id=i["id"], quality=i["quality"], count=i["count"]*count)
                                           for i in plan["ingredients"]]):
            if result["status"] == "completed":
                receipt.update(status="unknown", reason="recipe_changed")
            return receipt
        if result["status"] == "completed":
            changes = Counter({key: -n for key, n in needs.items()})
            changes[plan["output"], "normal"] = proof["produced"]
            try:
                after = _after(client, view, proof)
                if not _bag_changed(view, after, changes):
                    return dict(receipt, status="unknown", reason="inventory_changed")
            except (OSError, RuntimeError, ValueError, KeyError) as exc:
                return dict(receipt, status="unknown", reason=str(exc))
            receipt.update(status="done")
        return dict(receipt, completed=count, produced=proof["produced"])


def animals(seat, action="list", name=None):
    with crew.control_lock():
        return animals_locked(seat, action, name)


def animals_locked(seat, action, name=None, *, team=None, stop=None, expected=None):
    if action not in ("list", "pet", "feed", "collect") or name is not None and (action != "pet" or not name.strip()):
        raise ValueError("只支持查看、抚摸、喂养和收取。仅抚摸可指定名字")
    client = Gateway()
    original = _ready(client.view(seat), original=expected)
    offers = _options(original, "animals")
    if action == "list":
        return dict(seat=seat, animals=offers)
    chosen = [r for r in offers if r["op"] == action and (name is None or name == r["name"])]
    if name is not None and len(chosen) != 1:
        raise ValueError("未找到唯一同名的可抚摸动物")
    result = dict(seat=seat, status="blocked", done=0, skipped=0, attempts=[])
    if not chosen:
        return dict(result, reason="no_targets")
    seen = set()
    for row in chosen:
        # 固定本次命令的候选，不能把后续新出现的动物或产物也收进来。
        target = row["target"]
        key = target.get("animalId") or (row["x"], row["y"])
        if key in seen or row["map"] != original["map"]:
            raise ValueError("动物重复或不在本席当前地图")
        seen.add(key)
    for row in chosen:
        try:
            if stop and stop():
                result.update(status="cancelled", reason="stopped")
                break
            view = _resume(client, original)
            if row not in _options(view, "animals") or action == "collect" and view.get("energy", 0) <= 2:
                result["reason"] = "target_changed"
                break
            if action == "collect":
                inventory(view)
            job = client.submit(seat, action, [row["x"], row["y"]], expected=view, data=row["target"], team=team)
        except (RuntimeError, OSError, ValueError, KeyError) as exc:
            if not result["attempts"]:
                raise
            result["reason"] = str(exc)
            break
        reply = client.wait(job, stop=stop)
        attempt = dict(reply, request=job["request"], name=row.get("name"), tile=job["args"]["tile"])
        result["attempts"].append(attempt)
        if reply["status"] != "completed":
            result.update(status=reply["status"], reason=reply["reason"])
            break
        if reply["outcome"] == "skipped":
            result["skipped"] += 1
            continue
        if action == "collect":
            proof = reply["evidence"]
            target = row["target"]
            quality = QUALITIES[proof.get("qualityAfter", target["quality"])]
            try:
                after = _after(client, view, proof)
                change = Counter({(target["itemId"], quality): proof["itemDelta"]})
                if not _bag_changed(view, after, change):
                    raise RuntimeError("采集后物品、品质或数量不符")
            except (RuntimeError, OSError, ValueError, KeyError) as exc:
                attempt.update(status="unknown", outcome="unknown", reason=str(exc))
                result.update(status="unknown", reason=str(exc))
                break
        result["done"] += 1
    if result["done"] + result["skipped"] == len(chosen):
        result["status"] = "done" if result["done"] else "skipped"
    elif result["done"] and result["status"] != "unknown":
        result["status"] = "partial"
    return result


def _move(seat, steps, original, destination, *, gather=False, team=None):
    from farm_actions import _host
    from farm_arrival import nearby_tile

    frame = None

    def read():
        nonlocal frame
        frame = _host()
        return frame

    client = Gateway(read)
    location = destination["map"]
    baseline = original
    if original["map"] != location and not gather:
        return dict(seat=seat, status="stopped", reason="队友与房主不在同一张地图")

    def changed():
        try:
            row = client.view(seat)
            night = row.get("hostNight") or {}
            return (crew.STOP.exists() or row["paused"] is not False or row["seatConflict"]
                    or row["time"] >= 2200 or row["hostMenu"] == "ReadyCheckDialog" or frame["host"]["map"] != location
                    or night.get("due") is not False or night.get("changingDay") is not False
                    or any(row[k] != original[k] for k in ("day","session","routine","manual","farmer","screen"))
                    or any(row["teamManual"].get(s, 0) != n for s, n in (team or {}).items()))
        except (OSError, RuntimeError, ValueError, KeyError, TypeError):
            return True

    for step in range(steps):
        view = _resume(client, baseline)
        host = frame["host"]
        if host["map"] != location:
            return dict(seat=seat, status="stopped", reason="房主已换图")
        if view["map"] == location and _distance(view["tile"], [host["x"], host["y"]]) <= 1:
            if gather:
                break
            time.sleep(.5)
            continue
        target = destination["tile"] if gather else nearby_tile(frame, host, seat)
        if target is None or target == [host["x"], host["y"]]:
            return dict(seat=seat, status="blocked", reason="房主附近没有已核实的目标格")
        travel = view["map"] != location
        job = client.submit(seat, "travel" if travel else "walk", target, expected=view,
                            destination=location if travel else None, team=team)
        result = client.wait(job, timeout=150 if travel else 60, stop=changed)
        if changed():
            return dict(seat=seat, status="stopped", reason="房主地图或授权变化", request=job["request"])
        if result["status"] != "completed":
            return dict(seat=seat, status=result["status"], reason=result["reason"], request=job["request"])
        baseline = dict(view, map=location)
        after = _ready(client.view(seat), original=baseline, observing=True)
        if after["sample"] <= view["sample"] or after["tile"] != target:
            return dict(seat=seat, status="unknown", reason="实际站位未核实", request=job["request"])
        if not gather and step+1 < steps:
            time.sleep(.5)
    current = _ready(client.view(seat), original=baseline, observing=True)
    host = frame["host"]
    if host["map"] != location or current["map"] != location:
        return dict(seat=seat, status="stopped", reason="地图变化或未到达")
    point = [host["x"], host["y"]]
    nearby = _distance(point, current["tile"]) <= 1
    return dict(seat=seat, status="arrived" if nearby else "blocked", location=location, tile=current["tile"], host=point)


def follow(seat, steps=3):
    if type(steps) is not int or not 1 <= steps <= 120:
        raise ValueError("跟随轮数须在 1 至 120 之间")
    with crew.control_lock():
        frame = Gateway().read()
        view = _ready(Gateway(lambda:frame).view(seat))
        return _move(seat, steps, view, frame["host"])


def gather(seat=None):
    from farm_arrival import nearby_tile

    with crew.control_lock(), ThreadPoolExecutor(max_workers=len(crew.SEATS)) as pool:
        frame = Gateway().read()
        client = Gateway(lambda:frame)
        host = frame["host"]
        online = frame["control"]["native"]["seats"]
        targets = [seat] if seat else [s for s in crew.SEATS if s in online]
        if not targets:
            raise RuntimeError("没有就绪的助手")
        views = {s: _ready(client.view(s)) for s in targets}
        team = {s: v["manual"] for s, v in views.items()}
        reserved, jobs = set(), {}
        for s, view in views.items():
            target = nearby_tile(frame, host, s, reserved=reserved)
            if target is not None:
                reserved.add(tuple(target))
            jobs[s] = pool.submit(_move, s, 1, view, dict(host, tile=target), gather=True, team=team)
        return {s: job.result() for s, job in jobs.items()}


def _field_permit(row, action):
    _ready(row)
    grants, ops = row.get("grants"), row.get("capabilities")
    token = grants.get(action) if isinstance(grants, dict) else None
    if (row["map"] != "Farm" or not isinstance(ops, list) or action not in ops
            or not isinstance(token, str) or not re.fullmatch("[0-9a-f]{32}", token)):
        raise RuntimeError("本席不在农场或没有本次田间作业许可")


def _field_sample(row):
    updated = row.get("farmUpdated")
    if type(updated) is not int or not 0 <= int(time.time()*1000)-updated <= 3000:
        raise RuntimeError("责任田读数缺失或过期")
    return updated


def relay(seat, action, tiles):
    """只接力同一局、同一天仍待完成的原格。已跳过和未知的格都不重发。"""
    if action not in ("water", "harvest"):
        raise ValueError("接力仅限浇水和采收")
    crew._check_tiles(seat, tiles)
    with crew.control_lock():
        read = Gateway().read
        frame = read()
        client = Gateway(lambda: frame)
        origin = client.view(seat)
        _field_permit(origin, action)
        _field_sample(origin)
        if origin.get("plot") != list(crew.PLOTS[seat]):
            raise RuntimeError("原责任田授权与配置不符")
        initial = {s: client.view(s) for s in crew.SEATS if s in frame["control"]["native"]["seats"]}
        if any(row["seatConflict"] for row in initial.values()):
            raise RuntimeError("团队角色或分屏重复，未开始接力")
        team = {s: row["manual"] for s, row in initial.items()}
        identity = ("session", "day", "routine", "farmer", "screen", "manual")
        out = dict(attempts=[], done=[], skipped=[], unknown=[], remaining=[p.copy() for p in tiles])
        previous = None
        for worker in (seat, *(s for s in team if s != seat)):
            todo = out["remaining"]
            if not todo:
                break
            expected, handoff = origin, None
            if previous is not None:
                try:
                    stamp = previous.get("farmUpdated")
                    if type(stamp) is not int or any(previous.get(k) != origin[k] for k in ("session", "routine")):
                        raise RuntimeError("上一单缺少本局责任田读数")
                    # 结单会先于新田况发布。等采样真正更新，每次等候都要重新核对整个队伍。
                    deadline = time.monotonic()+3
                    while True:
                        frame = read()
                        live = {s: client.view(s) for s in team}
                        if any(row["seatConflict"] or any(row[k] != initial[s][k] for k in identity)
                               for s, row in live.items()):
                            raise RuntimeError("团队、日期或授权变化")
                        owner = _ready(live[seat], original=origin, observing=True)
                        if owner.get("plot") != origin["plot"]:
                            raise RuntimeError("原责任田已变化")
                        if _field_sample(owner) > stamp and owner["phase"] == "ready":
                            break
                        if time.monotonic() >= deadline:
                            raise RuntimeError("未读到更新的责任田状态")
                        time.sleep(.1)
                    _field_permit(owner, action)
                except (RuntimeError, OSError, ValueError, KeyError) as exc:
                    out["reason"] = str(exc)
                    break
                expected = live[worker]
                try:
                    _field_permit(expected, action)
                except RuntimeError as exc:
                    out["attempts"].append(dict(seat=worker, action=action, status="rejected", reason=str(exc),
                                                requests=[], done=[], skipped=[], unknown=[], remaining=todo))
                    continue
                handoff = dict(previous, seat=seat, remaining=todo, done=out["done"].copy(),
                               skipped=out["skipped"].copy(), unknown=out["unknown"].copy())

            result = crew.work_tiles(worker, action, todo, day=origin["day"], expected=expected, team=team, handoff=handoff)
            parts = [*result["done"], *result["skipped"], *result["unknown"], *result["remaining"]]
            if (result["seat"] != worker or result["action"] != action or len(parts) != len(todo)
                    or any(parts.count(p) != 1 for p in todo)):
                raise ValueError("接力回执必须完整覆盖本单目标，不能增删或重复")
            out["attempts"].append(result)
            for key in ("done", "skipped", "unknown"):
                out[key].extend(result[key])
            out["remaining"] = result["remaining"]
            previous = result
        if out["remaining"] or out["unknown"]:
            out["status"] = "partial"
        elif out["done"]:
            out["status"] = "done"
        else:
            out.update(status="skipped", message="无需处理，完成 0 格")
        return out


def _keep(text):
    item, quality, amount = text.rsplit(":", 2)
    return item, quality, int(amount)


def main(argv=None):
    parser = argparse.ArgumentParser(description="农场队友日常工作")
    commands = parser.add_subparsers(dest="task", required=True)
    functions = dict(stock=stock, store=store, take=take, ship=ship, craft=craft, animals=animals,
                     follow=follow, gather=gather, relay=relay)
    for name in functions:
        command = commands.add_parser(name, allow_abbrev=name != "ship")
        if name == "relay":
            command.add_argument("action", choices=["water", "harvest"])
        command.add_argument("seat", choices=tuple(crew.SEATS), nargs="?" if name == "gather" else None)
        if name in ("store", "take", "ship"):
            command.add_argument("item" if name == "take" else "item_id",
                                 help="箱内物品显示全名" if name == "take" else "背包物品 ID")
            command.add_argument("quality", choices=tuple(QUALITIES.values()))
            command.add_argument("quantity", type=int)
            if name != "ship":
                command.add_argument("location")
                command.add_argument("tile", type=tile)
            if name != "take":
                command.add_argument("--keep", type=int, required=name == "ship", default=0)
            if name == "ship":
                command.add_argument("--confirm", action="store_true", required=True, help="确认投入出货箱")
        elif name == "craft":
            command.add_argument("recipe", nargs="?")
            command.add_argument("--quantity", type=int, default=1)
            command.add_argument("--keep", type=_keep, action="append", default=[], metavar="ID:QUALITY:COUNT")
        elif name == "animals":
            command.add_argument("action", choices=["list", "pet", "feed", "collect"], nargs="?", default="list")
            command.add_argument("--name")
        elif name == "follow":
            command.add_argument("--steps", type=int, default=3)
        elif name == "relay":
            command.add_argument("tiles", type=tile, nargs="+", metavar="X,Y")
    options = vars(parser.parse_args(argv))
    task = options.pop("task")
    try:
        result = functions[task](**options)
    except SystemExit:
        parser.error("已停止或存档、角色不匹配")
    except (OSError, ValueError, RuntimeError, KeyError) as exc:
        parser.error(str(exc))
    print(json.dumps(result, ensure_ascii=False, indent=2))
    rows = result.values() if task == "gather" else [result]
    return int(any(row.get("status") not in (None, "done", "skipped", "arrived") for row in rows))


if __name__ == "__main__":
    raise SystemExit(main())
