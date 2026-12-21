"""星露谷派单台。后台线程请求操作或农活安排，Tk 主线程只处理界面。"""
from collections import defaultdict, deque
from dataclasses import dataclass
from queue import Empty, SimpleQueue
import threading
import time
import tkinter as tk
from tkinter import ttk

from farm_seats import SEATS as HELPERS


SEATS = {"p1": "房主", **HELPERS}
STRATEGIES = {"基本品种":"basic","估算收益":"profit","先用库存":"stock","补种收集包":"community"}
PRIORITIES = {"农活优先":"balanced","出货优先":"income","下矿优先":"mining","走访优先":"friends"}
GROUPS = {"craft": "工坊", "build": "建筑", "house": "改造", "delivery": "递物", "social": "家庭",
          "festival": "节庆", "game": "游戏", "passage": "开路"}
DELIVERY = {"waiting": "等待答复", "accepted": "收件人已收下", "declined": "已撤销或被拒收",
            "unknown": "递物结果未确认，请核对双方背包，勿重复发送"}
RECEIPTS = {"submitted": "请求已受理 · 效果待核实", "started": "操作进行中", "completed": "操作已完成",
            "rejected": "请求被拒绝", "blocked": "操作受阻", "cancelled": "已停止", "interrupted": "操作中断"}
GAME_PANELS = ("play", "entry", "arcade", "booth", "casino", "fair")
GAMES = {"AbigailGame": "草原之王", "MineCart": "祝尼魔赛车", "Darts": "飞镖", "CraneGame": "抓娃娃",
         "FishingGame": "展览会钓鱼", "TargetGame": "弹弓", "CalicoJack": "21 点", "Slots": "老虎机"}
PLACES = {"Farm": "农场", "FarmHouse": "农舍", "Beach": "海滩", "Town": "鹈鹕镇", "ScienceHouse": "木匠店",
          "BusStop": "巴士站", "Desert": "沙漠", "SkullCave": "骷髅洞穴入口",
          "Forest": "煤矿森林", "Submarine": "夜市潜艇", "BeachNightMarket": "夜市",
          "MermaidHouse": "美人鱼船", "DesertFestival": "沙漠节", "MovieTheater": "电影院",
          "Club": "赌场", "Saloon": "星之果实餐吧", "IslandSouthEastCave": "海盗湾"}
MENUS = {"TailoringMenu": "缝纫机", "ForgeMenu": "锻造台", "DyeMenu": "染缸",
         "CharacterCustomization": "选色或装扮", "CarpenterMenu": "木匠店",
         "Placement": "布局预览", "ShopMenu": "商店", "PendingProposalDialog": "等待答复",
         "NumberSelectionMenu": "选择数量", "DialogueBox": "对话", "ItemGrabMenu": "物品栏"}
BUILDINGS = {"Coop": "鸡舍", "Big Coop": "大鸡舍", "Deluxe Coop": "豪华鸡舍",
             "Barn": "畜棚", "Big Barn": "大畜棚", "Deluxe Barn": "豪华畜棚"}
FOREST, LEAF, MINT = "#304727", "#45692F", "#E2EECF"
PAGE, CARD, LINE = "#F1E3C7", "#FFFAEE", "#E4D4B6"
INK, MUTED, SUN, WARM = "#442F20", "#735E45", "#FFCF6B", "#FFE9B6"
WOOD = "#804824"
FONT = "Microsoft YaHei UI"


@dataclass(frozen=True)
class Advice:
    stage: str
    text: str
    until: float = 0
    plans: tuple = ()


@dataclass
class Daily:
    seats: tuple
    days: int
    options: dict
    save: str
    session: str
    models: bool = False
    expected: dict = None
    stop: threading.Event = None
    resume: bool = False

    def preview(self):
        import farm_daily
        if self.resume:
            return farm_daily.resume_preview()
        return farm_daily.preview(self.seats, **self.options)

    def run(self, report, report_event):
        import farm_daily
        if self.resume:
            return farm_daily.resume(self.expected, models=self.models, stop=self.stop,
                                     report=report, report_event=report_event)
        return farm_daily.run(self.seats, days=self.days, models=self.models, **self.options, expected=self.expected,
                              stop=self.stop, report=report, report_event=report_event)


@dataclass
class Trip:
    seat: str
    options: dict
    save: str
    session: str
    expected: dict = None
    stop: threading.Event = None

    def preview(self):
        import farm_expedition
        return farm_expedition.preview(self.seat, **self.options)

    def run(self, report):
        import farm_expedition
        return farm_expedition.run(self.seat, **self.options, expected=self.expected, stop=self.stop, report=report)

    def matches(self, grant, view):
        route = view.get("route") or {}
        price = grant.get("price")
        defaults = dict(store=False, meal=False, stairs=False)
        return (isinstance(grant.get("options"), dict)
                and defaults | grant["options"] == defaults | dict(seat=self.seat, **self.options)
                and grant.get("session") == self.session and grant.get("origin") == view.get("map")
                and grant.get("request") == (view.get("receipt") or {}).get("request")
                and grant.get("desert") == route.get("desert") in ("Desert", "DesertFestival")
                and type(price) is int and price == route.get("fare") and 0 <= price <= self.options["fare"]
                and type(route.get("limit")) is int and price <= route["limit"])


def festival_scene(view):
    state = (view.get("panels") or {}).get("festival") or {}
    return view.get("session"), view.get("map"), view.get("festival"), state.get("phase")


def place(name):
    return PLACES.get(name, name or "未知地点")


def order_lines(order):
    ticket = order.get("ticket") or {}
    aim, at = ticket.get("pot") or {}, ticket.get("at") or {}
    receipt = order.get("receipt") or {}
    seat = receipt.get("seat") or ticket.get("to") or "auto"
    who = "自动分配" if seat == "auto" else SEATS.get(seat, f"{seat.upper()}（未启用）")
    title = f"{who}  ·  {place(at.get('map'))} ({aim.get('x', '?')}, {aim.get('y', '?')})"
    if order.get("daily"):
        title += "  ·  每日"
    detail = receipt.get("text") or ("等待箱锁" if order.get("pending") else "等待接单或到场")
    return title, detail


def summary(group, data):
    """只摘游戏给出的当前状态，按钮的代价和目标一律沿用服务器原文。"""
    if not data:
        return ""
    rows = []
    if group == "delivery" and data.get("phase") in DELIVERY:
        phase = data["phase"]
        if phase == "unknown":
            return DELIVERY[phase]
        rows.append(DELIVERY[phase])
    if data.get("status"):
        rows.append(data["status"])
    if group == "casino" and {"coins", "spent", "remaining"} <= data.keys():
        rows.append(f"齐币余额 {data['coins']} · 已授权 {data['spent']} · 今日额度还剩 {data['remaining']}")
        if data.get("last"):
            rows.append(data["last"])
    elif group == "booth" and data.get("phase") == "Rewards":
        rows.extend(f"第 {p['slot']+1} 格 · {p['name']} ×{p['count']}" for p in data.get("prizes", []))
    elif group == "booth" and data.get("prizes"):
        columns = defaultdict(list)
        for item in data["prizes"]:
            columns[item['x']].append(item['y'])
        rows.append("奖品位置（X → Y）  " + "   ".join(
            f"{x} → {', '.join(map(str, sorted(ys)))}" for x, ys in sorted(columns.items())))
    elif group == "festival" and data.get("display"):
        rows.append("展台  " + "  ".join(f"{i+1} {obj['name'] if obj else '空'}"
                                           for i, obj in enumerate(data["display"])))
    elif group == "festival" and data.get("tiers"):
        tiers = []
        for tier in data["tiers"]:
            target = tier["target"]
            left = target - data["score"]
            state = "已发奖" if tier["claimed"] else "可领" if left <= 0 else f"还差 {left}"
            tiers.append(f"{target} 条{state}")
        rows.append(" · ".join(tiers))
    elif group == "craft":
        def item(i):
            return f"{i['name']} ×{i['count']}" if i else "空"

        if data.get("slots"):
            rows.append("槽位  " + "  /  ".join(item(i) for i in data["slots"]))
        if data.get("preview") or data.get("variable"):
            rows.append("预览  " + ("随机结果" if data.get("variable") else item(data["preview"])))
        if data.get("held"):
            rows.append("手持  " + item(data["held"]))
        stock = data.get("shardStock")
        if data.get("shards"):
            rows.append(f"需要火山晶石 ×{data['shards']}" + (f"  ·  背包剩余 ×{stock}" if stock is not None else ""))
        elif stock is not None:
            rows.append(f"背包剩余火山晶石 ×{stock}")
        if data.get("busy"):
            rows.append("正在制作，请等待完成")
        elif data.get("locked"):
            rows.append("松开 Shift 后可操作")
        if data.get("shirt") or data.get("pants"):
            rows.append("选色预览  " + "  /  ".join(c for c in (data.get("shirt"), data.get("pants")) if c))
        result = data.get("lastResult")
        if result:
            slot = result.get("slot")
            rows.append("上次收回  " + item(result) + (f"  ·  背包第 {slot + 1} 格" if slot is not None else ""))
        if data.get("materialStock"):
            names = {"(O)852": "龙牙", "(O)74": "五彩碎片", "(O)72": "钻石", "(O)848": "火山晶石"}
            for i in [result, *(data.get("slots") or []), *(data.get("inventory") or [])]:
                if i and i.get("id") and i.get("name"):
                    names[i["id"]] = i["name"]
            # 相同材料可占多个槽，但每项 count 都是背包总量。
            left = {i["id"]: i["count"] for i in data["materialStock"]}
            rows.append("上次配方余料（背包）  " + "、".join(f"{names.get(k, k)} ×{n}" for k, n in left.items()))
        for key, title in (("clothes", "当前穿戴"), ("lastDye", "上次染色")):
            clothes = data.get(key) or {}
            colors = []
            for part, name in (("shirt", "上衣"), ("pants", "裤子"), ("returned", "返还")):
                garment = clothes.get(part) or {}
                if garment.get("color"):
                    if part == "returned":
                        name += garment.get("name", "衣物")
                    colors.append(f"{name} {garment['color']}")
            if colors:
                rows.append(title + "  " + "  /  ".join(colors))
    elif group == "build":
        if data.get("busy"):
            rows.append("当前暂不能开工")
        buildings = {b["id"]: b for b in data.get("buildings", [])}
        for b in buildings.values():
            if b["state"] in ("started", "constructing", "completed"):
                status = {"started": f"升级中，剩 {b['days']} 天", "constructing": "施工中", "completed": "已完工"}
                rows.append(f"{BUILDINGS.get(b['type'], b['type'])} ({b['x']}, {b['y']}) · {status[b['state']]}")
        for q in data.get("quotes", []):
            if q.get("denied"):
                target = BUILDINGS.get(q["to"], q["to"])
                b = buildings.get(q["id"])
                location = f" ({b['x']}, {b['y']})" if b else ""
                rows.append(f"{target}{location}  ·  {q['cost']} 金，超出单笔上限")
                continue
            if q.get("affordable") or q.get("id") not in buildings:
                continue
            b = buildings[q["id"]]
            names = {"(O)388": "木材", "(O)390": "石头"}
            cost = [f"{q['cost']} 金"] + [f"{names.get(k, k)} ×{n}" for k, n in q["materials"].items()]
            rows.append(f"({b['x']}, {b['y']}) 材料或金额不足，需要" + "、".join(cost))
    elif group == "house":
        for entry in data.get("options", []):
            if entry.get("denied"):
                rows.append(f"{entry['name']}  ·  {entry['cost']} 金，超出单笔上限")
            for area in entry.get("areas", []):
                if area.get("blocked"):
                    rows.append(f"{entry['name']} · 区域 {area['index'] + 1}  {area['blocked']}")
    return "\n".join(rows)


def label(parent, text="", *, size=10, bold=False, fg=INK, **options):
    return tk.Label(parent, text=text, font=(FONT, size, "bold" if bold else "normal"),
                    bg=parent["bg"], fg=fg, anchor="w", justify="left", **options)


def button(parent, text, callback, bg=MINT, fg=FOREST, **options):
    return tk.Button(parent, text=text, command=callback, font=(FONT, 10, "bold"), cursor="hand2",
                     bg=bg, fg=fg, relief="flat", bd=0, highlightthickness=0, padx=11, pady=7,
                     activebackground=SUN, activeforeground=FOREST, disabledforeground=MUTED, **options)


def field_banner(parent):
    """新日程的空白页。按整数像素绘制，窗口变化时才重排。"""
    sky = tk.Canvas(parent, height=96, bg="#96D5E2", highlightthickness=0)
    sky.pack(fill="x", padx=15, pady=(12, 4))

    def paint(event):
        sky.delete("all")
        width = event.width // 3 + 1

        def block(x, y, w, h, color):
            sky.create_rectangle(3*x, 3*y, 3*(x+w), 3*(y+h), fill=color, outline="")

        block(0, 11, width, 6, "#C4E8DA")
        block(0, 15, width, 17, "#90BB57")
        block(0, 19, width, 13, "#BED965")
        for x, y in ((width//5, 3), (width//2, 6), (width-20, 3)):
            for dx, dy, w, h in ((-6, 2, 14, 1), (-4, 1, 10, 2), (-1, 0, 4, 1)):
                block(x+dx, y+dy, w, h, "#FFF9D8")
        for x in range(-10, width+18, 28):
            for row in range(7):
                block(x-2*row, 10+row, 8+row*4, 1, "#6FA584")
        for x in range(2, width+5, 11):
            for y in (18, 20):
                block(x, y, 11, 1, "#CA8747")
            block(x, 17, 2, 6, "#965935")
            block(x, 17, 2, 4, "#F7C16D")
        for x in (8, 17, width-27, width-11):
            block(x-1, 15, 3, 7, "#7D5630")
            for y, w in ((8, 2), (10, 4), (13, 5), (16, 4)):
                block(x-w, y, 2*w, 3, "#387044")
                block(x-w, y, w+1, 2, "#70A83D")
        x = width*2//3
        block(x-10, 12, 21, 11, "#773E2C")
        block(x-9, 13, 19, 9, "#DA6B37")
        for row in range(8):
            block(x-5-row, 5+row, 11+row*2, 1, "#843C2D")
            if row < 7:
                block(x-4-row, 5+row, 9+row*2, 1, "#EFA84F" if row < 2 else "#B94729")
        block(x-4, 15, 9, 8, "#FFE5AA")
        block(x-3, 16, 7, 7, "#73432C")
        block(x-1, 9, 3, 3, "#FFE5AA")
        for x in range(-4, width, 10):
            for y in (25, 30):
                block(x, y, 9, 2, "#AE6E3C")
                block(x, y, 9, 1, "#DC9650")
                block(x+2, y-2, 2, 2, "#497B33")
                block(x+4, y-3, 2, 3, "#65963B")
                block(x+4, y, 1, 1, "#FEE07B")

    sky.bind("<Configure>", paint)


class Scroll:
    def __init__(self, parent, width):
        frame = tk.Frame(parent, bg=CARD)
        frame.pack(fill="both", expand=True)
        bar = ttk.Scrollbar(frame)
        bar.pack(side="right", fill="y")
        self.canvas = tk.Canvas(frame, bg=CARD, highlightthickness=0, width=width, height=160,
                                yscrollcommand=bar.set)
        self.canvas.pack(side="left", expand=True, fill="both")
        bar.configure(command=self.canvas.yview)
        self.body = tk.Frame(self.canvas, bg=CARD)
        self.window = self.canvas.create_window(0, 0, anchor="nw", window=self.body, width=width)
        self.canvas.bind("<Configure>", self._resize)
        self.body.bind("<Configure>", lambda _: self._limits())
        self._content = None

    def _limits(self):
        box = self.canvas.bbox(self.window)
        if box:
            self.canvas.configure(scrollregion=(0, 0, box[2], max(box[3], self.canvas.winfo_height())))

    def _resize(self, event):
        self.canvas.itemconfigure(self.window, width=event.width)
        self._limits()

    def update(self, content, draw, reset=False):
        if self._content == content and not reset:
            return
        top = 0 if reset else max(0, self.canvas.canvasy(0))
        self._content = content
        for child in self.body.winfo_children():
            child.destroy()
        draw(self.body)
        self.canvas.update_idletasks()
        self._limits()
        self.canvas.yview_moveto(top / max(1, self.body.winfo_reqheight()))


def _worker(out, seat, generation, operation, fn, *args, **kwargs):
    try:
        value = fn(*args, **kwargs)
    except Exception as exc:
        out.put((seat, generation, operation, None, str(exc) or type(exc).__name__))
    else:
        out.put((seat, generation, operation, value, None))


class FarmPanel:
    def __init__(self, root, api):
        self.root, self.api = root, api
        self.queue = SimpleQueue()
        self.reading, self.sending, self.awaiting = set(), {}, set()
        self.session = None
        self.old_requests = deque(maxlen=64)
        self.last_receipt, self.notes = {}, {}
        self.fault = ""
        self.rows = []
        self.seat, self.group = "p1", ""
        self.view = self.choice = None
        self.advice = None
        self.daily, self.daily_note = None, ""
        self.daily_open = set()
        self.daily_reports, self.report_save, self.report_day = (), None, None
        self.daily_seats = {s: tk.BooleanVar(root) for s in ("p2", "p3", "p4") if s in SEATS}
        self.daily_days, self.daily_limit = tk.StringVar(root, "1"), tk.StringVar(root, "8")
        self.daily_relay, self.daily_pets = tk.BooleanVar(root), tk.BooleanVar(root)
        self.daily_refill, self.daily_sow = tk.BooleanVar(root), tk.BooleanVar(root)
        self.daily_gold = tk.StringVar(root, "0")
        self.daily_models = tk.BooleanVar(root)
        self.daily_pots, self.daily_free = tk.BooleanVar(root), tk.StringVar(root, "0")
        self.daily_explore = tk.BooleanVar(root)
        self.daily_recall = tk.BooleanVar(root)
        self.daily_together, self.daily_fish_along = tk.BooleanVar(root), tk.BooleanVar(root)
        self.daily_reserve_walk = tk.BooleanVar(root)
        self.daily_till = tk.BooleanVar(root)
        self.strategy = tk.StringVar(root, "基本品种")
        import farm_autonomy
        self.projects = {"关闭": None, **{v:k for k,v in farm_autonomy.PROJECTS.items()}}
        self.roles = {v:k for k,v in farm_autonomy.ROLES.items()}
        self.project = tk.StringVar(root, "关闭")
        self.daily_roles = {s:tk.StringVar(root, "机动") for s in self.daily_seats}
        self.priority = tk.StringVar(root, "农活优先")
        self.miner = tk.StringVar(root, "轮换")
        self.allowances = {k: tk.StringVar(root, "0") for k in ("ship", "visits", "gifts", "tickets")}
        self.daily_store, self.daily_meal = tk.BooleanVar(root), tk.BooleanVar(root)
        self.goal_text, self.goal_job = "", None
        for var in (*self.daily_seats.values(), self.daily_days, self.daily_limit, self.daily_till, self.strategy, self.project, *self.daily_roles.values(),
                    self.priority, self.miner, *self.allowances.values(), self.daily_store, self.daily_meal,
                    self.daily_relay, self.daily_pets, self.daily_refill, self.daily_sow, self.daily_gold, self.daily_models,
                    self.daily_pots, self.daily_free, self.daily_explore, self.daily_recall, self.daily_together, self.daily_fish_along,
                    self.daily_reserve_walk):
            var.trace_add("write", self._edit_daily)
        self.trip, self.trip_note = None, ""
        self.trip_fare, self.trip_mode = tk.StringVar(root, "0"), tk.StringVar(root, "delve")
        self.trip_store, self.trip_meal, self.trip_stairs = (tk.BooleanVar(root) for _ in range(3))
        for var in (self.trip_fare, self.trip_mode, self.trip_store, self.trip_meal, self.trip_stairs):
            var.trace_add("write", self._edit_trip)
        self.generation = 0
        self.next_read = self.updated = 0
        self.message = tk.StringVar(root)
        root.title("自在法  ·  星露谷派单台")
        root.geometry("980x690")
        root.minsize(840, 530)
        root.configure(bg=PAGE)
        root.protocol("WM_DELETE_WINDOW", self.close)
        root.bind("<Escape>", lambda _: self.cancel())
        root.bind("<MouseWheel>", self._wheel)
        self._layout()
        self._display(reset=True)
        self._pump()

    def _layout(self):
        top = tk.Frame(self.root, bg=FOREST, padx=18, pady=10)
        top.pack(fill="x")
        icon = tk.Canvas(top, width=32, height=34, bg=FOREST, highlightthickness=0)
        icon.pack(side="left", padx=(0, 12))
        for x, y, w, h, color in [(6, 27, 20, 3, "#DE8B42"), (3, 23, 26, 4, SUN), (14, 10, 4, 13, "#B6D97F"),
                                   (3, 8, 8, 6, "#91BE54"), (7, 12, 8, 5, "#91BE54"),
                                   (18, 8, 8, 6, "#D2EDAF"), (22, 4, 8, 6, "#D2EDAF")]:
            icon.create_rectangle(x, y, x+w, y+h, fill=color, outline="")
        label(top, "星露谷派单台", bold=True, size=16, fg=CARD).pack(side="left")
        label(top, "自在法", size=10, fg=MINT).pack(side="left", padx=12)
        self.connection = label(top, fg=SUN, bold=True)
        self.connection.pack(side="right")
        self.clock = label(top, fg=CARD, size=13, bold=True)
        self.clock.pack(side="right", padx=15)
        self.save = label(top, fg=MINT, size=9)
        self.save.pack(side="right")
        tk.Frame(self.root, bg="#B27437", height=3).pack(fill="x")

        select = tk.Frame(self.root, bg=PAGE)
        select.pack(fill="x", padx=14, pady=8)
        self.seats = {}
        for index, (seat, name) in enumerate(SEATS.items()):
            select.grid_columnconfigure(index, weight=1, uniform="seat")
            tab = button(select, f"{seat.upper()}   {name}", lambda s=seat: self.switch(s))
            tab.grid(row=0, column=index, sticky="ew", padx=(0, 5))
            tab.bind("<Configure>", lambda e: e.widget.configure(wraplength=max(80, e.width-30)))
            self.seats[seat] = tab
        button(select, "刷新", self.refresh, CARD).grid(row=0, column=len(SEATS))
        self.location = label(select, bold=True)
        self.location.grid(row=1, column=0, columnspan=len(SEATS)+1, sticky="w", pady=(5,0))

        bar = tk.Frame(self.root, bg=CARD, padx=16, pady=9)
        bar.pack(side="bottom", fill="x")
        self.accept = button(bar, "确认执行", self.confirm, LEAF, CARD)
        self.accept.pack(side="right", padx=(8, 0))
        self.reject = button(bar, "取消", self.cancel, PAGE)
        self.reject.pack(side="right")
        self.stop_daily = button(bar, "停止农活", lambda: self._stop_job(self.daily), SUN)
        self.stop_trip = button(bar, "停止出行", lambda: self._stop_job(self.trip), SUN)
        feedback = tk.Frame(bar, bg=CARD)
        feedback.pack(fill="x", expand=True)
        self.caption = label(feedback, bold=True, fg=LEAF)
        self.caption.pack(fill="x")
        note = label(feedback, textvariable=self.message, wraplength=580, pady=3)
        note.pack(fill="x")
        feedback.bind("<Configure>", lambda e: note.configure(wraplength=max(230, e.width-8)))

        center = tk.Frame(self.root, bg=PAGE)
        center.pack(fill="both", expand=True, padx=14, pady=(0, 10))
        sidebar = tk.Frame(center, bg=CARD)
        sidebar.pack(side="left", fill="y", padx=(0, 10))
        self.chest = chest = tk.Frame(sidebar, bg=MINT, padx=14, pady=13)
        chest.pack(fill="x")
        label(chest, "共享鱼饵箱", size=12, bold=True).pack(fill="x")
        self.chest_origin = label(chest, fg=MUTED, size=9, pady=3)
        self.chest_origin.pack(fill="x")
        self.quantities = []
        for col in ("库存", "保留", "可用"):
            block = tk.Frame(chest, bg=MINT)
            block.pack(side="left", fill="x", expand=True)
            value = label(block, "—", size=16, fg=LEAF, bold=True)
            value.pack(anchor="w")
            label(block, col, size=9, fg=MUTED).pack(anchor="w")
            self.quantities.append(value)
        self.orders_heading = label(sidebar, bold=True, size=11, fg=WOOD, padx=12, pady=8)
        self.orders_heading.pack(fill="x")
        self.orders = Scroll(sidebar, 262)

        work = tk.Frame(center, bg=CARD)
        work.pack(fill="both", expand=True)
        self.filters = {}
        tabs = tk.Frame(work, bg=CARD)
        tabs.pack(fill="x", padx=9, pady=8)
        for key, title in {"": "全部", **GROUPS, "daily": "农活", "trip": "出行"}.items():
            control = button(tabs, title, lambda g=key: self.filter(g))
            control.configure(padx=3)
            control.pack(side="left", fill="x", expand=True, padx=(0, 3))
            self.filters[key] = control
        self.daily_status = label(work, bold=True, size=9, padx=10, pady=6, wraplength=420)
        self.daily_status.bind("<Configure>", lambda e: e.widget.configure(wraplength=max(210, e.width-24)))
        self.actions = Scroll(work, 550)

    def _wheel(self, event):
        for pane in (self.orders, self.actions):
            if str(event.widget).startswith(str(pane.canvas)):
                pane.canvas.yview_scroll(-int(event.delta / 120), "units")
                break

    def close(self):
        for job in (self.daily, self.trip):
            if job and job.stop:
                job.stop.set()
        self.root.after_cancel(self.timer)
        self.root.destroy()

    def _start(self, op, fn, *args, **kwargs):
        threading.Thread(target=_worker, daemon=True,
                         args=(self.queue, self.seat, self.generation, op, fn, *args), kwargs=kwargs).start()

    def refresh(self):
        if self.seat in self.reading or self.seat in self.sending:
            return
        self.reading.add(self.seat)
        self.next_read = time.monotonic() + (.3 if self.view and (self.view.get("minigame") or self.view.get("busy")) else 1)
        self._start("read", self.api.list_actions, self.seat)

    def _pump(self):
        while True:
            try:
                seat, generation, op, result, error = self.queue.get_nowait()
            except Empty:
                break
            if isinstance(op, tuple):
                if op[0] == "goals":
                    if self.goal_job is op[1] and generation == self.generation and seat == self.seat:
                        self.goal_job = None
                        self.goal_text = error or result
                        self._display()
                elif isinstance(op[1], Trip):
                    self._trip_result(*op, result, error)
                else:
                    self._daily_result(*op, result, error)
            elif isinstance(op, Advice):
                # 建议请求与操作、读帧分开。取消、切席后，即便旧请求最后到达也不复用。
                if op is self.advice and seat == self.seat and generation == self.generation:
                    self._advice_result(result, error)
            elif op == "send":
                session, expected_op = self.sending.pop(seat)
                if session != self.session:
                    continue
                self.awaiting.add(seat)
                if error:
                    self.notes[seat] = error
                elif result.get("op") == expected_op or result.get("phase") == "rejected" and not result.get("op"):
                    self._record_receipt(seat, result)
                else:
                    self.notes[seat] = "操作回执不符，请核对本席，勿重复提交。"
                if seat == self.seat:
                    self.next_read = 0
                    self._display()
            else:
                self.reading.discard(seat)
                if seat != self.seat or generation != self.generation:
                    continue
                if error:
                    self._offline(error)
                else:
                    self._incoming(result)
        now = time.monotonic()
        if self.view and now-self.updated > 4 and self.seat not in self.sending:
            self._offline("连接超时，已停止派单，正在重连")
        if self.advice and self.advice.until and now >= self.advice.until:
            self.advice = Advice("notice", "本次建议已过期，请按当前场景重新获取")
            self._display()
        if now >= self.next_read:
            self.refresh()
        self.timer = self.root.after(55, self._pump)

    def _offline(self, reason):
        self.fault = reason
        self.view = self.choice = self.advice = None
        self._discard_pending()
        if self.trip and self.trip.stop and self.trip.seat == self.seat:
            self.trip.stop.set()
        self._display()

    def _record_receipt(self, seat, receipt):
        if not receipt or not receipt.get("request"):
            return
        request = receipt["request"]
        if (seat, request) in self.old_requests:
            return
        old = self.last_receipt.get(seat)
        if old and old["request"] == request:
            # 同一请求会从受理进入执行和终态。迟到的执行中回执不能覆盖终态。
            if (old.get("op") != receipt.get("op") or old.get("phase") not in ("submitted", "started")
                    or receipt.get("phase") in ("submitted", old.get("phase"))):
                return
        elif old:
            self.old_requests.append((seat, old["request"]))
        self.last_receipt[seat] = dict(receipt)
        self.notes.pop(seat, None)

    def _incoming(self, snapshot):
        if snapshot.get("seat", self.seat) != self.seat:
            self._offline("分屏身份已变化，请核对所选席位。")
            return
        if self.session != snapshot.get("session"):
            self.session = snapshot.get("session")
            self.old_requests.extend((s, r["request"]) for s, r in self.last_receipt.items())
            self.last_receipt.clear()
            self.notes.clear()
            self.awaiting.clear()
        previous = self.view or {}
        self.fault = ""
        # 游戏回执所在帧会清空所有按钮。保留上一帧已禁用的列表一帧，避免滚回开头。
        receipt_frame = self.seat in self.awaiting and not snapshot["buttons"]
        self.awaiting.discard(self.seat)
        self.updated = time.monotonic()
        self.view = snapshot
        if self.report_save and snapshot.get("save") != self.report_save:
            self.daily_reports, self.report_save, self.report_day = (), None, None
            self.daily_note = ""
        if self.daily:
            if self.daily.stop:
                # 正常换日也会更换 session。跨日授权由 farm_daily 核对。
                if snapshot.get("save") and snapshot["save"] != self.daily.save:
                    self.daily.stop.set()
            elif (snapshot.get("session") != self.daily.session or snapshot.get("save") != self.daily.save
                  or snapshot.get("paused")):
                self._discard_pending()
        changed = any(snapshot.get(k) != previous.get(k) for k in ("session", "name", "map", "save", "menu", "minigame"))
        if self.trip:
            if self.trip.stop:
                if snapshot.get("save") != self.trip.save or snapshot.get("session") != self.trip.session or snapshot.get("paused"):
                    self.trip.stop.set()
            elif (changed or not self._can_trip() or snapshot.get("route") != previous.get("route")
                  or snapshot.get("receipt") != previous.get("receipt")):
                self._discard_pending()
        if self.advice and (changed or snapshot.get("paused") or festival_scene(snapshot) != festival_scene(previous)
                            or any(snapshot.get(k) != previous.get(k) for k in ("busy", "stopped", "buttons"))):
            self.advice = None
        if self.choice and (changed or not self._valid(self.choice)):
            self.choice = None
            self.notes[self.seat] = "选项已变化，本次未发送。请重新选择"
        self._record_receipt(self.seat, snapshot.get("receipt"))
        # 房主过图或打开菜单时，保留正在回看的农活记录和阅读位置。
        browsing = self.group == "daily" and bool(self.daily_reports)
        self._display(reset=changed and not browsing, hold_actions=receipt_frame and not changed)

    def switch(self, seat, *, group=""):
        if seat not in self.seats or (seat == self.seat and not group):
            return
        self.seat = seat
        self.generation += 1
        self.choice = self.view = self.advice = None
        self._discard_pending()
        self.fault = ""
        self.group = group
        self._display(reset=True)
        self.next_read = 0
        self.refresh()

    def filter(self, group):
        self.group = group
        self.choice = self.advice = None
        self._discard_pending()
        self._display(reset=True)

    def _discard_pending(self):
        self.goal_text, self.goal_job = "", None
        if self.daily and not self.daily.stop:
            self.daily, self.daily_note = None, ""
        if self.trip and not self.trip.stop:
            self.trip, self.trip_note = None, ""

    def _edit_daily(self, key, *_):
        if key == str(self.daily_together) and not self.daily_together.get():
            self.daily_fish_along.set(False)
            self.daily_reserve_walk.set(False)
        for option in (self.daily_fish_along, self.daily_reserve_walk):
            if key == str(option) and option.get() and not self.daily_together.get():
                self.daily_together.set(True)
        if key == str(self.strategy) and self.strategy.get() == "补种收集包":
            self.project.set("社区中心")
        if key == str(self.project) and self.strategy.get() == "补种收集包" and self.project.get() != "社区中心":
            self.daily_sow.set(False)
        if key == str(self.daily_sow) and not self.daily_sow.get():
            self.daily_gold.set("0")
            self.strategy.set("基本品种")
        if key == str(self.allowances["tickets"]) and self.allowances["tickets"].get() == "0":
            self.miner.set("轮换")
            self.daily_store.set(False)
            self.daily_meal.set(False)
        if self.group == "daily" and not (self.daily and self.daily.stop):
            self.daily, self.daily_note = None, ""
            self._display()

    def _daily_settings(self):
        seats = tuple(s for s, var in self.daily_seats.items() if var.get())
        values = self.daily_days.get(), self.daily_limit.get()
        amount = self.daily_gold.get()
        free = self.daily_free.get()
        if not free.isdecimal() or len(free) > 2 or int(free) > 64:
            return None
        if (not all(v.isdecimal() and len(v) <= 2 for v in values)
                or not amount.isdecimal() or len(amount) > 4 or (int(amount) and not self.daily_sow.get())):
            return None
        days, limit = map(int, values)
        if seats and 1 <= days <= 28 and 1 <= limit <= 64:
            opts = dict(limit=limit, relay=self.daily_relay.get(), pets=self.daily_pets.get(),
                        refill=self.daily_refill.get(), sow=self.daily_sow.get(), gold=int(amount))
            if self.daily_pots.get():
                opts["pots"] = True
            if self.daily_together.get():
                opts["together"] = True
                if self.daily_reserve_walk.get():
                    opts["reserve_walk"] = True
                if self.daily_fish_along.get():
                    opts["fish_along"] = True
            if int(free):
                opts["free"] = int(free)
            if self.daily_recall.get():
                if not int(free):
                    return None
                opts["recall"] = True
            if self.daily_explore.get():
                if len(seats) < 2 or not int(free):
                    return None
                opts["explore"] = True
            if self.daily_till.get():
                opts["till"] = True
            if self.daily_sow.get() and self.strategy.get() != "基本品种":
                opts["strategy"] = STRATEGIES[self.strategy.get()]
            if any(not v.get().isdecimal() or len(v.get()) > 5 for v in self.allowances.values()):
                return None
            import farm_life
            try:
                if project := self.projects[self.project.get()]:
                    opts["autonomy"] = dict(project=project,roles={s:self.roles[self.daily_roles[s].get()] for s in seats})
                amounts = {k: int(v.get()) for k,v in self.allowances.items()}
                life = farm_life.settings(dict(**amounts, goal=PRIORITIES[self.priority.get()],
                    miner="auto" if self.miner.get()=="轮换" else self.miner.get().lower(),
                    store=self.daily_store.get(), meal=self.daily_meal.get()), seats)
            except (ValueError, KeyError):
                return None
            if life:
                opts["life"] = life
            return seats, days, opts

    def _can_schedule(self):
        return bool(self.view and self.view.get("session") and self.view.get("save")
                    and not self.view.get("paused") and time.monotonic()-self.updated <= 4
                    and not self.sending and self.seat not in self.awaiting)

    def _can_daily(self):
        return self.group == "daily" and not self.trip and self._can_schedule()

    def _preview_daily(self, resume=False):
        settings = ((), 0, {}) if resume else self._daily_settings()
        if self.daily or not settings or not self._can_daily():
            return
        self.daily_reports, self.report_save, self.report_day = (), self.view["save"], None
        self.daily = Daily(*settings, self.view["save"], self.view["session"],
                           models=self.daily_models.get(), resume=resume)
        self.goal_text = ""
        self.daily_note = "正在读取农场状态…"
        self._start(("preview", self.daily), self.daily.preview)
        self._display(reset=True)

    def _run_daily(self):
        job = self.daily
        if not job or job.stop or not job.expected:
            return
        if (not self._can_daily() or not job.resume and (job.seats, job.days, job.options) != self._daily_settings()
                or job.models != self.daily_models.get() or job.save != self.view["save"] or job.session != self.view["session"]):
            self.cancel()
            return
        self.daily_note = "正在启动农活…"
        self._launch(job, self.stop_daily)

    def _launch(self, job, stop_button):
        job.stop = threading.Event()
        stop_button.configure(state="normal")
        stop_button.pack(side="right", before=self.reject, padx=8)
        out = self.queue
        def report(text):
            out.put((None, None, ("progress", job), text, None))

        def report_event(event):
            out.put((None, None, ("event", job), event, None))

        if isinstance(job, Daily):
            self._start(("done", job), job.run, report, report_event)
        else:
            self._start(("done", job), job.run, report)
        self._display()

    def _stop_job(self, job):
        if job and job.stop:
            job.stop.set()
            self._display()

    def _daily_result(self, stage, job, result, error):
        # 切页也能停止已启动的农活，但取消或修改后迟到的预览必须丢弃。
        if self.daily is not job:
            return
        if stage == "preview" and not error:
            if not self._can_daily():
                self._discard_pending()
            elif (isinstance(result, dict) and result.get("id") and result.get("session") == job.session
                  and type(result.get("day")) is int and result["day"] >= 0
                  and isinstance(result.get("text"), str) and result["text"].strip()):
                job.expected = result
                self.daily_note = result["text"]
            else:
                error = "农活预览不完整，请重新预览"
        elif stage == "progress" and self.report_save == job.save:
            self.daily_note = result
        elif stage == "event":
            expected = job.expected or {}
            options = expected.get("options", {}) if job.resume else job.options
            start = expected.get("day")
            days = expected.get("days") if job.resume else job.days
            allowed = {"cooperation"}
            if options.get("autonomy"):
                allowed.update(("morning", "evening"))
            if options.get("explore"):
                allowed.add("outing")
            if (not job.stop or self.report_save != job.save
                    or not isinstance(result, dict) or not isinstance(result.get("kind"), str)
                    or result["kind"] not in allowed or type(start) is not int or start < 0
                    or type(days) is not int or not 1 <= days <= 28
                    or type(result.get("day")) is not int or not start <= result["day"] < start + days
                    or not all(isinstance(result.get(k), str) and result[k].strip() for k in ("title", "body"))):
                return
            # 每天每类只留最新一版，日期范围已经限制在本轮最多 28 天内。
            key = result["day"], result["kind"]
            earlier = (r for r in self.daily_reports if r[0] != key)
            self.daily_reports = ((key, result["title"], result["body"]), *earlier)
        if error or stage == "done":
            self.stop_daily.pack_forget()
            if job.stop:
                self.daily_gold.set("0")
                self.daily_free.set("0")
                self.daily_explore.set(False)
                self.daily_recall.set(False)
                self.daily_together.set(False)
                self.daily_fish_along.set(False)
                self.daily_reserve_walk.set(False)
                self.daily_pots.set(False)
                for var in self.allowances.values():
                    var.set("0")
                self.daily_till.set(False)
            if job.models:
                self.daily_models.set(False)
            self.daily = None
            self.daily_note = (error or result) if self.report_save == job.save else ""
        self._display()

    def _edit_trip(self, *_):
        if self.trip_mode.get() != "expedition" and self.trip_stairs.get():
            self.trip_stairs.set(False)
        if self.group == "trip" and not (self.trip and self.trip.stop):
            self.trip, self.trip_note = None, ""
            self._display()

    def _trip_settings(self):
        fare, mode = self.trip_fare.get(), self.trip_mode.get()
        if fare.isdecimal() and len(fare) <= 3 and int(fare) <= 500 and mode in ("delve", "guard", "expedition"):
            extras = {k: True for k,v in (("store",self.trip_store), ("meal",self.trip_meal),
                      ("stairs",self.trip_stairs)) if v.get()}
            return dict(fare=int(fare), mode=mode, **extras)

    def _can_trip(self):
        return bool(self.group == "trip" and not self.daily and self.seat in self.daily_seats and self._can_schedule()
                    and self.view.get("name") == SEATS[self.seat] and (self.view.get("route") or {}).get("ready") is True
                    and not any(self.view.get(k) for k in ("busy", "menu", "minigame", "festival")))

    def _preview_trip(self):
        settings = self._trip_settings()
        if self.trip or not settings or not self._can_trip():
            return
        self.trip = Trip(self.seat, settings, self.view["save"], self.view["session"])
        self.trip_note = "正在核对车票、装备和出发地点…"
        self._start(("preview", self.trip), self.trip.preview)
        self._display()

    def _run_trip(self):
        job = self.trip
        if not job or job.stop or not job.expected:
            return
        if (not self._can_trip() or job.seat != self.seat or job.options != self._trip_settings()
                or job.save != self.view["save"] or job.session != self.view["session"]
                or not job.matches(job.expected, self.view)):
            self.cancel()
            return
        self.trip_note = "正在启动出行…"
        self._launch(job, self.stop_trip)

    def _trip_result(self, stage, job, result, error):
        if self.trip is not job:
            return
        if stage == "preview" and not error:
            if not self._can_trip():
                self._discard_pending()
            elif (isinstance(result, dict) and result.get("id") and type(result.get("day")) is int
                  and isinstance(result.get("text"), str) and result["text"].strip() and job.matches(result, self.view)):
                job.expected = result
                self.trip_note = result["text"]
            else:
                error = "出行预览不完整或路线已变化，请重新预览"
        elif stage == "progress":
            self.trip_note = result
        if error or stage == "done":
            self.stop_trip.pack_forget()
            if job.stop:
                self.trip_fare.set("0")
                for var in (self.trip_store, self.trip_meal, self.trip_stairs):
                    var.set(False)
            self.trip = None
            self.trip_note = f"{job.seat.upper()} · {error or result}"
            self.notes[job.seat] = self.trip_note
        self._display()

    def _can_plan(self):
        return bool(self.group == "festival" and self.view and self.view.get("session") and self.view.get("map")
                    and not self.view.get("paused") and self.seat not in self.sending and self.seat not in self.awaiting
                    and time.monotonic() - self.updated <= 4)

    def _model_notice(self):
        if not self._can_plan():
            return
        self.choice = None
        self.advice = Advice("consent", "仅向同场各席已配置的模型发送该席精简的节庆选项、同场助手人数和必要数值。"
                             "角色名和存档名留在本机。模型可能在远端，调用可能计费。"
                             "只询问这一轮，不会执行操作。", time.monotonic()+30)
        self._display()

    def _request_plan(self, consent=None):
        now = time.monotonic()
        if not self._can_plan() or self.advice and self.advice.stage == "pending":
            return
        if consent is not None and (consent is not self.advice or consent.stage != "consent" or now >= consent.until):
            return
        self.choice = None
        text = "正在询问模型。取消只会忽略结果，无法撤回已发出的请求。" if consent else "正在读取各席的节庆选项"
        self.advice = Advice("pending", text, now+90)
        self._start(self.advice, self.api.plan_festival, self.seat, use_models=consent is not None)
        self._display()

    def _advice_result(self, result, error):
        now = time.monotonic()
        if not self._can_plan() or now >= self.advice.until:
            self.advice = None
        elif error:
            self.advice = Advice("notice", "本次未能取得建议，请核对场地和连接后重试")
        elif tuple(result.get(k) for k in ("session", "map", "festival", "phase")) != festival_scene(self.view):
            self.advice = Advice("notice", "节庆场景已变化，请重新获取建议")
        else:
            plans = tuple(row for row in result["plans"] if row["seat"] in self.seats and row["seat"] != "p1")
            self.advice = Advice("ready", result["status"], now+30, plans)
        self._display()

    def _review_seat(self, advice, seat):
        if advice is not self.advice or not self._can_plan() or time.monotonic() >= advice.until:
            return
        # 包括查看本席在内，一律重新读取。建议不带入选择或提交路径。
        self.switch(seat, group="festival")

    def _valid(self, button_data):
        return bool(not button_data["op"].startswith(("trip.", "ship.")) and self.view and self.view.get("paused") is False
                    and self.view.get("session") and (button_data["op"] != "play.stop" or
                    button_data.get("target") and button_data["target"] == self.view.get("activeRequest"))
                    and self.seat not in self.sending
                    and (not self._running() or button_data["op"] == "play.stop")
                    and self.seat not in self.awaiting
                    and button_data in self.view["buttons"] and time.monotonic()-self.updated <= 4)

    def _running(self):
        return bool(self.daily and self.daily.stop or self.trip and self.trip.stop)

    def choose(self, action):
        if self._valid(action):
            self.advice = None
            self.choice = action
            if action["op"] == "play.stop":
                self.confirm()
                return
            self._display()

    def cancel(self):
        self.choice = self.advice = None
        self._discard_pending()
        self._display()

    def confirm(self):
        if self.group == "daily":
            self._run_daily()
            return
        if self.group == "trip":
            self._run_trip()
            return
        if not self.choice or not self._valid(self.choice):
            self.cancel()
            return
        ident = self.choice["id"]
        self.sending[self.seat] = self.view["session"], self.choice["op"]
        self.choice = None
        self.generation += 1
        self._display()
        self._start("send", self.api.submit, self.seat, ident, confirmed=True)

    def _feedback(self):
        if self.choice:
            title, note = "等待玩家确认", f"{self.view['name']}  ·  {self.choice['label']}"
        elif self.seat in self.sending:
            title, note = "等待游戏回执", "请求已发送，请勿重复操作"
            if self.view and (self.view.get("minigame") or self.group in ("festival", "game", "passage") or
                              any((self.view.get("panels") or {}).get(k) for k in ("entry","arcade","festival"))):
                note = "请在 7 秒内切回游戏，超时会取消。已开始的输入在失焦时停止"
        elif self.view and self.view.get("paused"):
            title, note = "派单已暂停", "在房主分屏按 Ctrl + Shift + F9 恢复"
        elif not self.view:
            title, note = "连接提示", self.fault or "正在读取游戏状态"
        elif self._running():
            title = "出行中" if self.trip else "农活中"
            note = "请先停止当前安排。分屏下停手后怪物仍会攻击。" if self.trip else "请先停止农活再派发其他操作。"
        elif self.seat in self.last_receipt and self.seat not in self.notes:
            receipt = self.last_receipt[self.seat]
            phase = receipt.get("phase")
            if phase not in RECEIPTS or not receipt.get("op") and phase != "rejected":
                title, note = "结果未确认", "请核对本席游戏状态，勿重复提交。"
            else:
                title, note = RECEIPTS[phase], receipt.get("result") or ""
                if phase == "started" and self.view.get("activeRequest") != receipt["request"]:
                    title = "操作已启动 · 效果待核实"
        else:
            title, note = "最近回执", self.notes.get(self.seat, "选择一项操作，核对角色和代价后确认")
        self.caption.configure(text=title, fg="#9A5A15" if self.choice else LEAF)
        self.message.set(note)
        self.accept.configure(text="确认执行", state="normal" if self.choice else "disabled")
        self.reject.configure(state="normal" if self.choice or self.advice else "disabled")
        self.accept.configure(bg=LEAF if self.choice else LINE)
        for row, widget in self.rows:
            widget.configure(bg=WARM if row == self.choice else PAGE)

    def _display(self, reset=False, hold_actions=False):
        data = self.view or {}
        paused = data.get("paused")
        self.connection.configure(text="●  派单暂停" if paused else "●  已连接" if data else "○  等待连接",
                                  fg="#DEF0B8" if data and not paused else SUN)
        t = data.get("time")
        self.clock.configure(text=f"{t//100:02d}:{t%100:02d}" if isinstance(t, int) else "")
        self.save.configure(text=(data.get("save") or "")[:30])
        where = place(data.get("map"))
        menu = MENUS.get(data.get("menu"), data.get("menu") or "场景")
        if data.get("minigame"):
            menu = GAMES.get(data["minigame"], data["minigame"])
        self.location.configure(text=f"{data.get('name')}  ·  {where}  /  {menu}" if data else "")
        for name, control in self.seats.items():
            control.configure(bg=LEAF if name == self.seat else CARD, fg=CARD if name == self.seat else MUTED)
        for name, control in self.filters.items():
            control.configure(bg=MINT if name == self.group else CARD, fg=LEAF if name == self.group else MUTED)
        box = data.get("baitChest") or {}
        origin = f"{place(box.get('map'))} ({box.get('x')}, {box.get('y')})" if box else (
            "房主靠近普通箱，指向后按 F9" if data else "等待游戏数据")
        self.chest_origin.configure(text=origin)
        for field, widget in zip(("stock", "keep", "available"), self.quantities):
            widget.configure(text=box.get(field, "—"))
        if self.daily and self.daily.stop and self.daily.stop.is_set():
            self.stop_daily.configure(state="disabled")
        if self.trip and self.trip.stop and self.trip.stop.is_set():
            self.stop_trip.configure(state="disabled")
        if self.group == "daily":
            self._display_daily(reset)
            return
        self.daily_status.pack_forget()
        if self.group == "trip":
            self._display_trip(reset)
            return
        if self.group == "festival":
            self.chest.pack_forget()
            self.orders_heading.configure(text="分工建议")
            self.orders.update(("festival", self.advice, self._can_plan()), self._draw_advice, reset)
        else:
            if not self.chest.winfo_manager():
                self.chest.pack(fill="x", before=self.orders_heading)
            orders = [order_lines(o) for o in data.get("orders") or []]
            self.orders_heading.configure(text=f"蟹笼工单  ·  {len(orders)}")
            self.orders.update(orders, lambda frame: self._draw_orders(frame, orders), reset)
        groups = defaultdict(list)
        for row in data.get("buttons", []):
            kind = row["op"].partition(".")[0]
            if kind in ("trip", "ship"):
                continue
            key = "game" if kind in GAME_PANELS else kind
            if kind == "play" and self.group in ("festival", "passage"):
                key = self.group
            groups[key].append(row)
        sections = []
        panels = data.get("panels") or {}
        for group in ([self.group] if self.group else GROUPS):
            state = panels.get(group) or {}
            text = summary(group, state)
            if group == "game":
                text = "\n".join(filter(None, [*(summary(k, panels.get(k)) for k in GAME_PANELS), data.get("stopped")]))
            if group == "passage" and self.group:
                text = text or "选一名已到农场的助手。先查看路线，核对障碍和工具后再确认开路。"
                if data.get("stopped"):
                    text += "\n" + data["stopped"]
            if group == "festival" and self.group and text and not data.get("minigame"):
                assistance = summary("play", panels.get("play")) if data.get("busy") else data.get("stopped")
                if assistance:
                    text += "\n" + assistance
            if group == "festival" and data.get("festival") and not text:
                text = f"当前节庆 {data['festival']['id']} · 可用终端查询节庆操作"
            if group in ("festival","game") and self.group and not text:
                text = "先进入节庆场地再操作" if group == "festival" else "请先与机器或摊位互动。确认后请在 7 秒内切回游戏"
            denied = group == "house" and any(entry.get("denied") for entry in state.get("options", []))
            visible = (state.get("phase") in DELIVERY if group == "delivery" else
                       group in ("craft", "build", "game", "festival") or state.get("pending") or state.get("phase"))
            if groups[group] or self.group or denied or text and visible:
                sections.append((group, text, groups[group]))
        disabled = paused or self.seat in self.sending or self.seat in self.awaiting
        if not hold_actions:
            self.actions.update((sections, disabled, bool(data), self._running()),
                                lambda f: self._draw_actions(f, sections, disabled), reset)
        self._feedback()

    def _display_daily(self, reset):
        self.rows.clear()
        self.chest.pack_forget()
        self.orders_heading.configure(text="农活助手  ·  选择本轮成员")
        job = self.daily
        running = bool(job and job.stop)
        settings = self._daily_settings()
        available = self._can_daily()
        ready = available and job and (job.resume or settings) and job.expected and not running
        self.orders.update(("daily", running), self._draw_daily_options)
        self._daily_summary()
        self.seed_budget.configure(state="normal" if self.daily_sow.get() and not running else "disabled")
        self.seed_choice.configure(state="readonly" if self.daily_sow.get() and not running else "disabled")
        for s, field in self.role_fields.items():
            field.configure(state="readonly" if not running and self.project.get() != "关闭"
                            and self.daily_seats[s].get() else "disabled")
        self.goal_button.configure(state="normal" if available and not job and self.goal_job is None else "disabled")
        self.ledger_button.configure(state="normal" if not job and not self.goal_job else "disabled")
        self.resume_button.configure(state="normal" if available and not job and not self.goal_job else "disabled")
        can_preview = bool(available and settings and not job)
        self.preview_button.configure(state="normal" if can_preview else "disabled", bg=LEAF if can_preview else LINE)
        if running:
            title = "正在停止农活" if job.stop.is_set() else "农活进行中"
            note = "确认后请在 7 秒内切回游戏，失焦会停止。已提交的动作仍可能完成，分屏停手后怪物仍会攻击。"
        elif ready:
            title, note = "请核对农活安排", "确认后请在 7 秒内切回游戏，失焦会停止。"
        elif self.trip:
            title, note = "正在出行", "请先停止出行。分屏下停手后怪物仍会攻击。"
        elif not available:
            title, note = "暂不能安排农活", self.fault or "请先连接农场并恢复派单。"
        elif not settings:
            title, note = "设置农活", "请选择助手。天数 1–28，每席 1–64 项，送礼数不超过走访数。下矿须选本轮助手并设车费。"
            free = self.daily_free.get()
            if self.daily_explore.get() and (sum(v.get() for v in self.daily_seats.values()) < 2
                    or not free.isdecimal() or len(free) > 2 or not 1 <= int(free) <= 64):
                note = "结伴出游至少需要两位助手。请将「空闲问模型（次）」设为 1–64，可能计费。"
            elif self.daily_recall.get() and (not free.isdecimal() or len(free)>2 or not 1<=int(free)<=64):
                note = "提起共同回忆需要将「空闲问模型（次）」设为 1–64，可能计费。"
        elif job:
            title, note = "正在预览", "取消后不会安排农活。"
        else:
            title, note = "准备安排农活", "先预览各席责任田和计划，确认后才会开始。"
        self.caption.configure(text=title, fg="#9A5A15" if ready else LEAF)
        self.message.set(note)
        self.accept.configure(text="确认续作" if job and job.resume else "确认农活",
                              state="normal" if ready else "disabled", bg=LEAF if ready else LINE)
        self.reject.configure(state="normal" if job and not running else "disabled")
        selected = tuple(s for s, v in self.daily_seats.items() if v.get())
        self.actions.update(("daily", settings, selected, bool(job and job.resume),
                             self.daily_models.get(), self.daily_explore.get(), self.daily_recall.get(), self.daily_pots.get(),
                             self.daily_together.get(), self.daily_reserve_walk.get(), self.daily_fish_along.get(),
                             self.daily_note, self.goal_text, self.daily_reports, self.report_day),
                            lambda f: self._draw_daily(f, settings, selected), reset)

    def _daily_summary(self):
        def amount(var):
            value = var.get()
            if not value.isdecimal() or len(value) > 5:
                return "待核对"
            return str(int(value)) if int(value) else ""

        def mark(key, title, flags, paid=False):
            active = [text for text in flags if text]
            arrow = "▾" if key in self.daily_open else "▸"
            header = self.daily_groups[key][0]
            header.configure(text=f"{arrow}  {title}   ·   {'、'.join(active) or '关闭'}",
                             bg=WARM if paid else MINT if active else PAGE,
                             fg=WOOD if paid else FOREST if active else MUTED)

        seed = amount(self.daily_gold)
        mark("plant", "种植", [self.daily_sow.get() and "播种", seed and f"买种 {seed} 金", self.daily_till.get() and "开垦"])
        mark("company", "协作", [self.daily_pots.get() and "F5 蟹笼", self.daily_together.get() and "F4 同行",
                                  self.daily_reserve_walk.get() and "预留", self.daily_fish_along.get() and "钓鱼"])
        mark("roles", "自主生活", [self.project.get() != "关闭" and self.project.get()])
        budgets = [f"{name} {n}" for k,name in (("ship","出货"),("visits","走访"),("gifts","送礼"),("tickets","车费"))
                   if (n := amount(self.allowances[k]))]
        if self.priority.get() != "农活优先":
            budgets.insert(0, self.priority.get())
        mark("life", "生活安排", [*budgets, self.daily_store.get() and "物资箱", self.daily_meal.get() and "进食"])
        resume = self.daily and self.daily.resume
        free = "" if resume else amount(self.daily_free)
        models = self.daily_models.get()
        mark("models", "模型与出游", [(models or free) and "可能计费", not resume and self.daily_explore.get() and "结伴",
                                     not resume and self.daily_recall.get() and "回忆"],
             paid=bool(models or free))

        if resume:
            members = "续作 · 按账本剩余额度"
        else:
            members = "、".join(s.upper() for s,v in self.daily_seats.items() if v.get()) or "未选助手"
        costs = [name for name in (models and "优先项", free and f"每席整轮空闲 {free} 次") if name]
        status = "、".join(costs) + " · 可能计费" if costs else "本地安排 · 不问模型"
        self.daily_status.configure(text=f"{members}    |    {status}",
                                    bg=WARM if costs else MINT, fg=WOOD if costs else FOREST)
        if not self.daily_status.winfo_manager():
            self.daily_status.pack(fill="x", padx=10, pady=(0, 5), before=self.actions.canvas.master)

    def _toggle_daily_group(self, key):
        # 折叠只改变布局，保留输入状态和已核对的预览。
        header, rows = self.daily_groups[key]
        if key in self.daily_open:
            self.daily_open.remove(key)
            for row in rows:
                row.grid_remove()
        else:
            self.daily_open.add(key)
            for row in rows:
                row.grid()
        self._daily_summary()
        canvas = self.orders.canvas
        canvas.update_idletasks()
        self.orders._limits()
        if key in self.daily_open:
            bottom = rows[-1].winfo_y() + rows[-1].winfo_height() + 5
            top = min(header.winfo_y(), bottom - canvas.winfo_height())
            if top > canvas.canvasy(0):
                canvas.yview_moveto(top / max(1, self.orders.body.winfo_reqheight()))

    def _draw_daily_options(self, parent):
        state = "disabled" if self.daily and self.daily.stop else "normal"
        parent.grid_columnconfigure((0,1), weight=1, uniform="options")
        self.daily_groups = {}
        rows = None

        def add(widget, col=None, pady=2):
            row = parent.grid_size()[1] - int(col == 1)
            inset = (11,2) if col == 0 else (2,11) if col == 1 else 11
            widget.grid(row=row, column=col or 0, columnspan=2 if col is None else 1,
                        sticky="ew", padx=inset, pady=pady)
            if rows is not None:
                rows.append(widget)
            return widget

        def group(key):
            nonlocal rows
            rows = None
            control = button(parent, "", lambda: self._toggle_daily_group(key), state=state,
                             anchor="w", justify="left", wraplength=217)
            control.configure(font=(FONT,9,"bold"), padx=7, pady=3)
            add(control, pady=(3,1))
            rows = []
            self.daily_groups[key] = control, rows

        def check(text, var, *, nested=False, col=None):
            line = add(tk.Frame(parent, bg=CARD), pady=0) if nested else parent
            box = tk.Checkbutton(line, text=text, variable=var, state=state, bg=CARD, fg=INK,
                                 activebackground=MINT, anchor="w", font=(FONT, 9),
                                 justify="left", wraplength=202 if col is None else 91, highlightthickness=0)
            if nested:
                box.pack(fill="x")
            else:
                add(box, col, pady=0)

        def count(title, var, maximum, *, col=None, increment=1):
            line = add(tk.Frame(parent, bg=CARD), col)
            field = ttk.Spinbox(line, from_=1 if col is not None else 0, to=maximum, textvariable=var,
                                state=state, width=3 if col is not None else 6, increment=increment, font=(FONT,10))
            field.pack(side="right")
            label(line, title, size=9).pack(side="left")
            return field

        def select(title, var, values):
            line = add(tk.Frame(parent, bg=CARD))
            label(line, title).pack(side="left")
            field = ttk.Combobox(line, textvariable=var, values=tuple(values), width=9,
                                 state="disabled" if state == "disabled" else "readonly")
            field.pack(side="right")
            return field

        for seat, var in self.daily_seats.items():
            check(f"{seat.upper()}  ·  {SEATS[seat]}", var)
        count("天数", self.daily_days, 28, col=0)
        count("每席每天", self.daily_limit, 64, col=1)
        presets = add(tk.Frame(parent, bg=CARD))
        for n in (1, 3, 7):
            b = button(presets, f"{n} 天", lambda d=n: self.daily_days.set(str(d)), state=state)
            b.configure(pady=3)
            b.pack(side="left", expand=True, fill="x", padx=2)
        self.preview_button = add(button(parent, "预览农活", self._preview_daily, LEAF, CARD), 0)
        self.resume_button = add(button(parent, "预览续作", lambda: self._preview_daily(resume=True)), 1)
        self.ledger_button = add(button(parent, "查看日程账本", self._read_ledger, PAGE), 0)
        self.goal_button = add(button(parent, "查看当前席长期目标", self._read_goals, PAGE), 1)
        for b in (self.ledger_button, self.goal_button):
            b.configure(font=(FONT,9), padx=1, pady=3, wraplength=114, fg=WOOD)
        check("允许在所选责任田间接力", self.daily_relay)
        check("摸室外畜禽", self.daily_pets, col=0)
        check("按需去水边补水", self.daily_refill, col=1)

        group("plant")
        check("在空锄地播种", self.daily_sow)
        self.seed_budget = count("整轮买种上限（金）", self.daily_gold, 9999)
        self.seed_choice = select("种植策略", self.strategy, STRATEGIES)
        check("逐格开垦自己田里的空地", self.daily_till, nested=True)

        group("company")
        check("接新 F5 蟹笼委托和每日续单", self.daily_pots)
        check("一起浇水和 F4 同行（本地）", self.daily_together, nested=True)
        check("每席每天给 F4 预留一次", self.daily_reserve_walk, nested=True)
        check("同行跟钓和雨天钓鱼", self.daily_fish_along, nested=True)

        group("models")
        check("询问模型优先项（可能计费）", self.daily_models)
        count("空闲问模型（次）", self.daily_free, 64)
        add(label(parent, "每席整轮 0–64 次，可能计费", size=9, fg=WOOD))
        check("允许空闲助手结伴出游", self.daily_explore, nested=True)
        check("允许模型提起共同回忆", self.daily_recall, nested=True)

        group("roles")
        select("本轮目标", self.project, self.projects)
        self.role_fields = {s:select(s.upper() + " 分工", var, self.roles) for s,var in self.daily_roles.items()}

        group("life")
        add(label(parent, "全队整轮上限", size=9, fg=MUTED))
        select("优先安排", self.priority, PRIORITIES)
        for key,title,cap in (("ship","出货份数",999), ("visits","走访次数",28),
                              ("gifts","送礼份数",28), ("tickets","车费（金）",14000)):
            count(f"{title} ≤ {cap}", self.allowances[key], cap, increment=500 if key=="tickets" else 1)
        select("下矿助手", self.miner, ["轮换", *(s.upper() for s in self.daily_seats)])
        check("下矿时存取物资箱", self.daily_store, nested=True)
        check("下矿时按需进食", self.daily_meal, nested=True)
        for key, (_, items) in self.daily_groups.items():
            if key not in self.daily_open:
                for item in items:
                    item.grid_remove()

    def _read_ledger(self):
        if self.daily or self.goal_job:
            return
        import farm_ledger
        self.goal_job = object()
        self.goal_text = "正在读取本地日程账本…"
        self._start(("goals", self.goal_job), lambda: farm_ledger.describe(farm_ledger.latest()))
        self._display(reset=True)

    def _read_goals(self):
        if not self._can_daily() or self.daily or self.goal_job:
            return
        import farm_goals
        self.goal_job = object()
        self.goal_text = "正在核对本席的社区、工具和建筑进度…"
        self._start(("goals", self.goal_job), farm_goals.report, self.seat)
        self._display(reset=True)

    def _draw_reports(self, parent):
        # 同一份通报也会走普通进度通道，去掉重复正文，保留收工提示等前缀。
        _, title, body = self.daily_reports[0]
        note = self.daily_note.removesuffix(title + "\n" + body).rstrip()
        if note:
            self._line(parent, note)
        days = sorted({key[0] for key, _, _ in self.daily_reports}, reverse=True)
        current = days[0] if self.report_day is None else self.report_day
        if len(days) > 1:
            bar = tk.Frame(parent, bg=CARD)
            bar.pack(fill="x", padx=15, pady=6)

            def show(day):
                self.report_day = None if day == days[0] else day
                self._display(reset=True)

            index = days.index(current)
            for text, at in (("前一天", index+1), ("后一天", index-1)):
                control = button(bar, text, lambda i=at: show(days[i]))
                control.pack(side="left", padx=(0,6))
                if not 0 <= at < len(days):
                    control.configure(state="disabled")
            label(bar, f"第 {current+1} 天", bold=True).pack(side="left", padx=8)
            if index:
                button(bar, "看最新", lambda: show(days[0]), LEAF, CARD).pack(side="right")

        for (day, kind), title, body in self.daily_reports:
            if day != current:
                continue
            self._line(parent, title, True)
            if kind in ("cooperation", "outing"):
                prior, _, latest = body.rstrip().rpartition("\n")
                if prior:
                    self._line(parent, prior)
                self._line(parent, latest, highlight=True)
            else:
                self._line(parent, body)
            tk.Frame(parent, height=1, bg=LINE).pack(fill="x", padx=15, pady=6)

    def _draw_daily(self, parent, settings, selected):
        def line(text, heading=False):
            self._line(parent, text, heading)

        if self.goal_text:
            line(self.goal_text)
        if self.daily_reports:
            self._draw_reports(parent)
        elif self.daily_note:
            line(self.daily_note)
            tk.Frame(parent, height=1, bg=LINE).pack(fill="x", padx=15, pady=6)
        resume = self.daily and self.daily.resume
        if not (self.daily or self.goal_text or self.daily_reports or self.daily_note or selected):
            field_banner(parent)
            line("日常农活  ·  先选助手", True)
            line("1    在左侧勾选助手，设好天数和每席每天的操作上限。")
            line("2    点「预览农活」，核对每个人的责任田和计划。")
            line("3    点「确认农活」，在 7 秒内切回游戏。")
            tk.Frame(parent, height=1, bg=LINE).pack(fill="x", padx=15, pady=6)
            line("想接着上次的进度做？点「预览续作」查看剩余天数和额度。")
            return
        if settings and not resume:
            seats, days, options = settings
            line(f"日常农活  ·  {len(seats)} 位助手  ·  {days} 天", True)
            who = "、".join(f"{s.upper()} {SEATS[s]}" for s in seats)
            line(f"{who}    |    每席每天最多 {options['limit']} 次操作")
            line(f"接力 {'开' if options['relay'] else '关'}  ·  室外畜禽 {'开' if options['pets'] else '关'}  ·  "
                 f"水边补水 {'开' if options['refill'] else '关'}  ·  空地播种 {'开' if options['sow'] else '关'}")
            tk.Frame(parent, height=1, bg=LINE).pack(fill="x", padx=15, pady=5)
        elif not resume:
            line("日常农活  ·  请核对左侧设置", True)
        if self.daily_models.get():
            line("询问模型优先项（可能计费）", True)
            line("确认后，每天最多问每位有活的助手一次。只发人数、可选任务数量及优先方向。预览不调用模型。")
        if self.daily_pots.get() and not resume:
            line("接新 F5 蟹笼委托和次日续单，可使用随身鱼饵和已授权的鱼饵箱。")
        if self.daily_together.get() and not resume:
            line("一起浇水  ·  F4 同行", True)
            line("你开始浇水，助手从自己田的另一头加入。\n按 F4 邀请或结束同行。每段占一次操作，不调用模型。")
            line("同一垄成熟后给你留 12 秒先摘。久别重逢可走近四步内挥手，每天全队一次，占欢迎者一项。")
            line("走近刚忙完的助手，偶尔会收到招呼。你还醒着时，最后躺下的助手会道晚安。")
            keys = {"p2": "Shift+F4", "p3": "Ctrl+F4", "p4": "Ctrl+Shift+F4"}
            if selected:
                self._line(parent, "     ·     ".join(f"{keys[s]}  找 {s.upper()}" for s in selected), highlight=True)
            if self.daily_reserve_walk.get():
                line("每天预留一次给首次同行，计入上限。未用次数不转作农活，续作时不沿用。")
            if self.daily_fish_along.get():
                line("一段同行最多跟钓一竿。雨天每席还可在农场垂钓一次，占一项。可能消耗体力、鱼饵和钓具。")
                line("曾跟钓的助手可在雨天再次邀约。20 秒内按 F4 同行，也可以不回应。")
                line("同伴拉鱼时，附近空闲队友可挥手。全队每天最多一次，占挥手者一项，不问模型。")
        if settings and settings[2].get("free") and not resume:
            line(f"空闲活动 · 每席整轮最多问模型 {settings[2]['free']} 次（可能计费）", True)
            line("普通空闲建议发送游戏时刻、可选活动和团队任务数量。可发言、做表情、散步、钓一次鱼，均占一项。")
            if self.daily_recall.get():
                line("允许模型提起共同回忆。每席每天至多在一次普通空闲询问中附一句已核实的经历，不发姓名、日期、坐标或日记原文。")
        if self.daily_explore.get() and not resume:
            line("结伴出游 · 至少选两位助手，每席空闲额度至少 1 次", True)
            line("每天最多提议一次。双方各问一次，计入空闲额度。询问会附季节、天气和近 28 天两人的共同去处。"
                 "应邀后各占一项，去巴士站、森林或小镇，雨天下午也可去酒吧，再回农场。")
        if resume:
            line("继续上次日程 · 请核对剩余天数、席位和额度。更改左侧设置会取消预览。", True)
        elif settings:
            if options.get("autonomy"):
                line("自主生活 · " + self.project.get() + "　" +
                     "　".join(s.upper() + " " + self.daily_roles[s].get() for s in seats), True)
                line("早晨按缺口和擅长的活儿分工，收工按实绩汇报。只用下方已允许的次数和预算，不提交捐赠或升级。")
                if self.project.get()=="社区中心":
                    line("可见收集包涉及的普通物品整类留用，不出货或送礼。想按缺口播种，请在左侧勾选播种并选「补种收集包」。")
            if options["sow"]:
                variety = "春种防风草、夏种萝卜、秋种小白菜" if self.strategy.get()=="基本品种" else self.strategy.get()
                line(f"用助手自己的普通种子，{variety}，只在本季来得及收获时播种。"
                     f"整轮所选助手合计买种上限 {options['gold']} 金，0 金不购买。每笔还受本席单笔上限约束。")
            if options.get("till"):
                line("可用锄头开垦本席责任田空格，不清障。")
            if life := options.get("life"):
                line(f"{self.priority.get()}  ·  出货 {life['ship']} 份，走访 {life['visits']} 次，送礼 {life['gifts']} 份，"
                     f"下矿车费 {life['tickets']} 金。0 表示不授权。")
                if life["tickets"]:
                    line("短程最多到第 4 层。请核对手动接管和返程，分屏下即使停手怪物也会攻击。")
        line("到 22:00 或房主上床等待时，助手会尝试回屋、写日记并就寝。晚间日记只留在本轮记录里，是否过夜由房主决定。\n开启日程后，装有 Host View 的房主可在游戏队友栏按 Ctrl+J 翻看共同回忆。")

    @staticmethod
    def _line(parent, text, heading=False, *, highlight=False):
        item = label(parent, text, size=12 if heading else 10, bold=heading or highlight, wraplength=450,
                     fg=FOREST if highlight else INK if heading else MUTED)
        if highlight:
            item.configure(bg=MINT, padx=10, pady=8)
        item.pack(fill="x", padx=15, pady=6)
        inset = 28 if highlight else 8
        item.bind("<Configure>", lambda e: e.widget.configure(wraplength=max(210, e.width-inset)))

    def _display_trip(self, reset):
        self.rows.clear()
        self.chest.pack_forget()
        self.orders_heading.configure(text="选一位出行助手")
        job, settings = self.trip, self._trip_settings()
        running = bool(job and job.stop)
        available = self._can_trip()
        ready = available and settings and job and job.expected and not running
        seat = job.seat if running else self.seat
        self.orders.update(("trip", seat, running), lambda f: self._draw_trip_options(f, seat, running), reset)
        self.stair_box.configure(state="normal" if not running and self.trip_mode.get()=="expedition" else "disabled")
        self.preview_trip.configure(state="normal" if available and settings and not job else "disabled")
        warning = "分屏停手后怪物仍会攻击，请及时接管。"
        if running:
            title = "正在停止出行" if job.stop.is_set() else f"{seat.upper()} 出行中"
            note = "确认后 7 秒内切回游戏。已发出的动作仍可能完成。" + warning
        elif ready:
            title, note = "请核对出行安排", "确认后 7 秒内切回游戏，失焦会停止。" + warning
        elif self.daily:
            title, note = "正在安排农活", "停止农活后才能派助手出行。"
        elif seat not in self.daily_seats:
            title, note = "请选择助手", "在左侧选一个已配置的助手席位。房主保留手动控制。"
        elif not available:
            title, note = "暂不能安排出行", self.fault or "请核对连接和桥接版本，恢复派单，让助手在农场或小屋空闲。"
        elif not settings:
            title, note = "设置出行", "请选短程或迎战，票价上限填 0–500 的整数。"
        elif job:
            title, note = "正在预览", "取消后不会出发或买票。"
        else:
            title, note = "准备出行", "预览车票和装备，确认后才会出发。" + warning
        self.caption.configure(text=title, fg="#9A5A15" if ready else LEAF)
        self.message.set(note)
        self.accept.configure(text="确认出行", state="normal" if ready else "disabled", bg=LEAF if ready else LINE)
        self.reject.configure(state="normal" if job and not running else "disabled")
        route = (self.view or {}).get("route") if seat == self.seat and seat in self.daily_seats else None
        self.actions.update(("trip", seat, settings, route, self.trip_note),
                            lambda f: self._draw_trip(f, seat, settings, route), reset)

    def _draw_trip_options(self, parent, seat, running):
        state = "disabled" if running else "normal"
        for helper in self.daily_seats:
            bg, fg = (LEAF, CARD) if helper == seat else (PAGE, INK)
            button(parent, f"{helper.upper()}  ·  {SEATS[helper]}", lambda s=helper: self.switch(s, group="trip"),
                   bg, fg, state=state, wraplength=195).pack(fill="x", padx=14, pady=3)
        for title, value in (("短程下矿", "delve"), ("首层迎战", "guard"), ("长程下矿", "expedition")):
            tk.Radiobutton(parent, text=title, variable=self.trip_mode, value=value, state=state, bg=CARD,
                           activebackground=MINT, fg=INK, anchor="w", font=(FONT, 10)).pack(fill="x", padx=12)
        row = tk.Frame(parent, bg=CARD)
        row.pack(fill="x", padx=14, pady=6)
        ttk.Spinbox(row, from_=0, to=500, textvariable=self.trip_fare, state=state, width=5,
                    font=(FONT, 10)).pack(side="right")
        label(row, "票价上限（金）").pack(side="left")
        for title, var in (("存取物资箱",self.trip_store), ("按需进食",self.trip_meal), ("允许放梯",self.trip_stairs)):
            box = tk.Checkbutton(parent, text=title, variable=var, state=state, bg=CARD, fg=INK, activebackground=MINT,
                                 anchor="w", font=(FONT,10))
            box.pack(fill="x", padx=12)
            if var is self.trip_stairs:
                self.stair_box = box
        self.preview_trip = button(parent, "预览出行", self._preview_trip, LEAF, CARD)
        self.preview_trip.pack(fill="x", padx=14, pady=10)

    def _draw_trip(self, parent, seat, settings, route):
        who = f"{seat.upper()} {SEATS[seat]}" if seat in self.daily_seats else "待选助手"
        self._line(parent, f"骷髅洞穴往返  ·  {who}", True)
        if settings:
            plan = ("下至第 4 层，最多下行 3 次、120 秒、36 镐、24 剑。" if settings["mode"] == "delve"
                    else "长程最多第 30 层、480 秒、120 镐、72 剑。" if settings["mode"]=="expedition"
                    else "在首层迎战，最多 30 秒、24 剑。")
            food = "按需吃普通沙拉或野外零食" if settings.get("meal") else "不吃东西"
            stairs = "限额内可放楼梯" if settings.get("stairs") else "不放楼梯"
            self._line(parent, f"票价上限 {settings['fare']} 金，0 金只搭免费车。{plan}{food}，{stairs}。")
            if settings.get("store"):
                self._line(parent, "房主可在农场普通箱旁按 Ctrl+Shift+F6 授权。出发和回程可存普通材料，勾选进食才可补取沙拉。")
        if route:
            self._line(parent, f"目的地 {place(route.get('desert'))}  ·  车票 {route.get('fare', '？')} 金"
                       f"  ·  本席单笔上限 {route.get('limit', '？')} 金\n{route.get('note') or ''}".rstrip())
        self._line(parent, "尝试搭巴士往返并回小屋。房主等睡或 22:00 时尝试写日记并就寝。日记只保留在本轮记录中。"
                   "分屏停手后怪物仍会攻击，受阻请及时接管。")
        if self.trip_note:
            tk.Frame(parent, height=1, bg=LINE).pack(fill="x", padx=15, pady=6)
            self._line(parent, self.trip_note)

    def _draw_orders(self, parent, orders):
        if not orders:
            text = "暂无工单。房主指向相邻蟹笼按 F5 委托照料" if self.view else "连接后显示工单"
            label(parent, text, fg=MUTED, wraplength=230).pack(padx=12, pady=8, anchor="w")
        for title, detail in orders:
            label(parent, title, bold=True, wraplength=235).pack(fill="x", padx=12, pady=(8, 2))
            label(parent, detail, fg=MUTED, wraplength=235).pack(fill="x", padx=12, pady=(0, 10))
            tk.Frame(parent, height=1, bg=LINE).pack(fill="x", padx=12)

    def _draw_advice(self, parent):
        def note(text, bold=False):
            label(parent, text, fg=INK if bold else MUTED, bold=bold, wraplength=230).pack(
                fill="x", padx=14, pady=(2, 5))

        if not self._can_plan():
            note("连接到农场并恢复派单后，可查看各席的分工建议。")
            return
        advice = self.advice
        if advice and advice.stage in ("consent", "pending"):
            note(advice.text)
            if advice.stage == "consent":
                button(parent, "确认询问一次", lambda: self._request_plan(advice), SUN).pack(fill="x", padx=14, pady=4)
            button(parent, "取消", self.cancel, PAGE).pack(fill="x", padx=14, pady=4)
            return
        note("默认用本地规则。建议仅供参考，请切到对应席位复查并逐项确认。")
        button(parent, "获取本地建议", self._request_plan, LEAF, CARD).pack(fill="x", padx=14, pady=3)
        button(parent, "询问模型…", self._model_notice).pack(fill="x", padx=14, pady=(3, 7))
        if not advice:
            return
        note(advice.text)
        for row in advice.plans:
            seat = row["seat"]
            source = {"model": "模型建议", "fallback": "本地备选"}.get(row["source"], "本地规则")
            tk.Frame(parent, height=1, bg=LINE).pack(fill="x", padx=14, pady=6)
            note(f"{seat.upper()} · {SEATS[seat]}  ·  {source}", True)
            note(row["label"] + " · " + row["reason"])
            button(parent, f"查看 {seat.upper()} 当前操作", lambda s=seat: self._review_seat(advice, s),
                   PAGE).pack(fill="x", padx=14, pady=3)

    def _draw_actions(self, parent, sections, disabled):
        self.rows.clear()
        if not sections:
            title, guide = ("等待玩家入场", "进入指定农场后会自动同步") if not self.view else (
                "当前没有可用操作", "在游戏里打开缝纫机、锻造台、染缸或罗宾的建筑菜单。\n和队友相邻时可以递物。")
            label(parent, title, size=14, bold=True).pack(padx=20, pady=(38, 8), anchor="w")
            label(parent, guide, fg=MUTED, wraplength=425).pack(padx=20, anchor="w")
        for group, text, rows in sections:
            label(parent, f"{GROUPS[group]}  ·  {len(rows)}", size=12, bold=True).pack(fill="x", padx=15, pady=(8, 5))
            if not rows and not text:
                text = "请先在游戏里打开对应的菜单"
            if text:
                status = label(parent, text, fg=MUTED, wraplength=450)
                status.pack(fill="x", padx=15, pady=(0, 6))
                status.bind("<Configure>", lambda e: e.widget.configure(wraplength=max(210, e.width-8)))
            for action in rows:
                blocked = disabled or self._running() and action["op"] != "play.stop"
                item = button(parent, action["label"], lambda a=action: self.choose(a), bg=PAGE, fg=INK,
                              anchor="w", justify="left", wraplength=430, state="disabled" if blocked else "normal")
                item.pack(fill="x", padx=14, pady=3)
                self.rows.append((action, item))
                item.bind("<Configure>", lambda e: e.widget.configure(wraplength=max(210, e.width-32)))


def main():
    import farm_actions
    root = tk.Tk()
    _panel = FarmPanel(root, farm_actions)
    root.mainloop()


if __name__ == "__main__":
    main()
