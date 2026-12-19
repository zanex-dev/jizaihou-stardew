"""每晚通知在线农场工各一次，房主自行决定何时睡觉。"""
from http.client import HTTPException
from threading import Lock, Thread
import time

import farm_crew as crew


def _late(state):
    hour = (state.get("time") or "").partition(":")[0]
    return hour.isdigit() and int(hour) >= 22


def due(state, host):
    return host.get("menu") == "ReadyCheckDialog" or _late(state)


def _waiting_for_bed(host):
    # 节庆入场也会出现 ReadyCheckDialog，只有睡眠准备才会附带 sleep 进度。
    return host.get("menu") == "ReadyCheckDialog" and bool(host.get("sleep") or host.get("inBed"))


def daily_due(state, host):
    return _late(state) or _waiting_for_bed(host)


class Night:
    def __init__(self, *, allowed=None, authorized=None, summaries=None):
        self._daily = allowed is not None or authorized is not None or summaries is not None
        self._allowed = None if allowed is None else frozenset(allowed)
        self._authorized = authorized
        self._summaries = summaries if summaries is not None else {}
        self._lock = Lock()
        self._day = None
        self._sent_day = None
        self._closed = False
        self._workers = []

    @property
    def busy(self):
        return any(worker.is_alive() for worker in self._workers)

    def close(self):
        self._closed = True

    def handle(self, state, host):
        day = state.get("day")
        with self._lock:
            # StardewMCP 的 day 是从 1 开始的农场日。清晨也要作废前一晚未返回的读取。
            if self._daily and (type(day) is not int or day < 1 or self._day is not None and day < self._day):
                return True
            self._day = day
            if day is not None and self._sent_day == day:
                return True
            # 跨天时分屏会分批恢复，上一晚的准备框可能仍挂在清晨的快照里。
            if self._daily and any((p.get("state") or {}).get("night")
                                   for p in state.get("players", ()) if p.get("active")):
                return True
            if not (daily_due(state, host) if self._daily else due(state, host)):
                return False
            if self._daily and host.get("menu") and not _waiting_for_bed(host):
                return True
            if self._closed or self.busy or day is None or state.get("saveFolder") != crew.SAVE or state.get("stopNow"):
                return True
            self._sent_day = day
            # go_to_bed 可能等到次日才返回，各席和主监听都不能互相等待。
            self._workers = [Thread(target=self._return_home, args=(seat, day, self._summaries.get(seat)), daemon=True)
                             for seat in crew.online(state) if self._allowed is None or seat in self._allowed]
            for worker in self._workers:
                worker.start()
            return True

    def _current(self, seat, day, *, arriving=False):
        # 0.8.0 到家回执可能比过门淡出结束早几帧。只等这次过门，不重发移动或就寝。
        deadline = time.monotonic() + 3
        while True:
            if self._closed or self._day != day or crew.STOP.exists():
                return
            s = crew.request("/api/state")
            if (self._closed or self._day != day or crew.STOP.exists() or s.get("stopNow") or s.get("day") != day
                    or s.get("saveFolder") != crew.SAVE):
                return
            if not arriving:
                break
            me = crew._players(s).get(seat, {})
            if me.get("night") != "newDay:False fade:True sync:none":
                break
            if time.monotonic() >= deadline or me.get("name") != crew.SEATS[seat] or me.get("menu"):
                return
            time.sleep(.15)
        if not s.get("ready") or s.get("paused") or s.get("frozen"):
            print(seat, "游戏暂停、冻结或未就绪，返程中断", flush=True)
            return
        players = {p["id"]: p.get("state") or {} for p in s["players"] if p["active"]}
        host = players.get("p1", {})
        me = players.get(seat, {})
        if (host.get("name") != crew.HOST or me.get("name") != crew.SEATS[seat]
                or not due(s, host) or me.get("menu") == "ReadyCheckDialog"
                or me.get("inBed") and me.get("night")):
            return
        if self._daily:
            location = me.get("location")
            if (type(s.get("day")) is not int or crew.SEATS[seat] == crew.HOST
                    or s.get("eventUp") or s.get("festival") or s.get("dialogue")
                    or host.get("menu") and not _waiting_for_bed(host)):
                return
            if (me.get("menu") or not isinstance(location, str) or not location
                    or location.startswith(("Mine", "UndergroundMine", "SkullCave", "VolcanoDungeon", "QuarryMine"))):
                return
            if any(p.get("dialogue") or p.get("minigame") or p.get("night") or not p.get("ready", True)
                   or p.get("day", day) != day for p in (host, me)):
                return
            # 桥接侧的许可和小游戏状态由调用方复核。检查期间也可能切日或停止。
            if self._authorized is not None and self._authorized(seat, day) is not True:
                return
            if self._closed or self._day != day or crew.STOP.exists():
                return
        return me

    def _think(self, seat, day, text):
        result, ok = crew.call(seat, "think", text=text)
        if not ok:
            print(seat, "夜间任务说明未被接受，已停止本席返程", result[:240], flush=True)
            return
        return self._current(seat, day)

    def _return_home(self, seat, day, summary):
        try:
            me = self._current(seat, day)
            if not me:
                return
            location = me.get("location") or ""
            if location and not me.get("inBed") and location != "Home" and not location.startswith("Cabin"):
                if self._allowed is not None:
                    me = self._think(seat, day, "The workday is over. I will return to my cabin for the night.")
                    if not me or me.get("location") != location or me.get("inBed"):
                        return
                text, ok = crew.call(seat, "travel_to", location="Home", reason="Return to my cabin for the night")
                if not ok:
                    if self._allowed is not None:
                        print(seat, "回小屋受阻，已停止本席返程", text[:240], flush=True)
                        return
                    print(seat, "回小屋受阻，改由睡觉指令寻路", text[:240], flush=True)
                me = self._current(seat, day, arriving=self._daily)
                if not me:
                    return

            # StardewMCP 0.8 的 journal 是即时工具，不消耗 go_to_bed 所需的任务说明。
            if self._allowed is not None:
                me = self._think(seat, day, "It is time to rest. I will record today's work before going to bed.")
                if not me:
                    return

            # 日记必须晚于今天的最后一次行动。只更新今日计划，保留周、季计划。
            where = me.get("location") or "未知地点"
            activity = summary or "我收到了收工提醒"
            text, ok = crew.call(seat, "journal",
                                 diary=f"农场第 {day} 天，{activity}。当前位置是 {where}，接下来准备睡觉。",
                                 lessons="睡前先确认自己的位置，给返程留出时间。",
                                 plan="## Today\n醒来后等房主求助，接单前确认地点。")
            if not ok:
                print(seat, "日记未写入，无法请求睡觉", text[:240], flush=True)
                return
            if self._current(seat, day):
                text, ok = crew.call(seat, "go_to_bed", reason="Sleep in my bed and wait for the others")
                if not ok:
                    print(seat, "睡觉受阻", text[:240], flush=True)
        except (OSError, HTTPException, RuntimeError, ValueError, KeyError, TypeError) as exc:
            print(seat, "夜间返程中断", str(exc), flush=True)
