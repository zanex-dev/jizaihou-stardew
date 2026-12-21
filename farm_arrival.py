"""只有接单人前往按键时的位置，确认到场后再打招呼。"""
from copy import deepcopy
from threading import Lock
import time

import farm_crew as crew
import farm_pot_order
import farm_schedule
from farm_gateway import Gateway, grant_ready
from farm_night import due
from farm_pot_order import tickets


def _tile(point):
    return isinstance(point, (list, tuple)) and len(point) == 2 and all(type(n) is int and 0 <= n <= 300 for n in point)


def nearby_tile(frame, at, seat, *, reserved=()):
    """在指定点和周围一格选候选落点。游戏寻路器再核验碰撞、地形和动态占用。"""
    native = (frame.get("control") or {}).get("native") or {}
    seats = native.get("seats") or {}
    me = seats.get(seat) or {}
    here = me.get("tile")
    target = at.get("map")
    x, y = at.get("x"), at.get("y")
    if not target or not _tile((x,y)) or not me.get("map") or not _tile(here):
        return None
    same = me["map"] == target
    if same and max(abs(here[0]-x),abs(here[1]-y)) <= 1 and tuple(here) not in reserved:
        return list(here)
    blocked = set(reserved)
    host = frame.get("host") or {}
    if host.get("map") == target:
        blocked.add((host.get("x"),host.get("y")))
    for other, row in seats.items():
        if other != seat and row.get("map") == target and _tile(row.get("tile")):
            blocked.add(tuple(row["tile"]))
    if same:
        for item in (me.get("world") or {}).get("nearby") or ():
            if item.get("id"):
                blocked.add((item["x"],item["y"]))
    area = None
    if target == "Farm" and farm_schedule.paths_current(frame):
        area = farm_schedule.region(frame, me)
    options = [(i,j) for i in range(x-1,x+2) for j in range(y-1,y+2)
               if _tile((i,j)) and (i,j) not in blocked and (area is None or (i,j) in area[0])]
    if not options:
        return None
    return list(min(options, key=lambda p: (abs(p[0]-x)+abs(p[1]-y),
                                           abs(p[0]-here[0])+abs(p[1]-here[1]) if same else 0)))


def late(frame):
    control = frame.get("control") or {}
    night = (control.get("native") or {}).get("night") or {}
    clock = frame.get("time")
    return (type(clock) is not int or clock >= 2200 or due(frame) or night.get("day") != control.get("day")
            or night.get("changingDay") is not False or night.get("readyCheck") is not False)


def available(view):
    return (view.get("phase") == "ready" and view.get("active") is None and not view.get("seatConflict")
            and not view.get("menu") and not view.get("dialogue") and view.get("sleep") == "awake"
            and _tile(view.get("tile")) and bool((view.get("grants") or {}).get("say")))


class HelpOrder:
    """一席从接单到致意共用原票和原角色。过门可以换地图，不能换人或借用下一轮授权。"""
    def __init__(self, seat, ticket, current, read=None, *, team=None):
        self.seat, self.ticket, self.active = seat, deepcopy(ticket), current
        self.team = team
        self.client = Gateway(read)
        self.identity = None
        self.place = None
        self.reporting = False
        self.sample = -1

    def view(self, frame=None):
        if not self.active() or crew.STOP.exists():
            return None
        if frame is None:
            frame = self.client.read()
        if not frame or frame.get("paused") is not False or late(frame):
            return None
        ticket = self.ticket
        if ticket.get("to", "auto") not in ("auto", self.seat):
            return None
        matches = [(other, receipt) for other,receipt in tickets(frame) if other.get("id") == ticket.get("id")]
        if len(matches) != 1 or matches[0][0] != ticket:
            return None
        receipt = matches[0][1]
        if receipt is not None and (not self.reporting or receipt.get("seat") != self.seat
                                    or receipt.get("id") != ticket["id"]):
            return None
        row = Gateway(read=lambda:frame).view(self.seat)
        if self.team and (any(row["teamManual"].get(s, 0) != n for s, n in self.team.items())
                          or not all((frame["control"]["players"].get(s) or {}).get("focused") is True
                                     for s in ("p1", self.seat))):
            return None
        if (row["seatConflict"] or row.get("menu") or row.get("dialogue") or row.get("sleep") != "awake"
                or row.get("hostMenu") == "ReadyCheckDialog" or row["sample"] < self.sample
                or row.get("phase") != "busy" and not _tile(row.get("tile"))):
            return None
        self.sample = row["sample"]
        actor = tuple(row[k] for k in ("session","day","routine","manual","screen","farmer"))
        if self.identity is None:
            self.identity = actor
        if self.identity != actor or self.place and self.place != (row.get("map"),row.get("tile")):
            return None
        return row

    def current(self):
        try:
            return self.view() is not None
        except (OSError, RuntimeError, ValueError, KeyError, TypeError):
            return False

    def ready(self):
        # 终态可先于下一帧的授权发布。只等授权恢复，不重发上一单。
        for _ in range(12):
            row = self.view()
            if not row or available(row):
                return row
            if row.get("phase") != "unavailable" or row.get("active"):
                return None
            time.sleep(.1)
        return None

    def perform(self, row, op, *, tile=None, destination=None, text=None, approach=False):
        if not self.current():
            return "cancelled"
        data = dict(ticket=self.ticket["id"], text=text) if text is not None else None
        help_id = self.ticket["id"] if approach and "pot" not in self.ticket else None
        job = self.client.submit(self.seat, op, tile or row["tile"], expected=row, destination=destination,
                                 data=data, team=self.team, help_id=help_id)
        result = self.client.wait(job, timeout=155 if op=="travel" else 65, stop=lambda: not self.current())
        if not self.current():
            return "cancelled"
        if op in ("walk", "travel") and result["status"] == "blocked" and result.get("reason") == "no_path":
            return "no_path"
        return result["status"]


class Calls:
    """按工单号认领。原有委托不接手，同一只笼或同一岸格等前一席释放。"""
    def __init__(self, initial, *, pots=False):
        self.pots = pots
        self.seen = {ticket.get("id") for ticket, _ in tickets(initial)}
        self.lock = Lock()

    def claim(self, frame, candidates):
        return next(iter(self.assign(frame, candidates)), None)

    @staticmethod
    def _places(ticket):
        return {(ticket["at"]["map"], p["x"], p["y"]) for p in (ticket["at"], ticket["pot"])}

    def assign(self, frame, candidates, *, occupied=(), load=None):
        if not candidates or late(frame) or frame.get("paused") is not False:
            return []
        requests = []
        owners = {}
        already_sent = set()
        help_ticket = frame.get("help") or {}
        if help_ticket.get("id") and "pot" not in help_ticket:
            requests.append(help_ticket)
        reserved = set()
        if self.pots:
            for ticket in occupied:
                reserved.update(self._places(ticket))
            for row in frame.get("orders") or ():
                ticket = row.get("ticket")
                if not farm_pot_order.valid(ticket):
                    continue
                if row.get("pending") or row.get("receipt") is not None:
                    already_sent.add(ticket["id"])
                    if row.get("pending"):
                        reserved.update(self._places(ticket))
                    continue
                if row.get("owner") not in (None, "0", 0):
                    owners[ticket["id"]] = str(row["owner"])
                requests.append(ticket)
        # 先排点名和有主的笼，避免把唯一能照料它的人派给无主笼。
        requests.sort(key=lambda t: ("pot" in t, t.get("to", "auto") == "auto" and t["id"] not in owners))
        assigned = []
        free = set(candidates)
        with self.lock:
            self.seen.update(already_sent)
            for ticket in requests:
                if not free or ticket["id"] in self.seen:
                    continue
                at = ticket["at"]
                point = (at["x"], at["y"])
                places = self._places(ticket) if "pot" in ticket else set()
                if places & reserved or not _tile(point):
                    continue
                choices = []
                for seat in free:
                    if ticket.get("to", "auto") not in ("auto", seat):
                        continue
                    view = Gateway(lambda: frame).view(seat)
                    if ticket["id"] in owners and owners[ticket["id"]] != view["farmer"]:
                        continue
                    if not available(view) or not grant_ready(view):
                        continue
                    if at["map"] == "Farm" and "paths" in frame.get("routine", {}):
                        if not farm_schedule.paths_current(frame):
                            continue
                        if places:
                            area = farm_schedule.region(frame, view)
                            if area and point not in area[0]:
                                continue
                        elif not nearby_tile(frame, at, seat):
                            continue
                    same = view["map"] == at["map"]
                    distance = sum(abs(a-b) for a,b in zip(point, view["tile"])) if same else 0
                    choices.append((not same, distance, (load or {}).get(seat, 0), seat))
                if choices:
                    seat = min(choices)[-1]
                    assigned.append((seat, deepcopy(ticket)))
                    self.seen.add(ticket["id"])
                    free.remove(seat)
                    reserved.update(places)
        return assigned


def respond(seat, ticket, current, read, initial, *, team=None, return_to_farm=False):
    """沿用到场核验。日程需要跨图返回，旧工单失效时不再发起下一段移动。"""
    order = HelpOrder(seat, ticket, current, read, team=team)
    if not order.view(initial):
        return dict(status="cancelled", text="求助已失效。")
    result = arrive(seat, ticket, current, order)
    if "pot" in ticket and result["status"] == "arrived":
        at = ticket["at"]
        row = order.ready()
        if not row or row["map"] != at["map"] or row["tile"] != [at["x"], at["y"]]:
            return dict(status="cancelled", text="未核实指定岸格，已停止照料。")
        order.reporting = True
        result = farm_pot_order.tend(seat, ticket, order.current, read)
    missed = result.get("reason") == "no_path"
    if not return_to_farm or (result["status"] not in ("arrived","reported") and not missed) or ticket["at"]["map"] == "Farm":
        return result
    row = order.ready()
    if missed and (not row or row["map"] != ticket["at"]["map"]):
        return result
    gate = ((row or {}).get("world") or {}).get("farmGate")
    if not row or not _tile(gate):
        return dict(status="blocked", text="未核实返程入口，请接管。")
    order.place = None
    state = order.perform(row, "travel", tile=gate, destination="Farm")
    if state != "completed":
        return dict(status=state, text="返程未确认，请核对助手位置。")
    row = order.ready()
    if not row or row["map"] != "Farm" or row["tile"] != gate:
        return dict(status="unknown", text="未核实已回到农场。")
    if missed:
        return dict(status="blocked", text="求助点附近无路可走，已返回农场。")
    if result["status"] == "reported":
        return dict(result, text=result["text"] + " · 已返回农场。")
    return dict(status="arrived", text="已到求助点并返回农场。")


def arrive(seat, ticket, current, order=None):
    cancelled = dict(status="cancelled", text="这条求助已经失效，我先停下了。")
    blocked = dict(status="blocked", text="我还够不到这只蟹笼，先停在这里。" if "pot" in ticket
                   else "我还没到求助点，先停在这里。")
    if seat not in crew.SEATS:
        return blocked
    order = order or HelpOrder(seat,ticket,current)
    if order.ticket != ticket or order.seat != seat or not current():
        return cancelled
    at = ticket.get("at") or {}
    target, point = at.get("map"), [at.get("x"),at.get("y")]
    if not _tile(point) or not target:
        return blocked
    if "pot" in ticket:
        pot = ticket.get("pot") or {}
        if not _tile([pot.get("x"),pot.get("y")]) or max(abs(at[k]-pot[k]) for k in ("x","y")) != 1:
            return blocked
    try:
        frame = order.client.read()
        row = order.view(frame)
        if not row:
            return cancelled
        if not available(row):
            return blocked
        if target != row["map"] and target not in (
                "Farm","FarmHouse","Town","Forest","Beach","BusStop","Mountain","Mine","Saloon","SeedShop",
                "Blacksmith","AnimalShop","FishShop","ScienceHouse","Hospital","CommunityCenter","ArchaeologyHouse",
                "ManorHouse",(row.get("world") or {}).get("home")):
            return blocked
        tried = set()
        while True:
            tile = point if "pot" in ticket else nearby_tile(frame, at, seat, reserved=tried)
            if not tile:
                return dict(blocked, reason="no_path") if tried else blocked
            if row["map"] == target and row["tile"] == tile:
                break
            cross = row["map"] != target
            status = order.perform(row, "travel" if cross else "walk", tile=tile, destination=target if cross else None,
                                   approach=True)
            if status == "no_path" and "pot" not in ticket:
                # 过图前看不到对面的碰撞。只在确认已进目标地图后换站位，每格最多一次。
                tried.add(tuple(tile))
                before = row["sample"]
                row = order.ready()
                if not row or row["sample"] <= before or row["map"] != target:
                    return blocked if order.current() else cancelled
                frame = order.client.read()
                row = order.view(frame)
                if not row or not available(row) or row["map"] != target:
                    return cancelled
                continue
            if status == "unknown":
                return dict(status="unknown",text="没有核实本次移动，请检查位置。")
            if status != "completed":
                return cancelled if status == "cancelled" else blocked
            before = row["sample"]
            row = order.ready()
            if not row:
                return blocked if order.current() else cancelled
            if row["sample"] <= before or row["map"] != target or row["tile"] != tile:
                return blocked
            break
        order.place = target, tile
        emotes = ((row.get("options") or {}).get("social") or {}).get("emotes") or ()
        preferred = ("hi","heart") if seat == "p2" else ("heart","hi")
        greeting = next((name for name in preferred if name in emotes),None)
        status = order.perform(row, "emote", text=greeting) if greeting else "blocked"
        if status == "cancelled" or not order.current():
            return cancelled
        return dict(status="arrived", text="我到求助点了！" if status == "completed" else "我到了，表情没发出去。")
    except (OSError, RuntimeError, ValueError, KeyError, TypeError):
        return blocked
