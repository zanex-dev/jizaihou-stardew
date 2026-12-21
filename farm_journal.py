"""农场共同日记。只记核实过的首次经历，给当前游戏会话一份只读摘录。"""

from contextlib import closing
import json
from pathlib import Path
import re
import sqlite3
import tempfile

import farm_crew as crew
from farm_gateway import OUTING_MAPS
import farm_ledger


_SINGLE = ("water", "gate", "path", "greet", "follow", "cast")
_SEATS = ("p2", "p3", "p4")
_PLACES = {label:code for code,label in OUTING_MAPS.items()}


def _day(value):
    return type(value) is int and 0 <= value < 1 << 31


def _id(value):
    return (isinstance(value, str) and re.fullmatch(r"-?[1-9][0-9]{0,18}", value)
            and -(1 << 63) <= int(value) < 1 << 63)


def _entry(day, code, a, b):
    if not _day(day) or not isinstance(code, str) or not _id(a):
        return None
    if code in _SINGLE:
        return (day,code,a,b) if b == "0" else None
    if not _id(b) or a == b:
        return None
    if code in OUTING_MAPS:
        a,b = sorted((a,b), key=int)
    elif code != "relay":
        return None
    return day,code,a,b


def _bound(day, farmers, code, seat, partner):
    if not isinstance(farmers, dict) or seat not in _SEATS:
        return None
    if partner is not None and (partner not in _SEATS or code in _SINGLE):
        return None
    return _entry(day, code, farmers.get(seat), "0" if partner is None else farmers.get(partner))


def _legacy(db, day):
    # 旧日程每天每轮至多一趟出游。两张原单都完成、同地、不同人才认账。
    rows = db.execute("""
        SELECT j.day, j.action, min(j.seat), max(j.seat), min(j.target), r.progress
        FROM jobs j JOIN rounds r ON r.id=j.round
        WHERE r.farm=? AND r.host=? AND j.day BETWEEN 0 AND ?
          AND j.action IN ('follow','greet','outing')
        GROUP BY j.round, j.day, j.action, CASE WHEN j.action!='outing' THEN j.rowid END
        HAVING count(*)=CASE WHEN j.action='outing' THEN 2 ELSE 1 END
           AND count(DISTINCT j.seat)=count(*) AND count(j.target)=count(*) AND min(j.target)=max(j.target)
           AND count(*) FILTER (WHERE j.result='done')=count(*)
        ORDER BY j.day, max(j.rowid)
    """, (crew.SAVE, crew.HOST, day))
    for date,action,seat,other,target,data in rows:
        if (action == "follow" and target not in farm_ledger.WALK_PLACES
                or action == "greet" and target != "一起浇水"):
            continue
        try:
            progress = json.loads(data)
        except (TypeError, ValueError, RecursionError):
            continue
        if not isinstance(progress, dict):
            continue
        code = _PLACES.get(target) if action == "outing" else action
        entry = _bound(date, progress.get("farmers"), code, seat, other if action == "outing" else None)
        if entry:
            yield entry


def remember(db, progress, memory):
    """跟随账本事务写入。每个存档和房主首次记事时顺带收录可核对的旧回执。"""
    if (not crew.SAVE or not crew.HOST or not isinstance(progress, dict)
            or not isinstance(memory, tuple) or len(memory) != 3):
        return
    entry = _bound(progress.get("day"), progress.get("farmers"), *memory)
    if not entry:
        return
    scope = crew.SAVE, crew.HOST
    insert = "INSERT OR IGNORE INTO journal(farm,host,day,code,farmer1,farmer2) VALUES(?,?,?,?,?,?)"
    try:
        db.execute("""CREATE TABLE IF NOT EXISTS journal(
            farm TEXT, host TEXT, day INTEGER, code TEXT, farmer1 TEXT, farmer2 TEXT,
            UNIQUE(farm,host,code,farmer1,farmer2))""")
        if not db.execute("SELECT 1 FROM journal WHERE farm=? AND host=? LIMIT 1", scope).fetchone():
            db.executemany(insert, (scope + row for row in _legacy(db, entry[0])))
        db.execute(insert, scope + entry)
    except sqlite3.Error:
        # 日记表异常不影响主账本。若 SQLite 已回滚整笔事务，仍由账本处理写入失败。
        if not db.in_transaction:
            raise


def _entries(day, actors):
    path = farm_ledger._path()
    if not crew.SAVE or not crew.HOST or not _day(day) or not isinstance(actors, dict) or not path.is_file():
        return []
    ids = {v[0] for s,v in actors.items() if s in _SEATS and isinstance(v,(list,tuple))
           and len(v) == 2 and _id(v[0])}
    if not ids:
        return []
    with closing(sqlite3.connect(path.as_uri()+"?mode=ro", uri=True, timeout=.05)) as db:
        db.execute("BEGIN")
        rows = []
        if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='journal'").fetchone():
            rows = db.execute("""SELECT day,code,farmer1,farmer2 FROM journal
                WHERE farm=? AND host=? ORDER BY day, rowid""", (crew.SAVE,crew.HOST)).fetchall()
        firsts = {}
        for row in rows or _legacy(db, day):
            entry = _entry(*row)
            if entry and entry[0] <= day and entry[2] in ids and (entry[3] == "0" or entry[3] in ids):
                firsts.setdefault(entry[1:], entry)
        items = list(firsts.values())
        if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='team_events'").fetchone():
            sequels = db.execute("""SELECT day,code,actor,other,since FROM team_events
                WHERE farm=? AND host=? AND code IN ('picked','rainfish','welcome') AND day<=?
                ORDER BY day,rowid""", (crew.SAVE,crew.HOST,day))
            for date,code,a,b,since in sequels:
                if (a in ids and _day(date) and _day(since) and (4 if code=="welcome" else 1)<=date-since<=28
                        and (b in ids and b!=a if code=="welcome" else b=="0")):
                    items.append((date,code,a,b,since))
        return sorted(items,key=lambda row: row[0])[-24:][::-1]


def entries(day, actors):
    """只读查询当前农民的日记，按日期、同日首次写入顺序倒排。"""
    try:
        return _entries(day, actors)
    except (sqlite3.Error, OSError):
        return []


def publish(session, day, actors):
    """只导出固定代码和数字，换班或没有记录时也以空文件覆盖旧会话摘录。"""
    if not isinstance(session, str) or not re.fullmatch(r"[0-9a-f]{32}", session):
        return False
    try:
        path = Path(tempfile.gettempdir()) / f"stardew-trio-{session}.journal"
        data = "".join(" ".join(map(str,row))+"\n" for row in _entries(day,actors))
        tmp = tempfile.NamedTemporaryFile(dir=path.parent, delete=False)
        source = Path(tmp.name)
        try:
            with tmp:
                tmp.write(data.encode("ascii"))
            source.replace(path)
        finally:
            source.unlink(missing_ok=True)
        return True
    except (OSError, sqlite3.Error):
        return False
