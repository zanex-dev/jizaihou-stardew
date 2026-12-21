"""两名空闲助手约好目的地后，按各自的原生回执会合和返程。"""

from concurrent.futures import Future
from dataclasses import dataclass, field
from http.client import HTTPException
import time
from uuid import uuid4

import farm_crew as crew
from farm_gateway import Gateway, grant_ready, OUTING_MAPS as PLACES
from farm_memories import saloon_open


_INTERRUPTED = (OSError, HTTPException, RuntimeError, KeyError, ValueError)


@dataclass
class Invitation:
    keys: dict
    deadline: float
    destination: str = ""
    reply: Future | None = None
    context: str = field(default="", init=False)
    places: tuple = field(default=tuple(p for p in PLACES if p != "Saloon"), init=False)

    def question(self):
        leader, guest = self.keys
        if not self.destination:
            options = tuple("invite:" + name for name in self.places)
            places = "、".join(f"{key}（{PLACES[key]}）" for key in self.places)
            return leader, options, f"{self.context}可以邀请一名空闲同伴步行去{places}中的一处再一起回农场，或选 wait 留下。"
        if self.destination not in self.places:
            raise ValueError("未提供的出游地点。")
        place = PLACES[self.destination]
        join = "join:" + self.destination
        return guest, (join,), f"{self.context}同伴邀请你步行去{place}再一起回农场。选 {join} 应邀或 wait 婉拒。"


def can_leave(frame, row):
    return (frame["time"] < 1800 and row.get("map") == "Farm" and not row.get("menu")
            and crew._ready(frame, row) and grant_ready(row) and "travel" in row["capabilities"]
            and bool(row["grants"].get("travel")))


def _beside(tile, point):
    return (isinstance(point, list) and len(point) == 2
            and all(type(n) is int and 0 <= n <= 300 for n in point)
            and sum(abs(a-b) for a,b in zip(tile, point)) == 1)


def travel(invite, read, team, report):
    """第一人先让开入口，第二人再走到已知落点。只有各自核实过的位置才可续行。"""
    target = invite.destination
    if target not in PLACES or target not in invite.places or len(invite.keys) != 2:
        raise ValueError("无效的结伴邀请。")
    leader, guest = invite.keys
    trip = dict(id=uuid4().hex, leader=leader, guest=guest, destination=target)
    client = Gateway()
    result = dict.fromkeys(invite.keys, "cancelled")
    away = {}

    def current(seat):
        frame = read(seat)
        row = Gateway(read=lambda: frame).view(seat)
        night = row["hostNight"]
        if night["due"] or night["readyCheck"] or frame["time"] >= 2200:
            raise RuntimeError("该收工了。")
        return frame, row

    def stopped(seat):
        try:
            current(seat)
            return False
        except _INTERRUPTED:
            return True

    def ready(seat):
        # 房主短暂开背包、过门或令牌轮换时，等待新许可。已提交的原单不受普通菜单影响。
        deadline = time.monotonic() + 10
        while True:
            frame, row = current(seat)
            if row["active"] or row.get("menu") or row.get("dialogue"):
                raise RuntimeError("助手已离开当前行程。")
            if crew._ready(frame, row) and grant_ready(row) and row["grants"].get("travel"):
                return frame, row
            if time.monotonic() >= deadline:
                raise RuntimeError("未等到出游后的新授权。")
            time.sleep(.1)

    def departure(seat):
        frame, row = ready(seat)
        if (not can_leave(frame, row) or crew._decision_key(frame, row) != invite.keys[seat]
                or target == "Saloon" and not saloon_open(frame)):
            raise RuntimeError("出发前情况有变。")
        return row

    def act(seat, step, op, tile, *, destination=None, **kwargs):
        if seat in away:
            _, prior = ready(seat)
            if crew.activity_key(prior) != crew.activity_key(away[seat]):
                raise RuntimeError("出游中的位置或操作序号已变化。")
        else:
            prior = departure(seat)
        job = client.submit(seat, op, tile, expected=prior, destination=destination, team=team,
                            outing=dict(trip, step=step), **kwargs)
        # 只有新回执和最新站位同时吻合，才可再动作。任何未核实的单均留给玩家。
        away.pop(seat, None)
        result[seat] = "unknown"
        receipt = client.wait(job, timeout=155 if op == "travel" else 10, stop=lambda: stopped(seat))
        status = receipt["status"]
        if status not in ("completed", "blocked", "rejected", "cancelled"):
            raise RuntimeError("原单结果未核实。")
        _, row = ready(seat)
        facts = receipt.get("evidence", {})
        location, place = prior["map"], prior["tile"]
        if status == "completed":
            location = job["args"]["map"]
            place = facts["actualTile"] if kwargs.get("enter_only") else tile
        after = facts.get("afterSample", 0)
        if (row["map"] != location or row["tile"] != place or row["nextSeq"] != job["seq"] + 1
                or row["sample"] <= prior["sample"] or type(after) is not int or row["sample"] < after):
            raise RuntimeError("出游回执和当前站位不符。")
        if location != "Farm":
            away[seat] = row
        elif status != "completed":
            result[seat] = "blocked"
        if status != "completed" and op != "emote":
            raise RuntimeError("未到达指定位置。")
        return facts if status == "completed" else None

    met = False
    try:
        origin = {s:departure(s)["tile"] for s in invite.keys}
        facts = act(leader, "lead", "travel", origin[leader], destination=target, enter_only=True)
        landing, aside = facts["actualTile"], facts.get("stepAside")
        if _beside(landing, aside) and away[leader]["grants"].get("walk"):
            act(leader, "aside", "walk", aside)
            report(f"{leader.upper()} 已到{PLACES[target]}，让开入口等同伴。")
            act(guest, "join", "travel", landing, destination=target)
            frame, _ = ready(guest)
            view = Gateway(read=lambda: frame)
            together = {s:view.view(s) for s in invite.keys}
            met = (_beside(together[leader]["tile"], together[guest]["tile"])
                   and all(row["map"] == target and crew._ready(frame, row)
                           and crew.activity_key(row) == crew.activity_key(away[s]) for s, row in together.items()))
        else:
            report("入口旁没有确认可走的空位，同伴留在农场。")
    except _INTERRUPTED:
        # 保留已核实的一方，另一方的中断不能令其滞留在外。
        met = False

    if met:
        greeted = []
        for seat in invite.keys:
            row = away[seat]
            options = crew._social(row).get("emotes") or ()
            greeting = ("hi","happy","heart") if seat == leader else ("heart","hi","happy")
            hello = next((x for x in greeting if x in options), None)
            if hello and row["grants"].get("emote"):
                try:
                    other = guest if seat == leader else leader
                    if act(seat, "greet", "emote", row["tile"], data={"text":hello, "face":other}) is not None:
                        greeted.append(seat.upper())
                except _INTERRUPTED:
                    result[seat] = "unknown"
        hello = "、".join(greeted) + " 打了招呼。" if greeted else ""
        report(f"两人在{PLACES[target]}会合。" + hello + "准备回农场。")

    # 先让站在入口的一人返程，避免二人在狭窄的传送格上相互等待。
    for seat in (guest, leader):
        if seat in away:
            try:
                act(seat, "return", "travel", origin[seat], destination="Farm")
                result[seat] = "done" if met else "returned"
            except _INTERRUPTED:
                result[seat] = "unknown"
    return result
