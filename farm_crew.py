"""Control the configured local farmhands in one save."""
from collections import deque
from concurrent.futures import Future, ThreadPoolExecutor
from contextlib import contextmanager
import json
import math
import msvcrt
import os
from pathlib import Path
import subprocess
import tempfile
from threading import Lock, Thread
import time

from farm_models import _decode, decide, MODELS
from farm_seats import SEATS, PLOTS

ROOT = Path(__file__).resolve().parent
STOP = ROOT / "crew.stop"
SAVE = os.environ.get("STARDEW_TRIO_SAVE", "")
HOST = os.environ.get("STARDEW_TRIO_HOST", "")
ROLES = {s: f"你是 {name}（{s.upper()}），只在自己的责任田内耕种、浇水和收获。"
         for s, name in SEATS.items()}
FREE = {"farm_summary", "inventory", "calendar", "quests", "villagers"}
DESTINATIONS = {"Home", "Farm", "FarmHouse", "Town", "Forest", "Beach", "BusStop", "Mountain",
                "Mine", "Saloon", "SeedShop", "Blacksmith", "AnimalShop", "FishShop", "ScienceHouse",
                "Hospital", "CommunityCenter", "ArchaeologyHouse", "ManorHouse"}
SAFE_MENUS = {"ShopMenu", "GameMenu"}
FREE_POLL = .2
FREE_COOLDOWN = (10, 4)
_ARGUMENTS = {
    **{name: set() for name in FREE | {"close_menu"}},
    "walk_to": {"x", "y"}, "travel_to": {"location"}, "talk_to": {"name"}, "emote": {"name"},
    "clear_area": {"x", "y", "w", "h"}, "till_area": {"x", "y", "w", "h"},
    "plant": {"area", "item"}, "use_tool": {"tool", "tiles"}, "harvest": {"tiles"},
    "look": {"radius"}, "fish": {"tries"}, "rest": {"minutes"},
}


# Windows 下多个分屏同时追加可能覆盖同一行。锁只覆盖本进程写日志，不阻塞游戏动作。
_LOG_LOCK = Lock()


def log(seat, line):
    with _LOG_LOCK, (ROOT / "crew.log").open("a", encoding="utf8") as out:
        print(time.strftime("%Y-%m-%d %H:%M:%S"), seat, line, file=out)


@contextmanager
def control_lock():
    # 同一 Windows 用户的不同解压目录共用一把锁，同目录保留旧版锁。
    shared = Path(tempfile.gettempdir()) / "stardew-trio-crew.lock"
    with shared.open("a+b") as global_lock, (ROOT / "crew.lock").open("a+b") as local_lock:
        try:
            for lock in (global_lock, local_lock):
                lock.seek(0)
                msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError as exc:
            raise RuntimeError("已有控制器占用 crew.lock，未发送动作") from exc
        yield


def menu_block(menu):
    if not menu or menu in SAFE_MENUS:
        return None
    reason = {"LetterViewerMenu": "关信可能接任务或领附件", "ItemGrabMenu": "关闭可能领物",
              "PendingProposalDialog": "关闭可能撤回提议"}.get(menu, "未授权的菜单")
    return f"{menu} {reason}，请玩家处理"


def _check_tiles(owner, tiles):
    if owner not in SEATS or not isinstance(tiles, list) or not 1 <= len(tiles) <= 8:
        raise ValueError("请选择已配置助手责任田内的一至八格")
    left, top, right, bottom = PLOTS[owner]
    for p in tiles:
        if (not isinstance(p, list) or len(p) != 2 or any(type(n) is not int for n in p)
                or not left <= p[0] <= right or not top <= p[1] <= bottom):
            raise ValueError("目标格不在责任田内")
    if len(set(map(tuple, tiles))) != len(tiles):
        raise ValueError("同一格不能重复派工")


def validate(seat, move, here, menu=None):
    if seat not in SEATS:
        raise ValueError("Invalid seat")
    if (not isinstance(move, dict) or move.keys() != {"tool", "args"}
            or not isinstance(move["args"], str) or not isinstance(move["tool"], str)):
        raise ValueError("动作格式不符")
    return validate_args(seat, move["tool"], _decode(move["args"]), here, menu)


def validate_args(seat, name, a, here, menu=None):
    if (seat not in SEATS or not isinstance(name, str) or name not in _ARGUMENTS or not isinstance(a, dict)
            or a.keys() != _ARGUMENTS[name] and not (not a and name in ("look", "fish", "rest"))):
        raise ValueError("动作参数不符")
    for field in ("item", "name", "location"):
        if field in a:
            text = a[field]
            limit = 22 if name == "emote" else 36 if name == "talk_to" else 64
            if (not isinstance(text, str) or not text or text != text.strip() or not text.isprintable()
                    or len(text) > limit or text.startswith("/")):
                raise ValueError("目标名称无效")
    if name == "close_menu":
        if menu not in SAFE_MENUS or a:
            raise ValueError(menu_block(menu) or "没有可安全退出的菜单")
        return name, {}
    if menu:
        raise ValueError(menu_block(menu) or "请先退出当前菜单")
    if name in FREE or name == "emote":
        return name, a
    if name == "look":
        radius = a.get("radius", 4)
        if type(radius) is not int or not 1 <= radius <= 12:
            raise ValueError("视野范围无效")
        return name, {"radius": min(4, radius)}
    lo, top, hi, bottom = PLOTS[seat]

    def point(x, y):
        return type(x) is int and type(y) is int and 0 <= x <= 300 and 0 <= y <= 300

    def inside(x, y):
        return point(x, y) and lo <= x <= hi and top <= y <= bottom

    if name in {"clear_area", "plant", "till_area"}:
        if name == "plant" and (not isinstance(a["area"], list) or len(a["area"]) != 4):
            raise ValueError("播种范围无效")
        x, y, w, h = a["area"] if name == "plant" else (a["x"], a["y"], a["w"], a["h"])
        if not (here == "Farm" and inside(x, y) and point(w, h) and 1 <= w*h <= 25
                and inside(x+w-1, y+h-1)):
            raise ValueError("Outside own field")
        args = dict(item=str(a["item"])[:64], area=[x, y, w, h]) if name == "plant" else dict(x=x, y=y, w=w, h=h)
    elif name in ("harvest", "use_tool"):
        tiles = a["tiles"]
        if here != "Farm":
            raise ValueError("Bad tiles")
        _check_tiles(seat, tiles)
        args = dict(tiles=tiles)
        if name == "use_tool":
            if a.get("tool") != "Watering Can":
                raise ValueError("Only targeted watering is allowed")
            args["tool"] = "Watering Can"
    elif name == "walk_to" and point(a["x"], a["y"]):
        args = dict(x=a["x"], y=a["y"])
    elif name == "travel_to" and a["location"] in DESTINATIONS:
        args = dict(location=a["location"])
    elif name == "talk_to" and "gift_item" not in a:
        args = dict(name=str(a["name"])[:36])
    elif name == "fish" and type(a.get("tries", 1)) is int and a.get("tries", 1) == 1:
        args = dict(tries=1)
    elif name == "rest" and type(a.get("minutes", 30)) is int and a.get("minutes", 30) == 30:
        args = dict(minutes=30)
    else:
        raise ValueError("Invalid game targets")
    return name, args


def tile_needs(view, action):
    # FarmRoutine 会过滤不符合条件的地块，缺失的坐标不能当作空地或已湿。
    updated, farm = view.get("farmUpdated"), view.get("farm") or {}
    need = {}
    if type(updated) is int and 0 <= int(time.time()*1000) - updated <= 3000:
        need = {(c["x"], c["y"]): c.get(action) for c in farm.get("crops", [])}
        for cell in farm.get("settled", []):
            need[tuple(cell)] = False
        for cell in farm.get("empty", []):
            need[cell["x"], cell["y"]] = False
    return need


def _unattempted(result, tiles, view):
    need = tile_needs(view, result["action"])
    for tile in tiles:
        flag = need.get(tuple(tile))
        group = "remaining" if flag is True else "skipped" if flag is False else "unknown"
        result[group].append(tile)


def work_tiles(seat, action, tiles, *, day=None, handoff=None, authorized=None, team=None, stop=None, expected=None):
    """调用方持有 crew.lock。day 是 control.day 的零基日期，逐格读取本席的新授权。"""
    from farm_gateway import Gateway

    if seat not in SEATS or action not in ("water", "harvest"):
        raise ValueError("无效的助手或田间动作")
    owner = seat if handoff is None else handoff["seat"]
    _check_tiles(owner, tiles)
    if handoff is not None and (
        day is None or owner == seat or action != handoff["action"] or tiles != handoff["remaining"]
        or any(t in handoff.get(k, ()) for t in tiles for k in ("done", "skipped", "unknown"))
    ):
        raise ValueError("接力仅限原任务确认未完成的格子")

    client = Gateway()
    result = dict(seat=seat, action=action, requests=[], done=[], skipped=[], remaining=[], unknown=[],
                  status="completed", reason="")
    prior = {tuple(item["tile"]): item["request"] for item in (handoff or {}).get("attempted", [])}
    result["attempted"] = list((handoff or {}).get("attempted", []))
    first = None

    def current():
        view = client.view(seat)
        if (day is not None and (type(day) is not int or day != view["day"])) or view["map"] != "Farm":
            raise RuntimeError("日期或地图不符")
        if first and any(view[k] != first[k] for k in ("session", "day", "farmer", "screen", "routine", "manual")):
            raise RuntimeError("本批任务的会话、日期、席位或授权已变化")
        if team is not None and any(view["teamManual"].get(s, 0) != m for s, m in team.items()):
            raise RuntimeError("队友已接管，本批任务停止")
        if view["paused"] is not False or view["seatConflict"] or STOP.exists():
            raise RuntimeError("已停止、暂停或席位不匹配")
        if type(view["time"]) is not int or view["time"] >= 2200 or view["hostMenu"] == "ReadyCheckDialog":
            raise RuntimeError("已到收工时间或游戏时刻未知")
        if view.get("menu") or view.get("dialogue"):
            raise RuntimeError(menu_block(view.get("menu")) or "请先处理当前菜单或对话")
        return view

    for index, tile in enumerate(tiles):
        try:
            view = current()
            if first is None:
                first = view
                result["session"], result["routine"] = view["session"], view["routine"]
            elif view["phase"] == "unavailable":
                # 结单帧可能尚未重新发放授权。只等本席重新就绪，仍需逐项复核。
                until = time.monotonic() + 3
                while view["phase"] == "unavailable" and time.monotonic() < until:
                    time.sleep(.1)
                    view = current()
            previous = None
            result["farmUpdated"] = view.get("farmUpdated")
            if handoff is not None:
                if not team or seat not in team or owner not in team:
                    _unattempted(result, tiles[index:], view)
                    result.update(status="rejected", reason="未获得游戏端跨席接力授权")
                    break
                original = client.view(owner)
                if "farmUpdated" in handoff and (type(original.get("farmUpdated")) is not int
                        or type(handoff["farmUpdated"]) is not int or original["farmUpdated"] <= handoff["farmUpdated"]):
                    raise RuntimeError("尚无新的责任田读数")
                if (original["manual"] != team[owner] or original["seatConflict"] or
                        any(original[k] != view[k] for k in ("session", "day", "routine")) or
                        any(handoff.get(k) != view[k] for k in ("session", "routine"))):
                    raise RuntimeError("原责任田的授权已变化")
                _unattempted(result, [tile], original)
                if tile not in result["remaining"]:
                    if tile in result["unknown"]:
                        result.update(status="unknown", reason="接力前未能确认田况")
                    continue
                result["remaining"].remove(tile)
                # 已尝试过的格子必须使用前一单的编号。游戏端核对该格最后一单。
                previous = prior.get(tuple(tile), original["grants"].get(action))
                if not previous:
                    raise RuntimeError("未取得原责任田的接力授权")
            energy = view.get("energy")
            if type(energy) not in (int, float) or not math.isfinite(energy) or energy <= 2:
                _unattempted(result, tiles[index:], view)
                result.update(status="blocked", reason="体力不足或读数不可用")
                break
            if authorized is not None and authorized() is not True:
                raise RuntimeError("本格派工已撤销或田况有变化")
            proof = expected if index == 0 and expected is not None else view
            job = client.submit(seat, action, tile, expected=proof, team=team, owner=owner, previous=previous)
            result["requests"].append(job["request"])
            result["attempted"].append(dict(tile=tile, request=job["request"]))
            row = client.wait(job, stop=stop)
            plant = (row.get("evidence") or {}).get("plant")
            if row.get("done")==[tile] and isinstance(plant,str):
                result["attempted"][-1]["plant"] = plant
        except (SystemExit, OSError, ValueError, KeyError, RuntimeError) as exc:
            result["unknown"].extend(tiles[index:])
            result.update(status="unknown", reason=str(exc) or "已停止或存档、角色不匹配")
            break
        for group in ("done", "skipped", "remaining", "unknown"):
            result[group].extend(row[group])
        if row["status"] != "completed":
            result.update(status=row["status"], reason=row["reason"])
            tail = tiles[index+1:]
            if tail and row["status"] not in ("cancelled", "rejected"):
                try:
                    _unattempted(result, tail, current())
                except (OSError, ValueError, KeyError, RuntimeError):
                    result["unknown"].extend(tail)
            else:
                result["unknown"].extend(tail)
            break
    if len(result["skipped"]) == len(tiles):
        result["message"] = "无需处理，完成 0 格"
    return result


def _tickets(frame):
    return (frame.get("help"), [(o.get("ticket"), o.get("receipt")) for o in frame.get("orders") or []])


def _social(row):
    return (row.get("options") or {}).get("social") or {}


def _ready(frame, row):
    night = row.get("hostNight") or {}
    host = frame["control"]["players"]["p1"]
    panel = frame["control"]["players"].get(row["seat"]) or {}
    return (not STOP.exists() and row["paused"] is False and not row["seatConflict"]
            and panel.get("name") == row["name"] and panel.get("focused") is True
            and panel.get("map") == row["map"] and panel.get("menu") == row.get("menu")
            and not panel.get("minigame") and not panel.get("festival")
            and row.get("phase") == "ready" and row.get("active") is None
            and row.get("sleep") == "awake" and row.get("dialogue") is False
            and type(row["time"]) is int and row["time"] < 2200
            and night.get("day") == row["day"] and night.get("due") is False
            and night.get("changingDay") is False and night.get("readyCheck") is False
            and night.get("blocked") is False and host.get("focused") is True
            and not menu_block(row.get("menu")) and (not row.get("menu") or _social(row).get("menuStamp")))


def _scene(row):
    return (row["session"], row["day"], row["routine"], row["farmer"], row["screen"], row["manual"])


def activity_key(row):
    return (_scene(row), row["map"], row["tile"], row["nextSeq"], row.get("menu"),
            _social(row).get("menuStamp"))


def _decision_key(frame, row):
    return activity_key(row), _tickets(frame)


def idle_options(frame, row):
    """日程内只给出当前可选的一步，农活、跨图和消费仍由日程授权。"""
    if not _ready(frame, row) or row.get("menu"):
        return {}
    grants = row["grants"]
    choices = {}
    if grants.get("say"):
        choices["say"] = ("say", {})
    if grants.get("emote"):
        for name in _social(row).get("emotes") or ():
            if isinstance(name, str) and name and len(name) <= 22 and name.isprintable():
                choices["emote:"+name] = ("emote", {"name": name})
    if row["map"] != "Farm":
        return choices
    if (grants.get("fish") and row.get("space", 0) > 0 and row.get("energy", 0) >= 8
            and any(i.get("type") == "StardewValley.Tools.FishingRod" for i in row.get("items", ()))):
        choices["fish"] = ("fish", {"tries": 1})
    if grants.get("walk") and frame["routine"].get("paths"):
        import farm_schedule
        area = farm_schedule.region(frame, row)
        occupied = {tuple(other["tile"]) for other in frame["control"]["native"]["seats"].values()
                    if other.get("map") == "Farm" and other.get("tile")}
        host = frame.get("host") or {}
        if host.get("map") == "Farm":
            occupied.add((host.get("x"),host.get("y")))
        x, y = row["tile"]
        for name, dx, dy in (("north",0,-1), ("south",0,1), ("east",1,0), ("west",-1,0)):
            p = x+dx, y+dy
            if p in area[0] and p not in occupied:
                choices["walk:"+name] = ("walk_to", dict(x=p[0],y=p[1]))
    return choices


def _context(seat, frame, row, after, memory, history):
    messages = [m for m in _social(row).get("messages") or ()
                if m.get("day") == row["day"] and type(m.get("seq")) is int and m["seq"] > after
                and isinstance(m.get("text"), str)]
    world, farm = row.get("world") or {}, row.get("farm") or {}
    bag = [{k:i.get(k) for k in ("id","displayName","count","quality","slot")} for i in row.get("items") or ()]
    context = {
        "身份": ROLES[seat], "责任田左上右下": PLOTS[seat],
        "日期": [world.get("season"),world.get("dayOfMonth"),world.get("weather")],
        "真人位置": frame.get("host"), "自己": {k:row.get(k) for k in ("map","tile","time","menu","energy")},
        "聊天": [m["text"][:240] for m in messages[-8:]], "备忘": memory, "最近实际反馈": list(history),
        "背包": bag, "视野": (world.get("nearby") or [])[:48], "表情": _social(row).get("emotes") or [],
    }
    if row["map"] == "Farm":
        left,top,right,bottom = PLOTS[seat]
        context["农场"] = [c for c in farm.get("crops", ()) if left<=c["x"]<=right and top<=c["y"]<=bottom][:40]
    return context, max((m["seq"] for m in messages), default=after)


def _think(result, seat, context):
    # 线程只生成数据。控制权始终留在轮询游戏状态的席位循环。
    try:
        result.set_result(decide(seat, context))
    except (Exception, SystemExit) as exc:
        result.set_exception(exc)


def play(seat, calls=None):
    from farm_actions import _host
    from farm_arrival import respond
    from farm_gateway import Gateway
    from farm_night import Night, due
    from farm_permissions import execute
    from farm_pot_order import tickets as requests

    if seat not in SEATS:
        raise ValueError("无效席位")
    history = deque(maxlen=6)
    night = Night(allowed=[seat])
    session = pending = key = identity = None
    after = failures = retry = 0
    memory = ""
    log(seat, "started " + MODELS[seat])

    def read():
        f = _host()
        return f, Gateway(read=lambda: f).view(seat)

    def current(order=None):
        try:
            f, v = read()
            # 自由活动让位于任何新委托，已接的求助只随原单变更而撤销。
            valid = _tickets(f) == tickets if order is None else any(t == order for t, _ in requests(f))
            return (not STOP.exists() and _scene(v) == scene and valid
                    and v["paused"] is False and not v["seatConflict"] and not due(f)
                    and (v.get("hostNight") or {}).get("changingDay") is False)
        except (KeyError, ValueError, OSError, TypeError, RuntimeError):
            return False

    try:
        while not STOP.exists():
            try:
                frame, row = read()
                scene, tickets = _scene(row), _tickets(frame)
                if row["paused"] or row["seatConflict"] or STOP.exists():
                    return
                bound = scene[2:]
                if identity is not None and identity != bound:
                    return
                identity = bound
                if session != scene[:2]:
                    history.clear()
                    after = 0
                    session = scene[:2]
                    key = None
                    retry = 0
                if night.handle(frame) or not _ready(frame, row):
                    key = None
                    time.sleep(FREE_POLL)
                    continue
                if calls and (request := calls.claim(frame, (seat,))):
                    key = None  # 旧模型答复不能跟到新场景。
                    reply = respond(seat, request[1], lambda: current(request[1]), _host, frame, team={seat: row["manual"]})
                    history.append("房主求助 " + reply["text"])
                    log(seat, reply["text"])
                    if reply["status"] == "unknown":
                        return
                    continue
                if pending is None:
                    if time.monotonic() < retry:
                        time.sleep(FREE_POLL)
                        continue
                    context, cursor = _context(seat, frame, row, after, memory, history)
                    key = _decision_key(frame, row)
                    pending = Future()
                    Thread(target=_think, args=(pending, seat, context), daemon=True).start()
                    continue
                if key != _decision_key(frame, row):
                    key = None
                if not pending.done():
                    time.sleep(FREE_POLL)
                    continue
                result, pending = pending, None
                if key is None:
                    continue
                decision, cid = result.result()
                moves = decision["actions"]
                if (not isinstance(moves,list) or len(moves)>4 or not isinstance(decision["say"],str)
                        or not isinstance(decision["memory"],str)):
                    raise ValueError("无效的模型回复")
                line = decision["say"].strip()
                if line.startswith("/") or len(line)>112 or not line.isprintable():
                    raise ValueError("拒绝命令、控制字符或超长发言")
                if cid:
                    log(seat, "conversation " + str(cid)[:64])
                memory, after = decision["memory"][:420], cursor
                retry = time.monotonic() + FREE_COOLDOWN[bool(moves)]
                failures = 0
                original_menu = row.get("menu"), _social(row).get("menuStamp")
                for index, move in enumerate(([None] if line else []) + moves):
                    latest, view = read()
                    if index and view["phase"] == "unavailable" and not view.get("active"):
                        until = time.monotonic() + 2
                        while (view["phase"] == "unavailable" and not view.get("active") and not STOP.exists()
                               and time.monotonic() < until and _scene(view) == scene and _tickets(latest) == tickets
                               and (view.get("menu"), _social(view).get("menuStamp")) == original_menu):
                            time.sleep(FREE_POLL)
                            latest, view = read()
                    if (not _ready(latest, view) or _scene(view) != scene or _tickets(latest) != tickets
                            or (view.get("menu"), _social(view).get("menuStamp")) != original_menu
                            or index == 0 and key != _decision_key(latest, view)):
                        break
                    if move is None and index == 0 and line:
                        tool, args = "say", {"text": line}
                    else:
                        tool, args = validate(seat, move, view["map"], view.get("menu"))
                    feedback, ok = execute(seat, tool, args, expected=view, current=current)
                    history.append(tool + " " + feedback[:850])
                    if not ok:
                        break
            except (OSError, ValueError, KeyError, TypeError, RuntimeError, subprocess.TimeoutExpired, AttributeError) as exc:
                key = None
                failures += 1
                log(seat, "error " + type(exc).__name__)
                if isinstance(exc, ConnectionRefusedError) or failures >= 6:
                    return
                retry = time.monotonic() + min(20, 3 * failures)
                time.sleep(FREE_POLL)
    finally:
        night.close()


if __name__ == "__main__":
    from farm_actions import _host
    from farm_arrival import Calls

    with control_lock():
        log("crew", f"PID {os.getpid()}")
        calls = Calls(_host() or {})
        with ThreadPoolExecutor(max_workers=len(SEATS)) as pool:
            workers = [pool.submit(play, seat, calls) for seat in SEATS]
            for worker in workers:
                try:
                    worker.result()
                except SystemExit:
                    continue
        log("crew", "finished")
