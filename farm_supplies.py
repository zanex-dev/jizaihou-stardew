"""单个控制器内的单笼认领和鱼饵预留。库存由调用方提供，不操作游戏。"""
from threading import RLock

from farm_seats import SEATS


class Supplies:
    # 只有尚未结单的状态占用蟹笼。failed 只用于已经查明的失败。
    _next = {"reserved": ("released", "in_flight", "failed"),
             "in_flight": ("in_bag", "failed"),
             "in_bag": ("done", "failed")}

    def __init__(self):
        self._orders = {}
        self._lock = RLock()

    def available(self, stock, keep, *, pool="bait"):
        """按当前源库存计算。已到背包的饵已经从源库存移除。"""
        if any(type(n) is not int or n < 0 for n in (stock, keep)):
            raise ValueError("库存和房主保留量应为非负整数")
        with self._lock:
            held = sum(row["pool"] == pool and row["status"] in ("reserved", "in_flight")
                       for row in self._orders.values())
            return max(0, stock - keep - held)

    def reserve(self, ticket_id, seat, pot, stock, keep, *, pool="bait"):
        """每份委托只预留一份饵，缺饵或被占用的请求可稍后重试。"""
        if seat not in SEATS or not all(isinstance(k, str) and k.strip() for k in (ticket_id, pot, pool)):
            return {"status": "invalid"}
        order = dict(ticket_id=ticket_id, seat=seat, pot=pot, pool=pool)
        with self._lock:
            old = self._orders.get(ticket_id)
            if old:
                if any(old[k] != v for k, v in order.items()):
                    return {**order, "status": "conflict"}
                return old.copy()
            if any(row["pot"] == pot and row["status"] in self._next for row in self._orders.values()):
                return {**order, "status": "claimed"}
            try:
                free = self.available(stock, keep, pool=pool)
            except ValueError:
                return {**order, "status": "invalid"}
            if not free:
                return {**order, "status": "short"}
            order["status"] = "reserved"
            self._orders[ticket_id] = order
            return order.copy()

    def release(self, ticket_id):
        """仅撤销未发的请求。结果未知时保留原占用，等核对后再 mark。"""
        return self.mark(ticket_id, "released")

    def mark(self, ticket_id, status):
        """只接受顺序推进或已确认失败。重复、过期的回执返回当前状态。"""
        with self._lock:
            row = self._orders.get(ticket_id)
            if row is None:
                return {"status": "missing"}
            if status in self._next.get(row["status"], ()):
                row["status"] = status
            return row.copy()
