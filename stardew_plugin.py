"""星露谷的自在法插件。游戏提供只读快照，队友在内核里定向传话。"""
from jizaihou.protocol.jrp import JrpLoopbackClient
from farm_arrival import arrive
from farm_pot_order import tend
from farm_supplies import Supplies
from farm_seats import SEATS


class Stardew:
    name = "stardew"

    def __init__(self, endpoint="127.0.0.1:8771"):
        self.endpoint = endpoint
        self.client = JrpLoopbackClient()
        self.mail = {}
        self.supplies = Supplies()

    def setup(self, ctx):
        from farm_actions import list_actions, submit
        ctx.register_command("stardew.actions", lambda seat="p1": list_actions(seat, read=self.host))
        ctx.register_command("stardew.select", lambda seat, id, confirmed=False: submit(seat, id, confirmed, read=self.host))
        ctx.register_command("stardew.host", self.host)
        ctx.register_command("stardew.farm", self.farm)
        ctx.register_command("stardew.send", self.send)
        ctx.register_command("stardew.receive", self.receive)
        ctx.register_command("stardew.arrive", arrive)
        ctx.register_command("stardew.tend", tend)
        ctx.register_command("stardew.pots", self.pots)
        ctx.register_command("stardew.preview", self.preview)
        ctx.register_command("stardew.reserve", self.supplies.reserve)
        ctx.register_command("stardew.release", self.supplies.release)
        ctx.register_command("stardew.mark", self.supplies.mark)
        ctx.register_command("stardew.available", self.supplies.available)

    def host(self):
        return self.client.inspect(self.endpoint)["value"]

    def pots(self, keep=0):
        state = self.host()
        if not state or not state.get("pots"):
            return {"available": False, "reason": "请使用 StardewBridge 启动游戏并进入农场。"}
        pots = state["pots"]
        return {**pots, "orders": state.get("orders", []), "paused": state.get("paused", False),
                "baitChest": state.get("baitChest"), "hostKeep": state.get("keep"),
                "potResult": state.get("potResult"), "potReceipt": state.get("potReceipt"), "keep": keep,
                "availableBait": self.supplies.available(pots["baitCount"], keep)}

    def preview(self):
        state = self.host()
        if not state or not state.get("preview"):
            return {"available": False, "reason": "请使用 StardewBridge 启动游戏并进入农场。"}
        return state["preview"]

    def farm(self):
        from farm_goals import snapshot
        frame = self.host() or {}
        seats = snapshot(frame)
        host = seats.get("p1", {}).get("world", {})
        players = []
        for seat, row in seats.items():
            state = dict(name=row["name"], location=row.get("map"), tile=row.get("tile"),
                         menu=row.get("menu"), inBed=row["world"].get("inBed"))
            players.append(dict(id=seat, active=True, state=state))
        clock = frame.get("time")
        stamp = (f"{clock//100:02d}:{clock%100:02d}" if seats and type(clock) is int
                 and 0 <= clock <= 2600 and clock%100 < 60 else None)
        return dict(ready=bool(seats), saveFolder=frame.get("save") if seats else None,
                    season=host.get("season"), dayOfMonth=host.get("dayOfMonth"),
                    time=stamp, weather=host.get("weather"), players=players)

    def send(self, sender, ticket, text, to=None):
        if to is None:
            to = ticket.get("from")
        if to is None and len(SEATS) == 2:
            to = next(seat for seat in SEATS if seat != sender)
        if sender not in SEATS or to not in SEATS or to == sender:
            raise ValueError("请指定另一位已配置的收件人")
        message = {"id": ticket["id"], "at": ticket["at"], "from": sender, "text": text}
        if "pot" in ticket:
            message["pot"] = ticket["pot"]
        self.mail[to] = message

    def receive(self, seat):
        return self.mail.pop(seat, None)
