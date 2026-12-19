"""自主日程只根据本局快照提议分工，不授予权限，不执行交易。"""
from collections import Counter, defaultdict
from dataclasses import dataclass, field

import farm_growing

ROLES = {"general": "机动", "grower": "种植", "miner": "矿工", "neighbor": "社交", "rancher": "牧养"}
PROJECTS = {"team": "自由分工", "community": "社区中心", "copper": "铜工具", "coop": "鸡舍", "house": "首次扩建"}
# 固定筹备单，按原版基础价估算。角色是否具备开工资格仍由游戏菜单决定。
_COST = {"copper": (2000, {"(O)334": 5}), "coop": (4000, {"(O)388": 300, "(O)390": 100}),
         "house": (10000, {"(O)388": 450})}
_LABELS = {f"(O){key}": title for key, title in {
    16: "野山葵", 18: "黄水仙", 20: "韭葱", 22: "蒲公英", 24: "防风草", 66: "紫水晶",
    72: "钻石", 80: "石英", 82: "火水晶", 84: "泪晶", 86: "地晶", 188: "青豆", 190: "花椰菜",
    192: "土豆", 254: "甜瓜", 256: "番茄", 258: "蓝莓", 260: "辣椒", 262: "小麦",
    264: "萝卜", 266: "红叶卷心菜", 270: "玉米", 272: "茄子", 276: "南瓜", 278: "小白菜",
    280: "山药", 282: "蔓越莓", 334: "铜锭", 335: "铁锭", 336: "金锭", 338: "精炼石英",
    378: "铜矿石", 380: "铁矿石", 382: "煤炭", 384: "金矿石", 388: "木材", 390: "石头",
    376: "虞美人", 593: "夏季亮片", 595: "玫瑰仙子",
    421: "向日葵", 591: "郁金香", 597: "蓝爵", 766: "史莱姆泥", 767: "蝙蝠翅膀",
}.items()}
_MINERALS = {f"(O){i}" for i in (60,62,64,66,68,70,72,80,82,84,86,334,335,336,338,378,380,382,384,390,766,767)}


def settings(raw, seats):
    if raw is None:
        return None
    if (type(raw) is not dict or raw.keys() - {"project","roles"} or
            type(raw.get("project")) is not str or raw["project"] not in PROJECTS):
        raise ValueError("请选择自主日程的筹备目标。")
    roles = raw.get("roles", {})
    if (type(roles) is not dict or roles.keys() - set(seats) or
            any(type(v) is not str or v not in ROLES for v in roles.values())):
        raise ValueError("只能给本次选择的助手分配一种已知分工。")
    return dict(project=raw["project"], roles={s: roles.get(s, "general") for s in seats})


def describe(items):
    return "、".join(f"{_LABELS.get(i, i)}×{n}" for i,n in items.items() if n)


@dataclass
class Plan:
    detail: str
    crops: dict = field(default_factory=dict)
    reserved: dict = field(default_factory=dict)
    protection: set = field(default_factory=set)
    uncertain: bool = False
    minerals: bool = False
    earn: bool = False

    def protects(self, ident):
        return self.uncertain or ident in self.protection

    def signature(self):
        return self.detail, self.crops, self.reserved, sorted(self.protection), self.uncertain


def _needs(farm):
    data = farm.get("community")
    unclear = Plan("社区中心进度未核实，暂缓目标播种、出货和送礼。", uncertain=True)
    if not isinstance(data, dict):
        return unclear
    state = data.get("state")
    if state in ("closed", "joja", "complete"):
        return Plan({"closed": "社区中心尚未开放或还不能读祝尼魔文字。", "joja": "已走 Joja 路线。",
                     "complete": "社区中心已完成。"}[state] + "不安排收集包播种或留货。")
    needs = data.get("needs")
    if state != "ready" or type(needs) is not list or type(data.get("partial",False)) is not bool:
        return unclear
    groups = defaultdict(list)
    for row in needs:
        if (type(row) is not dict or type(row.get("id")) is not str or not row["id"].startswith("(O)") or
                not row["id"][3:].isascii() or not row["id"][3:].isalnum() or
                any(type(row.get(k)) is not int for k in ("count","bundle","quality","choose")) or
                row["quality"] not in (0,1,2,4) or not 1 <= row["count"] <= 999 or row["choose"] < 1 or
                row["bundle"] < 0):
            return unclear
        entries = groups[row["bundle"]]
        if entries and row["choose"] != entries[0]["choose"]:
            return unclear
        entries.append(row)
    return groups


def plan(frame, seats, project, *, depot=None):
    """只数已选助手的普通物品。农场里每株按一份估算，带星要求留给玩家。"""
    if project == "team":
        return Plan("按个人分工和前几天完成的任务轮换，空闲时回到农活。")
    farm = frame["routine"]["farm"]
    groups = _needs(farm) if project == "community" else None
    if isinstance(groups, Plan):
        return groups
    stocks = {}
    views = frame["control"]["players"]
    for s in seats:
        bags = [b["items"] for b in frame.get("bags", ()) if b["name"] == views[s]["name"]]
        if len(bags) != 1:
            return Plan("本席背包尚未同步，暂停目标播种、出货与送礼。", uncertain=True)
        stock = stocks[s] = Counter()
        for item in bags[0]:
            if (item.get("safe") is True and item.get("quality") == 0 and
                    type(item.get("count")) is int and 1 <= item["count"] <= 999):
                stock[item["id"]] += item["count"]
    total = sum(stocks.values(), Counter())
    result = Plan("")
    scope = "所选助手背包"
    if depot:
        box = frame.get("depot") or {}
        if box.get("locked") is not False or not all(box.get(k)==v for k,v in depot.items()):
            return Plan("指定物资箱忙碌或已变更，暂缓筹备和交易。", uncertain=True)
        for ident, number in box.get("stock",{}).items():
            if type(number) is int and number>0:
                total[ident] += number
        scope += "和指定箱"
    target = Counter()
    if project == "community":
        planted = farm.get("planted")
        if not isinstance(planted, dict) or any(type(n) is not int or n < 0 for n in planted.values()):
            return Plan("缺少田间株数，暂停目标播种、出货和送礼。", uncertain=True)
        eligible = farm_growing.eligible(farm)
        result.uncertain = farm["community"].get("partial",False)
        for entries in groups.values():
            # 任选包优先背包已有、已种、最后选当季能成熟的品种。不推算星级。
            normal = [q for q in entries if not q["quality"]]
            result.protection.update(q["id"] for q in normal)
            def rank(q):
                ident = q["id"]
                want = q["count"] + target[ident] - total[ident]
                return (want > 0, want > planted.get(ident,0), ident not in eligible, max(want,0), ident)
            for q in sorted(normal,key=rank)[:entries[0]["choose"]]:
                target[q["id"]] += q["count"]
        for ident, n in target.items():
            left = n - total[ident] - planted.get(ident,0)
            if left > 0 and ident in eligible:
                result.crops[ident] = left
        result.detail = "按可见收集包筹备普通材料，星级和最终交付请亲自核对。"
        growing = {i:min(q-total[i],planted.get(i,0)) for i,q in target.items()
                   if q>total[i] and planted.get(i)}
        if growing:
            result.detail += " 已在田里 " + describe(growing) + "。"
        if result.crops:
            result.detail += " 扣除背包和在田株数，当季可补种 " + describe(result.crops) + "。"
        if farm["community"].get("currency"):
            result.detail += " 金库仍需捐款，留给房主处理。"
        if result.uncertain:
            result.detail += " 存在未核实条目，暂缓出货和送礼。"
    else:
        price, goods = _COST[project]
        target.update(goods)
        # 分账时只列出本次第一席的资金缺口，不合并不同钱包。
        balance = views[seats[0]]["worker"].get("gold")
        result.detail = f"原版筹备参考 {price:,} 金和{describe(goods)}。"
        if type(balance) is int:
            result.earn = balance < price
            result.detail += f" {seats[0].upper()} 还差 {max(0,price-balance):,} 金。"
    missing = target - total
    result.minerals = bool(missing.keys() & _MINERALS)
    if project == "copper" and missing:
        bars = missing["(O)334"]
        ore = max(0, 5*bars-total["(O)378"])
        coal = max(0, bars-total["(O)382"])
        result.minerals = bool(ore or coal)
        result.detail += (f" 若用普通熔炉，还需铜矿石×{ore}、煤炭×{coal}。" if result.minerals else
                          " 铜矿石和煤炭够用，请先安排熔炼。")
    if missing:
        result.detail += " " + scope + "合计仍缺 " + describe(dict(list(missing.items())[:8]))
        if len(missing)>8:
            result.detail += f" 等 {len(missing)} 种"
        result.detail += "。"
    elif target:
        result.detail += " " + scope + "已备齐目标普通材料。"
    left = target.copy()
    for s, stock in stocks.items():
        held = left & stock
        if held:
            result.reserved[s] = dict(held)
            left -= held
    if result.minerals:
        result.detail += " 缺矿材，有车费授权和合适装备时优先安排一趟短程。"
    return result
