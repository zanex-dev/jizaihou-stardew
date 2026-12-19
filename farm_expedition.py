"""单席骷髅洞穴往返。MCP 负责行走、指定箱存取和就寝，购票、过门和矿内操作只认本席按钮。"""
from concurrent.futures import ThreadPoolExecutor
from http.client import HTTPException
from threading import Event
import time

import farm_actions
import farm_crew as crew
import farm_daily as daily
import farm_outfit as outfit
from farm_night import Night, daily_due


POLL = .4
# 短程 120 秒约为游戏内 3 小时，迎战 30 秒不足 1 小时，尽量在 20 点前返程。
CUTOFF = {"delve": 1700, "guard": 1900, "expedition": 1200}
LIMIT = {"guard": 30, "delve": 120, "expedition": 480}
PLAN = {"delve": "必要时切到工具栏的镐，短程至第 4 层后撤离，最多 120 秒、36 镐、24 剑",
        "guard": "进入首层迎战后撤离，最多 30 秒、24 剑",
        "expedition": "必要时切到工具栏的镐，长程至第 30 层后撤离，最多 480 秒、120 镐、72 剑"}
STEPS = {"trip.bus": "去程购票", "trip.in": "步行进洞", "trip.door": "靠近骷髅门",
         "trip.out": "步行出洞", "trip.return": "搭返程巴士"}


def _safe(route, mode, *, unloading=False):
    if route.get("key") is not True or route.get("sword") is not True:
        raise RuntimeError("请在游戏里确认骷髅门已解锁，在工具栏放一把可用的剑。")
    if mode != "guard" and not (route.get("hasPick") is True or route.get("pick") is True):
        raise RuntimeError("请在工具栏放一把镐。")
    if route["hp"] <= route["maxHp"]/2 or route["stamina"] <= 22 or (route["space"] < 1 and not unloading):
        raise RuntimeError("请确保生命过半、体力超过 22，并留一个空包格。")


def _fare(route, cap):
    price = route.get("fare")
    if route.get("unlocked") is not True or route.get("desert") not in ("Desert", "DesertFestival"):
        raise RuntimeError("请先修好巴士并核对目的地。")
    if type(price) is not int or price < 0 or type(route.get("limit")) is not int:
        raise RuntimeError("未核实本席票价和额度。")
    if price > cap or price > route["limit"]:
        raise RuntimeError(f"车票 {price} 金，本次上限 {cap} 金，本席单笔上限 {route['limit']} 金，未购票。")
    if type(route.get("gold")) is not int or route["gold"] < price:
        raise RuntimeError(f"请核对余额，需 {price} 金购买车票。")
    return price


def _player(game, players, seat, day):
    me = players.get(seat, {})
    if (game.get("day") != day or me.get("day") != day or me.get("name") != crew.SEATS[seat]
            or me.get("name") == crew.HOST):
        raise RuntimeError("日期、角色或联机状态已变化。")
    return me


def _free(game, me, view):
    return (me.get("ready", True) and (view.get("route") or {}).get("ready") is True
            and not any(game.get(k) for k in ("paused", "frozen", "eventUp", "festival"))
            and not any(me.get(k) for k in ("menu", "dialogue", "night", "minigame"))
            and not any(view.get(k) for k in ("busy", "menu", "festival", "minigame")))


def preview(seat, *, fare=0, mode="delve", store=False, meal=False, stairs=False):
    if (seat not in crew.SEATS or seat == "p1" or type(fare) is not int or not 0 <= fare <= 500
            or mode not in CUTOFF or any(type(x) is not bool for x in (store, meal, stairs))
            or stairs and mode != "expedition"):
        raise ValueError("请选择一位助手，车费上限 0 至 500 金，物资选项需逐项指定，只有长程可放梯。")
    options = dict(seat=seat, fare=fare, mode=mode, store=store, meal=meal, stairs=stairs)
    game, players = daily._load()
    frame = daily._host()
    daily._view(frame, "p1")
    view = daily._view(frame, seat)
    me = _player(game, players, seat, frame["control"]["day"]+1)
    route = view.get("route")
    if not route:
        raise RuntimeError("未读到出行信息，请核对桥接版本。")
    if (not _free(game, me, view) or not daily._location(me, view) or daily_due(game, players["p1"])
            or frame["time"] >= CUTOFF[mode]):
        raise RuntimeError(f"请在 {CUTOFF[mode]//100}:00 前，让助手在农场或小屋空闲，结束菜单和对话。")
    _safe(route, mode, unloading=store)
    price = _fare(route, fare)
    packing = outfit.plan(frame, view, options)
    dest = "沙漠节" if route["desert"] == "DesertFestival" else "沙漠"
    text = (f"第 {game['day']} 天 · {seat.upper()} {crew.SEATS[seat]} 单独出发\n"
            f"搭巴士去{dest}，原版票价 {price} 金，限购一次，本次上限 {fare} 金。\n"
            f"{PLAN[mode]}。{CUTOFF[mode]//100}:00 起不再入洞。\n{outfit.describe(packing)}\n"
            "离矿后搭车回小屋，22:00 或房主上床等待时尝试写日记和就寝，可能覆盖当日日记和计划。\n"
            "确认后 7 秒内切回游戏。分屏停手后怪物仍会攻击，受阻请立即接管。")
    board = frame["routine"]
    return dict(id=board["id"], session=frame["control"]["session"], day=game["day"],
                manual=board["manual"].get(seat), request=(view.get("receipt") or {}).get("request"),
                origin=view["map"], price=price, desert=route["desert"],
                options=options, text=text, **packing)


class _Stopped(RuntimeError):
    pass


class _LateEntry(RuntimeError):
    """仍在洞口，尚未发送入洞命令。"""


class _Trip:
    def __init__(self, grant, stop, report):
        self.grant, self.stop, self.report = grant, stop, report
        self.seat = grant["options"]["seat"]
        self.mode = grant["options"]["mode"]
        self.supplies = dict(grant["supplies"])
        self.last_request = grant["request"]
        self.team_manual = {}

    def frame(self, *, first=False, stopping=False):
        frame = daily._host()
        control, board = frame["control"], frame["routine"]
        if (board["id"] != self.grant["id"] or control["session"] != self.grant["session"]
                or control["day"]+1 != self.grant["day"]):
            raise RuntimeError("已撤销、失焦或本局日期发生变化。")
        if board["manual"].get(self.seat) != self.grant["manual"]:
            raise RuntimeError("已手动接管。")
        host, view = daily._view(frame, "p1"), daily._view(frame, self.seat)
        if (view.get("receipt") or {}).get("request") != self.last_request:
            raise RuntimeError("本席已收到其他操作，终止出行。")
        if not first and not (host.get("focused") and view.get("focused")):
            raise RuntimeError("游戏失焦。")
        if not stopping and any(board["manual"].get(s) != value for s,value in self.team_manual.items()):
            raise _Stopped("本轮有助手被接管，停止后续出行。")
        if not stopping and (self.stop.is_set() or crew.STOP.exists()):
            raise _Stopped("已请求停止。")
        return frame, view

    def wait(self, ready, seconds, reason):
        deadline = time.monotonic() + seconds
        while True:
            frame, view = self.frame()
            if ready(frame, view):
                return frame, view
            if time.monotonic() >= deadline:
                raise RuntimeError(reason)
            self.stop.wait(POLL)

    def at(self, where, *, seconds=15, arrived=None, reason=None):
        # 原版巴士、过门和回屋都会先更新地图，再结束淡出。两边可走之前不发动作。
        def here(frame, view):
            if (where != "Home" and view.get("map") != where) or view.get("busy"):
                return False
            try:
                game, players = daily._load()
            except daily._Unavailable:
                return False
            me = _player(game, players, self.seat, self.grant["day"])
            if not _free(game, me, view):
                return False
            location = daily._location(me, view) if where == "Home" else me.get("location")
            return location == where and (not arrived or arrived(view))

        return self.wait(here, seconds, reason or "未核实到达 " + where + " 或原版过场尚未结束。")

    def walk(self, here, destination):
        travel = isinstance(destination, str)
        tool = "travel_to" if travel else "walk_to"
        args = dict(location=destination) if travel else dict(x=destination[0], y=destination[1])
        reason = ({"BusStop": "Walk to the bus stop", "Home": "Return to my cabin", "Farm": "Walk to my farm"}[destination]
                  if travel else "Walk to the next stop on my desert trip")
        for attempt in range(2):
            self.at(here)
            if not crew.call(self.seat, "think", catalog=self.catalog, text=reason + ".")[1]:
                raise RuntimeError("未能说明行程。")
            self.at(here)
            # 正在执行的 MCP 走路不能撤回。期间持续核验，失焦或停止后不再开始下一段。
            with ThreadPoolExecutor(max_workers=1) as pool:
                future = pool.submit(crew.call, self.seat, tool, catalog=self.catalog, reason=reason, **args)
                while not future.done():
                    self.frame()
                    self.stop.wait(POLL)
                reply, ok = future.result()
            self.frame()
            sighting = reply.startswith(f"Interrupted: your {tool}") and " came into view." in reply.partition("\n")[0]
            if not sighting or attempt:
                if not ok or sighting:
                    raise RuntimeError("本席行走受阻，请核对位置。")
                return
            self.report("同伴进入视野打断行走，核实后再走一次。")

    def press(self, view, op):
        stopping = op == "play.stop"
        matches = [b for b in view["buttons"] if b["op"] == op and (stopping or b["confirm"] is True)
                   and (not op.startswith("festival.enter") or outfit.matches(b, self.supplies))]
        if len(matches) != 1:
            raise RuntimeError("本席没有唯一可确认的操作 " + op + "。")

        # submit 首次读取后才会写请求文件。其后的读取仅等该次回执，期间停手仍须识别本席那一笔。
        sent = False

        def read():
            nonlocal sent
            if sent:
                return farm_actions._host()
            frame, current = self.frame(stopping=stopping)
            if op == "trip.bus":
                self.check_fare(frame, current)
            elif op.startswith("festival.enter"):
                _safe(current["route"], self.mode)
                outfit.check(current["route"], self.supplies)
                if frame["time"] >= CUTOFF[self.mode]:
                    raise _LateEntry("已到返程时间，取消入洞。")
            sent = True
            return frame

        result = farm_actions.submit(self.seat, matches[0]["id"], confirmed=True, read=read)
        if not result.get("request") or not result["result"].startswith("已停止" if stopping else "已开始"):
            raise RuntimeError(result.get("result") or "未收到出行回执。")
        self.last_request = result["request"]
        self.report(result["result"])

    def check_fare(self, frame, view):
        route = view["route"]
        if self.grant["depot"]:
            outfit._depot(frame, self.grant["depot"])
        if route.get("driver") is not True:
            raise RuntimeError("司机不在，当前不能乘车，未购票。")
        _safe(route, self.mode)
        outfit.check(route, self.supplies)
        if (_fare(route, self.grant["options"]["fare"]) != self.grant["price"]
                or route["desert"] != self.grant["desert"] or frame["time"] >= CUTOFF[self.mode]):
            raise RuntimeError("票价、目的地或可用时间变化，取消购票。")

    def leg(self, where, op, destination=None):
        self.report(STEPS[op])
        back = op in ("trip.out", "trip.return")
        key, target = ("backStep", "back") if back else ("step", "target")
        frame, view = self.at(where, arrived=lambda v: (v.get("route") or {}).get(key) == op)
        if op == "trip.bus":
            self.check_fare(frame, view)
        route = view["route"]
        point = route.get(target)
        if point is not None:
            if (not isinstance(point, list) or len(point) != 2
                    or not all(type(n) is int and 0 <= n <= 300 for n in point)):
                raise RuntimeError("站位无效。")
            if [route["x"], route["y"]] != point:
                self.walk(where, point)

        def available(v):
            if op == "trip.door":
                return [v["route"]["x"], v["route"]["y"]] == point
            if op == "trip.bus" and v["route"].get("driver") is not True:
                raise RuntimeError("司机不在，未购票。")
            return v["route"].get(key) == op and any(b["op"] == op for b in v["buttons"])

        _, view = self.at(where, arrived=available)
        if op == "trip.door":
            return
        self.press(view, op)
        self.at(destination, seconds=45)

    def mine(self):
        frame, view = self.at("SkullCave")
        if frame["time"] >= CUTOFF[self.mode]:
            self.report("已到返程时间，不再入洞。")
            return
        if self.mode != "guard" and not view["route"].get("pick"):
            self.press(view, "trip.pick")
        op = "festival.enter" + self.mode
        frame, view = self.at("SkullCave", arrived=lambda v: any(
            b["op"] == op and outfit.matches(b, self.supplies) for b in v["buttons"]))
        if frame["time"] >= CUTOFF[self.mode]:
            return
        try:
            self.press(view, op)
        except _LateEntry as exc:
            self.report(str(exc))
            return
        previous, stopped_at = None, None

        def outside(frame, v):
            nonlocal previous, stopped_at
            panel = (v.get("panels") or {}).get("festival") or {}
            run = panel.get("run")
            if not v["busy"]:
                if v["map"] == "SkullCave" and panel.get("status", "").startswith("已回到骷髅洞穴入口"):
                    return True
                # 离矿问答提交后有几帧已经停手、却还在旧地图。未回洞口不能派返程。
                stopped_at = stopped_at or time.monotonic()
                if v.get("stopped") or time.monotonic()-stopped_at > 7:
                    raise RuntimeError("矿内操作已停，未核实离矿，请立即接管。")
            elif run:
                if run.get("op") != self.mode:
                    raise RuntimeError("本席矿内任务已变化。")
                progress = run["level"], panel["health"], run.get("returning") or run.get("state", "进行中")
                if progress != previous:
                    previous = progress
                    self.report(f"骷髅洞穴第 {progress[0]} 层 · 生命 {progress[1]} · {progress[2]}")
            return False

        _, view = self.wait(outside, LIMIT[self.mode]+15, "未核实离矿，请立即接管。")
        self.report(view["panels"]["festival"]["status"].splitlines()[0])

    def stop_active(self):
        # 只能打断由刚才那张回执启动、且仍在本席进行的操作。
        if self.last_request == self.grant["request"]:
            return
        # 本席收到回执时会清空按钮一帧，等下一次同回执的快照再确认停止。
        deadline = time.monotonic() + 3
        while time.monotonic() < deadline:
            _, view = self.frame(stopping=True)
            if not view.get("busy"):
                return
            if any(b["op"] == "play.stop" for b in view["buttons"]):
                self.press(view, "play.stop")
                return
            time.sleep(POLL)
        raise RuntimeError("未能确认本席停手，请在游戏中按 F7 并立即接管。")

    def rest(self):
        self.report("已回到小屋，等待 22:00 或房主准备就寝。")
        day = self.grant["day"]

        def authorized(seat, current):
            _, view = self.frame()
            return (seat == self.seat and day == current and view["map"].startswith(("Cabin", "FarmHouse"))
                    and not any(view.get(k) for k in ("menu", "busy", "minigame", "festival")))

        night = Night(allowed=[self.seat], authorized=authorized, summaries={self.seat: "完成了本次沙漠往返"})
        since = None
        try:
            while True:
                self.frame()
                game, players = daily._load()
                me = _player(game, players, self.seat, day)
                if since is not None:
                    if me.get("menu") == "ReadyCheckDialog" and (me.get("sleep") or me.get("inBed")):
                        return "已回小屋并确认本席等待就寝，过夜由房主决定。"
                    if time.monotonic() - since >= 30:
                        return "已回小屋，未能核实就寝，请查看游戏。"
                elif daily_due(game, players["p1"]):
                    if not authorized(self.seat, day):
                        raise RuntimeError("小屋状态变化，取消就寝。")
                    self.report("尝试写日记并请求就寝。")
                    night.handle(game, players["p1"])
                    since = time.monotonic()
                self.stop.wait(POLL)
        finally:
            night.close()

    def play(self, bedtime):
        deadline = time.monotonic() + 7
        while True:
            frame, view = self.frame(first=True)
            if daily._view(frame, "p1").get("focused") and view.get("focused"):
                break
            if time.monotonic() >= deadline:
                raise RuntimeError("请在确认后 7 秒内切回游戏。")
            self.stop.wait(POLL)
        self.catalog = crew.list_tools(self.seat)
        origin = "Home" if self.grant["origin"] != "Farm" else "Farm"
        if self.supplies["deposit"] or self.supplies["pickup"]:
            self.report("先去指定农场补给箱整理物资。")
            if origin == "Home":
                self.walk(origin, "Farm")
                origin = "Farm"
            outfit.visit(self)
        frame, view = self.at(origin)
        _safe(view["route"], self.mode)
        outfit.check(view["route"], self.supplies)
        if frame["time"] >= CUTOFF[self.mode]:
            raise RuntimeError("出发已晚，取消本次出行。")
        self.report("出发前往巴士站。")
        self.walk(origin, "BusStop")
        desert = self.grant["desert"]
        self.leg("BusStop", "trip.bus", desert)
        if self.frame()[0]["time"] < CUTOFF[self.mode]:
            self.leg(desert, "trip.in", "SkullCave")
            if self.frame()[0]["time"] < CUTOFF[self.mode]:
                self.leg("SkullCave", "trip.door")
                self.mine()
            self.leg("SkullCave", "trip.out", desert)
        self.leg(desert, "trip.return", "BusStop")
        here = "BusStop"
        if self.grant["depot"]:
            game, players = daily._load()
            if daily_due(game, players["p1"]):
                self.report("已到收工时间，跳过卸货，保留随身物资。")
            else:
                self.report("先回农场，核对指定补给箱并卸货。")
                self.walk(here, "Farm")
                here = "Farm"
                outfit.visit(self, returning=True)
        self.report("步行回小屋。")
        self.walk(here, "Home")
        self.at("Home")
        return self.rest() if bedtime else "已回到小屋，等待团队安排。"


def _confirmed(expected, options, stop, report):
    grant = preview(**options)
    if grant != expected:
        raise RuntimeError("预览、存档、席位或物资已变化，请重新预览。")
    return _Trip(grant, stop or Event(), report)


def run_locked(*, expected, stop=None, report=print, team_manual=None):
    """调用方已持有 crew.control_lock 并确认本席预览。回到小屋即结束，由团队另行处理就寝。"""
    if (not isinstance(expected, dict) or not isinstance(expected.get("options"), dict)
            or set(expected["options"]) != {"seat", "mode", "fare", "store", "meal", "stairs"}):
        raise RuntimeError("请提供本席完整的出行预览。")
    try:
        trip = _confirmed(expected, expected["options"], stop, report)
        trip.team_manual = dict(team_manual or {})
        return trip.play(bedtime=False)
    except _Stopped:
        trip.stop_active()
        raise
    except (HTTPException, OSError, ValueError, KeyError) as exc:
        raise RuntimeError("出行中止，未重试，请核对本席游戏状态。" + str(exc)) from exc


def run(seat, *, fare=0, mode="delve", store=False, meal=False, stairs=False, expected, stop=None, report=print):
    """单席独立出行，回屋后等待就寝。车票、开门和箱子存取不自动重试。"""
    options = dict(seat=seat, fare=fare, mode=mode, store=store, meal=meal, stairs=stairs)
    with crew.control_lock():
        trip = _confirmed(expected, options, stop, report)
        try:
            return trip.play(bedtime=True)
        except RuntimeError as exc:
            if isinstance(exc, _Stopped):
                trip.stop_active()
            return f"{seat.upper()} 出行停止。{exc} 分屏停手后怪物仍会攻击，请核对游戏。"
