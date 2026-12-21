"""久别重逢。只核对在线名册、最近同场日和当前站位，不派单。"""

from collections import deque
from itertools import permutations
import time

from farm_arrival import _tile
import farm_crew as crew
from farm_gateway import Gateway, grant_ready
import farm_journal
import farm_schedule
import farm_together


def _present(frame):
    # bags 来自 getOnlineFarmers()。副屏刚加入、掉帧或未绑定时，单看 native.seats 会误判缺席。
    control = frame["control"]
    players, native = control["players"], control["native"]
    night = native["night"]
    seats = native["seats"]
    if (frame.get("paused") is not False or not seats or not isinstance(seats, dict)
            or not farm_journal._day(night.get("day")) or night["day"] != control["day"]
            or any(night.get(k) is not False for k in ("changingDay","readyCheck","due","blocked"))
            or type(native["farmUpdated"]) is not int
            or not 0 <= int(time.time()*1000) - native["farmUpdated"] <= 3000
            or set(players) != {"p1", *seats}
            or any(p.get("focused") is not True for p in players.values())):
        return None
    online = [bag["name"] for bag in frame["bags"]]
    if (len(online) != len(players) or len(set(online)) != len(online)
            or set(online) != {p["name"] for p in players.values()}):
        return None
    client = Gateway(lambda: frame)
    rows = {s:client.view(s) for s in sorted(seats)}
    if any(row["seatConflict"] or row["name"] != players[s]["name"] for s,row in rows.items()):
        return None
    return rows


def roster(frame):
    """当前全体在线助手的农民 ID。未勾选的也在内，不能核实时不补空名册。"""
    try:
        rows = _present(frame)
        return tuple(row["farmer"] for row in rows.values()) if rows else None
    except (RuntimeError, ValueError, TypeError, KeyError, AttributeError):
        return None


def returning(day, history, actors):
    """返回 (欢迎者, 归来者, 上一次同场日)。间隔中每个游戏日都须有欢迎者在场的记录。"""
    if (not farm_journal._day(day) or day < 4 or not isinstance(actors, dict) or not isinstance(history, dict)
            or not actors.keys() <= {"p2","p3","p4"} or not all(farm_journal._day(d) for d in history)):
        return []
    ids, screens = {}, set()
    for seat, actor in actors.items():
        if (not isinstance(actor, (list,tuple)) or len(actor) != 2 or not farm_journal._id(actor[0])
                or type(actor[1]) is not int or actor[1] <= 0 or actor[0] in ids.values() or actor[1] in screens):
            return []
        ids[seat] = actor[0]
        screens.add(actor[1])
    today = history.get(day)
    if not isinstance(today, (set,frozenset)) or not set(ids.values()) <= today:
        return []
    result = []
    for speaker,guest in permutations(sorted(ids),2):
        for date in range(day-1,-1,-1):
            members = history.get(date)
            if (not isinstance(members, (set,frozenset)) or ids[speaker] not in members
                    or not all(farm_journal._id(farmer) for farmer in members)):
                break
            if ids[guest] in members:
                if day-date >= 4:
                    result.append((speaker,guest,date))
                break
    return result


def _pair(frame, speaker, guest, actors, manual):
    try:
        rows = _present(frame)
        company = frame.get("company") or {}
        if (not rows or speaker == guest or farm_together._called(frame) or company.get("harvest")
                or company.get("cast") or not farm_schedule.paths_current(frame)):
            return None
        players = frame["control"]["players"]
        if any(players["p1"].get(k) for k in ("menu","busy","festival","minigame","activeRequest")):
            return None
        a, b = rows[speaker], rows[guest]
        if any(type(n) is not int or a["teamManual"].get(s,0) != n for s,n in manual.items()):
            return None
        for row in (a,b):
            s = row["seat"]
            farmer, screen = actors[s]
            if (type(screen) is not int or (row["farmer"],row["screen"]) != (farmer,screen)
                    or row["manual"] != manual[s] or not crew._ready(frame,row)
                    or row["map"] != "Farm" or row["menu"] or not _tile(row["tile"])
                    or players[s].get("busy") or players[s].get("activeRequest")):
                return None
        if (tuple(a["tile"]) == tuple(b["tile"]) or not grant_ready(a) or "emote" not in a["capabilities"]
                or not farm_together._ID.fullmatch(a["grants"].get("emote",""))
                or "emote:hi" not in crew.idle_options(frame,a)):
            return None
        return a, b
    except (RuntimeError, ValueError, TypeError, KeyError, AttributeError):
        # 换日、接管、正在刷新或角色无法绑定时，不拿上一帧的站位作准。
        return None


def meeting(frame, speaker, guest, actors, manual):
    pair = _pair(frame, speaker, guest, actors, manual)
    return pair is not None and farm_together._near(pair[0]["tile"], pair[1]["tile"])


def approach(frame, speaker, guest, actors, manual):
    """只走同图四步内的空地，避免穿过房主、旁人和障碍；到达后仍须重新核实 meeting。"""
    pair = _pair(frame, speaker, guest, actors, manual)
    if not pair:
        return None
    a,b = pair
    paths = frame["routine"].get("paths")
    grant = a["grants"].get("walk")
    if (not paths or farm_together._near(a["tile"], b["tile"]) or "walk" not in a["capabilities"]
            or not isinstance(grant,str) or not farm_together._ID.fullmatch(grant)):
        return None
    width, height = paths["width"], paths["height"]
    seen = set()
    for row in frame["control"]["native"]["seats"].values():
        if row.get("map") == "Farm":
            if not _tile(row.get("tile")) or row["tile"][0] >= width or row["tile"][1] >= height:
                return None
            seen.add(tuple(row["tile"]))
    host = frame.get("host") or {}
    if not isinstance(host,dict) or not host.get("map"):
        return None
    if host["map"] == "Farm":
        spot = (host.get("x"),host.get("y"))
        if not _tile(spot):
            return None
        seen.add(spot)
    # 周围的物件可能在测绘后才放下；既不踩上去，也不从它们中间穿行。
    world = a.get("world") or {}
    if not isinstance(world,dict) or not isinstance(world.get("nearby",[]),list):
        return None
    for item in world.get("nearby",[]):
        if not isinstance(item,dict) or not _tile((item.get("x"),item.get("y"))):
            return None
        if item.get("id"):
            seen.add((item["x"],item["y"]))
    gx,gy = b["tile"]
    queue = deque([(*a["tile"],0)])
    while queue:
        x,y,steps = queue.popleft()
        if abs(gx-x)+abs(gy-y) == 1:
            return x,y
        if steps == 4:
            continue
        for i,j in ((x-1,y),(x+1,y),(x,y-1),(x,y+1)):
            if (0 <= i < width and 0 <= j < height and (i,j) not in seen and paths["cells"][j*width+i] == "."):
                seen.add((i,j))
                queue.append((i,j,steps+1))
    return None
