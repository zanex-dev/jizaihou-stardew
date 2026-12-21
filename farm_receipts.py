"""按原请求核对游戏端回执。remaining 只是接力候选，不能据此授权或重发。"""
from collections.abc import Iterable
from math import isfinite
import re
from typing import NotRequired, TypedDict


class Tiles(TypedDict):
    done: list[list[int]]
    skipped: list[list[int]]
    remaining: list[list[int]]
    unknown: list[list[int]]


class Result(Tiles):
    status: str
    reason: str
    evidence: NotRequired[dict]
    outcome: NotRequired[str]


_GROUPS = ("done", "skipped", "remaining", "unknown")
_FIELD = ("water", "harvest", "till", "sow", "refill")
_PENDING = ("accepted", "running")
_TERMINAL = ("completed", "rejected", "blocked", "cancelled", "interrupted", "unknown")
_IDENTITY = ("request", "session", "seat", "farmer", "day", "seq", "op")


def _matches(job, row, *, evidence=False):
    if not isinstance(row, dict):
        return False
    # 回执载明身份。证据中另带的身份也必须逐项相符，包括零基日期和带符号的角色 ID。
    for key in (*_IDENTITY, "save", "routine", "manual"):
        if key not in row and (evidence or key not in _IDENTITY):
            continue
        value = row.get(key)
        expected = int if key in ("day", "seq", "manual") else str
        if type(value) is not expected or type(job.get(key)) is not expected or value != job[key]:
            return False
    return True


def _tile(value):
    return isinstance(value, list) and len(value) == 2 and all(type(n) is int for n in value)


def _count(n, minimum=0):
    return type(n) is int and n >= minimum


def _text(value):
    return isinstance(value, str) and bool(value.strip())


def _quality(n):
    return type(n) is int and n in (0, 1, 2, 4)


def _same_order(actual, expected):
    # C# 会补出可选的 null。其余字段连同嵌套礼物都要同型同值，True 不能充作 1。
    if type(actual) is not type(expected):
        return False
    if isinstance(expected, dict):
        return all(_same_order(actual.get(k), expected.get(k)) for k in actual.keys() | expected.keys())
    return actual == expected


def _fresh(evidence):
    before, after = evidence.get("beforeSample"), evidence.get("afterSample")
    return type(before) is int and type(after) is int and 0 <= before < after


def _on_target(job, facts):
    args = job["args"]
    return (_matches(job, facts, evidence=True) and facts.get("map") == args["map"]
            and _tile(facts.get("tile")) and facts["tile"] == args.get("tile"))


def _field_result(job, receipt):
    args, status = job["args"], receipt["status"]
    evidence = receipt.get("evidence")
    if (not _matches(job, evidence, evidence=True) or evidence.get("map") != args["map"]
            or not _count(evidence.get("beforeSample"))):
        return "unknown"

    # 一个原单只有一个目标。漏格、越界、重复或同时出现在两组都要核对。
    tile = args["tile"]
    if "tile" in evidence and (not _tile(evidence["tile"]) or evidence["tile"] != tile):
        return "unknown"
    claims = [key for key in _GROUPS if receipt.get(key) != []]
    if len(claims) != 1:
        return "unknown"
    claim = claims[0]
    if (receipt.get(claim) != [tile] or not _tile(receipt[claim][0])
            or receipt.get("outcome", claim) != claim):
        return "unknown"

    if job["op"] in ("till", "sow", "refill"):
        data = args.get("data")
        if (args["map"] != "Farm" or args.get("owner") != job["seat"] or "tile" not in evidence
                or "outcome" not in receipt or not isinstance(data, dict) or not _count(data.get("slot"))
                or not _text(data.get("stamp")) or not _same_order(evidence.get("slot"), data["slot"])
                or evidence.get("stamp") != data["stamp"]):
            return "unknown"
        if job["op"] == "sow":
            seed = data.get("seedId")
            if (not _text(seed) or seed != evidence.get("seedId") or evidence.get("itemId") != "(O)" + seed
                    or "cropBefore" not in evidence):
                return "unknown"
            crop = evidence["cropBefore"]
            occupied = evidence.get("occupiedBefore", crop is not None)
            if type(occupied) is not bool or crop is not None and (not occupied or not _text(crop)):
                return "unknown"
            needed = not occupied
            if needed and not _count(evidence.get("stackBefore"), 1):
                return "unknown"
            effect = (evidence.get("cropAfter") == seed and _same_order(evidence.get("itemDelta"), -1)
                      and _delta(evidence, "stack") == -1)
        elif job["op"] == "till":
            needed = evidence.get("tilledBefore") is False
            if type(evidence.get("tilledBefore")) is not bool:
                return "unknown"
            effect = evidence.get("tilledAfter") is True and _same_order(evidence.get("hoedDelta"), 1)
        else:
            if (not _count(evidence.get("waterBefore")) or type(evidence.get("bottomless")) is not bool
                    or not _count(evidence.get("capacity"), 1)):
                return "unknown"
            needed = not evidence["bottomless"] and evidence["waterBefore"] == 0
            effect = _same_order(evidence.get("waterAfter"), evidence["capacity"])
        if claim in ("skipped", "remaining"):
            if not _untouched(evidence):
                return "unknown"
            if claim == "skipped" and not needed:
                return "skipped"
            if claim == "remaining" and needed and status in ("blocked", "interrupted"):
                return "remaining"
            return "unknown"
        return ("done" if claim == "done" and needed and effect and _fresh(evidence)
                and evidence.get("actorConfirmed") is True and evidence.get("attempted") is True else "unknown")
    if job["op"] == "water":
        needed, after, satisfied = evidence.get("dryBefore"), "wetAfter", True
    else:
        needed, after, satisfied = evidence.get("readyBefore"), "readyAfter", False
    if claim in ("skipped", "remaining"):
        if evidence.get("attempted") is not False or type(needed) is not bool:
            return "unknown"
        if "afterSample" in evidence or after in evidence:
            if not _fresh(evidence) or type(evidence.get(after)) is not bool:
                return "unknown"
            if evidence[after] is satisfied:
                return "skipped"
        elif not needed:
            return "skipped"
        if claim == "remaining" and needed and status in ("blocked", "interrupted"):
            return "remaining"
        return "unknown"

    if (claim != "done" or needed is not True or evidence.get("attempted", True) is not True
            or evidence.get("actorConfirmed") is not True or not _fresh(evidence)
            or evidence.get(after) is not satisfied):
        return "unknown"
    if job["op"] == "harvest":
        # 再生作物仍留在地里。按对应收成的背包总量净增核对，合堆不影响计数。
        item, delta = evidence.get("itemId"), evidence.get("itemDelta")
        if (not isinstance(item, str) or not item or item != args.get("itemId", item)
                or type(delta) is not int or delta <= 0):
            return "unknown"
    return "done"


def _delta(evidence, key):
    old, new = evidence.get(key+"Before"), evidence.get(key+"After")
    return new - old if type(old) is int and type(new) is int and min(old, new) >= 0 else None


def _untouched(facts):
    return (facts.get("attempted") is False and "actorConfirmed" not in facts and "afterSample" not in facts
            and "itemDelta" not in facts and not any(key.endswith("After") for key in facts))


def _moved(op, data, facts):
    n, count, dest = data.get("quantity"), data.get("count"), data.get("destCount")
    if (not _same_order(facts.get("move"), data) or not _count(n, 1) or not _count(count, n) or count > 999
            or not _count(dest) or dest + n > 999 or not _quality(data.get("quality"))
            or not all(_text(data.get(k)) for k in ("chest", "id", "stamp"))
            or not all(_count(data.get(k)) for k in ("slot", "destSlot"))):
        return False
    storing = op in ("store", "depot_store")
    if op in ("take", "store"):
        if data.get("depot") is not None or data.get("depotItem") is not None:
            return False
    else:
        if facts["map"] != "Farm" or not _text(data.get("depot")) or data["quality"] != 0:
            return False
        if (not storing or dest) and not _text(data.get("depotItem")):
            return False
        if storing and not dest and data.get("depotItem") is not None:
            return False
    source, target = ("bag", "chest") if storing else ("chest", "bag")
    if (_delta(facts, source) != -n or _delta(facts, target) != n
            or facts[source+"Before"] < count or facts[target+"Before"] < dest):
        return False

    # 整堆挪到空位保留原物品，拆堆生成新标记，合堆保留目的物品标记。
    left = count - n
    remaining = dict(id=data["id"], slot=data["slot"], count=left, stamp=data["stamp"]) if left else None
    landed = facts.get("destAfter")
    if ("sourceAfter" not in facts or not _same_order(facts["sourceAfter"], remaining)
            or not isinstance(landed, dict) or not _text(landed.get("stamp"))):
        return False
    stamp = landed["stamp"]
    if dest:
        if stamp != data.get("destStamp") or stamp == data["stamp"]:
            return False
    elif data.get("destStamp") is not None or (stamp == data["stamp"]) != (left == 0):
        return False
    return _same_order(landed, dict(id=data["id"], slot=data["destSlot"], count=dest+n, stamp=stamp))


def _shop(op, data, facts):
    if facts["map"] != "SeedShop" or facts.get("menuClosed") is not True:
        return False
    if op == "seed_quote":
        offers = facts.get("offers")
        if (not isinstance(offers, list) or not _count(facts.get("limit")) or not _count(facts.get("money"))
                or type(facts.get("separate")) is not bool):
            return False
        ids = set()
        for line in offers:
            if (not isinstance(line, dict) or not _text(line.get("id")) or line["id"] in ids
                    or not _count(line.get("price"), 1) or not _count(line.get("stock"), 1)):
                return False
            ids.add(line["id"])
        return True

    n, price, stock = data.get("quantity"), data.get("price"), data.get("stock")
    if (not _same_order(facts.get("order"), data) or not _text(data.get("id"))
            or not _count(n, 1) or n > 8 or not _count(price, 1) or price > 9999 or not _count(stock, n)
            or type(data.get("separate")) is not bool):
        return False
    cost = n * price
    return (_count(data.get("money"), cost) and _count(data.get("remaining"), cost)
            and _delta(facts, "money") == -cost and facts["moneyBefore"] == data["money"]
            and _delta(facts, "bag") == n and facts["bagBefore"] == 0
            and _delta(facts, "stock") == (0 if stock == 2147483647 else -n) and facts["stockBefore"] == stock
            and _same_order(facts.get("remaining"), data["remaining"] - cost)
            and _text(facts.get("stamp")) and _count(facts.get("slot")))


def _crafted(data, facts):
    n, each, spent = data.get("quantity"), facts.get("perCraft"), facts.get("spent")
    if (not _text(data.get("key")) or not _text(data.get("recipe")) or data["recipe"] != facts.get("recipe")
            or not _text(facts.get("output")) or not _count(each, 1) or each > 999 or not _count(n, 1) or n > 99
            or any(not _same_order(facts.get(k), n) for k in ("quantity", "completed", "attemptedCount"))
            or not _same_order(facts.get("produced"), n * each) or facts.get("menuClosed") is not True
            or not isinstance(spent, list) or not spent):
        return False
    seen = {facts["output"]}
    for material in spent:
        if (not isinstance(material, dict) or not _text(material.get("id")) or material["id"] in seen
                or not _quality(material.get("quality")) or not _count(material.get("count"), 1)
                or material["count"] % n or material["count"] > 999 * n):
            return False
        seen.add(material["id"])
    return True


def _animal(job, data, facts, skipped):
    if (not _same_order(facts.get("target"), data) or not _quality(data.get("quality"))
            or type(data.get("slot")) is not int or not _count(data.get("count"), 1)):
        return False
    animal, item = data.get("animalId"), data.get("itemId")
    if job["op"] == "feed":
        if (animal is not None or item != "(O)178" or data["count"] != 1 or data["quality"] != 0
                or data["slot"] != -1 or data.get("stamp") is not None or data.get("ownerId") is not None):
            return False
        return (facts.get("filledBefore") is skipped and
                (skipped or facts.get("filledAfter") is True and _delta(facts, "hay") == -1))
    if data.get("ownerId") not in ("0", job["farmer"]):
        return False
    if job["op"] == "pet":
        return (_text(animal) and item is None and data["slot"] == -1 and data["count"] == 1
                and data["quality"] == 0 and data.get("stamp") is None and facts.get("petBefore") is skipped
                and (skipped or facts.get("petAfter") is True))

    if not _text(item) or not _text(data.get("stamp")):
        return False
    delta = facts.get("itemDelta")
    if animal is not None:
        return (_text(animal) and data["slot"] >= 0 and data["count"] in (1, 2)
                and (skipped or _same_order(delta, data["count"]) and facts.get("produceBefore") == item
                     and "produceAfter" in facts and facts["produceAfter"] is None))
    # 地上拾取与挤奶、剪毛的证据不同。在农场采集松露可能改变品质或多一份。
    return (data["slot"] == -1 and data["count"] == 1 and
            (skipped or facts.get("floorEmpty") is True and _quality(facts.get("qualityAfter"))
             and _count(delta, 1) and (delta == 1 or delta == 2 and facts["map"] == "Farm")))


def _visited(op, data, facts):
    stand = facts.get("stand")
    if (not _text(data.get("name")) or not _same_order(facts.get("target"), data)
            or not _tile(stand) or sum(abs(a-b) for a, b in zip(stand, facts["tile"])) != 1
            or facts.get("accepted") is not True or facts.get("otherSlotsUnchanged") is not True
            or type(facts.get("talked")) is not bool):
        return False
    gift = data.get("gift")
    if any(_delta(facts, key) != (0 if gift is None else 1) for key in ("given", "week", "item")):
        return False
    if gift is None:
        return (facts.get("talked") is True and "bagBefore" in facts and facts["bagBefore"] is None
                and _same_order(facts.get("bagAfter"), 0))
    return (op == "visit" and isinstance(gift, dict) and _text(gift.get("id")) and _text(gift.get("stamp"))
            and _count(gift.get("slot")) and _same_order(gift.get("quality"), 0) and _count(gift.get("count"), 1)
            and _delta(facts, "bag") == -1 and facts["bagBefore"] == gift["count"])


def _area(op, data, facts, skipped):
    w, h = data.get("width"), data.get("height")
    if facts["map"] != "Farm" or not _count(w, 1) or not _count(h, 1) or w*h > 25:
        return False
    x, y = facts["tile"]
    cells = {(i, j) for i in range(x, x+w) for j in range(y, y+h)}
    groups = []
    for key in ("cleared", "tilled", "skipped"):
        tiles = facts.get(key)
        if not isinstance(tiles, list) or not all(_tile(t) for t in tiles):
            return False
        unique = set(map(tuple, tiles))
        if len(unique) != len(tiles) or not unique <= cells:
            return False
        groups.append(unique)
    cleared, tilled, untouched = groups
    # 清地时每格只清或跳过。开垦允许先清障，再按地况锄地或跳过。
    if op == "clear_area":
        return not tilled and cleared == cells - untouched and skipped == (not cleared)
    return tilled == cells - untouched and skipped == (not (cleared or tilled))


def _confirmed(job, receipt):
    op, args = job["op"], job["args"]
    facts, data = receipt.get("evidence"), args.get("data", {})
    outcome = receipt.get("outcome")
    skipped = outcome == "skipped"
    if (not isinstance(data, dict) or args.get("owner") != job["seat"] or outcome not in ("done", "skipped")
            or not _on_target(job, facts) or not _count(facts.get("beforeSample"))
            or any(receipt.get(k) != [] for k in _GROUPS)):
        return False
    if skipped:
        if not _untouched(facts):
            return False
    elif (not _fresh(facts) or facts.get("actorConfirmed") is not True
          or facts.get("attempted", op == "bedtime") is not True):
        return False
    if op in ("pet", "feed", "collect"):
        return _animal(job, data, facts, skipped)
    if op in ("clear_area", "till_area"):
        return _area(op, data, facts, skipped)
    if skipped:
        return False
    if op in ("take", "store", "depot_take", "depot_store"):
        return _moved(op, data, facts)
    if op in ("seed_quote", "buy"):
        return _shop(op, data, facts)
    if op == "bedtime":
        answer = facts.get("answerSample")
        return (type(answer) is int and facts["beforeSample"] < answer < facts["afterSample"]
                and facts.get("inBed") is True and facts.get("phase") in ("waiting", "asleep"))
    if op == "craft":
        return _crafted(data, facts)
    if op in ("visit", "talk"):
        return _visited(op, data, facts)
    if op in ("say", "emote"):
        text = data.get("text")
        if op == "emote" and "face" in data:
            if (data["face"] not in ("p1", "p2", "p3", "p4") or facts.get("faced") != data["face"]
                    or type(facts.get("facing")) is not int or not 0 <= facts["facing"] <= 3):
                return False
        return (_text(text) and not text.lstrip().startswith("/") and len(text) <= (112 if op == "say" else 22)
                and not any(ord(c) < 32 or 127 <= ord(c) <= 159 or c in "\u2028\u2029" for c in text)
                and (op == "say" or facts.get("emote") == text))
    if op == "close_menu":
        return _text(data.get("menu")) and facts.get("menu") == data["menu"]
    if op == "fish":
        return (_same_order(data.get("amount"), 1) and _count(data.get("slot")) and _text(data.get("stamp"))
                and _same_order(facts.get("casts"), 1) and _text(facts.get("itemId")) and _count(facts.get("itemDelta"), 1))
    if op == "rest":
        old, new = facts.get("energyBefore"), facts.get("energyAfter")
        return (_same_order(data.get("amount"), 30) and _same_order(facts.get("minutes"), 30)
                and all(type(x) is int or type(x) is float and isfinite(x) for x in (old, new)) and new >= old)
    return False


def _arrived(job, receipt):
    evidence = receipt.get("evidence")
    if job["op"] == "travel" and isinstance(evidence, dict):
        data = job["args"].get("data")
        if data is not None:
            actual = evidence.get("actualTile")
            if (not isinstance(data, dict) or set(data) != {"enterOnly"} or data["enterOnly"] is not True
                    or evidence.get("enterOnly") is not True or not _tile(actual)
                    or any(not 0 <= n <= 300 for n in actual)):
                return False
        elif "enterOnly" in evidence or "actualTile" in evidence:
            return False
    return (_on_target(job, evidence) and receipt.get("outcome", "done") == "done"
            and _fresh(evidence) and evidence.get("actorConfirmed") is True
            and (job["op"] == "walk" or evidence.get("ready") is True)
            and all(receipt.get(key) == [] for key in _GROUPS))


def classify(job: dict, receipt: dict | None) -> Result:
    """核对一份回执。未决格仍放 unknown，调用者按 status 等待或停止。"""
    result = Result(status="unknown", reason="unmatched", done=[], skipped=[], remaining=[], unknown=[])
    group = "unknown"
    if _matches(job, receipt) and receipt.get("status") in (*_PENDING, *_TERMINAL):
        status = receipt["status"]
        result["reason"] = receipt.get("reason", "")
        if status not in (*_PENDING, "rejected", "unknown"):
            if job["op"] in _FIELD:
                group = _field_result(job, receipt)
            elif job["op"] in ("walk", "travel"):
                if _arrived(job, receipt):
                    group = "done"
            elif _confirmed(job, receipt):
                group = receipt["outcome"]
        if status == "completed" and group not in ("done", "skipped"):
            status = "unknown"
        if job["op"] in ("water","harvest") and status=="completed" and group=="done":
            facts = receipt.get("evidence") or {}
            if "plant" in facts:
                token = facts["plant"]
                result["evidence"] = {"plant":token if isinstance(token,str) and re.fullmatch("[0-9a-f]{32}",token) else ""}
        elif job["op"] not in ("walk", "water", "harvest"):
            # 未关菜单的扣款、部分制作等仍需人工核销。原始观测不能冒充已验证的结果。
            facts = receipt.get("evidence")
            result["evidence"] = facts if _on_target(job, facts) else {}
            result["outcome"] = group
        if status != receipt["status"]:
            result["reason"] = "unverified"
        result["status"] = status
    if job["op"] in _FIELD:
        result[group].append(job["args"]["tile"].copy())
    return result


def summarize(jobs: Iterable[dict], receipts: Iterable[dict]) -> Tiles:
    """按同批原单逐格汇总，忽略回执的顺序、重复投递和其他请求。"""
    result = Tiles(done=[], skipped=[], remaining=[], unknown=[])
    batch, outcomes, targets = {}, {}, set()
    for job in jobs:
        request, tile = job["request"], job["args"]["tile"]
        if job["op"] not in _FIELD or not _tile(tile) or request in batch or tuple(tile) in targets:
            raise ValueError("逐格批次要求请求号和目标格各自唯一")
        batch[request] = job
        outcomes[request] = set()
        targets.add(tuple(tile))

    for receipt in receipts:
        if not isinstance(receipt, dict) or not isinstance(receipt.get("request"), str):
            continue
        request = receipt["request"]
        job = batch.get(request)
        if not job or not _matches(job, receipt) or receipt.get("status") in _PENDING:
            continue
        entry = classify(job, receipt)
        outcomes[request].update(key for key in _GROUPS if entry[key])

    for request, job in batch.items():
        seen = outcomes[request]
        # 撤销后可迟到确认已发生的效果。未尝试的候选复查已湿或已空，归入跳过。
        if seen == {"unknown", "done"}:
            group = "done"
        elif seen == {"remaining", "skipped"}:
            group = "skipped"
        else:
            group = next(iter(seen)) if len(seen) == 1 else "unknown"
        result[group].append(job["args"]["tile"].copy())
    return result
