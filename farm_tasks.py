"""农场工日常任务。每次调用只执行明示的一项工作，读回游戏结果。"""
import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import json
import re
import time

import farm_crew as crew
from farm_night import due
from farm_permissions import tile
from stardew_plugin import Stardew


QUALITIES = {0: "normal", 1: "silver", 2: "gold", 4: "iridium"}


def _state(seat, day=None, *, after_chest=False):
    state, host, me = crew.check(seat, wait=False)
    if (day is not None and day != state["day"]) or due(state, host):
        raise RuntimeError("日期变化或已收工")
    closing = after_chest and me.get("menu") == "ItemGrabMenu"
    if (me.get("menu") and not closing) or me.get("dialogue") or me.get("night"):
        raise RuntimeError(crew.menu_block(me.get("menu")) or "请先处理该席菜单、对话或睡眠")
    return state["day"], host, me


def _read(seat, catalog, tool, **args):
    text, ok = crew.call(seat, tool, catalog=catalog, **args)
    if not ok:
        raise RuntimeError(text[:200])
    return text


def _inventory(seat, catalog, *, require_space=False):
    text = _read(seat, catalog, "inventory")
    if require_space:
        capacity = re.search(r"inventory \((\d+)/(\d+) slots used\)", text)
        if not capacity or int(capacity[1]) >= int(capacity[2]):
            raise ValueError("背包已满或无法核实空位，未取物")
    slots = {}
    for slot, name, count, tags in re.findall(r"^  slot (\d+): (.+) x(\d+) \[([^\]]*)\]", text, re.M):
        quality = next((q for q in tags.split(", ") if q in QUALITIES.values()), "normal")
        slots[int(slot)] = (name, int(count), quality)
    return slots


def _bag(seat, catalog, day, *, after_chest=False, require_space=False, expected=None):
    # MCP 是即时分屏读数，桥接快照可滞后一秒。物品 ID 和品质都须对得上。
    for attempt in range(7 if after_chest or expected else 4):
        if attempt:
            time.sleep(0.4)
        # 仅本次 chest 打开的菜单可以等待自行消退，不调用 close_menu。
        if after_chest and _state(seat, day, after_chest=True)[2].get("menu"):
            continue
        slots = _inventory(seat, catalog, require_space=require_space)
        snapshot = Stardew().host()
        if not snapshot or snapshot.get("save") != crew.SAVE or snapshot.get("paused"):
            raise RuntimeError("桥接存档不一致或已暂停")
        bags = [bag for bag in snapshot.get("bags", []) if bag["name"] == crew.SEATS[seat]]
        if len(bags) != 1:
            raise RuntimeError("请检查 StardewBridge 是否已识别该席位的背包")
        items = bags[0]["items"]
        names = {i[k] for i in items for k in ("name", "displayName")}
        if (sum(name in names for name, _, _ in slots.values()) == len(items)
                and all(i["slot"] in slots and slots[i["slot"]][0] in (i["displayName"], i["name"])
                        and slots[i["slot"]][1:] == (i["count"], QUALITIES[i["quality"]]) for i in items)):
            if _state(seat, day, after_chest=after_chest)[2].get("menu"):
                continue
            bag = [dict(item, mcpName=slots[item["slot"]][0]) for item in items]
            if not expected or expected(bag):
                return bag
    if after_chest or expected:
        raise RuntimeError("菜单尚未关闭或背包余量未对上，请核实后再操作")
    raise RuntimeError("物品槽位、品质或数量与分屏背包不符")


def stock(seat):
    with crew.control_lock():
        day, _, _ = _state(seat)
        return dict(seat=seat, items=_bag(seat, crew.list_tools(seat), day))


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


def _adjacent(me, location, tile):
    if (location != me["location"] or len(tile) != 2 or any(type(n) is not int or n < 0 for n in tile)
            or _distance(me["tile"], tile) != 1):
        raise ValueError("请明确指定接单人身边同地图的箱子")


def _outgoing(items, item_id, quality, quantity, keep):
    key = item_id, quality
    _reserve(items, {key: quantity}, [(item_id, quality, keep)])
    stack = min((i for i in items if (i["id"], QUALITIES[i["quality"]]) == key), key=lambda i: i["slot"])
    label = stack["mcpName"].strip().casefold()
    if label in ("", "everything", "all") or any(
            i["id"] != item_id and label in (i["name"].casefold(), i["mcpName"].casefold()) for i in items):
        raise ValueError("物品名称有歧义，未操作")
    return stack


def _receipt(seat, catalog, day, before, text, verified, item_id, quality, change, *, chest=False, item=None):
    """取物前箱子仅提供全名。背包必须只增减指定品质与份数，取物后才能确认 ID。"""
    old = _counts(before)

    def expected(bag):
        delta = _counts(bag)
        delta.subtract(old)
        if item_id:
            return delta == Counter({(item_id, quality): change})
        return any(i["mcpName"] == item and delta == Counter({(i["id"], quality): change}) for i in bag)

    try:
        after = _counts(_bag(seat, catalog, day, after_chest=chest, expected=expected))
    except (RuntimeError, OSError, ValueError, KeyError, SystemExit) as exc:
        return dict(status="unknown", seat=seat, id=item_id, quality=quality, text=text,
                    reason=str(exc) or "存档已切换或控制已停止，请核对背包")
    if not item_id:
        item_id = next(iter(after - old))[0]
    return dict(status="done" if verified else "unknown", seat=seat, id=item_id, quality=quality,
                delta=abs(change), remaining=after[item_id, quality], text=text)


def store(seat, item_id, quality, quantity, location, tile, keep=0):
    """只向明确指定的相邻箱存入指定品质和份数，不从箱中取物。"""
    with crew.control_lock():
        day, _, me = _state(seat)
        _adjacent(me, location, tile)
        catalog = crew.list_tools(seat)
        before = _bag(seat, catalog, day)
        label = _outgoing(before, item_id, quality, quantity, keep)["mcpName"]
        _adjacent(_state(seat, day)[2], location, tile)
        text, ok = crew.call(seat, "chest", catalog=catalog, x=tile[0], y=tile[1], action="store",
                             item=label, quality=quality, quantity=quantity, reason="Store selected supplies")
        verified = (ok and text.startswith(f"Stored {quantity}x {label} ({quality}) in ")
                    and f" at ({tile[0]},{tile[1]})." in text)
        return _receipt(seat, catalog, day, before, text, verified, item_id, quality, -quantity, chest=True)


def _ship_once(seat, catalog, day, before, item_id, quality, quantity, label):
    text, ok = crew.call(seat, "ship", catalog=catalog, item=label, quantity=quantity,
                         reason="Ship confirmed supplies")
    if text.startswith("[no_path] Can't reach the shipping bin:") and _bag(seat,catalog,day)==before:
        return dict(status="blocked", seat=seat, id=item_id, quality=quality, text=text, delta=0)
    verified = ok and text.startswith(f"Shipped {quantity}x {label} (worth about ")
    return _receipt(seat, catalog, day, before, text, verified, item_id, quality, -quantity)


def ship_locked(seat, item_id, quantity, *, keep, day, catalog, stamp, local_stamp, authorized):
    """农活只用本席原版出货菜单。走路和投放分开，未知结果绝不重发。"""
    import farm_actions
    from farm_life import PRODUCE

    def check():
        if authorized() is not True or _state(seat, day)[2]["location"] != "Farm":
            raise RuntimeError("出货授权已变化，请核对本席和背包。")

    def press(view, op, shipment=None):
        buttons = [b for b in view["buttons"] if b["op"] == op and b["confirm"] is True
                   and b.get("shipment") == shipment]
        if len(buttons) != 1:
            raise RuntimeError("未找到唯一的本席出货操作，请重新核对。")
        check()
        return farm_actions.submit(seat, buttons[0]["id"], confirmed=True)

    def ready(session, *, walking=None, last=None):
        # 副屏可能尚在收工具，或刚返回上一笔回执，还没发布下一组按钮。这里只读等候。
        deadline = time.monotonic() + (95 if walking else 4)
        while True:
            check()
            view = farm_actions.list_actions(seat)
            if view["session"] != session or view.get("map") != "Farm" or not view.get("focused"):
                raise RuntimeError("出货场景变化，已停止。")
            if (walking or last) and (view.get("receipt") or {}).get("request") != (walking or last):
                raise RuntimeError("出货被其他操作替换。")
            if view.get("busy"):
                if not walking or not view.get("shipping"):
                    raise RuntimeError("本席已在执行其他操作。")
            else:
                if walking and view.get("stopped") == "无路到出货箱":
                    return None
                if walking and view.get("stopped") != "已到出货箱旁":
                    raise RuntimeError(view.get("stopped") or "出货行走未核实。")
                panel = view["panels"].get("ship") or {}
                if panel.get("adjacent"):
                    if any(b["op"] == "ship.send" for b in view["buttons"]):
                        return view
                elif not last and not walking and any(b["op"] == "ship.walk" for b in view["buttons"]):
                    return view
            if time.monotonic() >= deadline:
                raise RuntimeError("未确认出货箱或本席按钮。")
            time.sleep(.2)

    def approach(session):
        view = ready(session)
        if view["panels"]["ship"]["adjacent"]:
            return view
        reply = press(view, "ship.walk")
        if reply["result"] == "无路到出货箱":
            return None
        if reply["result"] != "已开始走向出货箱":
            raise RuntimeError(reply["result"])
        request = reply["request"]
        try:
            result = ready(session, walking=request)
            request = None
            return result
        finally:
            # 只停本次走路。首个回执与停止按钮可能相隔一个刷新周期。
            if request:
                for _ in range(8):
                    now = farm_actions.list_actions(seat)
                    if (now["session"] != session or not now.get("shipping")
                            or (now.get("receipt") or {}).get("request") != request):
                        break
                    stop = next((b for b in now["buttons"] if b["op"] == "play.stop"), None)
                    if stop:
                        farm_actions.submit(seat, stop["id"])
                        break
                    time.sleep(.2)

    try:
        if type(day) is not int or not stamp or not local_stamp or item_id not in PRODUCE:
            raise RuntimeError("未核实农场、日期或作物。")
        check()
        before = _bag(seat, catalog, day)
        stack = _outgoing(before, item_id, "normal", quantity, keep)
        if (stack.get("safe") is not True or stack.get("stamp") != stamp or stack["count"] != keep+quantity
                or sum(i["id"] == item_id for i in before) != 1):
            raise RuntimeError("作物不是已确认的唯一普通堆叠，停止出货。")
        session = farm_actions.list_actions(seat)["session"]
        view = approach(session)
        check()
        if _bag(seat, catalog, day) != before:
            raise RuntimeError("出货途中背包变化，未投放。")
        if view is None:
            return 0
        # 原版左键交整堆，右键交一份。与此前库存合堆时，每一份都重验身份和余量。
        remaining = quantity
        while remaining:
            count = keep + remaining
            n = 1 if keep else remaining
            expected = dict(id=item_id, slot=stack["slot"], stamp=local_stamp, count=count, quantity=n)
            receipt = press(view, "ship.send", expected)
            if receipt["result"] != f"已核实出货 ×{n}":
                raise RuntimeError(receipt["result"])
            check()
            after = [dict(i, count=count-n) if i is stack else i for i in before if i is not stack or count>n]
            _bag(seat, catalog, day, expected=lambda bag: bag == after)
            remaining -= n
            if remaining:
                view = ready(session, last=receipt["request"])
        return quantity
    except (SystemExit, OSError, ValueError, KeyError) as exc:
        raise RuntimeError("出货停止，未重试，请核对存档和物品。" + str(exc)) from exc


def ship(seat, item_id, quality, quantity, *, keep, confirm=False):
    """按指定 ID 和品质出货。上游只取同名首堆，且没有品质参数。"""
    if confirm is not True:
        raise ValueError("出货须明确确认 --confirm")
    with crew.control_lock():
        day, _, me = _state(seat)
        if me["location"] != "Farm":
            raise ValueError("出货须先到 Farm")
        catalog = crew.list_tools(seat)
        before = _bag(seat, catalog, day)
        stack = _outgoing(before, item_id, quality, quantity, keep)
        if any(i["id"] == item_id and i["quality"] != stack["quality"] for i in before):
            raise ValueError("出货无法区分同种物品的混合品质，请先分开")
        if stack["count"] < quantity:
            raise ValueError("出货只取第一堆，首堆份数不足")
        if _state(seat, day)[2]["location"] != "Farm":
            raise RuntimeError("已离开 Farm，停止出货")
        return _ship_once(seat, catalog, day, before, item_id, quality, quantity, stack["mcpName"])


def take(seat, item, quality, quantity, location, tile):
    """只取明确指定的相邻普通箱中，显示全名、品质和数量均已核实的物品。"""
    if (not item or item != item.strip() or item.casefold() in ("everything", "all")
            or quality not in QUALITIES.values() or type(quantity) is not int or quantity <= 0):
        raise ValueError("请明确指定物品显示全名、品质和正整数份数")
    with crew.control_lock():
        day, _, me = _state(seat)
        _adjacent(me, location, tile)
        catalog = crew.list_tools(seat)
        before = _bag(seat, catalog, day, require_space=True)
        spot = f"({tile[0]},{tile[1]})"
        view = _read(seat, catalog, "look")
        if not any(line.startswith("  O Chest (") and spot in line.rpartition(": ")[2].split()
                   for line in view.splitlines()):
            raise ValueError("目标格未发现普通箱子")
        # list 会开关一次箱子，紧接着再开箱可能失败。all 直接读取清单，只有 take 开箱。
        report = _read(seat, catalog, "chest", action="all", reason="Check selected supplies")
        rows = re.findall(r"^- chest(?: \([^\r\n]*?\))? at " + re.escape(f"{location} {spot}: ")
                          + r"([^\r\n]+)", report, re.M)
        label = item if quality == "normal" else f"{item} ({quality})"
        amounts = [int(n) for row in rows for part in row.split(", ")
                   for n, _, name in [part.partition(" ")] if n.isdecimal() and name == label]
        if len(rows) != 1 or len(amounts) != 1 or amounts[0] < quantity:
            raise ValueError("未能核实普通箱子或指定品质、份数，请使用箱内物品显示全名")
        _adjacent(_state(seat, day)[2], location, tile)
        text, ok = crew.call(seat, "chest", catalog=catalog, action="take", x=tile[0], y=tile[1],
                             item=item, quality=quality, quantity=quantity, reason="Take selected supplies")
        verified = (ok and text.startswith(f"Took {quantity}x {item} ({quality}) from ")
                    and f" at {spot}." in text)
        return _receipt(seat, catalog, day, before, text, verified, None, quality, quantity, chest=True, item=item)


def craft(seat, recipe=None, quantity=1, keep=()):
    with crew.control_lock():
        day, _, _ = _state(seat)
        catalog = crew.list_tools(seat)
        recipes = _read(seat, catalog, "craft")
        if not recipe:
            return dict(seat=seat, text=recipes)
        match = re.search(r"^  " + re.escape(recipe) + r"(?: \(makes (\d+)\))?: (.+) \[you can craft (\d+)\]\r?$",
                          recipes, re.M)
        if not match or type(quantity) is not int or not 1 <= quantity <= min(99, int(match[3])):
            raise ValueError("请指定当前可制作的完整配方名与可用次数")
        before = _bag(seat, catalog, day)
        needs = Counter()
        for ingredient in match[2].split(", "):
            amount, label = ingredient.split(" ", 1)
            keys = {(i["id"], QUALITIES[i["quality"]]) for i in before if i["mcpName"] == label}
            # 原生 craft 无品质参数，混合品质或类别配方不能保证消耗顺序。
            if len(keys) != 1:
                raise ValueError(f"{label} 的物品 ID 或品质不唯一，未消耗材料")
            needs[keys.pop()] += int(amount) * quantity
        _reserve(before, needs, keep)
        _state(seat, day)
        text, ok = crew.call(seat, "craft", catalog=catalog, recipe=recipe, quantity=quantity,
                             reason="Make requested supplies")
        after = _bag(seat, catalog, day)
        spent = _counts(before) - _counts(after)
        output = sum(i["count"] for i in after if i["mcpName"] == recipe) - sum(
            i["count"] for i in before if i["mcpName"] == recipe)
        verified = (ok and text.startswith(f"Crafted {quantity}x {recipe}") and spent == needs
                    and output == quantity * int(match[1] or 1))
        return dict(seat=seat, status="done" if verified else "unknown", produced=output, text=text)


def animals(seat, action="list", name=None):
    if action not in ("list", "pet", "feed", "collect") or (name and action != "pet"):
        raise ValueError("只支持查看、抚摸、喂养和收取。仅抚摸可指定名字")
    with crew.control_lock():
        day, _, me = _state(seat)
        catalog = crew.list_tools(seat)
        before = _read(seat, catalog, "animals", action="list")
        if action == "list":
            return dict(seat=seat, text=before)
        if before.startswith("No farm animals") or (action == "collect" and me.get("energy", 0) <= 2):
            return dict(seat=seat, status="blocked", text="尚无动物或体力不足", before=before)
        inventory = _inventory(seat, catalog) if action == "collect" else None
        _, _, here = _state(seat, day)
        if here["location"] != me["location"]:
            raise RuntimeError("已换图，请重新选择动物")
        args = dict(action=action, reason="Care for farm animals")
        if name:
            args["name"] = name
        text, ok = crew.call(seat, "animals", catalog=catalog, **args)
        _state(seat, day)
        after = _read(seat, catalog, "animals", action="list")
        status = "unknown"
        if action == "feed":
            filled = re.match(r"Filled the troughs in .+?: (\d+)/(\d+) have hay now", text)
            if ok and filled and before != after:
                status = "done" if filled[1] == filled[2] else "partial"
        else:
            changed = before != after
            if action == "collect":
                slots = _inventory(seat, catalog)
                changed = sum(n for _, n, _ in slots.values()) > sum(n for _, n, _ in inventory.values())
            counts = re.findall(r"(?:Picked up from the floor:|Harvested|Pet) (\d+) of (\d+)", text)
            if ok and changed and any(int(n) for n, _ in counts):
                status = "done" if all(n == total for n, total in counts) else "partial"
        return dict(seat=seat, status=status, text=text, after=after)


def _move(seat, steps, gather):
    day, host, me = _state(seat)
    location = host["location"]
    catalog = crew.list_tools(seat)
    for step in range(steps):
        _, host, me = _state(seat, day)
        if host["location"] != location:
            return dict(seat=seat, status="stopped", reason="房主已换图")
        if me["location"] != location:
            if not gather or step:
                return dict(seat=seat, status="stopped", reason="队友与房主不在同一张地图")
            tool, args = "travel_to", {"location": location}
        elif _distance(host["tile"], me["tile"]) > 1:
            tool, args = "walk_to", dict(x=host["tile"][0], y=host["tile"][1])
        elif gather:
            break
        else:
            time.sleep(0.5)
            continue
        _, args = crew.validate(seat, dict(tool=tool, args=json.dumps(args)), me["location"])
        text, ok = crew.call(seat, tool, catalog=catalog, **args)
        if not ok:
            return dict(seat=seat, status="blocked", reason=text)
        time.sleep(0.5)
    _, host, me = _state(seat, day)
    if host["location"] != location or me["location"] != location:
        return dict(seat=seat, status="stopped", reason="地图已变化或未到达")
    nearby = _distance(host["tile"], me["tile"]) <= 1
    return dict(seat=seat, status="arrived" if nearby else "blocked", location=location,
                tile=me["tile"], host=host["tile"])


def follow(seat, steps=3):
    if type(steps) is not int or not 1 <= steps <= 120:
        raise ValueError("跟随轮数须在 1 至 120 之间")
    with crew.control_lock():
        return _move(seat, steps, False)


def gather(seat=None):
    with crew.control_lock(), ThreadPoolExecutor(max_workers=len(crew.SEATS)) as pool:
        targets = [seat] if seat else crew.online(crew.check(wait=False)[0])
        jobs = {s: pool.submit(_move, s, 2, True) for s in targets}
        return {s: job.result() for s, job in jobs.items()}


def relay(seat, action, tiles):
    """只在本次命令下交接原任务中确认未完成的格，未知回执不重做。"""
    with crew.control_lock():
        state = crew.check(seat, wait=False)[0]
        day = state["day"]
        first = crew.work_tiles(seat, action, tiles, day=day)
        attempts = [first]
        for other in crew.online(state):
            if other == seat:
                continue
            todo = attempts[-1]["remaining"]
            if not todo or crew.STOP.exists():
                break
            # 每次按原责任田复核，已完成和结果不明的格都不交给下一人。
            handoff = dict(first, remaining=todo, done=[p for a in attempts for p in a["done"]],
                           unknown=[p for a in attempts for p in a["unknown"]])
            attempts.append(crew.work_tiles(other, action, todo, day=day, handoff=handoff))
        remaining = attempts[-1]["remaining"]
        unknown = [p for a in attempts for p in a["unknown"]]
        return dict(status="partial" if remaining or unknown else "done", attempts=attempts,
                    done=[p for a in attempts for p in a["done"]], remaining=remaining, unknown=unknown)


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
    return int(any(row.get("status") not in (None, "done", "arrived") for row in rows))


if __name__ == "__main__":
    raise SystemExit(main())
