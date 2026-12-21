"""日程账本。只有持控制锁的调度线程写入，预览只读。这里不保存动作授权。"""
from contextlib import closing, contextmanager
import json
import sqlite3
from uuid import uuid4

import farm_crew as crew

WALK_PLACES = {"BusStop":"巴士站", "Forest":"森林", "Town":"小镇", "Beach":"海滩", "Mountain":"山区", "Saloon":"酒吧"}

LABEL = {
    "water": "浇水", "harvest": "采收", "pet": "抚摸畜禽（批）", "travel": "去农场",
    "buy": "买种", "sow": "播种", "refill": "补水", "till": "锄地", "visit": "走访",
    "gift": "送礼", "ship": "出货（份）", "mine": "矿洞往返", "help": "响应求助",
    "pot": "蟹笼委托", "free": "空闲活动", "outing": "结伴出游",
    "follow": "陪房主同行", "greet": "碰头招呼", "rain_fish": "雨天垂钓",
}
RESULT = {
    "running": "等待核对", "unknown": "结果未核实", "done": "已核实", "gift": "已送礼",
    "no_path": "无路可走", "blocked": "未完成", "skipped": "已跳过", "remaining": "待接力",
    "arrived": "已到场", "cancelled": "已撤销", "interrupted": "已中断",
    "reported": "已收到蟹笼回执", "rejected": "未获批准",
    "returned": "未会合，已回农场", "deferred": "尚未派出，等待重排",
    "superseded": "派出前已无需处理，保留次数",
}


def _path():
    return crew.ROOT / "crew-ledger.sqlite3"


def latest():
    """按农场、房主取最后一轮。未收回执的任务保留预扣，不能按已完成记功。"""
    path = _path()
    if not path.is_file():
        raise RuntimeError("还没有本地日程记录。")
    try:
        with closing(sqlite3.connect(path.as_uri()+"?mode=ro", uri=True)) as db:
            db.execute("BEGIN")
            row = db.execute("SELECT id, revision, status, progress FROM rounds "
                             "WHERE farm=? AND host=? ORDER BY rowid DESC LIMIT 1", (crew.SAVE, crew.HOST)).fetchone()
            if not row:
                raise RuntimeError("当前存档和房主没有日程记录。")
            key, revision, status, data = row
            state = json.loads(data)
            state.update(id=key, revision=revision, status=status)
            state["recent"] = db.execute(
                "SELECT day,seat,action,target,result FROM jobs WHERE round=? ORDER BY rowid DESC LIMIT 12",
                (key,)).fetchall()
            state["uncertain"] = db.execute(
                "SELECT day,seat,action,target FROM jobs WHERE round=? AND result IN ('running','unknown')",
                (key,)).fetchall()
            return state
    except (sqlite3.Error, ValueError, TypeError) as exc:
        raise RuntimeError("无法读取日程账本，请核对文件。") from exc


class Book:
    def __init__(self, db, previous):
        self.db = db
        self.key = previous["id"] if previous else uuid4().hex
        self.version = previous["revision"] if previous else 0
        self.open = {}

    def save(self, progress, *, status="running", start=None, finish=None, visited=None, memory=None,
             event=None, roster=None):
        """一笔事务同时记录派工意图和预扣，或同时写入结果和新余量。"""
        data = json.dumps(progress, ensure_ascii=False, allow_nan=False, separators=(",",":"))
        with self.db:
            if not self.version:
                self.db.execute("INSERT INTO rounds VALUES(?,?,?,1,?,?)",
                                (self.key, crew.SAVE, crew.HOST, status, data))
            else:
                updated = self.db.execute(
                    "UPDATE rounds SET revision=revision+1,status=?,progress=? WHERE id=? AND revision=?",
                    (status, data, self.key, self.version))
                if not updated.rowcount:
                    raise RuntimeError("日程记录已变化，请重新预览。")
            if start:
                seat, task = start
                target = task.get("tile") or task.get("target") or ""
                if task["action"] == "buy":
                    target = f"{task['qty']} 粒，预留 {task['qty'] * task['price']} 金"
                self.open[seat] = self.db.execute(
                    "INSERT INTO jobs VALUES(?,?,?,?,?,'running')",
                    (self.key, progress["day"], seat, task["action"], str(target))).lastrowid
            if finish:
                seat, result = finish
                if result == "done" and visited in WALK_PLACES:
                    self.db.execute("UPDATE jobs SET target=? WHERE rowid=? AND action='follow'",
                                    (visited, self.open[seat]))
                self.db.execute("UPDATE jobs SET result=? WHERE rowid=?", (result, self.open.pop(seat)))
            if status != "running":
                self.db.execute("UPDATE jobs SET result='unknown' WHERE round=? AND result='running'", (self.key,))
            if memory is not None and not start and (not finish or result == "done"):
                from farm_journal import remember
                remember(self.db, progress, memory)
            if (event or roster) and not start and (not finish or result == "done"):
                from farm_events import record
                record(self.db, progress, event, roster)
                if event and event.code=="cast" and memory and memory[0]=="follow":
                    remember(self.db,progress,("cast",event.seat,None))
        self.version += 1


@contextmanager
def recording(previous):
    try:
        with closing(sqlite3.connect(_path())) as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS rounds(
                    id TEXT PRIMARY KEY, farm TEXT, host TEXT, revision INTEGER, status TEXT, progress TEXT);
                CREATE TABLE IF NOT EXISTS jobs(
                    round TEXT, day INTEGER, seat TEXT, action TEXT, target TEXT, result TEXT);
                CREATE INDEX IF NOT EXISTS by_round ON jobs(round);
            """)
            yield Book(db, previous)
    except sqlite3.Error as exc:
        raise RuntimeError("日程账本写入失败，停止派工。请核对在途操作。") from exc


def describe(state):
    phase = {"completed":"已结束", "stopped":"已停止", "running":"运行中或上次异常退出"}[state["status"]]
    lines = [f"最近日程 · {phase} · 农场第 {state['day']+1} 天 · 买种余额 {state['gold']} 金"]
    for seat, n in state["left"].items():
        held = seat in state.get("walk_held", ())
        extra = "，另为 F4 预留一次，续作不沿用" if held else ""
        lines.append(f"{seat.upper()} 当天剩余 {n} 项" + extra)
        if state.get("options", {}).get("free"):
            lines.append(f"{seat.upper()} 本轮空闲模型剩余 {state['free_left'][seat]} 次，续作不沿用")
    lines.extend((state.get("gate_wait") or {}).values())
    lines.extend((state.get("route_wait") or {}).values())
    quotas = state.get("remaining") or {}
    if quotas:
        lines.append(f"剩余出货 {quotas['ship']} 份，走访 {quotas['visits']} 次，送礼 {quotas['gifts']} 份，"
                     f"车费 {quotas['tickets']} 金。")
    for day, seat, action, target, result in reversed(state["recent"]):
        if action == "follow":
            target = WALK_PLACES.get(target, target)
        lines.append(f"第 {day+1} 天  {seat.upper()}  {LABEL.get(action, action)} {target}  {RESULT.get(result,result)}")
    if state["uncertain"]:
        lines.append("未核实的任务请先在游戏内核对，额度已预留，不会自动重发。")
        for day, seat, action, target in state["uncertain"]:
            lines.append(f"待核对 · 第 {day+1} 天  {seat.upper()}  {LABEL.get(action,action)} {target}")
    return "\n".join(lines)
