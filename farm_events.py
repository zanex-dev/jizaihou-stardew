"""共同经历的前因与后续，只存核实过的事实，不保存对话或模型输出。"""
from contextlib import closing
from dataclasses import dataclass, field
import json
import re
import sqlite3

import farm_crew as crew
import farm_journal as journal
import farm_ledger
import farm_schedule
from farm_arrival import _tile


@dataclass(frozen=True)
class Event:
    code: str
    seat: str
    since: int | None = None
    other: str | None = None
    plants: tuple = ()


@dataclass
class History:
    rows: dict = field(default_factory=dict)
    casts: dict = field(default_factory=dict)
    history: dict = field(default_factory=dict)
    today: set = field(default_factory=set)


def recall(day, actors, seat):
    """只从固定词表取一条本人经历。账本中的文本、坐标、日期和角色标识均不发往模型。"""
    actor = actors[seat][0]
    facts = {"picked":"你和房主一起收过当初合力浇过的庄稼", "rainfish":"你和房主雨天又一起钓过鱼",
             "welcome":"你向久别重逢的同伴挥过手", "cast":"你和房主一起钓过鱼",
             "greet":"你和房主浇完水后打过招呼", "water":"你和房主从两头浇过同一垄地",
             "relay":"你帮同伴照料过田地", "follow":"你曾陪房主出门，后来平安返回了农场"}
    for date,code,who,*_ in journal.entries(day,actors):
        if who==actor and code in facts and 0<=day-date<=28:
            return facts[code]


def plants(frame):
    return _tiles(frame["routine"]["farm"].get("plants"))


def _tiles(raw):
    if not isinstance(raw,list):
        return {}
    result = {}
    for p in raw:
        if (not isinstance(p,(list,tuple)) or len(p)!=3 or not _tile(p[:2])
                or not isinstance(p[2],str) or not re.fullmatch("[0-9a-f]{32}",p[2])
                or (p[0],p[1]) in result):
            return {}
        result[p[0],p[1]] = p[2]
    return result if len(result)==len(set(result.values())) else {}


def bind_row(frame, line, pour):
    """同一条直线上的原株。缺任意一株就保留普通浇水记事，不续写收获。"""
    active = plants(frame)
    if (len(line) < 2 or not all(p in active for p in line)
            or line[0] != (pour.get("x"),pour.get("y")) or active[line[0]] != pour.get("plant")):
        return None
    return tuple((x,y,active[x,y]) for x,y in line)


def shared_harvest(frame, history, crops, workers, plots, left, signal):
    """房主摘了一株时，优先选同一垄仍可收的另一端。仅调整原责任田内的任务。"""
    host = frame.get("host") or {}
    point = host.get("x"),host.get("y")
    if not history.rows or host.get("map")!="Farm" or not _tile(point):
        return
    ready = farm_schedule._tiles(crops,plots)
    if not any(op=="harvest" for _,op in ready.values()):
        return
    active = plants(frame)
    for seat,rows in history.rows.items():
        worker = workers.get(seat)
        if not worker or left[seat]<1 or not farm_schedule._capacity(worker).get("harvest"):
            continue
        for since,line in rows:
            if signal:
                start = signal.get("x"),signal.get("y")
                if (*start,signal.get("plant")) not in line or active.get(start) not in (None,signal.get("plant")):
                    continue
            else:
                start = point
                if min(max(abs(x-point[0]),abs(y-point[1])) for x,y,_ in line)>6:
                    continue
            choices = [(x,y,key) for x,y,key in line if (x,y)!=point and (not signal or (x,y)!=start)
                       and ready.get((x,y))==(seat,"harvest") and active.get((x,y))==key
                       and farm_schedule.can_work(worker,(x,y))]
            if len(choices)>=(1 if signal else 2):
                target = max(choices,key=lambda p: abs(p[0]-start[0])+abs(p[1]-start[1]))
                return seat,since,line,target


def field_confirmed(frame,task):
    """分屏各持一份农场时，等待房主新样本。缺项本身不算完成。"""
    tile = tuple(task["tile"])
    farm = frame["routine"]["farm"]
    active = plants(frame)
    if task["action"]=="water":
        return active.get(tile)==task["plant"] and list(tile) in farm.get("settled",[])
    return tile not in active and any((p.get("x"),p.get("y"))==tile for p in farm.get("empty",[]))


def _line(data):
    try:
        row = json.loads(data)
    except (ValueError,TypeError,RecursionError):
        return ()
    found = _tiles(row)
    if len(found)<2:
        return ()
    (x,y),(a,b) = list(found)[:2]
    dx,dy = a-x,b-y
    if abs(dx)+abs(dy)!=1 or any(p!=(x+i*dx,y+i*dy) for i,p in enumerate(found)):
        return ()
    return tuple(map(tuple,row))


def record(db, progress, event, roster):
    day = progress.get("day")
    if not crew.SAVE or not crew.HOST or not journal._day(day):
        return
    scope = crew.SAVE,crew.HOST
    try:
        db.execute("""CREATE TABLE IF NOT EXISTS team_events(
            farm TEXT, host TEXT, day INTEGER, code TEXT, actor TEXT, other TEXT, since INTEGER, data TEXT,
            UNIQUE(farm,host,day,code,actor,other))""")
        insert = "INSERT OR IGNORE INTO team_events VALUES(?,?,?,?,?,?,?,?)"
        if roster and all(journal._id(i) for i in roster):
            db.executemany(insert,(scope+(day,"present",i,"0",day,None) for i in roster))
        if event is None:
            return
        ids = progress["farmers"]
        a = ids.get(event.seat)
        b = ids.get(event.other) if event.other else "0"
        if not journal._id(a) or a==b or (event.code=="welcome" and not journal._id(b)):
            return
        code = event.code
        data = None
        since = event.since if event.since is not None else day
        if code=="row":
            data = json.dumps(event.plants,separators=(",",":"))
            if not _line(data):
                return
        elif code!="cast":
            root = {"picked":"row","ripe":"row","rainfish":"cast","rain":"cast","welcome":"present"}.get(code)
            if not root or not journal._day(since) or not (4 if code=="welcome" else 1)<=day-since<=28:
                return
            check = """SELECT 1 FROM team_events WHERE farm=? AND host=? AND day=? AND code=? AND actor=?"""
            if not db.execute(check,scope+(since,root,a)).fetchone():
                return
            if code=="welcome" and not db.execute(check,scope+(since,root,b)).fetchone():
                return
        db.execute(insert,scope+(day,code,a,b,since,data))
        if code=="rainfish":
            db.execute(insert,scope+(day,"cast",a,"0",day,None))
    except sqlite3.Error:
        if not db.in_transaction:
            raise


def load(day, actors):
    """一天只读一次。未见的游戏日不补齐，换人后按角色而非席位找回前因。"""
    result = History()
    path = farm_ledger._path()
    if not path.is_file():
        return result
    seats = {v[0]:s for s,v in actors.items()}
    try:
        with closing(sqlite3.connect(path.as_uri()+"?mode=ro",uri=True,timeout=.05)) as db:
            rows = db.execute("""SELECT day,code,actor,since,data FROM team_events
                WHERE farm=? AND host=? AND day BETWEEN ? AND ? ORDER BY day DESC,rowid DESC""",
                (crew.SAVE,crew.HOST,max(0,day-28),day)).fetchall()
    except (sqlite3.Error,OSError):
        return result
    finished,invited = set(),set()
    for date,code,actor,since,data in rows:
        seat = seats.get(actor)
        if not seat or not journal._day(date) or not journal._day(since):
            continue
        if code=="present":
            result.history.setdefault(date,set()).add(actor)
        elif code=="picked":
            finished.add((seat,since))
        elif code=="rain":
            invited.add((seat,since))
        if date==day:
            result.today.add(code)
        elif code=="row" and (seat,date) not in finished and (line:=_line(data)):
            result.rows.setdefault(seat,[]).append((date,line))
        elif code=="cast" and seat not in result.casts:
            result.casts[seat] = date
    result.casts = {s:d for s,d in result.casts.items() if (s,d) not in invited}
    return result
