"""单席出行的整包和物资授权。只用本席的原生箱子指令，核对箱内和随身两端的变化。"""
from collections import Counter

import farm_crew as crew
import farm_tasks as tasks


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
    if box.get("locked") is not False:
        raise RuntimeError("补给箱正在使用中。")
    return key


def _bag(frame, view):
    bags = [b["items"] for b in frame.get("bags", ()) if b["name"] == view["name"]]
    if len(bags) != 1:
        raise RuntimeError("未核实本席背包。")
    return bags[0]


def _stack(row, limit):
    if (not row or not row.get("stamp") or type(row.get("count")) is not int or row["count"] < 1
            or type(row.get("slot")) is not int or not 0 <= row["slot"] < 12):
        raise RuntimeError("物资不在工具栏或数量无法确认。")
    return dict(id=row["id"], slot=row["slot"], count=row["count"], stamp=row["stamp"], limit=min(limit, row["count"]))


def _ordinary(rows, ident):
    # MCP 按名称和品质匹配。若同名存在任务物品或其他 ID，不能只靠名字指定其中一堆。
    group = [i for i in rows if i["id"] == ident and i["quality"] == 0]
    if not group or any(i.get("safe") is not True or not i.get("stamp") or not 0 < i["count"] <= 999 for i in group):
        return []
    labels = {i["displayName"].strip().casefold() for i in group}
    if len(labels) != 1 or labels.intersection(("", "everything", "all")):
        return []
    if any(i["id"] != ident and (i["displayName"].casefold() in labels or i["name"].casefold() in labels) for i in rows):
        return []
    return group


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
            result.append(dict(id=ident, label=group[0]["displayName"], quantity=quantity,
                               stacks=[[i["slot"], i["stamp"], i["count"]] for i in group]))
            free -= slots
    return result


def plan(frame, view, opts):
    route = view["route"]
    supply = dict(deposit=[], food=None, stairs=None, pickup=None)
    key = None
    room = route["space"]
    if opts["store"]:
        key = _depot(frame)
        box = frame["depot"]
        bag = _bag(frame, view)
        supply["deposit"] = _cargo(bag, box)
        emptied = [slot for row in supply["deposit"] for slot, _, _ in row["stacks"]]
        room += len(emptied)

    if opts["stairs"]:
        stairs, cap = route.get("stairs"), route.get("stairLimit")
        if (opts["mode"] != "expedition" or not stairs or stairs["id"] != "(BC)71"
                or type(cap) is not int or cap < 1):
            raise RuntimeError("放梯限长程，请核对本席楼梯上限和工具栏的楼梯。")
        supply["stairs"] = _stack(stairs, min(29, cap))

    if opts["meal"]:
        limit = MEALS[opts["mode"]]
        if route.get("canEat") is not True:
            raise RuntimeError("当前不能进食，未授权改用其他物品。")
        foods = [_stack(f, limit) for f in route.get("foods", ()) if f["id"] in FOODS]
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
                    supply["pickup"] = dict(id=SALAD, label=salads[0]["displayName"], quantity=add,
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


def check(route, supplies):
    if supplies["food"]:
        food = supplies["food"]
        if (route.get("canEat") is not True or not any(f["id"] == food["id"] and _stack(f, food["limit"]) == food
                                                   for f in route.get("foods", ()))):
            raise RuntimeError("工具栏中的食物或进食条件已变化。")
    if supplies["stairs"]:
        cap = min(29, route["stairLimit"])
        if _stack(route.get("stairs"), cap) != supplies["stairs"]:
            raise RuntimeError("工具栏中的楼梯或放梯上限已变化。")


def _beside(trip):
    slots = tasks._inventory(trip.seat, trip.catalog)
    frame, view = trip.frame()
    key = _depot(frame, trip.grant["depot"])
    p = [view["route"]["x"], view["route"]["y"]]
    if (view["map"] != "Farm" or not view["route"]["ready"] or p not in frame["depot"]["stands"]
            or max(abs(p[0]-key["x"]), abs(p[1]-key["y"])) != 1):
        raise RuntimeError("未核实本席就在指定补给箱旁。")
    bag = _bag(frame, view)
    if any(i["slot"] not in slots or slots[i["slot"]][0] not in (i["name"], i["displayName"])
           or slots[i["slot"]][1:] != (i["count"], tasks.QUALITIES.get(i["quality"])) for i in bag):
        raise RuntimeError("背包格位、物品或数量未能核实。")
    inventory = Counter()
    for name, count, quality in slots.values():
        inventory[name, quality] += count
    return frame["depot"], bag, view["route"], inventory


def _transfer(trip, move, action):
    taking = action == "take"
    seat, catalog = trip.seat, trip.catalog
    ident, label, n = move["id"], move["label"], move["quantity"]
    trip.at("Farm")
    if not crew.call(seat, "think", catalog=catalog, text="I will check the designated farm chest and my pack.")[1]:
        raise RuntimeError("未确认本席整理任务。")
    trip.at("Farm")
    box, bag, route, carried = _beside(trip)
    if taking:
        stock = _ordinary(box["items"], SALAD)
        if (len(stock) != 1 or stock[0]["stamp"] != move["stamp"] or stock[0]["count"] < n
                or stock[0]["displayName"] != label):
            raise RuntimeError("补给箱里的普通沙拉已变化。")
        target = trip.supplies["food"]
        held = [f for f in route.get("foods", ()) if f["id"] == SALAD]
        if (route.get("canEat") is not True
                or len([i for i in bag if i["id"] == SALAD and i["quality"] == 0]) != len(held)
                or (target["stamp"] and held != [dict(id=SALAD, slot=target["slot"], stamp=target["stamp"],
                                                      count=target["count"]-n)])
                or (not target["stamp"] and (held or route["space"] < 2 or target["slot"] not in route["freeToolbar"]))):
            raise RuntimeError("预定沙拉格或可用空间已变化。")
    elif move not in _cargo(bag, box):
        raise RuntimeError("待存入物品或补给箱空间已变化。")
    x, y = box["x"], box["y"]
    text, ok = crew.call(seat, "chest", action=action, x=x, y=y, item=label, quality="normal", quantity=n,
                         catalog=catalog, reason="Take ordinary salad" if taking else "Store ordinary materials")
    prefix = f"Took {n}x {label} (normal) from " if taking else f"Stored {n}x {label} (normal) in "
    if not ok or not text.startswith(prefix) or f" at ({x},{y})." not in text.partition("\n")[0]:
        raise RuntimeError("存取回执不明，未重试，请核对补给箱和背包。")

    # 过场只等回读。物品总数必须在背包和箱内等量反向变化。
    before, old = tasks._counts(bag), tasks._counts(box["items"])
    change = Counter({(ident, "normal"): n if taking else -n})

    def settled(_):
        current, who = trip.frame()
        if (current.get("depot") or {}).get("locked"):
            return False
        _depot(current, trip.grant["depot"])
        gained = tasks._counts(_bag(current, who))
        gained.subtract(before)
        lost = old.copy()
        lost.subtract(tasks._counts(current["depot"]["items"]))
        if not gained == change == lost:
            return False
        if taking:
            return any(f["slot"] == target["slot"] and f["id"] == SALAD and f["count"] == target["count"]
                       for f in who["route"].get("foods", ()))
        # 分屏的工具栏与房主背包分开刷新。下一笔取沙拉前必须看到本席实际腾出的格子。
        free = who["route"].get("freeToolbar", ())
        return (who["route"]["space"] == route["space"] + len(move["stacks"])
                and all(slot >= 12 or slot in free for slot, _, _ in move["stacks"]))

    trip.at("Farm", seconds=6, arrived=settled, reason="背包、工具栏与物资箱未同步，未重试，请核对本次存取。")
    _, _, route, after = _beside(trip)
    after.subtract(carried)
    if after != Counter({(label, "normal"): n if taking else -n}):
        raise RuntimeError("本席背包实数未能核实，未重试，请核对存取结果。")
    if taking:
        row = next((f for f in route.get("foods", ()) if f["slot"] == target["slot"]), None)
        if (not row or row["id"] != SALAD or row["count"] != target["count"]
                or target["stamp"] and row["stamp"] != target["stamp"]):
            raise RuntimeError("沙拉未进入预定工具栏格，请手动核对。")
        trip.supplies["food"] = _stack(row, target["limit"])
    trip.report(("取出" if taking else "存入") + f"{label} ×{n}，已核对背包和补给箱。")


def visit(trip, *, returning=False):
    frame, view = trip.at("Farm")
    if returning and frame["time"] >= 2200:
        trip.report("已到 22:00，跳过卸货，保留随身物资。")
        return
    _depot(frame, trip.grant["depot"])
    box, supplies = frame["depot"], trip.supplies
    cargo = _cargo(_bag(frame, view), box)
    if not returning and cargo != supplies["deposit"]:
        raise RuntimeError("出发前的背包或箱内空间变化，请重新预览。")
    pickup = None if returning else supplies["pickup"]
    if not cargo and not pickup:
        return
    p = [view["route"]["x"], view["route"]["y"]]
    if p not in box["stands"]:
        target = box.get("stand")
        if not _point(target) or target not in box["stands"]:
            raise RuntimeError("指定补给箱旁没有可用站位。")
        trip.walk("Farm", target)
        trip.at("Farm", arrived=lambda v: [v["route"]["x"], v["route"]["y"]] in box["stands"])
    for move in cargo:
        if returning and trip.frame()[0]["time"] >= 2200:
            trip.report("已到 22:00，剩下的物资留在背包。")
            return
        _transfer(trip, move, "store")
    if pickup:
        _transfer(trip, pickup, "take")
