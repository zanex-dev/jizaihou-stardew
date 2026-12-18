"""只有接单人前往按键时的位置，确认到场后再打招呼。"""
import json
import time

import farm_crew as crew


def _position(seat):
    players = crew.request("/api/state")["players"]
    me = next((p["state"] for p in players if p["id"] == seat and p["active"]), None)
    if not me or not me["location"]:
        raise ValueError("Missing player location")
    x, y = me["tile"]
    if type(x) is not int or type(y) is not int:
        raise ValueError("Invalid player tile")
    return me["location"], x, y


def arrive(seat, ticket, current):
    cancelled = {"status": "cancelled", "text": "这条求助已经失效，我先停下了。"}
    if not current():
        return cancelled
    if seat not in crew.SEATS:
        return {"status": "blocked", "text": "找不到接单的队友。"}

    at = ticket["at"]
    target, x, y = at["map"], at["x"], at["y"]
    pot = ticket.get("pot")

    def in_reach(px, py):
        if pot is not None:
            return max(abs(px - pot["x"]), abs(py - pot["y"])) == 1
        return max(abs(px - x), abs(py - y)) <= 1

    def validate(tool, **args):
        return crew.validate(seat, {"tool": tool, "args": json.dumps(args)}, here)

    try:
        # 选笼单只能走到发单时的岸边格，不能把水里的笼当落点。
        if pot is not None and not in_reach(x, y):
            return {"status": "blocked", "text": "求助点不在蟹笼旁，请在岸边重新选笼。"}
        here, px, py = _position(seat)
        # 出发前一起校验地图和坐标，避免先跨图再发现落点无效。
        try:
            steps = [] if here == target else [validate("travel_to", location=target)]
            steps.append(validate("walk_to", x=x, y=y))
            steps.append(validate("emote", name="hi" if seat == "p2" else "heart"))
        except ValueError:
            return {"status": "blocked", "text": "这个求助地点我暂时去不了。"}

        resumed = False
        while steps:
            tool, args = steps.pop(0)
            if tool == "walk_to" and here == target and in_reach(px, py):
                continue
            if not current():
                return cancelled
            reply, ok = crew.call(seat, tool, **args)
            if not current():
                return cancelled
            if tool == "emote":
                return {"status": "arrived", "text": "我到求助点了！" if ok else "我到了，表情没发出去。"}
            if not ok:
                return {"status": "blocked", "text": "我没找到通往求助点的路。"}

            # 移动返回时快照可能还在上一格，先复查位置。
            for delay in (0, 0.5):
                if delay:
                    time.sleep(delay)
                    if not current():
                        return cancelled
                here, px, py = _position(seat)
                if here == target and (tool == "travel_to" or in_reach(px, py)):
                    break
            else:
                # StardewMCP 会因看见另一位队友打断正常行走。只对这类通知续走一次。
                if (tool == "walk_to" and here == target and not resumed
                        and reply.startswith("Interrupted: your walk_to")
                        and " came into view." in reply.partition("\n")[0]):
                    resumed = True
                    steps.insert(0, (tool, args))
                    continue
                if pot is not None:
                    return {"status": "blocked", "text": "我还够不到这只蟹笼，先停在这里。"}
                return {"status": "blocked", "text": "我还没到求助点，先停在这里。"}
    except (OSError, RuntimeError, ValueError, KeyError, TypeError):
        return {"status": "blocked", "text": "我没能确认位置，先停下了。"}
