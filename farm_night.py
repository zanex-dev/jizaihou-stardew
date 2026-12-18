"""assist 每晚通知在线农场工各一次，房主自行决定何时睡觉。"""
from http.client import HTTPException
from threading import Lock, Thread

import farm_crew as crew


def due(state, host):
    hour = (state.get("time") or "").partition(":")[0]
    return host.get("menu") == "ReadyCheckDialog" or (hour.isdigit() and int(hour) >= 22)


class Night:
    def __init__(self):
        self._lock = Lock()
        self._day = None
        self._closed = False
        self._workers = []

    def close(self):
        self._closed = True

    def handle(self, state, host):
        day = state.get("day")
        with self._lock:
            if day is not None and self._day == day:
                return True
            if not due(state, host):
                return False
            if self._closed or day is None or state.get("saveFolder") != crew.SAVE or state.get("stopNow"):
                return True
            self._day = day
            # go_to_bed 可能等到次日才返回，各席和主监听都不能互相等待。
            self._workers = [Thread(target=self._return_home, args=(seat, day), daemon=True)
                             for seat in crew.online(state)]
            for worker in self._workers:
                worker.start()
            return True

    def _current(self, seat, day):
        if self._closed or crew.STOP.exists():
            return
        s = crew.request("/api/state")
        if (self._closed or crew.STOP.exists() or s.get("stopNow") or s.get("day") != day
                or s.get("saveFolder") != crew.SAVE):
            return
        if not s.get("ready") or s.get("paused") or s.get("frozen"):
            print(seat, "游戏暂停、冻结或未就绪，返程中断", flush=True)
            return
        players = {p["id"]: p.get("state") or {} for p in s["players"] if p["active"]}
        host = players.get("p1", {})
        me = players.get(seat, {})
        if (host.get("name") == crew.HOST and me.get("name") == crew.SEATS[seat]
                and due(s, host) and me.get("menu") != "ReadyCheckDialog"
                and not (me.get("inBed") and me.get("night"))):
            return me

    def _return_home(self, seat, day):
        try:
            me = self._current(seat, day)
            if not me:
                return
            location = me.get("location") or ""
            if location and not me.get("inBed") and location != "Home" and not location.startswith("Cabin"):
                text, ok = crew.call(seat, "travel_to", location="Home", reason="Return to my cabin for the night")
                if not ok:
                    print(seat, "回小屋受阻，改由睡觉指令寻路", text[:240], flush=True)
                me = self._current(seat, day)
                if not me:
                    return

            # 日记必须晚于今天的最后一次行动。只更新今日计划，保留周、季计划。
            where = me.get("location") or "未知地点"
            text, ok = crew.call(seat, "journal",
                                 diary=f"农场第 {day} 天，我收到了收工提醒。当前位置是 {where}，接下来准备睡觉。",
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
