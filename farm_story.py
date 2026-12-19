"""一轮自主日程的本地记忆。只读调用方已核实的数字，不访问游戏、模型或存档。"""

from collections import Counter


# 每项计数沿用 farm_daily 的口径。出行可能因时间不足只到沙漠，不能据此推断进洞或到达层数。
_ACTIONS = {
    "harvest": ("采收", "格"),
    "water": ("浇水", "格"),
    "till": ("锄地", "格"),
    "sow": ("播种", "格"),
    "refill": ("补水", "次"),
    "buy": ("买种", "次"),
    "pet": ("抚摸畜禽", "批"),
    "ship": ("出货", "份"),
    "visit": ("走访", "次"),
    "gift": ("送礼", "份"),
    "mine": ("往返沙漠", "次"),
}
_ROLES = {
    "grower": ("偏好种植", ("harvest", "water", "till", "sow", "refill", "buy")),
    "miner": ("偏好下矿", ("mine",)),
    "neighbor": ("偏好走访", ("visit", "gift")),
    "rancher": ("偏好照料畜禽", ("pet",)),
    "general": ("灵活安排", ()),
}
_ITEMS = {
    "(O)24": "防风草", "(O)188": "青豆", "(O)190": "花椰菜", "(O)192": "土豆",
    "(O)254": "甜瓜", "(O)256": "番茄", "(O)258": "蓝莓", "(O)260": "辣椒",
    "(O)264": "夏萝卜", "(O)270": "玉米", "(O)272": "茄子", "(O)276": "南瓜",
    "(O)278": "小白菜", "(O)280": "山药", "(O)282": "蔓越莓",
    "(O)388": "木材", "(O)390": "石头", "(O)334": "铜锭", "(O)709": "硬木",
}


def _activity(counts, preferred=()):
    parts = []
    for key in dict.fromkeys((*preferred, *_ACTIONS)):
        if counts[key]:
            verb, unit = _ACTIONS[key]
            parts.append(f"{verb} {counts[key]} {unit}")
    return "、".join(parts)


def _kept(items):
    # 只说本席当前留有多少，不跨天累加库存，不把目标写成已交付。
    stock = {k: n for k, n in items.items() if type(n) is int and n > 0}
    if not stock:
        return ""
    known = [key for key in _ITEMS if key in stock][:3]
    parts = [f"{_ITEMS[key]} {stock.pop(key)} 份" for key in known]
    if stock:
        parts.append(f"其他物品 {sum(stock.values())} 份")
    return "为目标留着" + "、".join(parts)


class Story:
    """每轮新建一个实例。每天开始时用空计数更新一次，再按当天累计读数刷新。"""

    def __init__(self, seats):
        self._seats = tuple(s for s in dict.fromkeys(seats) if s in ("p2", "p3", "p4"))
        self._days = {}
        self._today = 0
        self._roles = {}
        self._kept = {}

    def update(self, day, counts, roles, *, reserved=None):
        """同日覆盖，不叠加。只保留含当天在内的最近 28 个游戏日。"""
        if type(day) is not int or day <= 0 or day < self._today:
            return
        rows = {}
        for s in self._seats:
            rows[s] = Counter({k: n for k, n in counts.get(s, {}).items()
                               if k in _ACTIONS and type(n) is int and n > 0})
        self._today = day
        self._days = {d: row for d, row in self._days.items() if d > day - 28}
        self._days[day] = rows
        self._roles = {s: _ROLES.get(roles.get(s), _ROLES["general"]) for s in self._seats}
        self._kept = {s: _kept((reserved or {}).get(s, {})) for s in self._seats}

    def load(self, seat, action):
        """按原计量单位累计此前已记录的日期，排除最近一次 update 所在的当天。"""
        if seat not in self._seats or action not in _ACTIONS:
            return 0
        return sum(rows[seat][action] for day, rows in self._days.items() if day < self._today)

    def diary(self, seat):
        """只返回本席的当日活动，日期、地点和句号由 Night 补全。"""
        if not self._today or seat not in self._seats:
            return ""
        work = _activity(self._days[self._today][seat], self._roles[seat][1])
        text = "，".join(filter(None, (work, self._kept[seat])))
        return "我今天" + text if text else "我今天还未核实任何进展"

    def lines(self):
        if not self._today or not self._seats:
            return []
        lines = [f"{s.upper()} · {self._roles[s][0]}　{self.diary(s)}。" for s in self._seats]
        totals = {s: Counter() for s in self._seats}
        for rows in self._days.values():
            for seat, work in rows.items():
                totals[seat].update(work)
        days = len(self._days)
        if days > 1:
            work = _activity(sum(totals.values(), Counter()))
            lines.append(f"这 {days} 天全队累计{work}。" if work else f"这 {days} 天还没有已核实的工作记录。")
        # 只比较同类工作的数量。外出和畜禽每天通常只轮到一席，先考虑这些机会。
        for action in ("mine", "visit", "pet", "harvest", "water", "sow", "till", "ship", "buy", "refill", "gift"):
            high = max(self._seats, key=lambda s: totals[s][action])
            low = min(self._seats, key=lambda s: (totals[s][action], action not in self._roles[s][1]))
            most, least = totals[high][action], totals[low][action]
            if most > least:
                label, unit = _ACTIONS[action]
                period = "今天" if days == 1 else f"这 {days} 天"
                lines.append(
                    f"{period} {high.upper()} {label} {most} {unit}，{low.upper()} {least} {unit}。"
                    f"明天若有授权且条件合适，可优先考虑让 {low.upper()} 接这项工作。"
                )
                break
        return lines
