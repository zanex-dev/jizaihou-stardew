"""按分屏实际就寝阶段派单。日记只留在本轮本地记录中。"""
from http.client import HTTPException
from threading import Lock, Thread

import farm_crew as crew
from farm_gateway import Gateway, grant_ready


def due(frame):
    """准备节庆、过场和正在换日时不能派就寝单。"""
    control = frame.get("control") or {}
    day = control.get("day")
    clock = frame.get("time")
    n = (control.get("native") or {}).get("night") or {}
    return (type(day) is int and day >= 0 and type(n.get("day")) is int and n["day"] == day
            and n.get("changingDay") is False and n.get("blocked") is False and n.get("due") is True
            and (n.get("waiting") is True and n.get("readyCheck") is True
                 or n.get("readyCheck") is False and type(clock) is int and 2200 <= clock < 2600))


def _eligible(row):
    if (row.get("phase") != "ready" or not grant_ready(row) or row.get("active") or not (row.get("grants") or {}).get("bedtime")
            or row.get("sleep") not in ("awake", "in_bed") or row.get("seatConflict")):
        return False
    location = row.get("map")
    world = row.get("world") or {}
    home, bed = world.get("home"), world.get("bed")
    if (not location or location.startswith(("Mine", "UndergroundMine", "SkullCave", "VolcanoDungeon", "QuarryMine"))
            or not home or not isinstance(bed, list) or len(bed) != 2
            or any(type(n) is not int or n < 0 for n in bed)):
        return False
    # 游戏端只在本人床上且原版选项和床均匹配时签发这个特例。
    if row.get("menu") or row.get("dialogue"):
        return row.get("menu") == "DialogueBox" and row["sleep"] == "in_bed" and location == home
    return True


def _binding(row, advance=0):
    return (row["session"], row["routine"], row["day"], row["farmer"], row["screen"],
            row["manual"], row["name"], row["nextSeq"]+advance)


class Night:
    def __init__(self, *, allowed=None, authorized=None, summaries=None, read=None, on_goodnight=None):
        self._allowed = frozenset(crew.SEATS if allowed is None else allowed)
        self._team = allowed is not None
        self._authorized = authorized
        self._summaries = {} if summaries is None else summaries
        self._read = read
        self._on_goodnight = on_goodnight
        self._beds = {}
        self._lock = Lock()
        self._day = None
        self._closed = False
        self._workers = []
        self._sent = set()
        self.notes = {}
        self.results = {}

    @property
    def busy(self):
        return any(worker.is_alive() for worker in self._workers)

    def close(self):
        self._closed = True

    def _last_sleeper(self, frame):
        # 游戏各屏共用递增的 sample。网络回执或工作线程返回的先后顺序不代表上床顺序。
        if not self._beds or self._beds.keys() != self._allowed:
            return None
        control = frame["control"]
        host = control["players"]["p1"]
        phase = control["native"]["night"]
        if (phase.get("waiting") is not False or phase.get("readyCheck") is not False or host.get("menu")
                or host.get("festival") or host.get("minigame")):
            return None
        client = Gateway(read=lambda: frame)
        order = {}
        for seat, binding in self._beds.items():
            try:
                row = client.view(seat)
            except (ValueError, RuntimeError, KeyError, TypeError):
                return None
            evidence = self.results[seat].get("evidence") or {}
            after = evidence.get("afterSample")
            panel = control["players"].get(seat) or {}
            if (binding != _binding(row) or row.get("seatConflict") or row.get("active")
                    or panel.get("name") != row.get("name") or panel.get("focused") is not True
                    or row.get("sleep") not in ("waiting","asleep")
                    or evidence.get("inBed") is not True or evidence.get("actorConfirmed") is not True
                    or evidence.get("phase") not in ("waiting","asleep")
                    or row.get("map") != evidence.get("map") or row.get("tile") != evidence.get("tile")
                    or type(after) is not int or type(row.get("sample")) is not int
                    or not 0 < after <= row["sample"] or after in order):
                return None
            order[after] = seat
        return order[max(order)]

    def handle(self, frame):
        control = frame.get("control") or {}
        host = (control.get("players") or {}).get("p1") or {}
        day = control.get("day")
        native = control.get("native") or {}
        phase = native.get("night") or {}
        routine = frame.get("routine") or {}
        with self._lock:
            if (self._closed or type(day) is not int or day < 0 or self._day is not None and day < self._day
                    or not crew.SAVE or frame.get("save") != crew.SAVE or not crew.HOST or host.get("name") != crew.HOST
                    or not control.get("session") or not routine.get("id")):
                return True
            if self._day != day:
                self._day = day
                self._sent.clear()
                self._beds.clear()
                self.results.clear()
                self.notes.clear()
            # 房主已经等睡时没有主屏通知的机会。即使随后取消，也不补发之前的晚安。
            if phase.get("changingDay") or phase.get("readyCheck") or phase.get("waiting"):
                self._beds.clear()
            if phase.get("changingDay"):
                return True
            if not due(frame):
                return bool(self._sent)
            if frame.get("paused") is not False or host.get("focused") is not True or crew.STOP.exists():
                return True
            self._workers = [w for w in self._workers if w.is_alive()]
            for seat, row in (native.get("seats") or {}).items():
                if (seat not in self._allowed or seat in self._sent or seat not in crew.SEATS
                        or row.get("name") != crew.SEATS[seat] or crew.SEATS[seat] == crew.HOST
                        or row.get("day") != day or not _eligible(row)):
                    continue
                # 先占本席当天的一次派单，再让各席独立过门、碰床、等候。
                self._sent.add(seat)
                manual = routine.get("manual") or {}
                expected = dict(row, session=control["session"], routine=routine["id"],
                                late=phase.get("waiting") is False and phase.get("readyCheck") is False,
                                team={s:manual.get(s, 0) for s in self._allowed} if self._team else None)
                worker = Thread(target=self._return_home, args=(seat, expected), daemon=True)
                self._workers.append(worker)
                worker.start()
            speaker = self._last_sleeper(frame)
            if speaker:
                self._beds.clear()
        if speaker and not self._closed and self._day == day and not crew.STOP.exists():
            try:
                self._on_goodnight(speaker)
            except (OSError, ValueError) as exc:
                print("未能显示晚安，已核实的就寝结果不变。", exc, flush=True)
        return True

    def _return_home(self, seat, expected):
        day = expected["day"]

        def stopped():
            return self._closed or self._day != day or crew.STOP.exists()

        try:
            if stopped():
                return
            permitted = self._authorized is None or self._authorized(seat, day) is True
            if stopped():
                return
            client = Gateway(read=self._read)
            view = client.view(seat)
            world = view.get("world") or {}
            if (stopped() or type(view.get("day")) is not int or view.get("paused") is not False
                    or view.get("seatConflict") or view.get("active") or view.get("sleep") not in ("awake","in_bed")
                    or any(view.get(k) != expected.get(k) for k in
                           ("day","farmer","manual","routine","session","screen","name","map","nextSeq"))
                    or any((view.get("teamManual") or {}).get(s, 0) != n for s,n in (expected["team"] or {}).items())
                    or any(world.get(k) != expected["world"].get(k) for k in ("home","bed"))):
                return
            if (view.get("hostNight") or {}).get("due") is not True or not _eligible(view):
                # 续签或临时菜单赶在复核时出现。只归还尚未调用 submit 的当日预占。
                with self._lock:
                    if not stopped():
                        self._sent.discard(seat)
                return
            if not permitted:
                return
            job = client.submit(seat, "bedtime", world["bed"], expected=view, destination=world["home"],
                                team=expected["team"])
            result = client.wait(job, timeout=155, stop=stopped)
        except (OSError, HTTPException, RuntimeError, ValueError, KeyError, TypeError) as exc:
            result = dict(status="unknown", reason=str(exc))
        with self._lock:
            if self._day != day or self._closed:
                return
            self.results[seat] = result
            if (self._on_goodnight is not None and expected["late"]
                    and result.get("status") == "completed" and result.get("outcome") == "done"
                    and (view.get("hostNight") or {}).get("waiting") is False
                    and type(expected.get("nextSeq")) is int):
                self._beds[seat] = _binding(expected, advance=1)
            summary = self._summaries.get(seat) or "收到收工提醒"
            self.notes[seat] = f"农场第 {day+1} 天，{summary}。"
            if result["status"] != "completed":
                print(seat, "尚未核实就寝，请查看本席。", result.get("reason", ""), flush=True)
