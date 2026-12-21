"""python farm_permissions.py capabilities [p2|p3|p4] / walk p2 8,9 / water p2 12,14 13,14 / harvest p3 8,47"""
import argparse
import json
import re
import time

import farm_crew as crew
from farm_gateway import Gateway


def _json(data):
    return json.dumps(data, ensure_ascii=False, separators=(",", ":"))


def _available(view, *, closing=False):
    night = view.get("hostNight")
    return (not crew.STOP.exists() and view.get("paused") is False and view.get("seatConflict") is False
            and view.get("phase") == "ready" and "active" in view and view["active"] is None and view.get("map")
            and view.get("dialogue") is False and view.get("sleep") == "awake"
            and "menu" in view and (view["menu"] in crew.SAFE_MENUS if closing else view["menu"] is None)
            and type(view.get("time")) is int and 600 <= view["time"] < 2200
            and view.get("hostMenu") != "ReadyCheckDialog" and isinstance(night, dict)
            and type(night.get("day")) is int and night["day"] == view["day"]
            and all(night.get(k) is False for k in ("changingDay", "blocked", "due", "readyCheck")))


def _facts(view, key):
    data, stamp = view.get(key), view.get(key + "Updated")
    if (not isinstance(data, dict) or type(stamp) is not int or not 0 <= int(time.time()*1000)-stamp <= 3000
            or key == "world" and data.get("name") != view["name"]):
        raise ValueError("本席地图或农田采样不可读，请等新一帧。")
    return data


def _rows(source, key, *required):
    rows = source.get(key)
    fields = set(required)
    if not isinstance(rows, list) or any(not isinstance(r, dict) or not fields <= r.keys() for r in rows):
        raise ValueError("本席查询数据不可读。")
    return rows


def observe(view, tool, args):
    """查询只用本次采样，不把授权码、工单、箱子或物品实例标记发给模型。"""
    if tool == "inventory":
        from farm_tasks import inventory

        fields = ("slot", "id", "displayName", "name", "count", "quality")
        return _json(dict(space=view["space"], items=[{k: i.get(k) for k in fields} for i in inventory(view)]))
    if tool == "farm_summary":
        farm = _facts(view, "farm")
        left, top, right, bottom = crew.PLOTS[view["seat"]]

        def own(c):
            return left <= c["x"] <= right and top <= c["y"] <= bottom

        crops = _rows(farm, "crops", "x", "y", "water", "harvest")
        data = {op: [[c["x"], c["y"]] for c in crops if own(c) and c[op]] for op in ("water", "harvest")}
        data.update(empty=[[c["x"], c["y"]] for c in _rows(farm, "empty", "x", "y") if own(c)], pets=farm.get("pets"))
        return _json(data)
    world = _facts(view, "world")
    if tool == "look":
        radius = min(4, args.get("radius", 4))
        x, y = view["tile"]
        cells = [c for c in _rows(world, "nearby", "x", "y") if max(abs(x-c["x"]), abs(y-c["y"])) <= radius]
        return _json(dict(map=view["map"], tile=[x,y], radius=radius, nearby=cells))
    if tool == "calendar":
        data = {k: world.get(k) for k in ("year", "season", "dayOfMonth", "weather")}
        if None in data.values():
            raise ValueError("本季日历不可读。")
        data["calendar"] = _rows(world, "calendar", "day")
        data["birthdays"] = [p["name"] for p in _rows(world, "people", "birthday", "name") if p["birthday"]]
        return _json(data)
    if tool == "villagers":
        return _json(_rows(world, "people", "name", "map", "x", "y"))
    if tool == "quests":
        return _json(_rows(world, "quests", "id", "done"))
    raise ValueError("该查询不可用。")


def _send(client, view, op, tile, current, **options):
    if (not _available(view, closing=op == "close_menu") or op not in view["capabilities"]
            or current() is not True):
        raise RuntimeError("自由行动授权已变化。")
    job = client.submit(view["seat"], op, tile, expected=view, **options)
    timeout = 185 if op in ("fish", "rest") else 155 if op == "travel" else 65
    return client.wait(job, timeout=timeout, stop=lambda: current() is not True)


def _plant(client, view, args, current):
    from farm_growing import PRODUCTS, eligible
    from farm_tasks import inventory

    farm = _facts(view, "farm")
    choices = [i for i in inventory(view) if i.get("plain") is True and i.get("safe") is True
               and i["quality"] == 0 and i["id"].startswith("(O)")
               and args["item"] in (i["id"], i["id"][3:], i.get("displayName"), i.get("name"))]
    if len({i["id"] for i in choices}) != 1 or PRODUCTS.get(choices[0]["id"][3:]) not in eligible(farm):
        return "请指定本席可播的当季普通种子。", False
    # 只可逐堆使用原采样里已核实的普通种子，不为补足数量临时改拿新堆。
    sources = iter(choices)
    count = 0
    x, y, w, h = args["area"]
    empty = {(c["x"], c["y"]) for c in farm["empty"]}
    tiles = [[a,b] for b in range(y, y+h) for a in range(x, x+w) if (a,b) in empty]
    if not tiles:
        return "该范围暂无已确认可播的空锄地。", False
    result = dict(done=[], skipped=[], remaining=[], unknown=[])
    for index, tile in enumerate(tiles):
        try:
            if count == 0:
                seed = next(sources, None)
                if seed is None:
                    result["remaining"] = tiles[index:]
                    break
                count = seed["count"]
                data = dict(slot=seed["slot"], stamp=seed["stamp"], seedId=seed["id"][3:])
            # 结单与恢复授权可能相差一帧。只接受本单后紧邻的下一序号。
            latest = client.view(view["seat"])
            until = time.monotonic()+3
            while index and latest["phase"] == "unavailable" and current() and time.monotonic() < until:
                time.sleep(.1)
                latest = client.view(view["seat"])
            if (latest["nextSeq"] != view["nextSeq"] + int(index > 0) or latest["map"] != "Farm"
                    or not index and latest["grants"].get("sow") != view["grants"].get("sow")
                    or index and latest["sample"] <= view["sample"]
                    or any(latest[k] != view[k] for k in ("session", "routine", "day", "farmer", "screen", "manual"))):
                raise RuntimeError("授权或席位已变化。")
            view = latest
            if (dict(seed, count=count) not in inventory(view)
                    or PRODUCTS[data["seedId"]] not in eligible(_facts(view, "farm"))
                    or not any([c["x"],c["y"]] == tile for c in view["farm"]["empty"])):
                raise RuntimeError("种子堆或田况已变化。")
            row = _send(client, view, "sow", tile, current, data=data)
            if row["done"]:
                if row["evidence"].get("stackBefore") != count:
                    raise RuntimeError("实际消耗与目标种子堆不符。")
                count -= 1
        except (OSError, KeyError, TypeError, ValueError, RuntimeError):
            result.update(unknown=tiles[index:], reason="请核对本席权限、种子堆与实际田况。")
            break
        for key in result:
            result[key].extend(row[key])
        if row["status"] != "completed":
            result["unknown"].extend(tiles[index+1:])
            result["reason"] = row["reason"]
            break
    return _json(result), not (result["unknown"] or result["remaining"] or "reason" in result)


def execute(seat, tool, args, *, expected, current, team=None, receipt=None, face=None):
    """执行一条已确认的模型指令。控制器持锁，current 在本席执行期间仍核对同一局和工单。"""
    view = expected
    try:
        if (seat not in crew.SEATS or seat != view["seat"] or not isinstance(args, dict)
                or not _available(view, closing=tool == "close_menu") or current() is not True):
            return "当前席位未获授权。", False
        if tool == "say":
            text = args["text"]
            if (args.keys() != {"text"} or not isinstance(text, str) or not text.strip()
                    or text.lstrip().startswith("/") or not text.isprintable() or len(text.encode("utf-16-le")) > 224):
                return "请只发简短的普通聊天。", False
        else:
            tool, args = crew.validate_args(seat, tool, args, view["map"], view.get("menu"))
        if tool in crew.FREE or tool == "look":
            return observe(view, tool, args), True
        if tool in ("use_tool", "harvest"):
            op = "water" if tool == "use_tool" else "harvest"
            if op not in view["capabilities"]:
                return "田间操作尚未授权。", False
            result = crew.work_tiles(seat, op, args["tiles"], day=view["day"], authorized=current,
                                     stop=lambda: not current(), expected=view)
            groups = {key: result[key] for key in ("done", "skipped", "remaining", "unknown")}
            return _json(groups), result["status"] == "completed"

        client = Gateway()
        if tool == "plant":
            return _plant(client, view, args, current)
        op, target, options = tool, view["tile"], {}
        social = (view.get("options") or {}).get("social") or {}
        if tool == "walk_to":
            op, target = "walk", [args["x"], args["y"]]
        elif tool == "travel_to":
            op, destination = "travel", args["location"]
            if destination in ("Home", "Farm"):
                world = _facts(view, "world")
                if destination == "Home":
                    destination, target = world["home"], world["entry"]
                else:
                    target = world["farmGate"]
            else:
                options["enter_only"] = True
            options["destination"] = destination
        elif tool == "rest":
            world = _facts(view, "world")
            target = world["bed"]
            options.update(destination=world["home"], data=dict(amount=30))
        elif tool == "fish":
            from farm_tasks import inventory

            rods = [i for i in inventory(view) if i.get("type") == "StardewValley.Tools.FishingRod"]
            if not rods or view["space"] < 1:
                return "需要鱼竿和背包空位。", False
            rod = next((i for i in rods if i["slot"] == view.get("selectedSlot")), rods[0])
            options["data"] = dict(amount=1, slot=rod["slot"], stamp=rod["stamp"])
        elif tool == "talk_to":
            people = [p for p in _rows(view["options"], "visits", "name", "map", "tile")
                      if args["name"] in (p["name"], p.get("label"))]
            if len(people) != 1:
                return "没有可确认的交谈对象。", False
            person = people[0]
            op, target = "talk", person["tile"]
            options.update(destination=person["map"], data=dict(name=person["name"]))
        elif tool in ("clear_area", "till_area"):
            target = [args["x"], args["y"]]
            options["data"] = dict(width=args["w"], height=args["h"])
        elif tool == "close_menu":
            mark = social.get("menuStamp")
            latest = client.view(seat)
            if (not isinstance(mark, str) or not re.fullmatch("[0-9a-f]{32}", mark)
                    or latest.get("menu") != view.get("menu")
                    or latest["options"]["social"].get("menuStamp") != mark):
                return "菜单已变化，请玩家处理。", False
            options["data"] = dict(menu=mark)
        elif tool == "emote":
            if args["name"] not in social.get("emotes", ()):
                return "本席没有这个表情。", False
            options["data"] = dict(text=args["name"])
            if face is not None:
                if face == seat or face not in ("p1", "p2", "p3", "p4"):
                    return "无法确认要招呼的同伴。", False
                options["data"]["face"] = face
        elif tool == "say":
            options["data"] = args
        else:
            return "未授权的动作。", False
        if "destination" in options and not options["destination"]:
            return "无法确认目的地图。", False
        if team is not None:
            options["team"] = team
        result = _send(client, view, op, target, current, **options)
        if receipt is not None:
            receipt.update(result)
        if result["status"] != "completed":
            return _json(dict(status=result["status"], reason=result["reason"])), False
        evidence = result.get("evidence") or {}
        feedback = dict(status="completed", outcome=result.get("outcome", "done"),
                        map=options.get("destination", view["map"]), tile=evidence.get("actualTile", target))
        for key in ("cleared", "tilled", "skipped", "itemId", "itemDelta", "minutes", "energyAfter", "talked"):
            if key in evidence:
                feedback[key] = evidence[key]
        return _json(feedback), True
    except (KeyError, TypeError, OSError):
        return "本席数据不可读，请先核对游戏状态。", False
    except (ValueError, RuntimeError) as exc:
        return f"本席数据不可读或操作已中止，{exc}", False


def capabilities(seat):
    data = dict(seat=seat, player=crew.SEATS[seat], field=crew.PLOTS[seat], active=False,
                walk=False, water=False, harvest=False)
    try:
        view = Gateway().view(seat)
    except (KeyError, OSError, ValueError, RuntimeError) as exc:
        return dict(data, reason=str(exc))
    data.update(active=True, apiVersion=1, location=view.get("map"), day=view["day"], phase=view.get("phase"),
                menu=view.get("menu"), manual=view["manual"], tile=view.get("tile"))
    if (not _available(view)
            or not isinstance(view.get("capabilities"), list) or not isinstance(view.get("grants"), dict)):
        return data
    for op in ("walk", "water", "harvest"):
        token = view["grants"].get(op)
        if op != "walk" and (view["map"] != "Farm" or view.get("plot") != list(crew.PLOTS[seat])):
            continue
        data[op] = op in view["capabilities"] and isinstance(token, str) and bool(re.fullmatch("[0-9a-f]{32}", token))
    return data


def tile(text):
    x, y = text.split(",")
    return [int(x), int(y)]


def main(argv=None):
    parser = argparse.ArgumentParser(description="查看助手能力、同图移动或在自己责任田内逐格作业")
    commands = parser.add_subparsers(dest="action", required=True)
    commands.add_parser("capabilities").add_argument("seat", nargs="?", choices=tuple(crew.SEATS))
    walk = commands.add_parser("walk")
    walk.add_argument("seat", choices=tuple(crew.SEATS))
    walk.add_argument("tile", type=tile, metavar="X,Y")
    for action in ("water", "harvest"):
        command = commands.add_parser(action)
        command.add_argument("seat", choices=tuple(crew.SEATS))
        command.add_argument("tiles", type=tile, nargs="+", metavar="X,Y", help="指定一至八格")
    args = parser.parse_args(argv)
    try:
        if args.action == "capabilities":
            result = [capabilities(seat) for seat in ([args.seat] if args.seat else crew.SEATS)]
        else:
            with crew.control_lock():
                if args.action == "walk":
                    client = Gateway()
                    job = client.submit(args.seat, "walk", args.tile)
                    result = dict(client.wait(job), seat=args.seat, action=args.action, request=job["request"])
                else:
                    result = crew.work_tiles(args.seat, args.action, args.tiles)
    except (KeyError, OSError, ValueError, RuntimeError) as exc:
        parser.error(str(exc))
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return int(isinstance(result, dict) and result["status"] != "completed")


if __name__ == "__main__":
    raise SystemExit(main())
