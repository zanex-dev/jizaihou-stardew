"""Control the configured local farmhands in one save."""
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from http.client import HTTPConnection
import json
import msvcrt
import os
from pathlib import Path
import subprocess
import tempfile
from threading import Lock
import time

from farm_models import decide, MODELS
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
REASONS = {"walk_to": "Get to the next spot", "travel_to": "Head to my destination",
           "talk_to": "Get to know a neighbor", "clear_area": "Gather supplies and clear weeds",
           "till_area": "Prepare my patch", "plant": "Sow my seeds", "use_tool": "Water my patch",
           "harvest": "Collect what is ready", "fish": "Try fishing", "rest": "Recover energy"}


# Windows 下多个分屏同时追加可能覆盖同一行。锁只覆盖本进程写日志，不阻塞游戏动作。
_LOG_LOCK = Lock()


def log(seat, line):
    with _LOG_LOCK, (ROOT / "crew.log").open("a", encoding="utf8") as out:
        print(time.strftime("%Y-%m-%d %H:%M:%S"), seat, line, file=out)


def request(path, data=None, timeout=4):
    conn = HTTPConnection("localhost", 8770, timeout=timeout)
    try:
        conn.request("GET" if data is None else "POST", path,
                     None if data is None else json.dumps(data).encode(),
                     {"Content-Type": "application/json"})
        res = conn.getresponse()
        if res.status != 200:
            raise ConnectionError(res.status)
        return json.loads(res.read().decode("utf-8-sig"))
    finally:
        conn.close()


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


def list_tools(seat):
    if seat not in SEATS:
        raise ValueError("Invalid seat")
    response = request("/mcp/" + seat, {"jsonrpc": "2.0", "method": "tools/list", "id": 1})
    if "error" in response:
        raise RuntimeError("无法读取该席位的工具清单")
    return {item["name"]: item["inputSchema"] for item in response["result"]["tools"]}


def supports(catalog, name, args):
    schema = catalog.get(name, {})
    props = schema.get("properties", {})
    if schema.get("type") != "object" or set(schema.get("required", ())) - args.keys():
        return False

    def matches(rule, value):
        kind = {"string": str, "integer": int, "array": list, "boolean": bool}.get(rule.get("type"))
        if type(value) is not kind or ("enum" in rule and value not in rule["enum"]):
            return False
        if kind is list:
            return (rule.get("minItems", 0) <= len(value) <= rule.get("maxItems", len(value))
                    and all(matches(rule.get("items", {}), item) for item in value))
        return True

    return all(matches(props.get(key, {}), value) for key, value in args.items())


# tool 为仅限位置参数。use_tool 还会通过 MCP 传入同名字段 tool。
def call(seat, tool, /, *, catalog=None, **args):
    if seat not in SEATS:
        raise ValueError("Invalid seat")
    if catalog is not None and not supports(catalog, tool, args):
        raise ValueError(f"{seat} 不支持 {tool} 或参数不匹配")
    res = request("/mcp/" + seat, {"jsonrpc": "2.0", "method": "tools/call", "id": 1,
                  "params": {"name": tool, "arguments": args}}, 900 if tool == "go_to_bed" else 100)
    if "error" in res:
        raise RuntimeError("MCP failed " + tool)
    result = res["result"]
    text = "\n".join(row.get("text", "") for row in result["content"])
    ok = not result.get("isError") and not text.startswith("[")
    if tool not in {"look", "inventory", "status"}:
        log(seat, tool + (" ok" if ok else " failed") +
            ("" if tool in {"say", "journal", "talk_to", "respond"} else " " + text.split("\n")[0][:105]))
    return text, ok


def menu_block(menu):
    if not menu or menu in SAFE_MENUS:
        return None
    reason = {"LetterViewerMenu": "关信可能接任务或领附件", "ItemGrabMenu": "关闭可能领物",
              "PendingProposalDialog": "关闭可能撤回提议"}.get(menu, "未授权的菜单")
    return f"{menu} {reason}，请玩家处理"


def validate(seat, move, here, menu=None):
    if seat not in SEATS:
        raise ValueError("Invalid seat")
    name = move["tool"]
    a = json.loads(move["args"])
    if not isinstance(a, dict):
        raise ValueError("Bad args")
    if name == "close_menu":
        if menu not in SAFE_MENUS or a:
            raise ValueError(menu_block(menu) or "没有可安全退出的菜单")
        return name, {}
    if menu:
        raise ValueError(menu_block(menu) or "请先退出当前菜单")
    if name in FREE:
        if a:
            raise ValueError("Read-only tool takes no arguments")
        return name, {}
    if name == "look":
        return name, {"radius": max(5, min(12, int(a.get("radius", 8))))}
    if name == "emote":
        return name, {"name": str(a["name"])[:22]}
    if name not in REASONS:
        raise ValueError("Unknown move")
    lo, top, hi, bottom = PLOTS[seat]

    def point(x, y):
        return type(x) is int and type(y) is int and 0 <= x <= 300 and 0 <= y <= 300

    def inside(x, y):
        return point(x, y) and lo <= x <= hi and top <= y <= bottom

    if name in {"clear_area", "plant", "till_area"}:
        x, y, w, h = a["area"] if name == "plant" else (a["x"], a["y"], a["w"], a["h"])
        if not (here == "Farm" and inside(x, y) and point(w, h) and 1 <= w*h <= 25
                and inside(x+w-1, y+h-1)):
            raise ValueError("Outside own field")
        args = dict(item=str(a["item"])[:64], area=[x, y, w, h]) if name == "plant" else dict(x=x, y=y, w=w, h=h)
    elif name in ("harvest", "use_tool"):
        tiles = a["tiles"]
        if (here != "Farm" or not isinstance(tiles, list) or not 1 <= len(tiles) <= 8
                or not all(isinstance(p, list) and len(p) == 2 and inside(*p) for p in tiles)
                or len(set(map(tuple, tiles))) != len(tiles)):
            raise ValueError("Bad tiles")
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
    elif name == "fish":
        args = dict(tries=1)
    elif name == "rest":
        args = dict(minutes=30)
    else:
        raise ValueError("Invalid game targets")
    return name, dict(reason=REASONS[name], **args)


def _players(state):
    # 新分屏建角时，StardewMCP 会先报 active，随后才填入角色名。
    return {p["id"]: p["state"] for p in state.get("players") or ()
            if p["active"] and (p.get("state") or {}).get("name")}


def online(state):
    active = _players(state)
    return [s for s in SEATS if s in active]


def check(seat=None, *, wait=True):
    """监听器只等任一助手，定向动作只等指定助手。在线者仍逐一核对角色。"""
    if seat is not None and seat not in SEATS:
        raise ValueError("Invalid seat")
    while not STOP.exists():
        s = request("/api/state")
        if STOP.exists() or s.get("stopNow") or s.get("saveFolder") not in (None, "", SAVE):
            raise SystemExit
        players = _players(s)
        target = seat or next((k for k in SEATS if k in players), None)
        if not s.get("ready") or s["paused"] or s["frozen"] or "p1" not in players or target not in players:
            if not wait:
                raise RuntimeError("游戏未就绪、已暂停或席位不齐")
            time.sleep(1)
            continue
        if not SAVE or not HOST or s.get("saveFolder") != SAVE or players["p1"].get("name") != HOST:
            raise SystemExit
        if any(players[k].get("name") != v or v == HOST for k, v in SEATS.items() if k in players):
            raise SystemExit
        return s, players["p1"], players[target]
    raise SystemExit


def work_tiles(seat, action, tiles, *, catalog=None, day=None, handoff=None, authorized=None):
    """调用方持有 crew.lock。只交接确定没做的格，回执不明的格单列。"""
    name = {"water": "use_tool", "harvest": "harvest"}[action]
    payload = {"tiles": tiles}
    if action == "water":
        payload["tool"] = "Watering Can"
    if seat not in SEATS:
        raise ValueError("Invalid seat")
    # 只有显式接力传入原席，按原席的责任田核验余格。调用仍走接力者自己的分屏。
    owner = seat
    if handoff is not None:
        owner = handoff["seat"]
        if (day is None or owner == seat or action != handoff["action"] or tiles != handoff["remaining"]
                or any(t in handoff["done"] or t in handoff["unknown"] for t in tiles)):
            raise ValueError("接力仅限原任务确认未完成的格子")
    _, args = validate(owner, {"tool": name, "args": json.dumps(payload)}, "Farm")
    tiles = args["tiles"]
    result = dict(seat=seat, action=action, done=[], remaining=list(tiles), unknown=[], reason="")
    for x, y in tiles:
        try:
            if catalog is None:
                catalog = list_tools(seat)
            args["tiles"] = [[x, y]]
            if not supports(catalog, name, args):
                result["reason"] = "工具不存在或参数不匹配"
                break
            state, host, me = check(seat, wait=False)
            if day is None:
                day = state["day"]
            if day != state["day"] or me["location"] != "Farm":
                result["reason"] = "日期或地图不符"
                break
            if int(state["time"].split(":")[0]) >= 22 or host.get("menu") == "ReadyCheckDialog":
                result["reason"] = "已到收工时间"
                break
            if me.get("menu") or me.get("dialogue"):
                result["reason"] = menu_block(me.get("menu")) or "请先处理当前菜单或对话"
                break
            energy = me.get("energy")
            if type(energy) not in (int, float) or energy <= 2:
                result["reason"] = "体力不足或读数不可用"
                break
            if authorized is not None and authorized() is not True:
                result["reason"] = "本格派工已撤销或田况有变化"
                break
        except SystemExit:
            result["reason"] = "已停止或存档、角色不匹配"
            break
        except (OSError, ValueError, KeyError, RuntimeError) as exc:
            result["reason"] = str(exc)
            break

        try:
            text, ok = call(seat, name, **args)
        except (OSError, ValueError, KeyError, RuntimeError) as exc:
            result["unknown"].append(result["remaining"].pop(0))
            result["reason"] = str(exc)
            break
        # 0.8.0 单格回执。成功返回的文本也可能只是跳过或未采到。
        prefix = f"({x},{y}) "
        line = next((row[len(prefix):] for row in text.splitlines() if row.startswith(prefix)), "")
        before, change, after = line.partition(" → now: ")
        confirmed = (line.startswith("watered") and "nothing to water" not in line if action == "water"
                     else change and before != "empty" and before != after and "Nothing was collected." not in text)
        if ok and confirmed:
            result["done"].append(result["remaining"].pop(0))
            continue
        if not (line.startswith("skipped:") or "nothing to water" in line or "Nothing was collected." in text
                or text.startswith(("[low_energy]", "[menu_open]", "[too_late]", "[no_item]", "Stopped:"))):
            result["unknown"].append(result["remaining"].pop(0))
        result["reason"] = text[:240] or "没有收到可核对的逐格回执"
        break
    return result


def bedtime(state, host):
    return (state["time"] >= "22:10" or
            (host.get("inBed") and (host.get("menu") or host.get("night") or state["time"] >= "09:00")))


def sleep(seat, activity, *, catalog=None):
    summary = ", ".join(activity) or "checked the time"
    plot = PLOTS[seat]
    call(seat, "journal", catalog=catalog, diary=f"I shared the farm with my friends. My activity today included {summary}. I am heading home for the night.",
         lessons="Check the actual crops and my inventory before working. Keep our shared money for the host.",
         plan=f"## Season\nTend the {plot} plot.\n## Today\nCheck my field, water crops, and help my friends.")
    return call(seat, "go_to_bed", catalog=catalog, reason="Head to bed so everyone can save the day")[1]


def play(seat):
    day = asleep = after = 0
    memory = ""
    history = deque(maxlen=6)
    activity = deque(maxlen=10)
    failures = 0
    catalog = None
    manual = None
    log(seat, "started " + MODELS[seat])
    while not STOP.exists():
        try:
            s, host, me = check(seat)
            blocked = menu_block(me.get("menu"))
            if blocked:
                if manual != blocked:
                    print(SEATS[seat], blocked, flush=True)
                    log(seat, blocked)
                manual = blocked
                time.sleep(1)
                continue
            manual = None
            if asleep == s["day"]:
                time.sleep(1)
                continue
            if day != s["day"] or catalog is None:
                if day and s.get("stopAfterDay"):
                    return
                catalog = list_tools(seat)
                day = s["day"]
                history.clear()
                activity.clear()
                log(seat, f"day {day} {s['time']}")
            if bedtime(s, host):
                if sleep(seat, activity, catalog=catalog):
                    asleep = day
                time.sleep(3)
                continue
            data = request("/api/feed?after=" + str(after))
            entries = data["entries"]
            chat = [[e["player"], e.get("text", "")[:240]] for e in entries
                    if e.get("kind") in ("say", "chat", "message") and e.get("day") == day]
            cursor = max([after] + [e["seq"] for e in entries])
            context = {"身份": ROLES[seat], "责任田左上右下": PLOTS[seat],
                       "日期": [s["season"], s["dayOfMonth"], s["weather"]],
                       "真人位置": host.get("location"), "自己": me, "备忘": memory,
                       "聊天": chat[-8:], "最近实际反馈": list(history),
                       "背包": call(seat, "inventory", catalog=catalog)[0][:850],
                       "视野": call(seat, "look", catalog=catalog, radius=8, kinds=["crops", "forage", "debris"])[0][:1520]}
            if not history and me["location"] == "Farm":
                context["农场"] = call(seat, "farm_summary", catalog=catalog)[0][:740]
            log(seat, "thinking " + s["time"])
            decision, cid = decide(seat, context)
            if cid:
                log(seat, "conversation " + str(cid)[:64])
            s, host, me = check(seat)
            if day != s["day"] or bedtime(s, host) or menu_block(me.get("menu")):
                continue
            line = " ".join(decision["say"].split())[:112]
            if line and not line.startswith("/"):
                call(seat, "say", catalog=catalog, text=line)
                history.append("我说过 " + line)
            memory = decision["memory"][:420]
            after = cursor
            failures = 0
            log(seat, "plan " + ", ".join(str(a.get("tool"))[:24] for a in decision["actions"]))
            for move in decision["actions"]:
                s, host, me = check(seat)
                if day != s["day"] or bedtime(s, host):
                    break
                try:
                    tool, args = validate(seat, move, me["location"], me.get("menu"))
                except (KeyError, TypeError, ValueError):
                    history.append("动作参数被拒绝，检查是否属于自己的地块和允许的工具。")
                    log(seat, "move rejected")
                    break
                if tool in ("use_tool", "harvest"):
                    action = "water" if tool == "use_tool" else "harvest"
                    work = work_tiles(seat, action, args["tiles"], catalog=catalog, day=day)
                    history.append(json.dumps(work, ensure_ascii=False))
                    if work["done"]:
                        activity.append(action + " " + str(work["done"]))
                    if work["remaining"] or work["unknown"]:
                        break
                    continue
                result, ok = call(seat, tool, catalog=catalog, **args)
                history.append(tool + " " + result[:580])
                if not ok:
                    break
                if tool in REASONS:
                    activity.append(tool.replace("_", " "))
            time.sleep(4 if decision["actions"] else 10)
        except (OSError, ValueError, KeyError, TypeError, RuntimeError, subprocess.TimeoutExpired, AttributeError) as exc:
            failures += 1
            log(seat, "error " + type(exc).__name__ + (" " + str(exc)[:64] if isinstance(exc, RuntimeError) else ""))
            if isinstance(exc, ConnectionRefusedError) or failures >= 6:
                return
            time.sleep(min(20, 3 * failures))


if __name__ == "__main__":
    with control_lock():
        log("crew", f"PID {os.getpid()}")
        with ThreadPoolExecutor(max_workers=len(SEATS)) as pool:
            workers = [pool.submit(play, seat) for seat in SEATS]
            for worker in workers:
                try:
                    worker.result()
                except SystemExit:
                    continue
        log("crew", "finished")
