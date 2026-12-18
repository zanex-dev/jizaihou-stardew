"""列出当前分屏的可用按钮，并向本机 SMAPI 提交一次已确认的选择。"""
import argparse
import json
import os
from pathlib import Path
import re
import tempfile
import time
from uuid import uuid4

import farm_crew as crew
from jizaihou.protocol.jrp import JrpLoopbackClient

ENDPOINT = "127.0.0.1:8771"
SEATS = ("p1", *crew.SEATS)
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
    view = control.get("players", {}).get(seat)
    if (control.get("players", {}).get("p1", {}).get("name") != crew.HOST
            or not view or view["name"] != (crew.HOST if seat == "p1" else crew.SEATS[seat])):
        raise RuntimeError("席位尚未就绪，请核对玩家名字和桥接版本。")
    return {**view, "session": control["session"], "seat": seat,
            **{k: frame.get(k) for k in ("save", "time", "orders", "paused", "baitChest")}}


def submit(seat, id, confirmed=False, *, read=None):
    view = list_actions(seat, read=read)
    choice = next((b for b in view["buttons"] if b["id"] == id), None)
    if view["paused"] or not choice:
        raise RuntimeError("已暂停或操作已变化，请重新查看选项。")
    if choice["confirm"] and confirmed is not True:
        raise ValueError("请确认本次操作和代价后再提交。")
    session = view["session"]
    if not re.fullmatch("[0-9a-f]{32}", session):
        raise RuntimeError("无效的游戏会话。")
    request = uuid4().hex
    data = dict(request=request, id=id, confirmed=confirmed is True, expires=int(time.time()*1000)+7000)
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
        if receipt and receipt["request"] == request:
            return receipt
    raise RuntimeError("未收到本次回执。请先在游戏核对，别重复提交。")


def festival(seat, action, confirmed=False, eggs=1):
    """仅调用本席上游公开的日历和节庆工具。展览会离场须由持有展品信息的桥接端处理。"""
    if seat not in crew.SEATS:
        raise ValueError("StardewMCP 节庆命令需要已配置的助手席位，房主请用游戏内操作或派单台。")
    if action not in ("calendar", "start", "leave", "eggs") or type(eggs) is not int or not 1 <= eggs <= 12:
        raise ValueError("节庆命令或寻蛋数量无效，单次可找 1 至 12 枚。")
    if action != "calendar" and confirmed is not True:
        raise ValueError("请核对当前节日和全部队友的准备情况，加 --confirm 确认一次。")
    with crew.control_lock():
        catalog = crew.list_tools(seat)
        _, _, me = crew.check(seat, wait=False)
        if action == "calendar":
            text, ok = crew.call(seat, "calendar", catalog=catalog)
            return dict(seat=seat, ok=ok, calendar=text)
        view = list_actions(seat)
        event = view.get("festival") or {}
        key = event.get("id")
        if (key not in FESTIVALS or not event.get("free") or view.get("paused") or view.get("busy")
                or not view.get("focused") or me.get("menu") or me.get("dialogue") or view.get("menu")
                or view.get("minigame") or me.get("location") != view.get("map")):
            raise RuntimeError("请核对节庆场地、所选分屏和菜单，保持游戏前台且可自由操作。")
        if action == "eggs":
            if key != "festival_spring13" or event.get("control") != "eggHunt":
                raise RuntimeError("请等待复活节寻蛋倒计时结束。")
        elif event.get("control") in ("eggHunt", "iceFishing"):
            raise RuntimeError("比赛中请先完成当前活动。")
        if action == "start" and key in ("festival_fall16", "festival_fall27", "festival_winter25"):
            raise RuntimeError("评审、迷宫和交换礼物请在游戏里亲自开始。")
        if action == "leave" and key == "festival_fall16":
            raise RuntimeError("展品取清后，请用节庆页的离场按钮。")
        args = dict(action=action, reason=f"Festival {action} at my host's request")
        if action == "eggs":
            args["max"] = eggs
        text, ok = crew.call(seat, "festival", catalog=catalog, **args)
        result = dict(seat=seat, event=FESTIVALS[key], action=action, upstream_ok=ok, report=text)
        try:
            after = list_actions(seat)
        except (OSError, ValueError, RuntimeError):
            after = {}
        result["after"] = ({k: after.get(k) for k in ("map", "festival", "menu")}
                           if after.get("session") == view["session"] else "本局状态待核对，请勿重发")
        return result


def main():
    cli = argparse.ArgumentParser(description="列出席位的当前操作。指定按钮 ID 和 --confirm 后仅提交一次。")
    cli.add_argument("seat", choices=SEATS, nargs="?", default="p1")
    cli.add_argument("id", nargs="?")
    cli.add_argument("--confirm", action="store_true")
    cli.add_argument("--details", action="store_true", help="附菜单、报价、库存和工单状态")
    cli.add_argument("--festival", choices=("calendar", "start", "eggs", "leave"),
                     help="助手查日历、找镇长并确认开场、寻蛋、离场。开场和离场会影响队友")
    cli.add_argument("--eggs", type=int, help="单次寻蛋上限，默认 1")
    args = cli.parse_args()
    try:
        if args.id and args.festival or args.eggs is not None and args.festival != "eggs":
            cli.error("节庆命令与按钮 ID 分开使用，--eggs 仅限 --festival eggs。")
        if args.festival:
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
