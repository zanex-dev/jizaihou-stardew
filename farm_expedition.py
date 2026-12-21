"""按本席快照、原生作业与原版操作回执核对一次骷髅洞穴往返。"""
from http.client import HTTPException
from threading import Event
import time

import farm_actions
import farm_crew as crew
import farm_outfit as outfit
import farm_tasks as tasks
from farm_gateway import Gateway
from farm_night import Night, due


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


def _view(frame, seat):
    view = farm_actions.list_actions(seat, read=lambda: frame)
    row = Gateway(lambda: frame).view(seat)
    if row["seatConflict"]:
        raise RuntimeError("本席或同屏角色冲突。")
    view["native"] = row
    return view


def _free(view):
    row, route = view["native"], view.get("route") or {}
    return (route.get("ready") is True and row["paused"] is False
            and not any(view.get(k) for k in ("busy", "menu", "festival", "minigame", "activeRequest"))
            and not any(row.get(k) for k in ("active", "menu", "dialogue"))
            and row["map"] == view.get("map") and row["tile"] == [route.get("x"), route.get("y")]
            and outfit._point(row["tile"]) and row["space"] == route.get("space"))


def _receipt_ok(receipt, op):
    state = receipt.get("phase"), receipt.get("reason")
    if receipt.get("op") != op or not receipt.get("request"):
        return False
    if op == "trip.pick":
        return state == ("completed", "pick_selected")
    if op.startswith("festival.enter"):
        return state == ("started", "entering")
    return (state == ("started", "ticket_open" if op == "trip.bus" else "approaching")
            or state == ("submitted", "transition")
            or op in ("trip.bus", "trip.return") and state == ("submitted", "answer_sent"))


def preview(seat, *, fare=0, mode="delve", store=False, meal=False, stairs=False):
    if (seat not in crew.SEATS or seat == "p1" or type(fare) is not int or not 0 <= fare <= 500
            or mode not in CUTOFF or any(type(x) is not bool for x in (store, meal, stairs))
            or stairs and mode != "expedition"):
        raise ValueError("请选择一位助手，车费上限 0 至 500 金，物资选项需逐项指定，只有长程可放梯。")
    options = dict(seat=seat, fare=fare, mode=mode, store=store, meal=meal, stairs=stairs)
    frame = farm_actions._host()
    view = _view(frame, seat)
    row = view["native"]
    world, route = row.get("world") or {}, view.get("route")
    if not route or not world.get("home") or not outfit._point(world.get("entry")):
        raise RuntimeError("未读到出行信息或本席小屋入口，请核对桥接版本。")
    if (not _free(view) or view["map"] not in ("Farm", world["home"]) or row["sleep"] != "awake"
            or row["hostMenu"] == "ReadyCheckDialog" or due(frame)
            or frame["time"] >= CUTOFF[mode]):
        raise RuntimeError(f"请在 {CUTOFF[mode]//100}:00 前，让助手在农场或小屋空闲，结束菜单和对话。")
    _safe(route, mode, unloading=store)
    price = _fare(route, fare)
    packing = outfit.plan(frame, view, options)
    dest = "沙漠节" if route["desert"] == "DesertFestival" else "沙漠"
    text = (f"第 {row['day']+1} 天 · {seat.upper()} {crew.SEATS[seat]} 单独出发\n"
            f"搭巴士去{dest}，原版票价 {price} 金，限购一次，本次上限 {fare} 金。\n"
            f"{PLAN[mode]}。{CUTOFF[mode]//100}:00 起不再入洞。\n{outfit.describe(packing)}\n"
            "离矿后搭车回小屋，22:00 或房主上床等待时尝试就寝并留本轮日记。\n"
            "确认后 7 秒内切回游戏。分屏停手后怪物仍会攻击，受阻请立即接管。")
    board = frame["routine"]
    return dict(id=board["id"], session=frame["control"]["session"], day=row["day"],
                manual=row["manual"], farmer=row["farmer"], screen=row["screen"],
                home=world["home"], entry=world["entry"], request=(view.get("receipt") or {}).get("request"),
                origin=view["map"], price=price, desert=route["desert"],
                options=options, text=text, **packing)


class _Stopped(RuntimeError):
    pass


class _LateEntry(RuntimeError):
    """仍在洞口，尚未发送入洞命令。"""


class _Closing(RuntimeError):
    """夜间仅保留返屋就寝权限。"""


class _Trip:
    def __init__(self, grant, stop, report):
        self.grant, self.stop, self.report = grant, stop, report
        self.seat = grant["options"]["seat"]
        self.mode = grant["options"]["mode"]
        self.supplies = dict(grant["supplies"])
        self.last_request, self.button = grant["request"], None
        self.team_manual = None
        self.client = Gateway()

    free = staticmethod(_free)

    @staticmethod
    def late(frame):
        return frame["time"] >= 2200 or due(frame)

    def frame(self, *, first=False):
        frame = farm_actions._host()
        view = _view(frame, self.seat)
        row, control = view["native"], frame["control"]
        if (row["routine"] != self.grant["id"] or row["session"] != self.grant["session"]
                or any(row[k] != self.grant[k] for k in ("day", "farmer", "screen"))):
            raise _Stopped("已撤销，或本局日期、角色、分屏发生变化。")
        if row["manual"] != self.grant["manual"] or any(
                row["teamManual"].get(s, 0) != value for s, value in (self.team_manual or {}).items()):
            raise _Stopped("本席或本轮队友已被接管，停止后续出行。")
        if self.stop.is_set() or crew.STOP.exists():
            raise _Stopped("已请求停止。")
        if row["paused"] is not False or not first and not (control["players"]["p1"].get("focused") and view.get("focused")):
            raise _Stopped("游戏暂停或失焦。")
        receipt = view.get("receipt") or {}
        if (receipt.get("request") != self.last_request or view.get("activeRequest") not in (None, self.last_request)
                or self.button and not _receipt_ok(receipt, self.button)):
            raise _Stopped("本席操作已变化或中止，请核对后接管。")
        return frame, view

    def changed(self):
        # Gateway.wait 负责按原单号撤销。即便本席暂时读不到，也不能跳出等候而遗留输入。
        try:
            self.frame()
        except (HTTPException, OSError, RuntimeError, ValueError, KeyError, TypeError):
            return True
        return False

    def wait(self, ready, seconds, reason):
        deadline = time.monotonic() + seconds
        while True:
            frame, view = self.frame()
            if ready(frame, view):
                return frame, view
            if time.monotonic() >= deadline:
                raise RuntimeError(reason)
            self.stop.wait(POLL)

    def at(self, where, *, seconds=15, arrived=None):
        def here(frame, view):
            return (_free(view) and view["map"] == where and (not arrived or arrived(view)))

        return self.wait(here, seconds, "未核实到达 " + where + " 或原版过场尚未结束。")

    def walk(self, here, destination):
        travel = isinstance(destination, str)
        op = "travel" if travel else "walk"
        frame, view = self.at(here, arrived=lambda v: v["native"]["phase"] == "ready")
        row = view["native"]
        if self.late(frame):
            raise _Closing("已到收工时间。")
        where = destination if travel else here
        if not travel:
            target = destination
        elif where == "BusStop":
            target = [17, 12]  # Excursion.Read 校验原版售票机后才会在这一格提供购票。
        elif where == "Farm":
            outfit._depot(frame, self.grant["depot"])
            target = frame["depot"].get("stand")
            if target not in frame["depot"]["stands"]:
                raise RuntimeError("指定补给箱旁没有可用站位。")
        elif where == self.grant["home"] and row["world"].get("home") == where:
            target = row["world"].get("entry")
            if target != self.grant["entry"]:
                raise RuntimeError("小屋入口已变化。")
        else:
            raise RuntimeError("未授权的远征目的地。")
        if not outfit._point(target):
            raise RuntimeError("目的地站位无效。")
        job = self.client.submit(self.seat, op, target, expected=row,
                                 destination=where if travel else None, team=self.team_manual)
        result = self.client.wait(job, timeout=150 if travel else 60, stop=self.changed)
        current, _ = self.frame()
        if result["status"] != "completed":
            if result["status"] in ("cancelled", "interrupted", "rejected") and self.late(current):
                raise _Closing("已到收工时间，原单已停止。")
            raise RuntimeError("本席行走未核实，未重试。"+result["reason"])
        self.at(where, arrived=lambda v: v["native"]["sample"] > row["sample"] and v["native"]["tile"] == target)

    def press(self, view, op):
        matches = [b for b in view["buttons"] if b["op"] == op and b["confirm"] is True
                   and (not op.startswith("festival.enter") or outfit.matches(b, self.supplies))]
        if len(matches) != 1:
            raise RuntimeError("本席没有唯一可确认的操作 " + op + "。")
        before = None

        def read():
            nonlocal before
            if before is not None:
                return farm_actions._host()
            frame, current = self.frame()
            if (not _free(current) or current["map"] != view["map"] or matches[0] not in current["buttons"]
                    or current["native"]["tile"] != view["native"]["tile"]):
                raise RuntimeError("按钮、位置或本席状态已变化。")
            if op == "trip.bus":
                self.check_fare(frame, current)
            elif op.startswith("festival.enter"):
                _safe(current["route"], self.mode)
                outfit.check(current["route"], self.supplies, tasks.inventory(current["native"]))
                if frame["time"] >= CUTOFF[self.mode] or self.late(frame):
                    raise _LateEntry("已到返程时间，取消入洞。")
            before = current
            return frame

        result = farm_actions.submit(self.seat, matches[0]["id"], confirmed=True, read=read, team=self.team_manual)
        if not _receipt_ok(result, op):
            raise RuntimeError(result.get("result") or "未收到匹配的出行回执。")
        self.last_request, self.button = result["request"], op
        self.report(result.get("result") or op)
        return before

    def check_fare(self, frame, view):
        route = view["route"]
        if self.grant["depot"]:
            outfit._depot(frame, self.grant["depot"])
        if route.get("driver") is not True:
            raise RuntimeError("司机不在，当前不能乘车，未购票。")
        _safe(route, self.mode)
        outfit.check(route, self.supplies, tasks.inventory(view["native"]))
        if (_fare(route, self.grant["options"]["fare"]) != self.grant["price"]
                or route["desert"] != self.grant["desert"] or frame["time"] >= CUTOFF[self.mode]
                or self.late(frame) or view["native"]["hostMenu"] == "ReadyCheckDialog"):
            raise RuntimeError("票价、目的地或可用时间变化，取消购票。")

    def leg(self, where, op, destination=None):
        self.report(STEPS[op])
        back = op in ("trip.out", "trip.return")
        key, target = ("backStep", "back") if back else ("step", "target")
        frame, view = self.at(where, arrived=lambda v: v["route"].get(key) == op)
        if op == "trip.bus":
            self.check_fare(frame, view)
        point = view["route"].get(target)
        if not outfit._point(point):
            raise RuntimeError("站位无效。")
        if view["native"]["tile"] != point:
            self.walk(where, point)

        def available(v):
            if op == "trip.bus" and v["route"].get("driver") is not True:
                raise RuntimeError("司机不在，未购票。")
            return (v["route"].get(key) == op and v["route"].get(target) == point and v["native"]["tile"] == point
                    and (op == "trip.door" or any(b["op"] == op for b in v["buttons"])))

        _, view = self.at(where, arrived=available)
        if op == "trip.door":
            return
        before = self.press(view, op)
        _, after = self.at(destination, seconds=45, arrived=lambda v:
                           v["receipt"]["phase"] == "submitted" and v["native"]["sample"] > before["native"]["sample"])
        if op == "trip.bus" and after["route"].get("gold") != before["route"]["gold"] - self.grant["price"]:
            raise RuntimeError("到站后余额与确认的票价不符，未重试，请接管。")

    def mine(self):
        frame, view = self.at("SkullCave")
        if frame["time"] >= CUTOFF[self.mode] or self.late(frame):
            self.report("已到返程时间，不再入洞。")
            return
        if self.mode != "guard" and not view["route"].get("pick"):
            self.press(view, "trip.pick")
        op = "festival.enter" + self.mode
        frame, view = self.at("SkullCave", arrived=lambda v:
                              (self.mode == "guard" or v["route"].get("pick") is True)
                              and any(b["op"] == op and outfit.matches(b, self.supplies) for b in v["buttons"]))
        if frame["time"] >= CUTOFF[self.mode]:
            return
        try:
            before = self.press(view, op)
        except _LateEntry as exc:
            self.report(str(exc))
            return
        previous, stopped_at = None, None

        def outside(frame, v):
            nonlocal previous, stopped_at
            panel = (v.get("panels") or {}).get("festival") or {}
            run, exit_run = panel.get("run"), panel.get("exit") or {}
            if not v["busy"]:
                if (panel.get("returned") is True and panel.get("phase") == "SkullCave"
                        and v["map"] == "SkullCave" and _free(v) and v["native"]["sample"] > before["native"]["sample"]):
                    if exit_run.get("op") != self.mode:
                        raise RuntimeError("洞口记录不属于本次远征，请接管。")
                    outfit.check_remaining(tasks.inventory(v["native"]), self.supplies, exit_run)
                    return True
                # 回答离矿后可能短暂留在旧地图。没有本次离矿证据不能派返程。
                stopped_at = stopped_at or time.monotonic()
                if v.get("stopped") or time.monotonic()-stopped_at > 7:
                    raise RuntimeError("矿内操作已停，未核实离矿，请立即接管。")
            elif v.get("activeRequest") != self.last_request:
                raise RuntimeError("本席矿内请求已变化。")
            elif run:
                if run.get("op") != self.mode:
                    raise RuntimeError("本席矿内任务已变化。")
                progress = run["level"], panel["health"], run.get("returning") or run.get("state", "进行中")
                if progress != previous:
                    previous = progress
                    self.report(f"骷髅洞穴第 {progress[0]} 层 · 生命 {progress[1]} · {progress[2]}")
            return False

        _, view = self.wait(outside, LIMIT[self.mode]+15, "未核实离矿，请立即接管。")
        evidence = view["panels"]["festival"]["exit"]
        self.report(f"已回到骷髅洞穴入口 · 第 {evidence['level']} 层，挥镐 {evidence['strikes']} 次，"
                    f"进食 {evidence['eaten']} 份，放梯 {evidence['placed']} 座。")

    def stop_active(self):
        if not self.button:
            return
        # 暂停与接管只撤销原操作。回执帧的按钮为空，等同一请求的停止按钮发布。
        deadline = time.monotonic() + 3
        while True:
            frame = farm_actions._host()
            view = farm_actions.list_actions(self.seat, read=lambda: frame)
            row = Gateway(lambda: frame).view(self.seat)
            if (view.get("activeRequest") != self.last_request
                    or any(row[k] != self.grant[k] for k in ("session", "day", "farmer", "screen"))):
                return
            matches = [b for b in view["buttons"] if b["op"] == "play.stop" and b.get("target") == self.last_request]
            if len(matches) == 1:
                sent = False

                def read():
                    nonlocal sent
                    fresh = farm_actions._host()
                    if fresh["control"]["session"] != self.grant["session"]:
                        raise RuntimeError("会话变化，未提交停手。")
                    if not sent and fresh["control"]["players"][self.seat].get("activeRequest") != self.last_request:
                        raise RuntimeError("本席操作已变化，未提交停手。")
                    sent = True
                    return fresh

                receipt = farm_actions.submit(self.seat, matches[0]["id"], confirmed=True, read=read)
                if (receipt.get("target") == self.last_request and receipt.get("op") == "play.stop"
                        and receipt.get("phase") == "cancelled" and receipt.get("reason") == "stopped"):
                    return
                break
            if time.monotonic() >= deadline:
                break
            time.sleep(POLL)
        raise RuntimeError("未能确认本席停手，请在游戏中按 F7 并立即接管。")

    def rest(self):
        self.report("等候 22:00 或房主准备就寝，届时由本席回屋就寝。")

        def authorized(seat, current):
            _, view = self.frame()
            return (seat == self.seat and self.grant["day"] == current
                    and view["native"]["map"] in ("BusStop", "Farm", self.grant["home"])
                    and view["native"]["world"].get("home") == self.grant["home"])

        night = Night(allowed=[self.seat], authorized=authorized, summaries={self.seat: "完成了本次沙漠往返"})
        since = None
        try:
            while True:
                frame, view = self.frame()
                if due(frame) and since is None:
                    if not authorized(self.seat, self.grant["day"]):
                        raise RuntimeError("小屋状态变化，取消就寝。")
                    self.report("准备就寝并记录本轮日记。")
                    since = time.monotonic()
                if since is not None:
                    night.handle(frame)
                    result = night.results.get(self.seat)
                    if result and self.seat in night.notes:
                        if result["status"] == "completed":
                            self.report(night.notes[self.seat])
                            return "已回小屋并确认本席就寝，过夜由房主决定。"
                        raise RuntimeError("未核实本席就寝，请核对游戏。")
                    if time.monotonic() - since >= 160:
                        raise RuntimeError("未能核实就寝，请查看游戏。")
                self.stop.wait(POLL)
        finally:
            night.close()

    def play(self, bedtime):
        deadline = time.monotonic() + 7
        while True:
            frame, view = self.frame(first=True)
            if frame["control"]["players"]["p1"].get("focused") and view.get("focused"):
                break
            if time.monotonic() >= deadline:
                raise RuntimeError("请在确认后 7 秒内切回游戏。")
            self.stop.wait(POLL)
        origin = self.grant["origin"]
        if self.supplies["deposit"] or self.supplies["pickup"]:
            self.report("先去指定农场补给箱整理物资。")
            if origin != "Farm":
                self.walk(origin, "Farm")
                origin = "Farm"
            outfit.visit(self)
        frame, view = self.at(origin)
        _safe(view["route"], self.mode)
        outfit.check(view["route"], self.supplies, tasks.inventory(view["native"]))
        if frame["time"] >= CUTOFF[self.mode] or self.late(frame):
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
        try:
            if self.late(self.frame()[0]):
                raise _Closing("已到收工时间。")
            if self.grant["depot"]:
                self.report("先回农场，核对指定补给箱并卸货。")
                self.walk(here, "Farm")
                here = "Farm"
                outfit.visit(self, returning=True)
            self.report("步行回小屋。")
            self.walk(here, self.grant["home"])
        except _Closing as exc:
            self.report(str(exc)+"跳过卸货，保留随身物资。")
            if not bedtime:
                return "已到收工时间，交由团队安排返家就寝。"
        return self.rest() if bedtime else "已回到小屋，等待团队安排。"


def _play(trip, *, bedtime):
    try:
        return trip.play(bedtime)
    except (HTTPException, OSError, ValueError, KeyError, TypeError, RuntimeError):
        trip.stop_active()
        raise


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
        if team_manual is not None:
            trip.team_manual = {s: 0 if n is None else n for s, n in team_manual.items()}
            trip.team_manual.setdefault(trip.seat, trip.grant["manual"])
        return _play(trip, bedtime=False)
    except (HTTPException, OSError, ValueError, KeyError, TypeError) as exc:
        raise RuntimeError("出行中止，未重试，请核对本席游戏状态。" + str(exc)) from exc


def run(seat, *, fare=0, mode="delve", store=False, meal=False, stairs=False, expected, stop=None, report=print):
    """单席独立出行，回屋后等待就寝。车票、开门和箱子存取不自动重试。"""
    options = dict(seat=seat, fare=fare, mode=mode, store=store, meal=meal, stairs=stairs)
    with crew.control_lock():
        trip = _confirmed(expected, options, stop, report)
        try:
            return _play(trip, bedtime=True)
        except (HTTPException, OSError, ValueError, KeyError, TypeError, RuntimeError) as exc:
            return f"{seat.upper()} 出行停止。{exc} 分屏停手后怪物仍会攻击，请核对游戏。"
