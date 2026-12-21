"""列出当前分屏的可用按钮，并向本机 SMAPI 提交一次已确认的选择。"""
import argparse
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import re
from subprocess import TimeoutExpired
import tempfile
import time
from uuid import uuid4

import farm_crew as crew
from farm_gateway import Gateway
import farm_models
from jizaihou.protocol.jrp import JrpLoopbackClient

ENDPOINT = "127.0.0.1:8771"
SEATS = ("p1", *crew.SEATS)
_TEAM_BUTTONS = {"ship.walk", "ship.send", "trip.bus", "trip.in", "trip.out", "trip.pick", "trip.return",
                 "festival.enterguard", "festival.enterdelve", "festival.enterexpedition"}
FESTIVALS = {"festival_spring13": "复活节", "festival_spring24": "花舞节", "festival_summer11": "夏威夷宴会",
             "festival_summer28": "月光水母起舞", "festival_fall16": "展览会", "festival_fall27": "万灵节",
             "festival_winter8": "冰雪节", "festival_winter25": "冬日星盛宴"}


def _host():
    return JrpLoopbackClient().inspect(ENDPOINT)["value"]


def list_actions(seat="p1", *, read=None):
    if seat not in SEATS:
        raise ValueError("可选席位为 " + "、".join(SEATS))
    frame = (read or _host)()
    if not crew.SAVE or not crew.HOST or not frame or frame.get("save") != crew.SAVE:
        raise RuntimeError("请先进入指定农场，核对 STARDEW_TRIO_SAVE 和 STARDEW_TRIO_HOST。")
    control = frame.get("control") or {}
    players = control.get("players") or {}
    view = players.get(seat) or {}
    if ((players.get("p1") or {}).get("name") != crew.HOST or not control.get("session")
            or view.get("name") != (crew.HOST if seat == "p1" else crew.SEATS[seat])):
        raise RuntimeError("席位尚未就绪，请核对玩家名字和桥接版本。")
    return {**view, "session": control["session"], "seat": seat,
            **{k: frame.get(k) for k in ("save", "time", "orders", "paused", "baitChest")}}


def submit(seat, id, confirmed=False, *, read=None, team=None):
    """只投递一次并返回本单首份原始回执。started、submitted 仍需由调用者核对实际效果。"""
    if team is not None:
        frame = (read or _host)()
        view = list_actions(seat, read=lambda: frame)
    else:
        view = list_actions(seat, read=read)
    matches = [b for b in view["buttons"] if b["id"] == id]
    if view["paused"] is not False or len(matches) != 1:
        raise RuntimeError("已暂停或操作已变化，请重新查看选项。")
    choice = matches[0]
    if choice["confirm"] is not False and confirmed is not True:
        raise ValueError("请确认本次操作和代价后再提交。")
    stopping = choice["op"] == "play.stop"
    if stopping and (not choice.get("target") or choice["target"] != view.get("activeRequest")):
        raise RuntimeError("本席执行中的请求已变化，未发送停止操作。")
    session = view["session"]
    if not isinstance(session, str) or not re.fullmatch("[0-9a-f]{32}", session):
        raise RuntimeError("无效的游戏会话。")
    request = uuid4().hex
    data = dict(request=request, id=id, confirmed=confirmed is True, expires=int(time.time()*1000)+7000)
    if team is not None:
        if choice["op"] not in _TEAM_BUTTONS or not isinstance(team, dict) or seat not in team:
            raise ValueError("请核对日程团队和本席操作。")
        row = Gateway(lambda: frame).view(seat)
        if row["seatConflict"] or any(
                s not in crew.SEATS or s not in ("p2", "p3", "p4") or type(n) is not int or not 0 <= n <= 2147483647
                or type(row["teamManual"].get(s, 0)) is not int or row["teamManual"].get(s, 0) != n
                for s, n in team.items()):
            raise RuntimeError("团队成员或接管记录已变化。")
        data.update(routine=row["routine"], team=dict(team))
    path = Path(tempfile.gettempdir()) / f"stardew-trio-{session}-{seat}.action"
    draft = path.with_suffix(f".{request}.tmp")
    draft.write_text(json.dumps(data), encoding="utf8")
    try:
        # 先完整写入，再创建链接。已有同席待处理文件时不覆盖。
        os.link(draft, path)
    except FileExistsError as exc:
        raise RuntimeError("本席还有一条请求待处理，请稍后刷新。") from exc
    finally:
        draft.unlink()
    deadline = time.monotonic()+9
    while time.monotonic() < deadline:
        time.sleep(.2)
        now = list_actions(seat, read=read)
        if now["session"] != session:
            break
        receipt = now.get("receipt")
        if isinstance(receipt, dict) and receipt.get("request") == request:
            # 旧按钮已失效时桥接端无法再解析操作，仍可原样返回本单的明确拒绝。
            if receipt.get("phase") == "rejected" and receipt.get("op") is None:
                return receipt
            if (receipt.get("op") != choice["op"] or
                    stopping and receipt.get("phase") == "cancelled" and receipt.get("target") != choice["target"]):
                raise RuntimeError("回执的操作或停止目标不符，请核对本席，勿重复提交。")
            return receipt
    raise RuntimeError("未收到本次回执。请先在游戏核对，别重复提交。")


def _festival_view(seat, frame, gateway):
    view = list_actions(seat, read=lambda: frame)
    control = frame["control"]
    native = control.get("native") or {}
    if seat == "p1":
        world = native.get("host") or {}
        day = control.get("day")
        stamp = native.get("hostUpdated")
        if (type(native.get("v")) is not int or native["v"] != 1 or world.get("name") != crew.HOST
                or (frame.get("host") or {}).get("map") != view.get("map")
                or type(stamp) is not int or not 0 <= int(time.time()*1000) - stamp <= 3000
                or type(day) is not int or day < 0):
            raise RuntimeError("未核实本局房主和日期。")
        return dict(view, world=world, worldUpdated=stamp, scope=(view["session"], day))
    # 节庆用按钮协议，普通作业授权此时可以为空。仍用同一帧核实本地助手、接管和日期。
    row = gateway.view(seat)
    if row["seatConflict"] or row.get("map") != view.get("map"):
        raise RuntimeError("本席角色或地图不一致，请核对分屏。")
    return dict(view, world=row.get("world"), worldUpdated=row.get("worldUpdated"),
                occupied=row.get("dialogue") is not False or row.get("menu") or row.get("active"),
                scope=tuple(row[k] for k in ("session", "day", "routine", "farmer", "screen", "manual")))


def _festival_button(view, action, eggs):
    event = view.get("festival") or {}
    key, control = event.get("id"), event.get("control")
    panel = (view.get("panels") or {}).get("festival") or {}
    if (key not in FESTIVALS or event.get("free") is not True or not view.get("map")
            or view["paused"] is not False or view.get("busy") is not False or view.get("activeRequest")
            or view.get("occupied") or view.get("focused") is not True or view.get("menu") or view.get("minigame")):
        raise RuntimeError("请核对节庆场地、所选分屏和菜单，保持游戏前台且可自由操作。")
    if action == "eggs":
        timer, score = panel.get("remainingMs"), panel.get("score")
        if (key != "festival_spring13" or control != "eggHunt" or panel.get("phase") != "eggHunt"
                or type(timer) is not int or timer <= 0 or type(score) is not int or score < 0):
            raise RuntimeError("请等待复活节寻蛋倒计时结束，并核对本席分数和剩余时间。")
    elif control in ("eggHunt", "iceFishing"):
        raise RuntimeError("比赛中请先完成当前活动。")
    elif action == "start":
        if view["seat"] != "p1":
            raise RuntimeError("只有房主能与镇长交谈，须由房主在游戏中亲自确认开场。")
        if key in ("festival_fall16", "festival_fall27", "festival_winter25"):
            raise RuntimeError("评审、迷宫和交换礼物请在游戏里亲自开始。")
    elif key == "festival_fall16":
        if (control != "fair" or panel.get("phase") != "fair" or panel.get("judging") is not False
                or type(panel.get("count")) is not int or panel["count"] != 0
                or panel.get("display") != [None]*9 or panel.get("held") is not None):
            raise RuntimeError("请等评审结束，取清展品并放回手持物。")
    op = "festival.mayor" if action == "start" else "festival." + action
    matches = [b for b in view.get("buttons", []) if b.get("op") == op and b.get("confirm") is True
               and (action != "eggs" or type(b.get("max")) is int and b["max"] == eggs)]
    if len(matches) != 1 or not matches[0].get("id"):
        raise RuntimeError("未找到本席唯一可确认的节庆操作，请刷新现场。")
    return matches[0]


def festival(seat, action, confirmed=False, eggs=1, *, read=None):
    """只操作指定屏当前发布的按钮。与镇长交谈、离场请求均不代替玩家同意。"""
    if seat not in SEATS or seat == "p1" and action not in ("calendar", "start"):
        raise ValueError("请选择已配置的助手席位。房主可以查日历或与镇长交谈。")
    if action not in ("calendar", "start", "leave", "eggs") or type(eggs) is not int or not 1 <= eggs <= 12:
        raise ValueError("节庆命令或寻蛋数量无效，单次可找 1 至 12 枚。")
    read = read or _host
    frame = None
    gateway = Gateway(read=lambda: frame)
    if action == "calendar":
        frame = read()
        view = _festival_view(seat, frame, gateway)
        world, stamp = view["world"] or {}, view["worldUpdated"]
        if (type(stamp) is not int or not 0 <= int(time.time()*1000) - stamp <= 3000
                or world.get("name") != view["name"] or not isinstance(world.get("calendar"), list)):
            raise RuntimeError("本席日历尚未更新，请核对农场与日期。")
        return dict(seat=seat, ok=True, **{k: world.get(k) for k in ("year", "season", "dayOfMonth", "calendar")})
    if confirmed is not True:
        raise ValueError("请核对当前节日和全部队友的准备情况，加 --confirm 确认一次。")

    with crew.control_lock():
        frame = read()
        before = now = _festival_view(seat, frame, gateway)
        button = _festival_button(before, action, eggs)
        event = before["festival"]["id"]
        if action == "eggs":
            start = before["panels"]["festival"]["score"]

        first = True
        def refresh():
            nonlocal first, frame, now
            # 交给 submit 的正是刚刚确认的那一帧。以后只查询本次请求。
            if first:
                first = False
                return frame
            frame = read()
            now = _festival_view(seat, frame, gateway)
            if now["scope"] != before["scope"]:
                raise RuntimeError("本局、席位或接管状态已变化，请核对游戏，勿重复提交。")
            return frame

        receipt = submit(seat, button["id"], True, read=refresh)

    request = receipt["request"]
    phase, reason, quantity = receipt.get("phase"), receipt.get("reason"), receipt.get("quantity")
    result = dict(seat=seat, event=FESTIVALS[event], eventId=event, action=action, request=request, op=button["op"])
    if action == "eggs":
        # 游戏端最多寻蛋 55 秒。首个 started 回执与实际得分可以相隔很多帧。
        deadline = time.monotonic()+56
        while phase == "started":
            if (time.monotonic() >= deadline or now.get("activeRequest") != request
                    or reason != "hunting" or now.get("busy") is not True):
                phase, reason, quantity = "unknown", "hunt_unconfirmed", None
                break
            time.sleep(.2)
            refresh()
            receipt = now.get("receipt") or {}
            if receipt.get("request") != request or receipt.get("op") != button["op"]:
                phase, reason, quantity = "unknown", "receipt_changed", None
                break
            phase, reason, quantity = receipt.get("phase"), receipt.get("reason"), receipt.get("quantity")
        panel = (now.get("panels") or {}).get("festival") or {}
        score = panel.get("score")
        result.update(scoreBefore=start, scoreAfter=score, remainingMs=panel.get("remainingMs"))
        current = now.get("festival") or {}
        same_hunt = (now.get("map") == before["map"] and current.get("id") == event
                     and current.get("control") == panel.get("phase") == "eggHunt")
        valid = (type(quantity) is int and 0 <= quantity <= eggs and
                 phase in ("completed", "blocked", "rejected", "cancelled", "unknown", "interrupted"))
        if phase == "completed":
            valid = valid and reason == "egg_limit" and quantity == eggs
        if quantity:
            valid = (valid and same_hunt and type(score) is int and score-start == quantity
                     and not now.get("activeRequest") and now.get("busy") is False)
        if not valid:
            phase, reason, quantity = "unknown", reason if phase == "unknown" else "score_unverified", None
    elif (phase == "submitted" and reason != ("talked_to_mayor" if action == "start" else "leave_requested")
          or phase not in ("submitted", "blocked", "rejected", "cancelled", "unknown", "interrupted")):
        phase, reason, quantity = "unknown", "unverified", None
    result.update(phase=phase, reason=reason, quantity=quantity,
                  after={k: now.get(k) for k in ("map", "festival", "menu")})
    if phase == "submitted":
        result["next"] = ("请房主在游戏内核对镇长对话并亲自决定是否开场。" if action == "start" else
                          "已请求离场，请在游戏内核对提示和队友的准备情况。")
    elif phase == "unknown":
        result["next"] = "请先核对游戏中的本席进度，勿重复提交。"
    return result


# 顺序也是本地优先级。只建议明确的节庆输入，消费、送礼、离场和个人答复留给玩家。
_ROLES = ("finishPrize", "prize", "collect", "reel", "next", "tag", "squid", "challenge", "quest",
          "rating", "race", "guess", "chest", "walk", "recipient", "offer", "pot", "dance", "open",
          "stall", "shop", "booth", "captain", "shell", "cast", "cover", "delve", "expedition",
          "explore", "descend", "enterdelve", "enterexpedition", "enterguard", "guard")
_ONCE = {"challenge", "open", "dance", "captain"}
_LEAD = {"delve", "expedition", "explore", "descend", "enterdelve", "enterexpedition"}
_DAYS = {"DesertFestival", "SkullCave", "NightMarket", "TroutDerby", "SquidFest"}


def _scene(view, panel):
    event = view.get("festival") or {}
    if not view.get("map"):
        return None
    if event.get("id") in FESTIVALS:
        return view["map"], event["id"], event.get("control")
    if not event and panel.get("phase") in _DAYS:
        return view["map"], panel["phase"], panel.get("level")
    return None


def _low_health(panel):
    hp, top = panel.get("health"), panel.get("maxHealth")
    return type(hp) is int and type(top) is int and top > 0 and hp * 100 <= 65 * top


def _choices(view, roles, here):
    # 只取当前可点的按钮。同一操作按原版桥接顺序，先取不放楼梯、不进食的选项。
    choices, covers = {}, {}
    for button in view.get("buttons", []):
        if button.get("confirm") is not True or not button.get("label"):
            continue
        op, label = button.get("op"), button["label"]
        if op == "festival.cover":
            target = button.get("coverSeat")
            if target not in here:
                continue
            covers.setdefault(target, label)
        choices.setdefault(op, label)
    return {"festival."+r: choices["festival."+r] for r in roles if "festival."+r in choices}, covers


def _intent(seat, ops, panel, count):
    # 只发送白名单枚举和有界数字。角色名、场景文字、按钮文案及参数均留在本机。
    data = {k: v for k in ("level", "health", "maxHealth", "stamina", "remainingMs", "score", "tags", "available")
            if type(v := panel.get(k)) is int and 0 <= v <= 1000000}
    data.update(helpers=count, options=ops)
    schema = {"type": "object", "properties": {
        "choice": {"type": "string", "enum": [*ops, "stay"]}, "text": {"type": "string", "enum": [""]}},
        "required": ["choice", "text"], "additionalProperties": False}
    prompt = ("根据同场助手人数和本席可用动作，提出一项星露谷节庆分工意向。只返回 JSON，"
              "choice 从 options 选一项或用 stay 留守，text 留空。禁止执行动作、调用工具或访问文件和网络。\n"
              + json.dumps(data))
    try:
        answer, _ = farm_models.ask(seat, prompt, schema)
        choice = answer["choice"]
        return choice if choice in ops or choice == "stay" else None
    except (OSError, TimeoutExpired, RuntimeError, ValueError, KeyError, TypeError, AttributeError, IndexError):
        return None


def plan_festival(seat="p1", *, use_models=False, read=None):
    """读取一个全局快照，按参照席所在场景建议助手分工，不生成可提交的请求。"""
    if type(use_models) is not bool:
        raise ValueError("使用模型需要显式指定 use_models=True。")
    frame = (read or _host)()
    anchor = list_actions(seat, read=lambda: frame)
    players = frame["control"]["players"]
    views = {s: players[s] for s, name in {"p1": crew.HOST, **crew.SEATS}.items()
             if (players.get(s) or {}).get("name") == name}
    panels = {s: (v.get("panels") or {}).get("festival") or {} for s, v in views.items()}
    scene = _scene(anchor, panels[seat])
    here = {s for s, v in views.items() if scene and _scene(v, panels[s]) == scene}
    runs = {s: panels[s].get("run") or {} for s in here}
    # 各席刷新可能错开一帧。同层队友刚观察到的危险也要计入，操作仍限当事人自己的按钮。
    facts = [(s, panels[s]) for s in here]
    facts.extend((a["seat"], a) for s in here for a in panels[s].get("allies", []) if a.get("seat") in here)
    low = {s for s, p in facts if _low_health(p)}
    attacked = {s for s, p in facts if p.get("threat") is True}
    tired = {s for s, p in facts if type(p.get("stamina")) is int and p["stamina"] <= 22}
    active = [(s, r.get("op")) for s, r in runs.items()] + [(s, p.get("role")) for s, p in facts]
    leaders = {s for s, op in active if op in _LEAD}
    danger = low | attacked | tired | {s for s, op in active if op in ("guard", "cover")}
    covered = {r.get("coverSeat") for r in runs.values() if r.get("op") == "cover"}
    plans, options = {}, {}
    for s, view in views.items():
        if s == "p1":
            continue
        panel = panels[s]
        reason = ("已暂停派单" if anchor["paused"] else "请先进入节庆场地" if not scene else
                  "与参照席不在同一场景" if s not in here else
                  "本席正在操作" if view.get("busy") or view.get("minigame") else "")
        plans[s] = dict(seat=s, op=None, label="留守", source="local", reason=reason or "暂无合适的节庆操作")
        if reason:
            continue
        roles = _ROLES
        if s in tired or s in low and s in attacked:
            roles = ("retreat", "guard")
        elif s in low:
            roles = ("heal", "retreat", "guard")
        elif s in danger:
            roles = ("guard", "retreat")
        elif danger:
            roles = ("cover", "guard")
        moves, targets = _choices(view, roles, here - {s} - covered)
        if moves:
            options[s] = moves, targets

    # 同场有人遇险时，整队立即用本地规则，避免其他席位的模型请求拖延救援。
    intents = {}
    if use_models and options and not danger:
        with ThreadPoolExecutor(max_workers=len(options)) as pool:
            tasks = {s: pool.submit(_intent, s, list(moves), panels[s], len(here-{"p1"}))
                     for s, (moves, _) in options.items()}
            intents = {s: task.result() for s, task in tasks.items()}
    # 先排有领队意向或具备开路条件的席位，再按真实掩护按钮配对。显示仍按席号排列。
    def priority(s):
        if intents.get(s):
            return 0 if intents[s].removeprefix("festival.") in _LEAD else 2
        return 1 if any(op.removeprefix("festival.") in _LEAD for op in options[s][0]) else 2

    assigned = set()
    for s in sorted(options, key=priority):
        moves, targets = options[s]
        plan, pick = plans[s], intents.get(s)
        if pick == "stay":
            plan.update(source="model", reason="本席建议暂时留守")
            continue
        fallback = s in intents and pick is None
        reason = "模型未给出有效意向，按本地规则安排" if fallback else "当前可操作，请核对后确认"
        if danger:
            reason = "先照顾本席安全" if s in danger else "同层队友需要支援"
        if fallback:
            plan.update(source="fallback", reason=reason)
        for op in sorted(moves, key=lambda item: item != pick):
            role, label = op.removeprefix("festival."), moves[op]
            if role in _LEAD:
                if leaders:
                    plan["reason"] = "已有先行席，等队友站稳后再看分工"
                    continue
                leaders.add(s)
                reason = "本席先行，确认落点后再让队友跟进"
            elif role == "cover":
                waiting = ((low | attacked | tired) or leaders) - covered
                target = min((t for t in targets if t in waiting), key=lambda t: t not in low, default=None)
                if not target:
                    plan["reason"] = "没有需要本席掩护的同层队友"
                    continue
                label = targets[target]
                covered.add(target)
                reason = f"照应 {target.upper()}，注意本席生命和撤离路线"
            elif role in ("guard", "enterguard") and s not in danger:
                if "guard" in assigned:
                    plan["reason"] = "已有队友警戒，请在安全处等候"
                    continue
                assigned.add("guard")
                reason = "待先行席就位后入洞警戒" if role == "enterguard" else "原地警戒，照应同行"
            elif role == "retreat":
                reason = "先脱离危险，确认是否回到洞口"
            elif role == "heal":
                reason = "生命偏低，确认食物和份数后再继续"
            elif role in _ONCE:
                if role in assigned:
                    reason = "队友已负责该项，改做其他操作"
                    plan["reason"] = "队友已负责该项，暂时留守"
                    continue
                assigned.add(role)
            if op == pick:
                plan.update(source="model")
            plan.update(op=op, label=label, reason=reason)
            break
    status = "请逐席核对当前按钮并确认" if plans else "没有已就绪的助手"
    if plans and not any(p["op"] for p in plans.values()):
        status = "当前建议留守，场景变化后可重新查看"
    if danger:
        status = "优先生存，直接采用本地建议。" + status
    elif None in intents.values():
        status = "部分模型意向不可用，已回退本地。" + status
    return dict(session=anchor["session"], map=anchor.get("map"), festival=anchor.get("festival"),
                phase=panels[seat].get("phase"), status=status, plans=list(plans.values()))


def main():
    cli = argparse.ArgumentParser(description="列出席位的当前操作。指定按钮 ID 和 --confirm 后仅提交一次。", allow_abbrev=False)
    cli.add_argument("seat", choices=SEATS, nargs="?", default="p1")
    cli.add_argument("id", nargs="?")
    cli.add_argument("--confirm", action="store_true")
    cli.add_argument("--details", action="store_true", help="附菜单、报价、库存和工单状态")
    cli.add_argument("--plan", action="store_true", help="只读当前席位的节庆现场，给在线助手建议分工")
    cli.add_argument("--models", action="store_true", help="配合 --plan 使用，向每席模型发送可选动作和必要数值")
    cli.add_argument("--festival", choices=("calendar", "start", "eggs", "leave"),
                     help="查本席日历、助手寻蛋或请求离场。仅 p1 可与镇长交谈，仍须房主在游戏里亲自确认开场")
    cli.add_argument("--eggs", type=int, help="单次寻蛋上限，默认 1")
    args = cli.parse_args()
    try:
        if args.models and not args.plan:
            cli.error("--models 仅可与 --plan 一起使用。")
        if args.plan and (args.id is not None or args.confirm or args.festival or args.eggs is not None or args.details):
            cli.error("--plan 只读，不能同时提交动作、确认或查询详情。")
        if args.id and args.festival or args.eggs is not None and args.festival != "eggs":
            cli.error("节庆命令与按钮 ID 分开使用，--eggs 仅限 --festival eggs。")
        if args.plan:
            result = plan_festival(args.seat, use_models=args.models)
        elif args.festival:
            result = festival(args.seat, args.festival, args.confirm, 1 if args.eggs is None else args.eggs)
        elif args.id:
            result = submit(args.seat, args.id, args.confirm)
        else:
            result = list_actions(args.seat)
            if not args.details:
                result = {k: result.get(k) for k in ("name","map","menu","festival","minigame","busy","stopped",
                                                      "focused","buttons","receipt","paused")}
    except (OSError, ValueError, RuntimeError) as exc:
        cli.error(str(exc))
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
