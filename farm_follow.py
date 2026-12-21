"""房主 F4 邀请一席同行。在店外会合后可原地等候，再按 F4、换人或离开支持区域就回农场。
夜晚直接交还就寝安排。
每段占本席一个日程任务。额外授权跟钓时，房主浮漂入水后可在身边试钓一次。
"""
from copy import deepcopy
from math import isfinite
from pathlib import Path
import re
import tempfile
import time

import farm_arrival as arrival
import farm_crew as crew
import farm_memories
import farm_schedule
from farm_gateway import FOLLOW_MAPS as PLACES, Gateway, grant_ready
from farm_tasks import inventory


_TIMEOUT = {"walk":65, "travel":155, "fish":185, "emote":10}
# 仅识别房主从已会合的外图进入这些地点。室内坐标不能当门口坐标，也不扩大可派单地图。
OUTSIDE = {
    "SeedShop":"Town", "Blacksmith":"Town", "Hospital":"Town", "CommunityCenter":"Town",
    "ArchaeologyHouse":"Town", "ManorHouse":"Town", "FishShop":"Beach",
    "AnimalShop":"Forest", "ScienceHouse":"Mountain", "FarmHouse":"Farm",
}
_ENTRY_GRACE = 3
_DOOR_WAIT = 90


def _distance(a, b):
    return max(abs(a[0]-b[0]), abs(a[1]-b[1]))


def _valid(ticket):
    return (isinstance(ticket, dict) and isinstance(ticket.get("id"), str)
            and re.fullmatch("[a-f0-9]{32}", ticket["id"]) is not None)


def wait_hint(ticket, code):
    """一张 F4 邀约对应一条临时原因。游戏只读固定短码，不能用它派单或确认接单。"""
    if not _valid(ticket):
        raise ValueError("同行邀约无效")
    path = Path(tempfile.gettempdir()) / f"stardew-trio-{ticket['id']}.follow"
    with path.open("xb") as stream:
        stream.write(code.encode("ascii"))
    return path


def _detour(actor, host, goal):
    """房主继续直走时走完当前一段。折返或拐弯后，绕旧点多走四格以上才改道。"""
    if actor.get("map") != host["map"] or not arrival._tile(actor.get("tile")):
        return False
    now = (host["x"], host["y"])
    extra = sum(abs(a-b)+abs(b-c)-abs(a-c) for a,b,c in zip(actor["tile"], goal, now))
    return _distance(goal, now) > 5 and (extra >= 4 or _distance(actor["tile"], now) <= 2)


def _smile(frame, row):
    if not farm_memories.rain(frame) or frame.get("help") or any(o.get("pending") for o in frame.get("orders") or ()):
        return None
    moves = crew.idle_options(frame, row)
    return next((name for name in ("happy", "heart") if "emote:"+name in moves), None)


def _rod(row):
    energy = row.get("energy")
    if (not row["grants"].get("fish") or type(energy) not in (float, int) or not isfinite(energy)
            or energy < 8 or row.get("space", 0) < 1):
        return None
    rods = [item for item in inventory(row) if item.get("type") == "StardewValley.Tools.FishingRod"]
    if rods:
        rod = next((item for item in rods if item["slot"] == row.get("selectedSlot")), rods[0])
        return dict(amount=1, slot=rod["slot"], stamp=rod["stamp"])


def _occupied(frame, seat):
    seats = frame["control"]["native"]["seats"]
    busy = {tuple(p["tile"]) for s, p in seats.items()
            if s != seat and p.get("map") == "Farm" and arrival._tile(p.get("tile"))}
    if seats[seat]["map"] == "Farm":
        world = seats[seat].get("world") or {}
        busy.update((item["x"], item["y"]) for item in world.get("nearby") or () if item.get("id"))
    host = frame.get("host") or {}
    if host.get("map") == "Farm":
        busy.add((host.get("x"), host.get("y")))
    return busy


def _neighbor(frame, origin, busy):
    """跨图时本席看不到农场，用当前测绘核对原地周围，再由原生寻路确认。"""
    if not farm_schedule.paths_current(frame):
        return None
    seat = origin["seat"]
    x, y = origin["tile"]
    reserved = busy | {(x,y)}
    if frame["control"]["native"]["seats"][seat]["map"] != "Farm":
        area = farm_schedule.region(frame, origin)
        if area:
            reserved.update((i,j) for i in range(x-1,x+2) for j in range(y-1,y+2) if (i,j) not in area[0])
    return arrival.nearby_tile(frame, dict(map="Farm", x=x, y=y), seat, reserved=reserved)


class Follow:
    def __init__(self, seat, ticket, origin):
        self.seat, self.ticket = seat, deepcopy(ticket)
        self.origin = origin

    def _host(self, frame, *, places=PLACES):
        host = frame.get("host") or {}
        company = frame.get("company")
        if (isinstance(company, dict) and company.get("follow") == self.ticket and host.get("map") in places
                and arrival._tile((host.get("x"), host.get("y")))):
            return host
        return None

    def run(self, read, team, *, fish=False, report=print, on_wait=None):
        """read 每次都复核日程的控制权。撤单按原 request 等终态，绝不重投未决动作。"""
        origin, seat = self.origin, self.seat
        if (not _valid(self.ticket) or self.ticket.get("to") not in ("auto", seat)
                or origin.get("seat") != seat or origin.get("map") != "Farm" or not arrival._tile(origin.get("tile"))):
            return dict(status="blocked", text="同行点名或出发位置不明确。")
        revoked = False
        frame = None

        def poll():
            # wait 对临时读取异常会继续查原单。一旦上层撤权，只允许对账，不能再派单。
            nonlocal frame, revoked
            try:
                frame = read()
                manual = frame["routine"]["manual"]
                if (crew.STOP.exists() or frame["routine"]["id"] != origin["routine"]
                        or any(manual.get(s, 0) != n for s, n in team.items())):
                    revoked = True
                return frame
            except (RuntimeError, OSError, ValueError, KeyError, TypeError) as exc:
                revoked = True
                raise RuntimeError(str(exc)) from exc

        client = Gateway(poll)
        name = origin["name"]
        previous = origin
        returning = greeted = cast = fished = cheer = False
        meeting = visit = None
        announced = expired = False
        home = origin["tile"]
        failed = None
        visited = None
        tried = set()
        waited = 0
        pending = False
        try:
            while True:
                row = client.view(seat)
                # 只看收竿后的第一帧，进门、错身或接到新请求时不补发表情。
                caught_now, cheer = cheer, False
                if (revoked or crew._scene(row) != crew._scene(origin) or row["seatConflict"]
                        or row["paused"] is not False):
                    return dict(status="cancelled", text=f"{name} 已交还控制。")
                if arrival.late(frame):
                    return dict(status="done", text=f"{name} 结束同行，交回就寝安排。")
                if (row["map"] not in PLACES or not arrival._tile(row["tile"])
                        or crew.activity_key(row) != crew.activity_key(previous) or row["sample"] < previous["sample"]):
                    return dict(status="unknown", text=f"{name} 的位置或任务已变，停止同行。")
                host = self._host(frame)
                p1_map = frame["control"]["players"]["p1"].get("map")
                if meeting and not returning:
                    street, until = meeting
                    inside = self._host(frame, places=OUTSIDE)
                    now = time.monotonic()
                    if visit:
                        room, deadline = visit
                        location = (host or inside or {}).get("map")
                        if now >= deadline:
                            expired = returning = True
                        elif location not in (room, street) or p1_map not in (room, street):
                            returning = True
                        elif location != p1_map:
                            if now <= until:
                                time.sleep(.25)
                                continue
                            returning = True
                        elif location == room:
                            meeting = street, now + _ENTRY_GRACE
                            time.sleep(.4)
                            continue
                        else:
                            meeting = visit = None
                    elif inside and now <= until and OUTSIDE[inside["map"]] == street == row["map"]:
                        # 主屏位置发布快于 P1 面板。只在短暂的过门期内等两边读数对齐。
                        if p1_map != inside["map"]:
                            time.sleep(.25)
                            continue
                        meeting = street, now + _ENTRY_GRACE
                        visit = inside["map"], now + _DOOR_WAIT
                        if not announced:
                            announced = True
                            report(f"{name} 在门外等你，{_DOOR_WAIT} 秒内出来就继续同行。")
                            if on_wait is not None:
                                on_wait()
                        time.sleep(.4)
                        continue
                if row["hostNight"].get("blocked"):
                    # 房主开菜单、过门或过场期间暂停派单。
                    time.sleep(.25)
                    continue
                if row.get("phase") == "unavailable" or not grant_ready(row):
                    if waited < 12:
                        waited += 1
                        time.sleep(.1)
                        continue
                if not crew._ready(frame, row) or row.get("menu") or not grant_ready(row):
                    return dict(status="cancelled", text=f"{name} 暂时无法行动，已停止同行。")
                waited = 0
                returning = returning or not host
                data = None
                smile = None
                if returning:
                    busy = _occupied(frame, seat)
                    if home is None or (home == origin["tile"] and tuple(home) in busy):
                        home = _neighbor(frame, origin, busy)
                    if not home or tuple(home) in busy:
                        return dict(status="blocked", text=f"{name} 的出发处和相邻格都没有可确认的空位。")
                    place, tile = "Farm", home
                    if row["map"] == place and row["tile"] == tile:
                        where = "农场出发处" if tile == origin["tile"] else "农场出发处的相邻格"
                        reason = "门外等候超时" if expired else failed or "结束同行"
                        result = dict(status="blocked" if failed else "done",
                                      text=f"{name} {reason}，已回到{where}。")
                        if visited and not failed:
                            result["visited"] = visited
                        if fished and not failed:
                            result["fished"] = True
                        return result
                else:
                    place = host["map"]
                    point = (host["x"], host["y"])
                    close = row["map"] == place and 1 <= _distance(row["tile"], point) <= 2
                    if close:
                        if p1_map == place:
                            meeting = place, time.monotonic() + _ENTRY_GRACE
                            if place != "Farm":
                                visited = place
                        if not greeted:
                            report(f"{name} 跟上房主了。再按 F4 结束同行。")
                            greeted = True
                        if fish and not cast and place != "Saloon" and _valid(frame["company"].get("cast")):
                            signal = frame["company"]["cast"]
                            data = _rod(row)
                            if not data:
                                cast = True
                                report(f"{name} 留在岸边陪伴，钓鱼需要鱼竿、背包空位和至少 8 点体力。")
                        if caught_now and p1_map == place:
                            smile = _smile(frame, row)
                            if smile:
                                data = {"text":smile, "face":"p1"}
                        if not data:
                            time.sleep(.3)
                            continue
                        tile = row["tile"]
                    else:
                        meeting = None
                        tile = arrival.nearby_tile(frame, host, seat, reserved=tried | {point})
                        if not tile:
                            failed, returning = "找不到安全的同行位置", True
                            continue
                op = "emote" if smile else "fish" if data else "walk" if row["map"] == place else "travel"
                if op not in row["grants"]:
                    return dict(status="blocked", text=f"{name} 缺少行动许可，已停止同行。")

                # 目标选择后再读一次。按下 F4、换票或房主收竿后，不可发出先前考虑的动作。
                latest = client.view(seat)
                if (revoked or arrival.late(frame) or not crew._ready(frame, latest) or not grant_ready(latest)
                        or crew.activity_key(latest) != crew.activity_key(row)):
                    continue
                if returning:
                    if tuple(tile) in _occupied(frame, seat):
                        continue
                else:
                    current = self._host(frame)
                    if not current or current["map"] != place:
                        continue
                    gap = _distance(tile, (current["x"], current["y"]))
                    if not 1 <= gap <= (2 if data else 4):
                        continue
                    if smile:
                        if _smile(frame, latest) != smile or frame["control"]["players"]["p1"].get("map") != place:
                            continue
                    elif data:
                        if frame["company"].get("cast") != signal or _rod(latest) != data:
                            continue
                        cast = True
                step = "return" if returning else "fish" if data else "seek"
                job = Gateway(lambda:frame).submit(seat, op, tile, expected=row, data=data, team=team,
                                                  destination=place if op == "travel" else None,
                                                  follow=None if smile else dict(id=self.ticket["id"], step=step))
                pending = True
                stopped = False
                started = time.monotonic()

                def stop():
                    # Gateway.wait 每次先查原单，poll 同时刷新本帧。F4 无须等走完旧路线。
                    nonlocal stopped
                    if revoked or arrival.late(frame):
                        return True
                    if returning:
                        return False
                    current = self._host(frame)
                    stopped = not current or current["map"] != place
                    if not stopped and op != "fish" and time.monotonic()-started >= 1.5:
                        actor = frame["control"]["native"]["seats"][seat]
                        stopped = _detour(actor, current, tile)
                    return stopped

                result = client.wait(job, timeout=_TIMEOUT[op], stop=stop)
                pending = False
                status = result["status"]
                if status == "unknown":
                    return dict(status="unknown", text=f"{name} 的同行回执待核对，已停手。")
                if revoked:
                    return dict(status="cancelled", text=f"{name} 已交还控制。")
                if arrival.late(frame):
                    return dict(status="done", text=f"{name} 结束同行，交回就寝安排。")
                cancelled = status == "cancelled" and stopped and result["reason"] == "cancelled"
                if status not in ("completed", "blocked") and not cancelled:
                    return dict(status="cancelled", text=f"{name} 的同行已中断。")
                previous = client.view(seat)
                if (previous["sample"] <= latest["sample"] or previous["nextSeq"] != job["seq"]+1
                        or previous.get("active") or previous["sample"] < result.get("evidence", {}).get("afterSample", 0)
                        or status=="completed" and (previous["map"] != place or previous["tile"] != tile)):
                    return dict(status="unknown", text=f"{name} 的同行落点待核对，已停手。")
                if op == "fish":
                    if status == "completed":
                        # cast 限制尝试次数。回执另须核实原单、本人下竿和入包，返程后才记进日记。
                        fished = not stopped and result.get("outcome") == "done"
                        cheer = fished and farm_memories.rain(frame)
                        facts = result["evidence"]
                        caught = next((item.get("displayName") for item in previous["items"]
                                       if item["id"] == facts["itemId"]), None)
                        report(f"{name} 在房主身边钓到了{caught or '东西'} ×{facts['itemDelta']}。")
                    elif status == "blocked":
                        report(f"{name} 在这里没法下竿，继续陪在身边。")
                elif op == "emote":
                    if status == "completed":
                        report(f"{name} 收了竿，转过来冲你笑了笑。")
                elif status == "blocked":
                    if returning:
                        # 没进农场不重走跨图路线。只有原格明确无路，才允许换一次站位。
                        if result["reason"] == "no_path" and previous["map"] == "Farm" and tile == origin["tile"]:
                            home = None
                            continue
                        return dict(status="blocked", text=f"{name} 回出发处的路被挡住了。")
                    # 跨图前看不到对面水面或障碍。已在目标地图才允许另选，最多换两格。
                    if result["reason"] == "no_path" and previous["map"] == place and len(tried) < 2:
                        tried.add(tuple(tile))
                    else:
                        failed, returning = "同行路线受阻", True
                else:
                    tried.clear()
                time.sleep(.2)
        except (RuntimeError, OSError, KeyError, TypeError, ValueError) as exc:
            return dict(status="unknown" if pending else "cancelled", text=f"{name} 已停止同行，{exc}")
