"""星露谷派单台。所有请求交给 farm_actions，Tk 主线程只处理界面。"""
from collections import defaultdict
from queue import Empty, SimpleQueue
import threading
import time
import tkinter as tk
from tkinter import ttk

from farm_seats import SEATS as HELPERS


SEATS = {"p1": "房主", **HELPERS}
GROUPS = {"craft": "工坊", "build": "建筑", "house": "改造", "delivery": "递物", "social": "家庭",
          "festival": "节庆", "game": "游戏"}
GAME_PANELS = ("play", "entry", "arcade", "booth", "casino", "fair")
GAMES = {"AbigailGame": "草原之王", "MineCart": "祝尼魔赛车", "Darts": "飞镖", "CraneGame": "抓娃娃",
         "FishingGame": "展览会钓鱼", "TargetGame": "弹弓", "CalicoJack": "21 点", "Slots": "老虎机"}
PLACES = {"Farm": "农场", "FarmHouse": "农舍", "Beach": "海滩", "Town": "鹈鹕镇", "ScienceHouse": "木匠店"}
MENUS = {"TailoringMenu": "缝纫机", "ForgeMenu": "锻造台", "DyeMenu": "染缸",
         "CharacterCustomization": "选色或装扮", "CarpenterMenu": "木匠店",
         "Placement": "布局预览", "ShopMenu": "商店", "PendingProposalDialog": "等待答复"}
BUILDINGS = {"Coop": "鸡舍", "Big Coop": "大鸡舍", "Deluxe Coop": "豪华鸡舍",
             "Barn": "畜棚", "Big Barn": "大畜棚", "Deluxe Barn": "豪华畜棚"}
FOREST, LEAF, MINT = "#183F36", "#247354", "#E4F2E9"
PAGE, CARD, LINE = "#F3F3EC", "#FFFFFF", "#DCE5DC"
INK, MUTED, SUN, WARM = "#193A32", "#566A63", "#F6CE73", "#FFF3D9"
FONT = "Microsoft YaHei UI"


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
    if data.get("status"):
        rows.append(data["status"])
    if group == "casino":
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
        self.reading, self.sending, self.awaiting = set(), set(), set()
        self.last_receipt, self.notes = {}, {}
        self.fault = ""
        self.rows = []
        self.seat, self.group = "p1", ""
        self.view = self.choice = None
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
        top = tk.Frame(self.root, bg=FOREST, padx=22, pady=15)
        top.pack(fill="x")
        icon = tk.Canvas(top, width=32, height=34, bg=FOREST, highlightthickness=0)
        icon.pack(side="left", padx=(0, 12))
        for x, y, w, h, color in [(4, 24, 24, 5, SUN), (14, 10, 4, 15, "#BCD9A2"),
                                   (3, 8, 8, 6, "#88C59F"), (7, 12, 8, 5, "#88C59F"),
                                   (18, 8, 8, 6, "#D2EDAF"), (22, 4, 8, 6, "#D2EDAF")]:
            icon.create_rectangle(x, y, x+w, y+h, fill=color, outline="")
        label(top, "星露谷派单台", bold=True, size=16, fg=CARD).pack(side="left")
        label(top, "自在法", size=10, fg="#B5DACA").pack(side="left", padx=12)
        self.connection = label(top, fg=SUN, bold=True)
        self.connection.pack(side="right")
        self.clock = label(top, fg=CARD, size=13, bold=True)
        self.clock.pack(side="right", padx=15)
        self.save = label(top, fg="#B5DACA", size=9)
        self.save.pack(side="right")

        select = tk.Frame(self.root, bg=PAGE)
        select.pack(fill="x", padx=18, pady=12)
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

        bar = tk.Frame(self.root, bg=CARD, padx=20, pady=12)
        bar.pack(side="bottom", fill="x")
        self.accept = button(bar, "确认执行", self.confirm, LEAF, CARD)
        self.accept.pack(side="right", padx=(8, 0))
        self.reject = button(bar, "取消", self.cancel, PAGE)
        self.reject.pack(side="right")
        feedback = tk.Frame(bar, bg=CARD)
        feedback.pack(fill="x", expand=True)
        self.caption = label(feedback, bold=True, fg=LEAF)
        self.caption.pack(fill="x")
        note = label(feedback, textvariable=self.message, wraplength=580, pady=3)
        note.pack(fill="x")
        feedback.bind("<Configure>", lambda e: note.configure(wraplength=max(230, e.width-8)))

        center = tk.Frame(self.root, bg=PAGE)
        center.pack(fill="both", expand=True, padx=18, pady=(0, 14))
        sidebar = tk.Frame(center, bg=CARD)
        sidebar.pack(side="left", fill="y", padx=(0, 14))
        chest = tk.Frame(sidebar, bg=MINT, padx=14, pady=13)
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
        self.orders_heading = label(sidebar, bold=True, size=12, padx=12, pady=11)
        self.orders_heading.pack(fill="x")
        self.orders = Scroll(sidebar, 262)

        work = tk.Frame(center, bg=CARD)
        work.pack(fill="both", expand=True)
        self.filters = {}
        tabs = tk.Frame(work, bg=CARD)
        tabs.pack(fill="x", padx=12, pady=12)
        for key, title in {"": "全部", **GROUPS}.items():
            control = button(tabs, title, lambda g=key: self.filter(g))
            control.configure(padx=3)
            control.pack(side="left", fill="x", expand=True, padx=(0, 3))
            self.filters[key] = control
        self.actions = Scroll(work, 550)

    def _wheel(self, event):
        for pane in (self.orders, self.actions):
            if str(event.widget).startswith(str(pane.canvas)):
                pane.canvas.yview_scroll(-int(event.delta / 120), "units")
                break

    def close(self):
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
            if op == "send":
                self.sending.discard(seat)
                self.awaiting.add(seat)
                self.notes[seat] = error or result["result"]
                if result:
                    self.last_receipt[seat] = result["request"]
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
        if now >= self.next_read:
            self.refresh()
        self.timer = self.root.after(55, self._pump)

    def _offline(self, reason):
        self.fault = reason
        self.view = self.choice = None
        self._display()

    def _incoming(self, snapshot):
        previous = self.view or {}
        self.fault = ""
        # 游戏回执所在帧会清空所有按钮。保留上一帧已禁用的列表一帧，避免滚回开头。
        receipt_frame = self.seat in self.awaiting and not snapshot["buttons"]
        self.awaiting.discard(self.seat)
        self.updated = time.monotonic()
        self.view = snapshot
        changed = any(snapshot.get(k) != previous.get(k) for k in ("session", "name", "map", "save", "menu", "minigame"))
        if self.choice and (changed or not self._valid(self.choice)):
            self.choice = None
            self.notes[self.seat] = "选项已变化，本次未发送。请重新选择"
        receipt = snapshot.get("receipt")
        if receipt and receipt["request"] != self.last_receipt.get(self.seat):
            self.notes[self.seat] = receipt["result"]
            self.last_receipt[self.seat] = receipt["request"]
        elif previous and previous.get("session") != snapshot.get("session") and not receipt:
            self.notes.pop(self.seat, None)
        self._display(reset=changed, hold_actions=receipt_frame and not changed)

    def switch(self, seat):
        if seat == self.seat or seat not in self.seats:
            return
        self.seat = seat
        self.generation += 1
        self.choice = self.view = None
        self.fault = ""
        self.group = ""
        self._display(reset=True)
        self.next_read = 0
        self.refresh()

    def filter(self, group):
        self.group = group
        self.choice = None
        self._display(reset=True)

    def _valid(self, button_data):
        return bool(self.view and not self.view.get("paused") and self.seat not in self.sending
                    and self.seat not in self.awaiting
                    and button_data in self.view["buttons"] and time.monotonic()-self.updated <= 4)

    def choose(self, action):
        if self._valid(action):
            self.choice = action
            if action["op"] == "play.stop":
                self.confirm()
                return
            self._feedback()

    def cancel(self):
        self.choice = None
        self._feedback()

    def confirm(self):
        if not self.choice or not self._valid(self.choice):
            self.cancel()
            return
        ident = self.choice["id"]
        self.choice = None
        self.sending.add(self.seat)
        self.generation += 1
        self._display()
        self._start("send", self.api.submit, self.seat, ident, confirmed=True)

    def _feedback(self):
        if self.choice:
            title, note = "等待玩家确认", f"{self.view['name']}  ·  {self.choice['label']}"
        elif self.seat in self.sending:
            title, note = "等待游戏回执", "请求已发送，请勿重复操作"
            if self.view and (self.view.get("minigame") or self.group in ("festival", "game") or
                              any((self.view.get("panels") or {}).get(k) for k in ("entry","arcade","festival"))):
                note = "请在 7 秒内切回游戏，超时会取消。已开始的输入在失焦时停止"
        elif self.view and self.view.get("paused"):
            title, note = "派单已暂停", "在房主分屏按 Ctrl + Shift + F9 恢复"
        elif not self.view:
            title, note = "连接提示", self.fault or "正在读取游戏状态"
        else:
            title, note = "最近回执", self.notes.get(self.seat, "选择一项操作，核对角色和代价后确认")
        self.caption.configure(text=title, fg="#9A5A15" if self.choice else LEAF)
        self.message.set(note)
        for control in (self.accept, self.reject):
            control.configure(state="normal" if self.choice else "disabled")
        self.accept.configure(bg=LEAF if self.choice else LINE)
        for row, widget in self.rows:
            widget.configure(bg=WARM if row == self.choice else PAGE)

    def _display(self, reset=False, hold_actions=False):
        data = self.view or {}
        paused = data.get("paused")
        self.connection.configure(text="●  派单暂停" if paused else "●  已连接" if data else "○  等待连接",
                                  fg="#C3EECF" if data and not paused else SUN)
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
        orders = [order_lines(o) for o in data.get("orders") or []]
        self.orders_heading.configure(text=f"蟹笼工单  ·  {len(orders)}")
        self.orders.update(orders, lambda frame: self._draw_orders(frame, orders), reset)
        groups = defaultdict(list)
        for row in data.get("buttons", []):
            kind = row["op"].partition(".")[0]
            key = "game" if kind in GAME_PANELS else kind
            if kind == "play" and self.group == "festival":
                key = "festival"
            groups[key].append(row)
        sections = []
        panels = data.get("panels") or {}
        for group in ([self.group] if self.group else GROUPS):
            state = panels.get(group) or {}
            text = summary(group, state)
            if group == "game":
                text = "\n".join(filter(None, [*(summary(k, panels.get(k)) for k in GAME_PANELS), data.get("stopped")]))
            if group == "festival" and data.get("festival") and not text:
                text = f"当前节庆 {data['festival']['id']} · 可用终端查询节庆操作"
            if group in ("festival","game") and self.group and not text:
                text = "先进入节庆场地再操作" if group == "festival" else "请先与机器或摊位互动。确认后请在 7 秒内切回游戏"
            denied = group == "house" and any(entry.get("denied") for entry in state.get("options", []))
            if groups[group] or self.group or denied or (text and (group in ("craft", "build", "game", "festival") or
                       state.get("pending") or state.get("phase") or (group == "delivery" and state.get("status", "").startswith(("已", "递物"))))):
                sections.append((group, text, groups[group]))
        disabled = paused or self.seat in self.sending or self.seat in self.awaiting
        if not hold_actions:
            self.actions.update((sections, disabled, bool(data)), lambda f: self._draw_actions(f, sections, disabled), reset)
        self._feedback()

    def _draw_orders(self, parent, orders):
        if not orders:
            text = "暂无工单。房主指向相邻蟹笼按 F5 委托照料" if self.view else "连接后显示工单"
            label(parent, text, fg=MUTED, wraplength=230).pack(padx=12, pady=8, anchor="w")
        for title, detail in orders:
            label(parent, title, bold=True, wraplength=235).pack(fill="x", padx=12, pady=(8, 2))
            label(parent, detail, fg=MUTED, wraplength=235).pack(fill="x", padx=12, pady=(0, 10))
            tk.Frame(parent, height=1, bg=LINE).pack(fill="x", padx=12)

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
                item = button(parent, action["label"], lambda a=action: self.choose(a), bg=PAGE, fg=INK,
                              anchor="w", justify="left", wraplength=430, state="disabled" if disabled else "normal")
                item.pack(fill="x", padx=14, pady=3)
                self.rows.append((action, item))
                item.bind("<Configure>", lambda e: e.widget.configure(wraplength=max(210, e.width-32)))


def main():
    import farm_actions
    root = tk.Tk()
    panel = FarmPanel(root, farm_actions)
    root.mainloop()


if __name__ == "__main__":
    main()
