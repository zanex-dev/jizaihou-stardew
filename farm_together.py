"""本地日程的田间协作和雨天选点。"""

import re

from farm_arrival import _tile
import farm_crew as crew
from farm_gateway import Gateway, grant_ready
import farm_schedule


_ID = re.compile("[a-f0-9]{32}")


def _wet(frame):
    return {tuple(p) for p in frame["routine"]["farm"].get("settled", ()) if _tile(p)}


def _near(a, b):
    return max(abs(a[0]-b[0]), abs(a[1]-b[1])) <= 2


def other_end(frame, signal, crops, workers, plots, left):
    """只调整当轮一格。横、竖择更长的连续作物段，空地、成熟株和责任田边界都截断。"""
    start = signal.get("x"), signal.get("y")
    host = frame.get("host") or {}
    if host.get("map") != "Farm" or not _tile(start):
        return None
    wet = _wet(frame)
    if start not in wet:
        return None
    # 已湿的格不在待办中，和干格用同一套所有权判定。
    owners = farm_schedule._tiles([dict(x=x, y=y, water=True) for x,y in wet], plots)
    seat = owners.get(start, (None,))[0]
    if seat not in workers or not left[seat] or farm_schedule._capacity(workers[seat]).get("water", 0) < 1:
        return None
    dry = farm_schedule._tiles(crops, plots)
    best = ()
    for dx, dy in ((1,0), (-1,0), (0,1), (0,-1)):
        line = [start]
        x, y = start
        while True:
            x, y = x+dx, y+dy
            tile = (x,y)
            if (owners.get(tile) or dry.get(tile)) != (seat,"water"):
                break
            line.append(tile)
            if (tile not in wet and tile != (host.get("x"), host.get("y"))
                    and len(line) > len(best) and farm_schedule.can_work(workers[seat], tile)):
                best = tuple(line)
    if best:
        return seat, best


def meet(frame, row, line):
    host = frame.get("host") or {}
    point = host.get("x"), host.get("y")
    return (host.get("map") == row.get("map") == "Farm" and _tile(point) and _tile(row.get("tile"))
            and _near(point, row["tile"]) and any(_near(point, p) for p in line)
            and _wet(frame).issuperset(line))


def passing(frame, row):
    host = frame.get("host") or {}
    point = host.get("x"), host.get("y")
    company = frame.get("company") or {}
    p1 = frame["control"]["players"]["p1"]
    return (not _called(frame) and not company.get("harvest") and not company.get("cast")
            and not any(p1.get(k) for k in ("menu", "busy", "festival", "minigame"))
            and host.get("map") == row.get("map") == "Farm"
            and _tile(point) and _tile(row.get("tile")) and point != tuple(row["tile"])
            and _near(point, row["tile"]))


def picked_near(line, frame, row):
    host = frame.get("host") or {}
    point = host.get("x"),host.get("y")
    return (not _called(frame) and host.get("map")==row.get("map")=="Farm"
            and _tile(point) and _tile(row.get("tile")) and _near(point,row["tile"])
            and any(_near(point,(x,y)) for x,y,_ in line))


def shore(frame, row, reserved):
    """只选同一次农场测绘中可走到的岸边，避开房主、队友和已经派出的站位。"""
    paths = frame["routine"].get("paths")
    if not paths or row.get("map") != "Farm" or not _tile(row.get("tile")):
        return None
    area = farm_schedule.region(frame, row)[0]
    busy = set(reserved)
    host = frame.get("host") or {}
    if host.get("map") == "Farm":
        busy.add((host.get("x"), host.get("y")))
    for s, other in frame["control"]["native"]["seats"].items():
        if s != row["seat"] and other.get("map") == "Farm" and _tile(other.get("tile")):
            busy.add(tuple(other["tile"]))
    spots = {tuple(p) for p in paths.get("shores", ()) if _tile(p)}
    x, y = row["tile"]
    return min((spots & area) - busy, key=lambda p: (abs(x-p[0]) + abs(y-p[1]), p), default=None)


def _called(frame):
    company = frame.get("company", {})
    if not isinstance(company, dict) or company.get("follow") or company.get("water"):
        return True
    # 主屏 help 也会镜像最后一张 F5 票。只有同一张票已经收回执时才忽略它。
    help_ticket = frame.get("help")
    for order in frame.get("orders") or ():
        ticket, receipt = order.get("ticket"), order.get("receipt")
        if (order.get("pending") or not isinstance(ticket, dict) or not ticket.get("id")
                or not isinstance(receipt, dict) or receipt.get("id") != ticket["id"]):
            return True
        if "pot" in ticket and ticket == help_ticket:
            help_ticket = None
    return help_ticket is not None


def shore_meeting(frame, speaker, angler, shore, actors, manual, request=None):
    """只观察同一帧内正在拉鱼的原单。仅打招呼者需要空闲和有效的表情授权。"""
    if speaker == angler or not _tile(shore):
        return None
    try:
        client = Gateway(lambda: frame)
        guest, fisher = client.view(speaker), client.view(angler)
        players = frame["control"]["players"]
        if (_called(frame) or any(players["p1"].get(k) for k in ("menu", "busy", "festival", "minigame"))
                or any(type(n) is not int or guest["teamManual"].get(s, 0) != n for s, n in manual.items())):
            return None
        for row in (guest, fisher):
            seat = row["seat"]
            panel = players[seat]
            farmer, screen = actors[seat]
            if (row["seatConflict"] or type(screen) is not int or (row["farmer"], row["screen"]) != (farmer, screen)
                    or row["manual"] != manual[seat] or panel.get("name") != row["name"]
                    or panel.get("focused") is not True or panel.get("activeRequest")
                    or panel.get("festival") or panel.get("minigame") or not _tile(row.get("tile"))
                    or row["map"] != "Farm" or panel.get("map") != "Farm"):
                return None
        spot = list(shore)
        if (fisher["tile"] != spot or guest["tile"] == spot or not _near(guest["tile"], spot)
                or not farm_schedule.paths_current(frame) or spot not in frame["routine"]["paths"]["shores"]
                or players[speaker].get("busy") or not grant_ready(guest) or "emote" not in guest["capabilities"]
                or not _ID.fullmatch(guest["grants"].get("emote", ""))
                or "emote:hi" not in crew.idle_options(frame, guest)):
            return None
        # NativeStarted 会暂时收起副屏的菜单字段，真实钓鱼条和原单取自本席同一次 Capture。
        active = fisher.get("active")
        if (fisher["phase"] != "busy" or fisher["menu"] != "BobberBar" or fisher["dialogue"]
                or fisher["sleep"] != "awake" or players[angler].get("menu") not in (None, "BobberBar")
                or not isinstance(active, dict) or active["op"] != "fish" or active["status"] != "running"
                or type(active["seq"]) is not int or not 0 < active["seq"] == fisher["nextSeq"]-1):
            return None
        for key in ("save", "session", "day", "routine", "seat", "farmer", "manual"):
            if type(active[key]) is not type(fisher[key]) or active[key] != fisher[key]:
                return None
        current = active["request"]
        if _ID.fullmatch(current) and (request is None or current == request):
            return current
    except (RuntimeError, ValueError, TypeError, KeyError, AttributeError):
        # 席位正在刷新或原单无法核实。没有可用于致意的任务号。
        return None
    return None
