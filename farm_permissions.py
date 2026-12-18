"""python farm_permissions.py capabilities [p2|p3|p4] / water p2 12,14 13,14 / harvest p3 8,47"""
import argparse
import json

import farm_crew as crew


def capabilities(seat):
    catalog = crew.list_tools(seat)
    data = dict(seat=seat, player=crew.SEATS[seat], field=crew.PLOTS[seat], tools=len(catalog),
                parameters={name: list(rule.get("properties", {})) for name, rule in catalog.items()})
    for action, name in (("water", "use_tool"), ("harvest", "harvest")):
        args = dict(tiles=[list(crew.PLOTS[seat][:2])], reason=crew.REASONS[name])
        if action == "water":
            args["tool"] = "Watering Can"
        data[action] = crew.supports(catalog, name, args)
    data["team"] = {name: crew.supports(catalog, name, args) for name, args in {
        "walk_to": dict(x=1, y=1, reason="Meet my team"),
        "animals": dict(action="pet", reason="Care for animals"),
        "craft": dict(recipe="Wood Fence", quantity=1, reason="Make a fence"),
        "chest": dict(action="store", x=1, y=1, item="Wood", quality="normal", quantity=1,
                      reason="Store supplies")
    }.items()}
    try:
        state, _, me = crew.check(seat, wait=False)
    except (SystemExit, RuntimeError) as exc:
        data.update(active=False, reason=str(exc) or "已停止或存档、角色不匹配")
    else:
        data.update(active=True, apiVersion=state.get("apiVersion"), location=me.get("location"),
                    menu=me.get("menu"), manual=crew.menu_block(me.get("menu")))
    return data


def tile(text):
    x, y = text.split(",")
    return [int(x), int(y)]


def main(argv=None):
    parser = argparse.ArgumentParser(description="查看助手能力，或在自己责任田内逐格作业")
    commands = parser.add_subparsers(dest="action", required=True)
    commands.add_parser("capabilities").add_argument("seat", nargs="?", choices=tuple(crew.SEATS))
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
                result = crew.work_tiles(args.seat, args.action, args.tiles)
    except (KeyError, OSError, ValueError, RuntimeError) as exc:
        parser.error(str(exc))
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 1 if isinstance(result, dict) and (result["remaining"] or result["unknown"]) else 0


if __name__ == "__main__":
    raise SystemExit(main())
