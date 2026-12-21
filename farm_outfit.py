"""单席出行的整包和物资授权。只用本席的原生箱子指令，核对箱内和随身两端的变化。"""
from collections import Counter

import farm_crew as crew
import farm_tasks as tasks
from farm_gateway import Gateway


MATERIALS = {"(O)390": "石头", "(O)388": "木材", "(O)771": "纤维", "(O)92": "树液",
             "(O)382": "煤炭", "(O)378": "铜矿石", "(O)380": "铁矿石", "(O)766": "史莱姆泥",
             "(O)767": "蝙蝠翅膀", "(O)684": "虫肉"}
SALAD = "(O)196"
FOODS = {SALAD: "沙拉", "(O)403": "野外零食"}
MEALS = {"guard": 1, "delve": 2, "expedition": 4}


def _point(p):
    return isinstance(p, list) and len(p) == 2 and all(type(n) is int and 0 <= n <= 300 for n in p)


def _depot(frame, expected=None):
    box = frame.get("depot") or {}
    key = {k: box.get(k) for k in ("map", "x", "y", "stamp")}
    if (key["map"] != "Farm" or not key["stamp"] or not _point([key["x"], key["y"]])
            or expected is not None and key != expected):
        raise RuntimeError("未指定农场补给箱或箱子已变化，请重新核对。")
    if box.get("locked") is not False or box.get("syncing") is not False:
        raise RuntimeError("补给箱正在使用中或仍在同步。")
    return key


def _bag(frame, view):
    # 出行和日程共用同一份分屏快照。房主 bags 只含部分类型，且栈标记属于另一屏。
    seats = [s for s, name in crew.SEATS.items() if name == view.get("name")]
    if len(seats) != 1 or view.get("seat", seats[0]) != seats[0]:
        raise RuntimeError("未核实本席背包。")
    local = Gateway(lambda: frame).view(seats[0])
    if local["seatConflict"] or local.get("map") != view.get("map"):
        raise RuntimeError("本席位置或身份变化。")
    return tasks.inventory(local)


def _stack(row, limit):
    if (not row or not row.get("stamp") or type(row.get("count")) is not int or row["count"] < 1
            or type(row.get("slot")) is not int or not 0 <= row["slot"] < 12):
        raise RuntimeError("物资不在工具栏或数量无法确认。")
    return dict(id=row["id"], slot=row["slot"], count=row["count"], stamp=row["stamp"], limit=min(limit, row["count"]))


def _ordinary(rows, ident):
    group = [i for i in rows if i["id"] == ident and i["quality"] == 0]
    if any(i.get("safe") is not True or i.get("plain") is not True or not i.get("stamp")
           or not 0 < i["count"] <= 999 for i in group):
        return []
    return group


def _carried(bag, target, count):
    rows = [i for i in bag if i["stamp"] == target["stamp"]]
    if not count:
        return not rows
    return (len(rows) == 1 and rows[0]["slot"] == target["slot"] and rows[0]["count"] == count
            and _ordinary(rows, target["id"]) == rows)


def check_remaining(bag, supplies, evidence):
    for key, used in (("food", "eaten"), ("stairs", "placed")):
        target, n = supplies[key], evidence.get(used)
        if (type(n) is not int or not 0 <= n <= (target["limit"] if target else 0)
                or target and not _carried(bag, target, target["count"] - n)):
            raise RuntimeError("离矿后的食物、楼梯消耗或原堆余量未核实，请接管。")


def _cargo(bag, box):
    free = box["space"]
    result = []
    for ident in MATERIALS:
        group = _ordinary(bag, ident)
        if not group:
            continue
        existing = _ordinary(box["items"], ident)
        if not existing and any(i["id"] == ident and i["quality"] == 0 for i in box["items"]):
            continue
        quantity = sum(i["count"] for i in group)
        need = max(0, quantity - sum(999-i["count"] for i in existing))
        slots = (need+998)//999
        if free >= slots:
            result.append(dict(id=ident, quantity=quantity,
                               stacks=[[i["slot"], i["stamp"], i["count"]] for i in group]))
            free -= slots
    return result


def plan(frame, view, opts):
    route = view["route"]
    supply = dict(deposit=[], food=None, stairs=None, pickup=None)
    key = None
    room = route["space"]
    bag = _bag(frame, view)
    if opts["store"]:
        key = _depot(frame)
        box = frame["depot"]
        tasks._items(box, bag=False)
        supply["deposit"] = _cargo(bag, box)
        emptied = [slot for row in supply["deposit"] for slot, _, _ in row["stacks"]]
        room += len(emptied)

    if opts["stairs"]:
        stairs, cap = route.get("stairs"), route.get("stairLimit")
        if (opts["mode"] != "expedition" or not stairs or stairs["id"] != "(BC)71"
                or type(cap) is not int or cap < 1):
            raise RuntimeError("放梯限长程，请核对本席楼梯上限和工具栏的楼梯。")
        supply["stairs"] = _stack(stairs, min(29, cap))
        if not _carried(bag, stairs, stairs["count"]):
            raise RuntimeError("楼梯与背包不符。")

    if opts["meal"]:
        limit = MEALS[opts["mode"]]
        if route.get("canEat") is not True:
            raise RuntimeError("当前不能进食，未授权改用其他物品。")
        foods = [_stack(f, limit) for f in route.get("foods", ()) if f["id"] in FOODS]
        if any(not _carried(bag, f, f["count"]) for f in foods):
            raise RuntimeError("食物与背包不符。")
        chosen = max(foods, key=lambda f: f["limit"], default=None)
        if key and (not chosen or chosen["limit"] < limit):
            # 新取的沙拉必须直接进入工具栏，不能挤占最后一个采矿空格。
            salads = _ordinary(box["items"], SALAD)
            held = [f for f in foods if f["id"] == SALAD]
            own = [i for i in bag if i["id"] == SALAD and i["quality"] == 0]
            free = [s for s in [*route.get("freeToolbar", ()), *emptied] if type(s) is int and 0 <= s < 12]
            if (len(salads) == 1 and len(held) == len(own) <= 1 and (held or free and room >= 2)
                    and box["stock"].get(SALAD) == salads[0]["count"]):
                before = held[0]["count"] if held else 0
                add = min(limit-before, salads[0]["count"])
                if add > 0 and (not chosen or before+add > chosen["limit"]):
                    chosen = dict(id=SALAD, slot=held[0]["slot"] if held else min(free),
                                  stamp=held[0]["stamp"] if held else None, count=before+add, limit=before+add)
                    supply["pickup"] = dict(id=SALAD, quantity=add, slot=salads[0]["slot"], count=salads[0]["count"],
                                            stamp=salads[0]["stamp"])
        if not chosen:
            raise RuntimeError("请在工具栏准备普通沙拉或野外零食，补给时还需留足空格。")
        supply["food"] = chosen
    if room < 1:
        raise RuntimeError("请先腾出一个空包格，补给箱没有可存的普通材料或空间不足。")
    return dict(depot=key, supplies=supply)


def describe(plan):
    key, supply = plan["depot"], plan["supplies"]
    parts = []
    if key:
        details = "、".join(f"{MATERIALS[i['id']]}×{i['quantity']}" for i in supply["deposit"]) or "暂无"
        parts.append(f"农场补给箱 ({key['x']},{key['y']})，出发前存入 {details}。"
                     "回程卸下可存的普通" + "、".join(MATERIALS.values()) + "。")
    if supply["pickup"]:
        parts.append(f"从该箱补取普通沙拉 {supply['pickup']['quantity']} 份。")
    food, stairs = supply["food"], supply["stairs"]
    meal = (f"矿内生命不超过 65% 时可用第 {food['slot']+1} 格普通{FOODS[food['id']]}最多 {food['limit']} 份"
            if food else "不吃东西")
    uses = f"最多消耗第 {stairs['slot']+1} 格楼梯 {stairs['limit']} 座" if stairs else "不放楼梯"
    return "\n".join([*parts, meal+"，"+uses+"。"])


def matches(button, supplies):
    if not supplies["food"] and not supplies["stairs"] and button.get("noSupplies") is not True:
        return False
    return all(button.get(k) == supplies[k] for k in ("food", "stairs"))


def check(route, supplies, bag):
    for target in (supplies["food"], supplies["stairs"]):
        if target and not _carried(bag, target, target["count"]):
            raise RuntimeError("工具栏物资与原堆不符。")
    if supplies["food"]:
        food = supplies["food"]
        if (route.get("canEat") is not True or not any(f["id"] == food["id"] and _stack(f, food["limit"]) == food
                                                   for f in route.get("foods", ()))):
            raise RuntimeError("工具栏中的食物或进食条件已变化。")
    if supplies["stairs"]:
        cap = min(29, route["stairLimit"])
        if _stack(route.get("stairs"), cap) != supplies["stairs"]:
            raise RuntimeError("工具栏中的楼梯或放梯上限已变化。")


def _beside(frame, view, key):
    _depot(frame, key)
    row, box = view["native"], frame["depot"]
    tile = [key["x"], key["y"]]
    if (row["map"] != "Farm" or row["tile"] not in box["stands"]
            or max(abs(a-b) for a,b in zip(row["tile"], tile)) != 1):
        raise RuntimeError("未核实本席就在指定补给箱旁。")
    return box, tasks.chest_at(row, tile), tasks.inventory(row)


def _transfer(trip, frame, view, stack, n, dest, *, taking=False):
    row = view["native"]
    key = trip.grant["depot"]
    tile = [key["x"], key["y"]]
    box, local, bag = _beside(frame, view, key)
    op = "depot_take" if taking else "depot_store"
    result = tasks.move_locked(trip.client, row, op, tile, stack, n, dest_slot=dest,
                               team=trip.team_manual, stop=trip.changed)
    if result["status"] != "done" or result["delta"] != n:
        raise RuntimeError("存取未核实，未重试，请核对补给箱和背包。" + result["reason"])
    change = Counter({(stack["id"], "normal"): n if taking else -n})
    before, old = tasks._counts(bag), tasks._counts(box["items"])
    landed = result["evidence"]["destAfter"]

    def settled(current, who):
        host = current.get("depot") or {}
        if host.get("locked") or host.get("syncing"):
            return False
        _depot(current, key)
        native, route = who["native"], who["route"]
        if not trip.free(who) or native["phase"] != "ready":
            return False
        _, chest, held = _beside(current, who, key)
        if chest["stamp"] != local["stamp"]:
            raise RuntimeError("补给箱已更换。")
        # move_locked 已验本席两端每个格位；继续等房主看到相同余量、本席工具栏同步。
        gained, lost = tasks._counts(held), old.copy()
        gained.subtract(before)
        lost.subtract(tasks._counts(host["items"]))
        if (gained != change or lost != change or tasks._counts(host["items"]) != tasks._counts(chest["items"])
                or route["space"] != native["space"]
                or route["freeToolbar"] != [s for s in native["emptySlots"] if s < 12]):
            return False
        return not taking or landed in route["foods"] and _carried(held, landed, landed["count"])

    trip.wait(settled, 6, "背包、工具栏与补给箱未同步，未重试，请核对本次存取。")
    if taking:
        trip.supplies["food"] = _stack(landed, trip.supplies["food"]["limit"])
    trip.report(("取出" if taking else "存入") + f"{FOODS.get(stack['id']) or MATERIALS[stack['id']]} ×{n}，已核对背包和补给箱。")


def visit(trip, *, returning=False):
    key, supplies = trip.grant["depot"], trip.supplies
    frame, view = trip.at("Farm")
    if returning and trip.late(frame):
        trip.report("已到收工时间，跳过卸货，保留随身物资。")
        return
    _depot(frame, key)
    box = frame["depot"]
    cargo = _cargo(tasks.inventory(view["native"]), box)
    if not returning and cargo != supplies["deposit"]:
        raise RuntimeError("出发前的背包或箱内空间变化，请重新预览。")
    pickup = None if returning else supplies["pickup"]
    if not cargo and not pickup:
        return
    if view["native"]["tile"] not in box["stands"]:
        target = box.get("stand")
        if not _point(target) or target not in box["stands"]:
            raise RuntimeError("指定补给箱旁没有可用站位。")
        trip.walk("Farm", target)
    for move in cargo:
        for slot, stamp, left in move["stacks"]:
            while left:
                frame, view = trip.at("Farm")
                if returning and trip.late(frame):
                    trip.report("已到收工时间，剩下的物资留在背包。")
                    return
                _, chest, bag = _beside(frame, view, key)
                source = next((i for i in _ordinary(bag, move["id"]) if i["slot"] == slot), None)
                if not source or source["stamp"] != stamp or source["count"] != left:
                    raise RuntimeError("待存入物品或数量变化，请重新核对。")
                # 一张单只许挪到一个格。优先补上旧堆，剩余数量仍绑定原格、原实例。
                dest = next((i for i in _ordinary(chest["items"], move["id"]) if i["count"] < i["maxStack"]), None)
                n = min(left, dest["maxStack"] - dest["count"]) if dest else left
                _transfer(trip, frame, view, source, n, dest["slot"] if dest else None)
                left -= n
    if pickup:
        frame, view = trip.at("Farm")
        host, chest, bag = _beside(frame, view, key)
        stock, local = _ordinary(host["items"], SALAD), _ordinary(chest["items"], SALAD)
        n = pickup["quantity"]
        if (len(stock) != 1 or len(local) != 1 or host["stock"].get(SALAD) != pickup["count"]
                or any(stock[0][k] != pickup[k] for k in ("stamp", "slot", "count"))
                or any(local[0][k] != pickup[k] for k in ("slot", "count"))):
            raise RuntimeError("补给箱里的普通沙拉已变化。")
        target, route = supplies["food"], view["route"]
        held = [f for f in route["foods"] if f["id"] == SALAD]
        before = target["count"] - n
        if (route.get("canEat") is not True or len([i for i in bag if i["id"] == SALAD and i["quality"] == 0]) != len(held)
                or before and (not _carried(bag, target, before) or held != [dict(id=SALAD, slot=target["slot"],
                                                                                 stamp=target["stamp"], count=before)])
                or not before and (held or route["space"] < 2 or target["slot"] not in route["freeToolbar"])):
            raise RuntimeError("预定沙拉格或可用空间已变化。")
        _transfer(trip, frame, view, local[0], n, target["slot"], taking=True)
