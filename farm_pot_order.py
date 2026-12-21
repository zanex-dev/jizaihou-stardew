"""到场确认后只发一次空标记，蟹笼操作和结果由游戏端负责。"""
import os
from pathlib import Path
import re
import tempfile
import time

from farm_seats import SEATS


def tickets(host):
    """新版蟹笼只认 orders。普通求助和旧版工单仍走 help。"""
    if not host:
        return
    for row in host.get("orders") or ():
        yield row["ticket"], row.get("receipt")
    single = host.get("help")
    if single and ("orders" not in host or "pot" not in single):
        yield single, host.get("potReceipt") if "pot" in single else None


def valid(ticket):
    if not isinstance(ticket, dict):
        return False
    order = ticket.get("id")
    at, pot = ticket.get("at"), ticket.get("pot")
    if (not isinstance(order, str) or not re.fullmatch("[0-9a-f]{32}", order)
            or not isinstance(at, dict) or not isinstance(at.get("map"), str) or not at["map"].strip()
            or not isinstance(pot, dict)
            or any(type(p.get(k)) is not int or p[k] < 0 for p in (at, pot) for k in ("x", "y"))
            or max(abs(at[k] - pot[k]) for k in ("x", "y")) != 1):
        return False
    return True


def tend(seat, ticket, current, read_host):
    cancelled = {"status": "cancelled", "text": "蟹笼委托已失效，停止处理。"}
    unknown = {"status": "unknown", "text": "没有确认这次蟹笼操作的结果，请检查蟹笼和背包。"}
    if not valid(ticket) or seat not in SEATS or ticket.get("to") not in ("auto", seat):
        return cancelled
    order = ticket["id"]

    try:
        if not current():
            return cancelled
        marker = Path(tempfile.gettempdir()) / f"stardew-trio-{order}-{seat}.ready"
        marker.touch(exist_ok=False)
        created = marker.stat()
    except OSError:
        return unknown

    try:
        deadline = time.monotonic() + 5
        for _ in range(20):
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                break
            time.sleep(min(0.25, remaining))
            if not current():
                return cancelled
            state = read_host()
            if not isinstance(state, dict):
                continue
            if state.get("paused"):
                return cancelled
            if "orders" in state or "help" in state:
                for candidate, receipt in tickets(state):
                    if candidate == ticket:
                        break
                else:
                    return cancelled
            else:
                receipt = state.get("potReceipt")
            if (isinstance(receipt, dict) and receipt.get("id") == order and receipt.get("seat") == seat
                    and isinstance(receipt.get("text"), str) and receipt["text"].strip()):
                return {"status": "reported", "text": receipt["text"]}
        return unknown
    except OSError:
        return unknown
    finally:
        if marker.exists() and os.path.samestat(created, marker.stat()):
            marker.unlink(missing_ok=True)
