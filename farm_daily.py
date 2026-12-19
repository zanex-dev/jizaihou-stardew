"""本次联机的有限期日常派工。只使用玩家选定的席位、责任田及原生工具。"""

import argparse
import re
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, wait
from http.client import HTTPException
from threading import Event

import farm_actions
import farm_autonomy as autonomy_plan
from farm_story import Story
import farm_crew as crew
import farm_growing
import farm_life
import farm_schedule
from farm_night import Night, daily_due

POLL = 0.5
LABEL = {
    "water": "浇水",
    "harvest": "采收",
    "pet": "抚摸畜禽（批）",
    "travel": "去农场",
    "buy": "买种",
    "sow": "播种",
    "refill": "补水",
    "till": "锄地",
    "visit": "走访",
    "gift": "送礼",
    "ship": "出货（份）",
    "mine": "矿洞往返",
}
THOUGHT = {
    "till": "I will hoe one clear tile in my assigned field.",
    "ship": "I will ship only fresh produce from my own harvest.",
    "buy": "I have space in my field and no suitable seeds. I will check the prices at Pierre's shop.",
    "sow": "I have ordinary seeds for this season. I will plant one in my tilled soil.",
    "refill": "My watering can is empty. I will refill it at a nearby water source.",
    "water": "The farm has growing crops on dry soil. I will water the assigned tile and keep enough energy to return.",
    "harvest": "A crop is ripe and I have room in my bag. I will pick it and keep the harvest.",
    "pet": "There are farm animals outside that still need attention. I will pet them while they are awake.",
    "travel": "I have work scheduled outside today. I will walk from my cabin to the farm.",
}


def _options(seats, limit, relay, pets, refill, sow, gold, strategy, till, life, autonomy):
    seats = tuple(seats)
    if (
        not seats
        or len(set(seats)) != len(seats)
        or not set(seats) <= crew.SEATS.keys()
        or type(limit) is not int
        or not 1 <= limit <= 64
        or type(relay) is not bool
        or type(pets) is not bool
    ):
        raise ValueError("请选择已配置的助手，每席每天 1 至 64 项。接力和抚摸须明确选择。")
    if (
        type(refill) is not bool
        or type(sow) is not bool
        or type(gold) is not int
        or not 0 <= gold <= 9999
        or (gold and not sow)
    ):
        raise ValueError("补水和播种须明确选择。只有允许播种时才可设置整轮买种预算（0 至 9999 金）。")
    autonomy = autonomy_plan.settings(autonomy, seats)
    if strategy == "community" and (not autonomy or autonomy["project"] != "community"):
        raise ValueError("按收集包播种需选择社区中心目标。")
    if type(till) is not bool or strategy not in ("basic", "profit", "stock", "community") or (not sow and strategy != "basic"):
        raise ValueError("请单独确认锄地，启用播种后再选择种植策略。")
    return dict(
        seats=tuple(sorted(seats)),
        limit=limit,
        relay=relay,
        pets=pets,
        refill=refill,
        sow=sow,
        gold=gold,
        strategy=strategy,
        till=till,
        life=farm_life.settings(life, seats),
        autonomy=autonomy,
    )


class _Unavailable(RuntimeError):
    """换日间隙只等新快照，禁止用上一帧派工。"""


def _host():
    frame = farm_actions._host()
    if not crew.SAVE or not crew.HOST or not frame or frame.get("save") != crew.SAVE:
        raise RuntimeError("未连接到指定农场。")
    routine = frame.get("routine") or {}
    updated = routine.get("updated")
    if frame.get("paused"):
        raise RuntimeError("已暂停派单。")
    if not routine.get("id") or not routine.get("farm") or type(updated) is not int:
        raise RuntimeError("农场读数缺失，请检查桥接版本与游戏状态。")
    if not -1000 <= time.time() * 1000 - updated <= 5500:
        raise _Unavailable("农场读数过期，请检查游戏状态。")
    return frame


def _view(frame, seat):
    view = frame["control"]["players"].get(seat)
    if not view or view.get("name") != (crew.HOST if seat == "p1" else crew.SEATS[seat]):
        raise RuntimeError(seat.upper() + " 已离线或角色不符。")
    return view


def _load():
    game = crew.request("/api/state")
    if game.get("stopNow") or game.get("saveFolder") != crew.SAVE:
        raise RuntimeError("联机已停止或存档已变化。")
    if not game.get("ready"):
        raise _Unavailable("联机未就绪。")
    players = crew._players(game)
    if not crew.HOST or players.get("p1", {}).get("name") != crew.HOST:
        raise RuntimeError("请核对房主名称。")
    return game, players


def _sync(frame, game, players, seat=None):
    # StardewMCP 从第 1 天开始计数，桥接的 Date.TotalDays 从 0 开始。
    return frame["control"].get("day") == game["day"] - 1 and all(
        p.get("day") == game["day"]
        and (
            not p.get("night")
            or (seat is not None and s not in ("p1", seat) and p["night"] == "newDay:False fade:True sync:none")
        )
        for s, p in players.items()
    )


def _location(me, view):
    place, screen = me.get("location"), view.get("map") or ""
    if place == "Farm" and screen == "Farm":
        return "Farm"
    if (place in ("Cabin", "Home", "FarmHouse") or (place or "").startswith("Cabin_")) and screen.startswith(
        ("FarmHouse", "Cabin")
    ):
        return "Home"
    return None


def _workers(frame, players, seats):
    result = {}
    for seat in seats:
        view = _view(frame, seat)
        me = players.get(seat) or {}
        if me.get("name") != crew.SEATS[seat] or me.get("name") == crew.HOST:
            raise RuntimeError(seat.upper() + " 不在本次联机中，请核对名字。")
        if (
            not me.get("ready", True)
            or me.get("menu")
            or me.get("dialogue")
            or not _location(me, view)
            or any(view.get(k) for k in ("menu", "busy", "minigame", "festival"))
        ):
            continue
        result[seat] = dict(view["worker"], energy=me.get("energy"))
        if me.get("location") != "Farm":
            result[seat].update(x=None, y=None)
    return result


def _pets(frame, pets):
    return pets and frame["time"] < 1900 and frame["routine"]["farm"]["pets"] > 0


def _summary(count):
    return (
        "、".join(
            f"{LABEL[k]} {count[k]}"
            for k in ("harvest", "water", "pet", "refill", "buy", "sow", "till", "ship", "visit", "gift", "mine")
            if count[k]
        )
        or "暂无可做的农活"
    )


def _targets(frame, options, seat, board):
    """同队有可用种子时不重复购买。保留已有任务和预算的全部限制。"""
    if options["strategy"] != "community":
        return options
    crops = dict(board.crops)
    own = _view(frame, seat)["worker"]
    available = {farm_growing.PRODUCTS.get(stack["id"]) for stack in own.get("seeds", ())
                 if stack["quality"] == 0 and stack["id"] not in own.get("blockedSeeds", ())}
    for s in options["seats"]:
        if s == seat:
            continue
        other = _view(frame, s)["worker"]
        for stack in other.get("seeds", ()):
            ident = farm_growing.PRODUCTS.get(stack["id"])
            if ident in crops and ident not in available and stack["id"] not in other.get("blockedSeeds", ()) and stack["quality"] == 0:
                crops[ident] -= stack["stack"]
    return dict(options, priority_crops={i:n for i,n in crops.items() if n>0})


def _one_grower(plans, options):
    """全队一次只执行一项定向种植，下一次读取最新余量。其他农活仍能并行。"""
    if options["strategy"] != "community":
        return
    roles = options["autonomy"]["roles"]
    phase = {"sow":0,"buy":1,"till":2}
    proposals = [(phase[jobs[0]["action"]], roles[s]!="grower", s)
                 for s,jobs in plans.items() if jobs and jobs[0]["action"] in phase]
    for _,_,s in sorted(proposals)[1:]:
        plans[s].clear()


def preview(
    seats,
    *,
    limit=8,
    relay=False,
    pets=False,
    refill=False,
    sow=False,
    gold=0,
    strategy="basic",
    till=False,
    life=None,
    autonomy=None,
):
    options = _options(seats, limit, relay, pets, refill, sow, gold, strategy, till, life, autonomy)
    frame = _host()
    _view(frame, "p1")
    game, players = _load()
    if not _sync(frame, game, players) or game.get("paused") or game.get("frozen"):
        raise RuntimeError("游戏暂停或正在换日，请稍后再看。")
    team = options["seats"]
    workers = _workers(frame, players, team)
    if len(workers) != len(team):
        raise RuntimeError("请让所选助手在小屋或农场空闲，先结束对话、菜单或其他操作。")
    board = frame["routine"]
    plots = {s: crew.PLOTS[s] for s in team}
    tasks = farm_schedule.plan(
        board["farm"]["crops"], workers, plots=plots, limit=limit, relay=relay, pets=_pets(frame, pets)
    )
    prefs = options["autonomy"]
    extra_lines, depot = farm_life.describe(options["life"], frame)
    project = autonomy_plan.plan(frame, team, prefs["project"], depot=depot) if prefs else None
    remaining = gold
    for s, choices in tasks.items():
        if not choices:
            extra = farm_growing.extra(
                s, workers[s], board["farm"], plots[s], _targets(frame,options,s,project),
                frame["time"], limit, set(), gold if strategy=="community" else remaining
            )
            if extra:
                choices.append(extra)
                if extra["action"] == "buy":
                    remaining -= extra["price"] * extra["qty"]
    _one_grower(tasks, options)
    lines = [f"第 {game['day']} 天 · 每席每天最多 {limit} 项"]
    if prefs:
        lines.append("自主生活 · " + autonomy_plan.PROJECTS[prefs["project"]] + "。仅在本轮已允许的任务内调配。")
        lines.append(project.detail)
        lines.append("  ".join(f"{s.upper()} · {autonomy_plan.ROLES[prefs['roles'][s]]}" for s in team))
        if prefs["project"] != "team" and options["life"].get("tickets"):
            lines.append("仅在有矿材缺口时派矿工。选择下矿优先可独立安排出行。")
        if prefs["project"] == "community":
            lines.append("收集包涉及的普通物品整类保留，不出货、不送礼。仅筹备，不提交。")
        if project.reserved:
            lines.append("  ".join(s.upper()+" 留用 "+autonomy_plan.describe(q) for s,q in project.reserved.items()))
    for s in team:
        x, y, r, b = plots[s]
        lines.append(
            f"{s.upper()} {crew.SEATS[s]}  ({x},{y}) 至 ({r},{b})  "
            + _summary(Counter(t["action"] for t in tasks[s]))
        )
    lines.append(
        ("限所选责任田间接力" if relay else "各做自己的田")
        + "，"
        + ("全队每天最多抚摸一批本席或无主的室外畜禽" if pets else "不摸畜禽")
    )
    if refill:
        lines.append("空壶时可按需到水边补水，每席每天最多一次。")
    if till:
        lines.append("允许用锄头逐格开垦本席责任田内的空地，不清障。")
    if sow:
        wording = {
            "basic": "春防风草、夏萝卜、秋小白菜",
            "profit": "按本季剩余收成估算收益",
            "stock": "优先用手里能成熟的种子",
            "community": "只补种可见收集包所缺的普通作物",
        }[strategy]
        lines.append(
            f"只在自己的空锄地播普通种子（{wording}）。"
            f"所选席位整轮合计买种上限 {gold} 金，另受本席单笔限额约束。0 金不买。"
        )
    lines.extend(extra_lines)
    if options["life"].get("tickets"):
        for s in team:
            if options["life"]["miner"] in ("auto", s):
                route = _view(frame, s).get("route") or {}
                lines.append(
                    f"{s.upper()} 当前去程票价 {route.get('fare', '？')} 金，单笔限额 {route.get('limit', '？')} 金。天数和实际出发次数可能不同。"
                )
    lines.append("每日按实况重排。22 点或房主就寝时尝试回屋、写日记和就寝，可能覆盖当日日记和计划。")
    return dict(
        id=board["id"],
        day=game["day"],
        manual=board["manual"],
        options=options,
        text="\n".join(lines),
        plans=tasks,
        depot=depot,
        project=project.signature() if project else None,
    )


def _label(task):
    return LABEL[task["action"]] + (str(task["tile"]) if task["tile"] else "")


def _key(task):
    if task["action"] in ("buy", "refill"):
        return task["action"], task["owner"]
    return task["action"], tuple(task["tile"] or ())


def _todo(frame, seen):
    return [
        c
        for c in frame["routine"]["farm"]["crops"]
        if ("harvest" if c["harvest"] else "water", (c["x"], c["y"])) not in seen
    ]


class _Stopped(RuntimeError):
    pass


class _Round:
    def __init__(self, grant, stop, report):
        self.grant, self.stop, self.report = grant, stop, report
        self.team = grant["options"]["seats"]
        self.budget = grant["options"]["gold"]
        self.plots = {s: crew.PLOTS[s] for s in self.team}
        self.blocked = set()
        self.day = grant["day"]
        self.session = None
        self.closed = False
        self.life = grant["options"].get("life", {})
        self.remaining = dict(self.life)
        self.active = {}
        self.total = Counter()
        prefs = grant["options"].get("autonomy")
        self.story = Story(self.team) if prefs else None
        self.project = prefs["project"] if prefs else None
        self.roles = prefs["roles"] if prefs else {}
        self.board = None
        self.sown = Counter()
        self.replants = Counter()

    def check(self):
        if self.closed or self.stop.is_set() or crew.STOP.exists():
            raise _Stopped("已停止后续派单。")
        frame = _host()
        board = frame["routine"]
        if board["id"] != self.grant["id"]:
            raise _Stopped("已撤销、暂停、失焦或重新载入，旧授权失效。")
        for s in self.team:
            if board["manual"].get(s) != self.grant["manual"].get(s):
                raise _Stopped(s.upper() + " 已手动接管，停止本轮派工。")
        return frame

    def authorized(self, seat, day):
        frame = self.check()
        if frame["control"]["day"] != day - 1 or frame["control"]["session"] != self.session:
            return False
        view = _view(frame, seat)
        location = view.get("map") or ""
        return (
            view.get("focused") is True
            and (location == "Farm" or location.startswith(("FarmHouse", "Cabin")))
            and not any(view.get(k) for k in ("menu", "busy", "minigame", "festival"))
        )

    def valid(self, seat, task):
        game, players = _load()
        if (
            game.get("paused")
            or game.get("frozen")
            or game.get("eventUp")
            or game.get("festival")
            or game["day"] != self.day
            or daily_due(game, players["p1"])
            or players["p1"].get("menu") == "ReadyCheckDialog"
        ):
            return False
        frame = self.check()
        if (
            not _sync(frame, game, players)
            or frame["time"] >= 2200
            or frame["control"]["session"] != self.session
            or not _view(frame, "p1").get("focused")
            or not _view(frame, seat).get("focused")
        ):
            return False
        workers = _workers(frame, players, [seat])
        if seat not in workers:
            return False
        if task["action"] == "travel":
            return players[seat]["location"] != "Farm"
        if players[seat]["location"] != "Farm":
            return False
        if task["action"] in ("refill", "sow", "buy", "till"):
            return self.extra(frame, seat, workers[seat], task) == task
        if task["action"] == "pet":
            return workers[seat].get("canPet") is True and _pets(frame, self.grant["options"]["pets"])
        crops = [c for c in frame["routine"]["farm"]["crops"] if [c["x"], c["y"]] == task["tile"]]
        opts = self.grant["options"]
        return (
            task
            in farm_schedule.plan(
                crops, workers, limit=1, relay=opts["relay"], plots={s: crew.PLOTS[s] for s in self.team}
            )[seat]
        )

    def extra(self, frame, seat, worker, task=None):
        return farm_growing.extra(
            seat,
            worker,
            frame["routine"]["farm"],
            self.plots[seat],
            _targets(frame, self.grant["options"], seat, self.current_plan(frame) if task else self.board),
            frame["time"],
            self.left[seat] + int(task is not None),
            self.seen - {_key(task)} if task else self.seen,
            self.budget,
        )

    def shop(self, seat, task, menu, *, buying=False, balance=None, returned=False):
        # 两个本机接口分别刷新。只允许在自己的原版种子商店内继续。
        for _ in range(25):
            frame = self.check()
            game, players = _load()
            view, me, host = _view(frame, seat), players.get(seat, {}), players["p1"]
            if (
                game["day"] != self.day
                or frame["control"]["session"] != self.session
                or not _view(frame, "p1").get("focused")
                or not view.get("focused")
                or not me.get("ready", True)
                or me.get("name") != crew.SEATS[seat]
                or any(game.get(k) for k in ("paused", "frozen", "eventUp", "festival"))
                or any(view.get(k) for k in ("busy", "minigame", "festival"))
                or me.get("dialogue")
                or daily_due(game, host)
                or host.get("menu") == "ReadyCheckDialog"
            ):
                raise _Stopped("商店行程已中止，请核对本席状态。")
            # 过门淡出也标为 night。等到两边都确认同一天、同一地点，期间不下发任何操作。
            if (
                _sync(frame, game, players)
                and view.get("map") == me.get("location") == ("Farm" if returned else "SeedShop")
                and view.get("menu") == me.get("menu") == menu
            ):
                worker = dict(view["worker"], energy=me.get("energy"))
                if buying:
                    return (
                        worker["gold"]
                        if self.extra(frame, seat, worker, task) == task and worker["gold"] == me.get("money")
                        else None
                    )
                if balance is None or (
                    worker["gold"] == balance == me.get("money")
                    and farm_growing._stock(worker, task) == task["qty"]
                ):
                    return
            self.stop.wait(0.2)
        raise _Stopped("商店、背包或余额未核实，已停止，请核对游戏。")

    def perform(self, seat, task):
        op, tile, owner = task["action"], task["tile"], task["owner"]
        catalog = crew.list_tools(seat)
        if not self.valid(seat, task):
            return "skipped"
        if not crew.call(seat, "think", catalog=catalog, text=THOUGHT[op])[1] or not self.valid(seat, task):
            return "skipped"
        if op == "buy":
            return farm_growing.purchase(
                seat, task, catalog, lambda menu, **kw: self.shop(seat, task, menu, **kw), self.report
            )
        if op == "till":
            return farm_growing.till(seat, task, catalog)
        if op == "sow":
            text, ok = crew.call(
                seat,
                "plant",
                catalog=catalog,
                item=task["name"],
                tiles=[tile],
                reason="Grow seasonal crops in my plot",
            )
            return "done" if ok and text.startswith("Planted 1/1 tiles.") else self.interruption("plant", text)
        if op == "refill":
            text, ok = crew.call(
                seat,
                "use_tool",
                catalog=catalog,
                tool="Watering Can",
                tiles=[tile],
                reason="Refill my watering can",
            )
            filled = re.search(rf"\({tile[0]},\s*{tile[1]}\) refilled watering can \(([1-9]\d*)/(\d+)\)", text)
            return "done" if ok and filled and int(filled[1]) <= int(filled[2]) else "unknown"
        if op == "travel":
            text, ok = crew.call(
                seat, "travel_to", catalog=catalog, location="Farm", reason="Walk to my assigned crops"
            )
            return "done" if ok and text.startswith("Arrived in Farm ") else "blocked"
        if op == "pet":
            text, ok = crew.call(seat, "animals", catalog=catalog, action="pet", reason="Care for farm animals")
            count = re.match(r"Pet ([1-9]\d*) of (\d+) animal", text)
            return "done" if ok and count and count[1] == count[2] else "unknown"
        handoff = None
        if owner != seat:
            handoff = dict(seat=owner, action=op, remaining=[tile], done=[], unknown=[])
        produce, before = None, None
        if op == "harvest" and self.remaining.get("ship"):
            frame = self.check()
            produce = next(
                (
                    c.get("produce")
                    for c in frame["routine"]["farm"]["crops"]
                    if [c["x"], c["y"]] == tile and c["harvest"]
                ),
                None,
            )
            if produce in farm_life.PRODUCE:
                before = farm_life.harvest_stack(frame, _view(frame, seat), produce)
                if before is None and any(
                    row["id"] == produce
                    for bag in frame["bags"]
                    if bag["name"] == crew.SEATS[seat]
                    for row in bag["items"]
                ):
                    produce = None
        result = crew.work_tiles(
            seat,
            op,
            [tile],
            day=self.day,
            handoff=handoff,
            catalog=catalog,
            authorized=lambda: self.valid(seat, task),
        )
        if result["done"]:
            if produce in farm_life.PRODUCE:
                self.record_crop(seat, produce, before)
            return "done"
        if result["reason"].startswith("[partial · no_path]") and "skipped: No reachable tile" in result["reason"]:
            return "no_path"
        if not result["unknown"]:
            return "blocked"
        # 只有明确的同伴入场打断可以复查。超时、断线、普通未知回执都不重发。
        tool = "use_tool" if op == "water" else "harvest"
        return self.interruption(tool, result["reason"])

    @staticmethod
    def interruption(tool, text):
        return "sighting" if farm_growing.interrupted_on_farm(tool, text) else "unknown"

    def fresh_after_interrupt(self, seat, task):
        # 必须读到打断之后的新田况，且原席仍能做这项工作。
        after = time.time() * 1000
        for _ in range(10):
            if self.stop.wait(0.2):
                break
            if self.check()["routine"]["updated"] > after:
                return self.valid(seat, task)
        return False

    def begin_day(self, frame):
        self.session = frame["control"]["session"]
        self.counts = {s: Counter() for s in self.team}
        self.missed = Counter()
        self.last_issue = {}
        self.no_trip = {}
        self.left = {s: self.grant["options"]["limit"] for s in self.team}
        self.seen = set(self.blocked)
        self.trips = set()
        self.preferences = None
        self.assigned = set()
        self.earned = {s: {} for s in self.team}
        self.bin_blocked = set()
        self.idle = False
        self.replants.clear()
        if self.story:
            self.board = self.current_plan(frame)
            self.story.update(self.day, self.counts, self.roles, reserved=self.board.reserved)
            self.report(f"早上分工 · 第 {self.day} 天 · {autonomy_plan.PROJECTS[self.project]}\n"
                        + "  ".join(s.upper()+" "+autonomy_plan.ROLES[self.roles[s]] for s in self.team)
                        + "\n" + self.board.detail)

    def current_plan(self, frame):
        if self.story is None:
            return None
        return autonomy_plan.plan(frame, self.team, self.project, depot=self.grant.get("depot"))

    def local_preferences(self, offers, pets, workers=None):
        # 先保留玩家明确给出的目标，再按材料缺口、专长与此前已完成次数分派。
        workers = workers if workers is not None else dict.fromkeys(self.team, {})
        opts = self.life
        priority = {"mining":"mine","friends":"visit","income":"ship"}.get(opts.get("goal"))
        wanted = "mine" if self.board.minerals else "ship" if self.board.earn else None
        preferences = {}
        for action in dict.fromkeys((priority, wanted, "mine", "visit", "pet", "ship")):
            if not action:
                continue
            candidates = [s for s in workers if s not in preferences and self.left[s] and
                          (action in offers.get(s,{}) or action == "pet" and pets and workers[s].get("canPet"))]
            if not candidates:
                continue
            role = {"mine":"miner", "visit":"neighbor", "pet":"rancher", "ship":"grower"}[action]
            def rank(s):
                return (self.roles[s] != role, self.story.load(s,action), self.roles[s] != "general",
                        len(offers.get(s,{})), s)
            seat = min(candidates, key=rank)
            # 自由分工的种植者先照料田地，不会仅为赶出货离开待浇的地块。
            if action != "ship" or priority == action or wanted == action:
                preferences[seat] = action
        for seat in workers:
            if self.roles[seat] == "grower":
                preferences.setdefault(seat,"water")
        return preferences

    def bulletin(self, frame):
        board = self.current_plan(frame)
        self.story.update(self.day, self.counts, self.roles, reserved=board.reserved)
        lines = self.story.lines()
        if self.replants:
            lines.append("之前种过的作物已不在田里，按现有缺口补种 " + autonomy_plan.describe(self.replants) + "。")
        return "\n".join([*lines, board.detail])

    def record_crop(self, seat, ident, before):
        # 完成采收后等背包刷新。混合品质、堆叠被换、数量不符均不记入可出货量。
        for _ in range(8):
            if self.stop.wait(0.2):
                return
            frame = self.check()
            if frame["control"]["session"] != self.session:
                return
            row = farm_life.harvest_stack(frame, _view(frame, seat), ident)
            n = farm_life.credit(before, row)
            if not n:
                continue
            previous, qty = self.earned[seat].get(ident, (None, 0))
            self.earned[seat][ident] = (row, n + (qty if previous == before else 0))
            return

    def offers(self, frame, workers):
        if not self.life:
            return {}
        opts = self.life
        offers = {}
        for s in workers:
            if not self.left[s]:
                continue
            view = _view(frame, s)
            if not view.get("focused"):
                continue
            roles = {}
            route = view.get("route") or {}
            if (
                self.remaining["tickets"]
                and (not self.story or self.project == "team" or self.board.minerals or opts["goal"] == "mining")
                and "mine" not in self.assigned
                and frame["time"] < 1500
                and opts["miner"] in ("auto", s)
                and route.get("driver") is True
                and route.get("ready") is True
            ):
                import farm_expedition as trip
                import farm_outfit

                args = dict(
                    mode="delve",
                    fare=min(500, self.remaining["tickets"]),
                    store=opts["store"],
                    meal=opts["meal"],
                    stairs=False,
                )
                try:
                    trip._safe(route, "delve", unloading=opts["store"])
                    trip._fare(route, args["fare"])
                    packing = farm_outfit.plan(frame, view, args)
                except RuntimeError as exc:
                    reason = str(exc)
                    if self.no_trip.get(s) != reason:
                        self.no_trip[s] = reason
                        self.report(s.upper() + " 暂不下矿。" + reason)
                else:
                    if packing["depot"] != self.grant["depot"]:
                        raise _Stopped("物资箱已变化，须重新授权。")
                    roles["mine"] = args
            if self.remaining["visits"] and "visit" not in self.assigned and 900 <= frame["time"] < 1530:
                target = farm_life.neighbor(frame, view, self.remaining["gifts"] > 0)
                if target and target["gift"] and self.board and self.board.protects(target["gift"]["id"]):
                    target = farm_life.neighbor(frame, view, False)
                if target:
                    roles["visit"] = target
            if (
                self.remaining["ship"]
                and s not in self.bin_blocked
                and all(role != "ship" for _, role in self.active.values())
                and view["map"] == "Farm"
                and frame["time"] < 2000
            ):
                for ident, (row, n) in self.earned[s].items():
                    if self.board and self.board.protects(ident):
                        continue
                    if n and farm_life.harvest_stack(frame, view, ident) == row:
                        roles["ship"] = (row, min(n, self.remaining["ship"]))
                        break
            if roles:
                offers[s] = roles
        return offers

    def visit_state(self, seat, gift=None):
        f = self.check()
        if gift and self.story and self.current_plan(f).protects(gift["id"]):
            raise _Stopped("礼物已列入目标或进度变化，请核对。")
        g, players = _load()
        v = _view(f, seat)
        me = players.get(seat, {})
        if (
            g["day"] != self.day
            or f["control"]["session"] != self.session
            or not _view(f, "p1").get("focused")
            or not v.get("focused")
            or me.get("name") != crew.SEATS[seat]
            or not me.get("ready", True)
            or g.get("eventUp")
            or g.get("festival")
            or v.get("minigame")
            or v.get("festival")
        ):
            raise _Stopped("走访中断，请核对角色或过场。")
        if _sync(f, g, players, seat) and not (g.get("paused") or g.get("frozen") or v.get("busy")):
            f["closing"] = daily_due(g, players["p1"]) or players["p1"].get("menu") == "ReadyCheckDialog"
            return f, v, me, self.day
        return None

    def sell(self, seat, row, n):
        import farm_tasks

        def authorized():
            f = self.check()
            v = _view(f, seat)
            if self.story and self.current_plan(f).protects(row["id"]):
                return False
            g, people = _load()
            return (
                f["control"]["session"] == self.session
                and v.get("focused") is True
                and not any(v.get(k) for k in ("menu", "minigame", "festival"))
                and (not v.get("busy") or v.get("shipping") is True)
                and _sync(f, g, people, seat)
                and g["day"] == self.day
                and not daily_due(g, people["p1"])
                and not any(g.get(k) for k in ("paused", "frozen", "eventUp", "festival"))
                and _view(f, "p1").get("focused") is True
                and _view(f, seat)["map"] == "Farm"
                and people[seat]["name"] == crew.SEATS[seat]
                and people[seat]["location"] == "Farm"
            )

        catalog = crew.list_tools(seat)
        if not authorized() or not crew.call(seat, "think", catalog=catalog, text=THOUGHT["ship"])[1]:
            raise _Stopped("出货准备中断。")
        return farm_tasks.ship_locked(
            seat,
            row["id"],
            n,
            keep=row["count"] - n,
            day=self.day,
            catalog=catalog,
            stamp=row["stamp"],
            local_stamp=row["local_stamp"],
            authorized=authorized,
        )

    def start_outings(self, pool, offers, plans, preferences=None):
        from farm_life import choose

        chosen = choose(
            offers,
            preferences or self.preferences or {},
            {s for s in plans if plans[s]},
            self.life["goal"],
            self.day - self.grant["day"],
        )
        for s, role in chosen.items():
            task = offers[s][role]
            self.check()
            if role == "mine":
                import farm_expedition as trip

                grant = trip.preview(s, **task)
                if (
                    grant["session"] != self.session
                    or grant["id"] != self.grant["id"]
                    or grant["manual"] != self.grant["manual"].get(s)
                    or grant["depot"] != self.grant["depot"]
                    or grant["day"] != self.day
                ):
                    raise _Stopped("出行授权已变化。")
                self.remaining["tickets"] -= grant["price"]
                future = pool.submit(
                    trip.run_locked,
                    expected=grant,
                    stop=self.stop,
                    report=self.report,
                    team_manual={k: self.grant["manual"].get(k) for k in self.team},
                )
            elif role == "visit":
                self.remaining["visits"] -= 1
                self.remaining["gifts"] -= int(bool(task["gift"]))
                future = pool.submit(
                    farm_life.visit, s, task, lambda seat=s, gift=task["gift"]: self.visit_state(seat, gift),
                    self.stop, self.report
                )
            else:
                row, n = task
                self.remaining["ship"] -= n
                self.shipping = n
                del self.earned[s][row["id"]]
                future = pool.submit(self.sell, s, row, n)
            self.active[future] = (s, role)
            self.assigned.add(role)
            self.left[s] -= 1
            if role == "ship":
                self.report(f"{s.upper()} 准备出货 {row['displayName']} ×{n}。")
            elif role == "visit":
                self.report(f"{s.upper()} 开始走访 {task['label']}。")
            else:
                self.report(f"{s.upper()} 开始矿洞往返，本轮车费还可用 {self.remaining['tickets']} 金。")

    def finish_outings(self):
        for future, (seat, role) in list(self.active.items()):
            if not future.done():
                continue
            del self.active[future]
            try:
                result = future.result()
            except (OSError, HTTPException, ValueError, KeyError, RuntimeError) as exc:
                raise _Stopped(f"{seat.upper()} {LABEL[role]}已中断，请接管。{exc}") from exc
            if role == "ship" and result == 0:
                self.remaining["ship"] += self.shipping
                self.bin_blocked.add(seat)
                self.report(seat.upper() + " 无路到出货箱，背包已核对未变，今天该席不再尝试出货。可在停止农活后选该席查看「开路」。")
                continue
            if role == "visit" and not result:
                self.report(f"{seat.upper()} 未遇到指定村民，今天不再走访。")
                continue
            if role == "mine":
                self.trips.discard(seat)
            self.counts[seat][role] += result if role == "ship" else 1
            if result == "gift":
                self.counts[seat]["gift"] += 1
            self.report(f"{seat.upper()} 已核实" + _summary(self.counts[seat]))

    def work(self, pool, frame, players, models):
        opts = self.grant["options"]
        away = {s for s, _ in self.active.values()}
        workers = _workers(frame, players, [s for s in self.team if s not in away])
        if self.story:
            self.board = self.current_plan(frame)
        offers = self.offers(frame, workers)
        crops = _todo(frame, self.seen)
        pets = _pets(frame, opts["pets"]) and ("pet", ()) not in self.seen
        if models and self.preferences is None and workers and (crops or pets or offers):
            self.preferences = farm_schedule.prefer(
                workers, crops, plots=self.plots, pets=pets, outings=offers, goal=self.life.get("goal", "balanced")
            )
            self.report(
                "今日优先项  "
                + "  ".join(s.upper() + " " + LABEL.get(v, "本地安排") for s, v in self.preferences.items())
            )
            return  # 模型回复后先核实存档、授权、时钟及田况。
        preferences = self.preferences
        if self.story:
            preferences = self.local_preferences(offers, pets, workers)
            preferences.update({s:v for s,v in (self.preferences or {}).items() if v != "auto"})
        plans = farm_schedule.plan(
            crops,
            workers,
            plots=self.plots,
            limit=self.left,
            relay=opts["relay"],
            pets=pets,
            preferences=preferences,
        )
        for seat, choices in plans.items():
            if not choices and (extra := self.extra(frame, seat, workers[seat])):
                choices.append(extra)
        if offers:
            self.start_outings(pool, offers, plans, preferences)
        _one_grower(plans, opts)
        away = {s for s, _ in self.active.values()}
        jobs = {}
        market = None
        for seat, choices in plans.items():
            if seat in away:
                continue
            if not choices:
                continue
            task = choices[0]
            if task["action"] == "buy" and players[seat]["location"] == "Farm":
                if market is None:
                    market = seat, task
                continue
            if players[seat]["location"] != "Farm":
                if seat in self.trips:
                    self.left[seat] = 0
                    continue
                task = dict(action="travel", owner=seat, tile=None)
                self.trips.add(seat)
            else:
                self.seen.add(_key(task))
                self.left[seat] -= 1
            jobs[pool.submit(self.perform, seat, task)] = seat, task
        # 共享钱包，同一轮只让一席进店。购买前按最新田况与余额复核。
        if not jobs and market and not self.active:
            seat, task = market
            self.seen.add(_key(task))
            self.left[seat] -= 1
            jobs[pool.submit(self.perform, seat, task)] = seat, task
        if not jobs and not self.idle and not self.active:
            remaining = "、".join(
                f"{title} {self.remaining[k]}"
                for k, title in (("ship", "出货"), ("visits", "走访"), ("gifts", "送礼"), ("tickets", "车费"))
                if self.life.get(k)
            )
            self.report(
                "当下无可派任务，等待田况变化或收工。"
                + "  ".join(
                    s.upper()
                    + " "
                    + _summary(c)
                    + (f"（未核实 {self.missed[s]} 项，{self.last_issue[s]}）" if self.missed[s] else "")
                    for s, c in self.counts.items()
                )
                + (f"。整轮剩余额度 {remaining}。" if remaining else "")
                + ("\n"+self.bulletin(frame) if self.story else "")
            )
        self.idle = not jobs and not self.active
        for future, (seat, task) in jobs.items():
            op = task["action"]
            line = seat.upper() + " " + _label(task)
            if task["owner"] != seat:
                line += " 接力 " + task["owner"].upper()
            while not future.done():
                wait([future], timeout=0.2)
                if not future.done():
                    self.check()
                    self.finish_outings()
            result = future.result()
            # 从商店回田会先后经过另外两席。播种每次都须核实空格和同一堆种子数量。
            for _ in range(2 if op == "sow" else 1):
                if result != "sighting" or not self.left[seat] or not self.fresh_after_interrupt(seat, task):
                    break
                self.report(line + " 被同伴打断，已核实仍需处理，原席再试一次。")
                self.left[seat] -= 1
                result = self.perform(seat, task)
            if op == "sow" and result == "done" and opts["strategy"] == "community":
                product = farm_growing.PRODUCTS[task["id"]]
                if self.sown[product] and not frame["routine"]["farm"]["planted"].get(product):
                    self.replants[product] += 1
                self.sown[product] += 1
            if op == "buy" and result == "done":
                self.budget -= task["price"] * task["qty"]
            if result == "done":
                if op != "travel":
                    self.counts[seat][op] += 1
                self.report(line + " 已核实")
            else:
                self.missed[seat] += 1
                if result == "no_path":
                    self.blocked.add(_key(task))
                    self.last_issue[seat] = f"{_label(task)} 无路可走，本轮跳过"
                else:
                    self.last_issue[seat] = _label(task) + " 未确认，今天跳过"
                self.report(seat.upper() + " " + self.last_issue[seat] + "，请核对游戏。")
                if result in ("unknown", "sighting") or op == "travel":
                    self.left[seat] = 0
        # 过门后等待各席视野刷新，避免 MCP 刚开始采收就被新进入视野的同伴打断。
        travelled = any(task["action"] in ("travel", "refill", "sow", "buy", "till") for _, task in jobs.values())
        self.stop.wait(1.6 if travelled else POLL)

    def play(self, days, models):
        totals = {}
        night = Night(allowed=self.team, authorized=self.authorized, summaries=totals)
        first = self.day
        focus_by = time.monotonic() + 7
        prompt = ()
        waiting = None
        bedtime = False
        since_bed = None
        pool = ThreadPoolExecutor(max_workers=len(self.team))
        try:
            while True:
                try:
                    frame = self.check()
                    game, players = _load()
                except _Unavailable:
                    if not bedtime:
                        raise
                    waiting = waiting or time.monotonic()
                    if time.monotonic() - waiting > 30:
                        raise _Stopped("换日时未收到新田况，请核对联机状态。")
                    self.stop.wait(POLL)
                    continue
                host = players["p1"]
                self.finish_outings()
                pending_menus = tuple(
                    s.upper()
                    for s in ("p1", *self.team)
                    if players.get(s, {}).get("menu") in ("ShippingMenu", "LevelUpMenu")
                    or (game["day"] == self.day + 1 and players.get(s, {}).get("menu") == "DialogueBox")
                )
                if bedtime and pending_menus:
                    if pending_menus != prompt:
                        self.report(
                            "换日等待 "
                            + "、".join(pending_menus)
                            + "。请在游戏中逐席处理提示或结算，助手不会代选。"
                        )
                        prompt = pending_menus
                    waiting = waiting or time.monotonic()
                    if time.monotonic() - waiting >= 120:
                        raise _Stopped("仍有换日提示未处理，已停止。请逐席处理后重新预览。")
                    self.stop.wait(POLL)
                    continue
                if prompt:
                    waiting = None
                    prompt = ()
                if since_bed is not None and time.monotonic() - since_bed > 20 and self.day == game["day"]:
                    pending = [
                        s.upper()
                        for s in self.team
                        if players.get(s, {}).get("menu") != "ReadyCheckDialog"
                        and not players.get(s, {}).get("night")
                    ]
                    if pending:
                        self.report("、".join(pending) + " 尚未确认就寝，请核对游戏，必要时接管。")
                        since_bed = None
                if (
                    not _sync(frame, game, players)
                    or night.busy
                    or game.get("paused")
                    or game.get("frozen")
                    or not all(s in frame["control"]["players"] for s in ("p1", *self.team))
                ):
                    if not night.busy:
                        waiting = waiting or time.monotonic()
                        if time.monotonic() - waiting > 30:
                            raise _Stopped("联机暂停或过场时间过长，请重新核对。")
                    self.stop.wait(POLL)
                    continue
                waiting = None
                if not _view(frame, "p1").get("focused"):
                    if time.monotonic() >= focus_by:
                        raise _Stopped("游戏失去焦点，已停止派工。")
                    self.stop.wait(POLL)
                    continue
                focus_by = 0
                day = game["day"]
                if day != self.day:
                    if day != self.day + 1 or not bedtime or frame["control"]["session"] == self.session:
                        raise _Stopped("日期或联机状态异常，已停止派工。")
                    if day - first >= days or game.get("stopAfterDay"):
                        skipped = "、".join(f"{LABEL[op]}{list(pos)}" for op, pos in sorted(self.blocked)[:6])
                        note = f"有 {len(self.blocked)} 格无路可走，包括{skipped}。" if self.blocked else ""
                        return (
                            f"已完成 {day - first} 天，今天不再派工。"
                            + note
                            + (" 合计" + _summary(self.total) if self.total else "")
                            + ("\n" + "\n".join(self.story.lines()) if self.story else "")
                        )
                    self.day = day
                    self.session = None
                if self.session is None:
                    self.begin_day(frame)
                    bedtime = False
                    since_bed = None
                    self.report(f"农场第 {day} 天 · 本轮第 {day - first + 1}/{days} 天")
                if frame["control"]["session"] != self.session:
                    raise _Stopped("本局已变化，旧授权失效。")
                if bedtime or daily_due(game, host):
                    if self.active:
                        self.stop.wait(POLL)
                        continue
                    if not bedtime:
                        for count in self.counts.values():
                            self.total.update(count)
                        totals.update(
                            {
                                s: ("完成" + _summary(self.counts[s]) if self.counts[s] else "今天没有已核实的农活")
                                for s in self.team
                            }
                        )
                        message = "收工，尝试回屋、写日记和就寝。请房主自行决定就寝时间。"
                        if self.story:
                            message += f"\n第 {day} 天 · 收工小结\n" + self.bulletin(frame)
                            totals.update({s: self.story.diary(s) for s in self.team})
                        self.report(message)
                        bedtime = True
                        since_bed = time.monotonic()
                    night.handle(game, host)
                    self.stop.wait(POLL)
                    continue
                if (
                    frame["time"] >= 2200
                    or host.get("menu") == "ReadyCheckDialog"
                    or game.get("eventUp")
                    or game.get("festival")
                ):
                    self.stop.wait(POLL)
                    continue
                self.work(pool, frame, players, models)
        finally:
            self.closed = True
            if self.active:
                self.stop.set()
                if any(role == "mine" for _, role in self.active.values()):
                    self.report("分屏停手后怪物仍会攻击，请立即核对矿中助手。")
            night.close()
            pool.shutdown(wait=True, cancel_futures=True)


def run(
    seats,
    *,
    days=1,
    limit=8,
    relay=False,
    pets=False,
    models=False,
    refill=False,
    sow=False,
    gold=0,
    strategy="basic",
    till=False,
    life=None,
    autonomy=None,
    expected=None,
    stop=None,
    report=print,
):
    """调用方确认名单与日数后启动。模型只能选择优先项，不能下达任意动作。"""
    if type(days) is not int or not 1 <= days <= 28 or type(models) is not bool:
        raise ValueError("请选择 1 至 28 个农场日。")
    options = _options(seats, limit, relay, pets, refill, sow, gold, strategy, till, life, autonomy)
    with crew.control_lock():
        grant = preview(**options)
        if expected is not None and any(
            grant[k] != expected.get(k) for k in ("id", "day", "manual", "options", "depot", "project")
        ):
            raise RuntimeError("场景、助手或授权参数已变化，请重新预览。")
        try:
            return _Round(grant, stop or Event(), report).play(days, models)
        except _Stopped as exc:
            caution = " 请核对矿中助手，分屏停手后怪物仍会攻击。" if options["life"].get("tickets") else ""
            return str(exc) + caution
        except SystemExit:
            return "已停止，或存档、角色发生变化。"


def main(argv=None):
    cli = argparse.ArgumentParser(description="查看本日农活。明确确认后才在本次联机派工。", allow_abbrev=False)
    cli.add_argument("seats", nargs="+", choices=tuple(crew.SEATS), help="参与的助手席号，同时授权这些责任田")
    cli.add_argument("--days", type=int, default=1, help="农场日数，含今天，1–28")
    cli.add_argument("--limit", type=int, default=8, help="每席每天最多 1–64 项")
    cli.add_argument("--relay", action="store_true", help="允许在所选责任田之间接力")
    cli.add_argument("--pets", action="store_true", help="允许每日最多一次抚摸农场室外畜禽")
    cli.add_argument("--refill", action="store_true", help="允许空壶按需在水边补水")
    cli.add_argument("--sow", action="store_true", help="允许在自己的空锄地播当季普通种子")
    cli.add_argument(
        "--strategy", choices=("basic", "profit", "stock", "community"), default="basic", help="基本、收益、库存或补种收集包"
    )
    cli.add_argument("--till", action="store_true", help="逐格开垦本席责任田的空地")
    cli.add_argument("--project", choices=tuple(autonomy_plan.PROJECTS), help="开启自主生活，设置本轮筹备目标")
    for s in crew.SEATS:
        cli.add_argument("--role-"+s, choices=tuple(autonomy_plan.ROLES), help="该席优先分工")
    cli.add_argument("--goal", choices=tuple(farm_life.GOALS), default="balanced")
    cli.add_argument("--miner", choices=("auto", *crew.SEATS), default="auto")
    for key, title in (
        ("tickets", "下矿车费上限"),
        ("ship", "出货份数"),
        ("visits", "走访次数"),
        ("gifts", "送礼份数"),
    ):
        cli.add_argument("--" + key, type=int, default=0, help="整轮全队" + title)
    cli.add_argument("--store", action="store_true", help="允许下矿时存取指定物资箱")
    cli.add_argument("--meal", action="store_true", help="允许下矿时按需进食")
    cli.add_argument("--gold", type=int, default=0, help="整轮全队合计买种上限 0–9999 金，需要 --sow，默认不买")
    cli.add_argument("--models", action="store_true", help="每天最多询问各席模型一次优先项，可能计费")
    cli.add_argument("--confirm", action="store_true", help="确认自动派工及晚间回屋、记录日记和请求就寝")
    args = cli.parse_args(argv)
    if not 1 <= args.days <= 28:
        cli.error("请选择 1 至 28 个农场日。")
    try:
        roles = {s:v for s in crew.SEATS if (v:=getattr(args,"role_"+s))}
        if roles and not args.project:
            cli.error("分工需要选择 --project")
        grant = preview(
            args.seats,
            autonomy=dict(project=args.project,roles=roles) if args.project else None,
            limit=args.limit,
            relay=args.relay,
            pets=args.pets,
            refill=args.refill,
            sow=args.sow,
            gold=args.gold,
            strategy=args.strategy,
            till=args.till,
            life={k: getattr(args, k) for k in farm_life.DEFAULTS},
        )
        mode = "每天询问各席模型优先项，可能计费" if args.models else "本地分工"
        print(f"共 {args.days} 天（含今天），{mode}。", flush=True)
        print(grant["text"], flush=True)
        if not args.confirm:
            print("仅预览。确认时添加 --confirm。")
            return
        print("7 秒内切回游戏。F7 或 Ctrl+C 停止后续派单，已发出的动作可能继续。", flush=True)
        print(
            run(
                **grant["options"],
                days=args.days,
                models=args.models,
                expected=grant,
                report=lambda t: print(t, flush=True),
            )
        )
    except (OSError, HTTPException, KeyError, ValueError, RuntimeError) as exc:
        cli.error(str(exc))
    except KeyboardInterrupt:
        print("停止派单。请核对已提交的动作。")


if __name__ == "__main__":
    main()
