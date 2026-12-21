"""通过只读 JRP 核对本机任务，沿用每席原子投递槽。调用方负责控制器互斥。"""
import json
import os
from pathlib import Path
import re
import tempfile
from threading import Lock
import time
from uuid import uuid4

import farm_crew as crew
from farm_receipts import classify


_HEX = re.compile(r"[0-9a-f]{32}")
_IDENTITY = ("save", "session", "day", "seat", "farmer", "routine", "manual")
_PENDING = ("accepted", "running")
_DELIVERY_MS = 7000
_FILES = Lock()
OUTING_MAPS = {"BusStop": "巴士站", "Forest": "森林", "Town": "小镇", "Saloon": "酒吧"}
FOLLOW_MAPS = frozenset(("Farm", *OUTING_MAPS, "Mountain", "Beach"))
_FIELD = {"water", "harvest", "till", "sow", "clear_area", "till_area"}
_CROSS = {"travel", "bedtime", "visit", "talk", "rest"}
_OPS = _FIELD | _CROSS | {
    "walk", "refill", "take", "store", "depot_take", "depot_store", "seed_quote", "buy",
    "pet", "feed", "collect", "craft", "say", "emote", "fish", "close_menu",
}


def grant_ready(view):
    """留出快照发布和跨帧投递的余量。旧桥接没有绝对到期时间。"""
    if "grantUntil" not in view:
        return True
    until = view["grantUntil"]
    return type(until) is int and 1000 < until-int(time.time()*1000) <= 30000


class _Changed(RuntimeError):
    """本局或玩家身份已变化，旧单不跟到新局。"""


def _slot(job):
    seat, session = job["seat"], job["session"]
    if seat not in ("p2", "p3", "p4") or not _HEX.fullmatch(session):
        raise ValueError("无效的助手席位或游戏会话")
    return Path(tempfile.gettempdir()) / f"stardew-trio-{session}-{seat}.action"


def show_advice(session, routine, seat, reason, ticket=None):
    """主屏只读当前局和日程的短提示。不给作业槽写入通知。"""
    if (seat not in ("p2","p3","p4") or not all(isinstance(k,str) and _HEX.fullmatch(k) for k in (session,routine))
            or reason not in ("energy","water","bag","path","gate","door","gate_ok","path_ok",
                              "ripe","picked","rain","welcome","night")
            or (reason == "door") != (ticket is not None)
            or ticket is not None and (not isinstance(ticket,str) or not _HEX.fullmatch(ticket))):
        raise ValueError("无效的队友提示")
    path = Path(tempfile.gettempdir()) / f"stardew-trio-{session}-{routine}.advice"
    text = f"{seat} {reason}" + (f" {ticket}" if ticket else "")
    source = path.with_suffix(f".{uuid4().hex}.tmp")
    try:
        with source.open("xb") as stream:
            stream.write(text.encode("ascii"))
        source.replace(path)
    finally:
        source.unlink(missing_ok=True)
    return path


def _journal(job):
    return _slot(job).with_suffix(f".{job['day']}.pending")


def _pending(job):
    try:
        return json.loads(_journal(job).read_text("utf8"))
    except FileNotFoundError:
        return None


def _send(message):
    # 游戏取走 .action 后仍能按原单对账。两次链接都不覆盖已有文件。
    path = _slot(message)
    pending = _journal(message)
    draft = path.with_suffix(f".{message['request']}.tmp")
    data = json.dumps(message, ensure_ascii=False).encode("utf8")
    if len(data) > 8192:
        raise ValueError("请求过大")
    with draft.open("xb") as out:
        out.write(data)
    try:
        if message["kind"] == "job":
            os.link(draft, pending)
        try:
            os.link(draft, path)
        except OSError:
            if message["kind"] == "job":
                pending.unlink(missing_ok=True)
            raise
    finally:
        draft.unlink()


def _unknown(job, reason):
    return dict(classify(job, None), reason=reason)


def _check_follow(note, job, view):
    """同行标记只供显示。跟上和下竿要有原票，解除后只标记回农场的移动。"""
    if (not isinstance(note, dict) or note.keys() != {"id","step"}
            or not isinstance(note["id"], str) or not _HEX.fullmatch(note["id"])
            or "helpId" in job or "outing" in job or job["seat"] not in (job.get("team") or {})):
        raise ValueError("同行提示须绑定一张同行请求和本轮助手。")
    args, op = job["args"], job["op"]
    here, there = view["map"], args["map"]
    moving = (op == "travel" and here != there or op == "walk" and here == there) and "data" not in args
    if here in FOLLOW_MAPS and there in FOLLOW_MAPS:
        if note["step"] == "return" and moving and there == "Farm":
            return
        request = view.get("follow")
        if (isinstance(request, dict) and request.get("id") == note["id"]
                and request.get("to") in ("auto", job["seat"])):
            if note["step"] == "seek" and moving:
                return
            if (note["step"] == "fish" and op == "fish" and here == there != "Saloon"
                    and args["tile"] == view.get("tile") and args.get("data", {}).get("amount") == 1):
                return
    raise ValueError("同行提示与房主请求或实际行程不符。")


def _check_outing(note, job, view):
    """仅附带固定的行程阶段，不能通过提示传任意文字或扩大原单权限。"""
    if not isinstance(note, dict) or set(note) != {"id","leader","guest","destination","step"} or not all(
            isinstance(x, str) for x in note.values()):
        raise ValueError("结伴出游信息格式不符。")
    lead, guest, target = note["leader"], note["guest"], note["destination"]
    actor, op, args = job["seat"], job["op"], job["args"]
    if (not _HEX.fullmatch(note["id"]) or target not in OUTING_MAPS or lead == guest
            or actor not in (lead, guest) or not {lead, guest} <= (job.get("team") or {}).keys()
            or "helpId" in job or args["owner"] != actor):
        raise ValueError("结伴出游的助手或目的地不符。")
    step = note["step"]
    here, there = view["map"], args["map"]
    if ((step == "lead" and actor == lead and op == "travel" and here == "Farm" and there == target
         and args.get("data") == {"enterOnly":True})
            or (step == "join" and actor == guest and op == "travel" and here == "Farm" and there == target
                and "data" not in args)
            or (step == "aside" and actor == lead and op == "walk" and here == there == target)
            or (step == "greet" and op == "emote" and here == there == target)
            or (step == "return" and op == "travel" and here == target and there == "Farm" and "data" not in args)):
        return
    raise ValueError("出游提示与实际行程不符。")


class Gateway:
    def __init__(self, read=None):
        if read is None:
            from farm_actions import _host
            read = _host
        self.read = read
        self._seen = {}

    def view(self, seat):
        """读取同一帧的身份、授权和任务。暂停或忙碌时仍可查询。"""
        if seat not in crew.SEATS or seat not in ("p2", "p3", "p4"):
            raise ValueError("请指定已配置的助手")
        frame = self.read() or {}
        control = frame.get("control") or {}
        host = (control.get("players") or {}).get("p1") or {}
        if not crew.SAVE or not crew.HOST or frame.get("save") != crew.SAVE or host.get("name") != crew.HOST:
            raise _Changed("请核对农场和房主")
        native, routine = control.get("native") or {}, frame.get("routine") or {}
        if type(native.get("v")) is not int or native["v"] != 1:
            raise RuntimeError("当前桥接不支持原生任务 v1")
        seats = native.get("seats") or {}
        row = seats.get(seat) or {}
        session, day = control.get("session"), control.get("day")
        farmer, screen = row.get("farmer"), row.get("screen")
        if (not isinstance(session, str) or not _HEX.fullmatch(session)
                or type(day) is not int or day < 0 or type(row.get("day")) is not int or row["day"] != day
                or row.get("name") != crew.SEATS[seat] or crew.SEATS[seat].casefold() == crew.HOST.casefold()
                or not isinstance(farmer, str) or not re.fullmatch(r"-?[1-9][0-9]{0,18}", farmer)
                or not -(1 << 63) <= int(farmer) < 1 << 63 or type(screen) is not int or screen <= 0):
            raise _Changed("会话、日期或本地助手身份不符")
        manual = row.get("manual")
        if (not isinstance(routine.get("id"), str) or not routine["id"]
                or type(manual) is not int or manual < 0 or not isinstance(routine.get("manual"), dict)
                or type(routine["manual"].get(seat, 0)) is not int or routine["manual"].get(seat, 0) != manual):
            raise RuntimeError("本轮授权或接管记录不符")
        updated = row.get("updated")
        stamp = (native.get("seq"), row.get("sample"), row.get("nextSeq"))
        previous = self._seen.get((session, seat), (0, 0, 1))
        if (type(updated) is not int or not 0 <= int(time.time()*1000) - updated <= 3000
                or any(type(n) is not int or n < old for n, old in zip(stamp, previous))):
            raise RuntimeError("席位快照过期或序号回退")
        self._seen[session, seat] = stamp
        # 已发布的角色必须与配置相符。缺席不影响其他助手，对账和停手不受此限制。
        conflict = any(
            not isinstance(other, dict) or other.get("name") != crew.SEATS[key]
            or other.get("screen") == screen or other.get("farmer") == farmer
            for key, other in seats.items() if key != seat and key in crew.SEATS
        )
        company = frame.get("company")
        return dict(row, save=frame["save"], session=session, day=day, routine=routine["id"], seat=seat,
                    seq=stamp[0], paused=frame.get("paused"), time=frame.get("time"), hostMenu=host.get("menu"),
                    hostWorld=native.get("host"), hostNight=native.get("night"), depot=frame.get("depot"),
                    teamManual=routine["manual"], follow=company.get("follow") if isinstance(company, dict) else None,
                    seatConflict=conflict, farm=routine.get("farm"), farmUpdated=native.get("farmUpdated"))

    def pending(self, seat):
        """进程重启后只取当前会话尚未结清的原单。"""
        return _pending(self.view(seat))

    def ensure_clear(self, view):
        job = _pending(view)
        if job is None:
            return
        # F7 或手动接管会先移除席位，原单终态可能要到重新绑定才可见。
        if (isinstance(job, dict) and job.get("seat") == view["seat"]
                and type(job.get("seq")) is int and job["seq"] < view["nextSeq"]):
            self._resolve(job, view)
            if _pending(view) is None:
                return
        raise RuntimeError("本席有待取请求或未结原单，请先查询")

    def submit(self, seat, op, tile, *, expected=None, destination=None, data=None, team=None,
               owner=None, previous=None, plan=None, enter_only=False, help_id=None, outing=None, follow=None):
        """只投递一次。仅进公共地图时传本席当前格，指定格 travel 仍传目的格。"""
        if (not isinstance(op, str) or op not in _OPS or not isinstance(tile, list) or len(tile) != 2
                or type(enter_only) is not bool or enter_only and (op != "travel" or previous is not None)
                or data is not None and (not isinstance(data, dict) or op=="travel" or "enterOnly" in data)
                or destination is not None and (op not in _CROSS or not isinstance(destination, str) or not destination)
                or any(type(n) is not int or not 0 <= n <= 300 for n in tile)):
            raise ValueError("不支持的动作或坐标")
        if help_id is not None and (op not in ("walk", "travel") or enter_only or data is not None
                                    or not isinstance(help_id, str) or not help_id
                                    or len(help_id) > 64 or not help_id.isprintable()):
            raise ValueError("求助编号只可关联前往指定格的移动。")
        view = self.view(seat)
        if enter_only:
            if (destination == "Home" or destination not in crew.DESTINATIONS
                    or view.get("tile") != tile or any(type(n) is not int for n in view["tile"])
                    or expected is not None and expected.get("tile") != tile):
                raise ValueError("请指定公共目的地图并核对本席当前格")
            data = {"enterOnly": True}
        if view["seatConflict"]:
            raise RuntimeError("其他已连接席位的名字、角色或分屏冲突")
        if view["hostMenu"] == "ReadyCheckDialog" and op != "bedtime":
            raise RuntimeError("房主正在确认就寝，已停止新派工")
        if not isinstance(view.get("grants"), dict) or not isinstance(view.get("capabilities"), list):
            raise RuntimeError("未知的操作授权格式")
        grant = view["grants"].get(op)
        if (expected is not None and
                (any(view.get(k) != expected.get(k) for k in (*_IDENTITY, "screen", "map", "nextSeq"))
                 or grant != expected["grants"].get(op))):
            raise RuntimeError("席位或操作授权已变化，请重新核对")
        if (view["paused"] is not False or view.get("phase") != "ready" or "active" not in view
                or view["active"] is not None or not isinstance(view.get("receipts"), list)
                or not isinstance(view.get("map"), str) or not view["map"] or crew.STOP.exists()):
            raise RuntimeError("已暂停、本席忙碌或尚未就绪")
        if op not in view["capabilities"] or not isinstance(grant, str) or not _HEX.fullmatch(grant):
            raise RuntimeError("当前席位未获该操作授权")
        if team is not None:
            if (not isinstance(team, dict) or seat not in team or any(
                    s not in crew.SEATS or type(m) is not int or m < 0 or view["teamManual"].get(s, 0) != m
                    for s, m in team.items())):
                raise ValueError("团队授权变化，请重新核对")
        owner = seat if owner is None else owner
        if owner != seat and (op not in ("water","harvest") or owner not in crew.PLOTS
                              or not team or owner not in team or not isinstance(previous, str)
                              or not _HEX.fullmatch(previous)):
            raise ValueError("接力须有同队的原始未动工记录")
        if op in _FIELD:
            left, top, right, bottom = crew.PLOTS[owner]
            if (view["map"] != "Farm" or owner == seat and
                    (view.get("plot") != [left, top, right, bottom] or any(type(n) is not int for n in view["plot"]))
                    or not left <= tile[0] <= right or not top <= tile[1] <= bottom):
                raise ValueError("目标不在本席已授权责任田内")
        job = {key: view[key] for key in _IDENTITY}
        job.update(v=1, kind="job", seq=view["nextSeq"], request=uuid4().hex, grant=grant,
                   expires=int(time.time()*1000)+_DELIVERY_MS, op=op,
                   args=dict(owner=owner, map=destination or view["map"], tile=tile.copy()))
        if data is not None:
            job["args"]["data"] = json.loads(json.dumps(data, allow_nan=False))
        if help_id is not None:
            job["helpId"] = help_id
        if previous is not None:
            job["args"]["previous"] = previous
        if team is not None:
            job["team"] = dict(team)
        if outing is not None:
            _check_outing(outing, job, view)
            job["outing"] = dict(outing)
        if follow is not None:
            _check_follow(follow, job, view)
            job["follow"] = dict(follow)
        if plan is not None:
            if (not isinstance(plan, dict) or not team or op not in ("visit", "buy")):
                raise ValueError("日程额度须绑定团队与具体操作")
            job["plan"] = dict(plan)
        self.ensure_clear(view)
        try:
            with _FILES:
                _send(job)
        except FileExistsError as exc:
            raise RuntimeError("本席有待取请求或未结原单，请先查询") from exc
        return job

    def _lookup(self, job):
        try:
            view = self.view(job["seat"])
        except _Changed:
            return _unknown(job, "scope_changed")
        except (RuntimeError, ValueError, OSError, KeyError):
            return None
        return self._resolve(job, view)

    @staticmethod
    def _resolve(job, view):
        if any(view[k] != job[k] for k in ("session", "day", "save", "farmer")):
            return _unknown(job, "scope_changed")
        for row in [*(view.get("receipts") or []), view.get("active")]:
            if not isinstance(row, dict) or row.get("request") != job["request"]:
                continue
            result = classify(job, row)
            if job["op"] == "travel" and job["args"].get("data") and result["status"] == "completed":
                facts = result["evidence"]
                if (view.get("map") != facts["map"] or view.get("tile") != facts["actualTile"]
                        or any(type(n) is not int for n in view["tile"]) or view["sample"] < facts["afterSample"]):
                    return _unknown(job, "landing_unverified")
            if result["status"] not in (*_PENDING, "unknown"):
                with _FILES:
                    if _pending(job) == job:
                        _journal(job).unlink(missing_ok=True)
            return result
        return None

    def query(self, job):
        """只查原单，查询不到或未核实的结果保留在待核对记录中。"""
        return self._lookup(job) or _unknown(job, "no_receipt")

    def cancel(self, job):
        """不取控制器锁，不等待新授权。返回值只代表撤销消息是否投递。"""
        if _slot(job).exists() or _pending(job) != job:
            return False
        stop = dict(job, kind="cancel", target=job["request"], request=uuid4().hex,
                    expires=int(time.time()*1000)+_DELIVERY_MS)
        try:
            _send(stop)
        except FileExistsError:
            return False
        return True

    def wait(self, job, *, timeout=60, stop=None):
        """使用单调时钟限制动作时长。超时或叫停后按原请求号撤销，等游戏给出结论。"""
        deadline = time.monotonic() + timeout
        stopping = None
        sent = False
        while True:
            result = self._lookup(job)
            if result is not None and result["status"] not in _PENDING:
                return result
            now = time.monotonic()
            if stopping is None and (now >= deadline or crew.STOP.exists() or (stop and stop())):
                stopping = "timeout" if now >= deadline else "stop_requested"
                # 原单仍占槽时，等它取走或过收件期。只补投撤销，不覆盖原单。
                left = max(0, min(_DELIVERY_MS, job["expires"] - int(time.time()*1000)))
                deadline = now + left/1000 + .2
            if stopping:
                if not sent and self.cancel(job):
                    sent = True
                    deadline = now + 1
                if now >= deadline:
                    return _unknown(job, stopping)
            time.sleep(.1)
