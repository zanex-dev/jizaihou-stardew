"""只读本地日程账本，把最近一季双方已核实的出游带到下一次邀请。"""

from contextlib import closing
import json
import sqlite3
import time

import farm_crew as crew
from farm_gateway import OUTING_MAPS
import farm_ledger


_SEASON = {"spring":"春天", "summer":"夏天", "fall":"秋天", "winter":"冬天"}
_WEATHER = {"Sun":"晴天", "Wind":"有风", "Rain":"下雨", "Storm":"有雷雨", "GreenRain":"绿雨", "Snow":"下雪"}
_RAIN = ("Rain", "Storm")


def _host(frame):
    native = frame["control"]["native"]
    stamp = native.get("hostUpdated")
    if "hostUpdated" in native and (type(stamp) is not int or not 0 <= int(time.time()*1000) - stamp <= 3000):
        return {}
    host = native.get("host")
    return host if isinstance(host, dict) and host.get("name", crew.HOST) == crew.HOST else {}


def rain(frame):
    return _host(frame).get("weather") in _RAIN


def saloon_open(frame):
    # 午后才发起避雨邀请，实际开门时间及通行条件继续由桥接按原版门判定。
    host = _host(frame)
    if host.get("weather") not in _RAIN or not 1200 <= frame["time"] < 1800:
        return False
    calendar = host.get("calendar", [])
    return isinstance(calendar, list) and all(
        isinstance(event, dict) and not (event.get("festival") and event.get("day") == host.get("dayOfMonth"))
        for event in calendar)


def _verified(day, actors, action):
    # 同一天同一轮最多一次双人邀请，须两张原单同地点且都完成。跟随房主则每次单独核对。
    paired = action == "outing"
    labels = {name:name for name in OUTING_MAPS.values()} if paired else farm_ledger.WALK_PLACES
    path = farm_ledger._path()
    if not crew.SAVE or not crew.HOST or not path.is_file():
        return
    with closing(sqlite3.connect(path.as_uri()+"?mode=ro", uri=True, timeout=.05)) as db:
        rows = db.execute("""
            SELECT j.day, min(j.seat), max(j.seat), min(j.target), r.progress
            FROM jobs j JOIN rounds r ON r.id=j.round
            WHERE r.farm=? AND r.host=? AND j.action=? AND j.day>=? AND j.day<?
            GROUP BY j.round, j.day, CASE WHEN j.action='follow' THEN j.rowid END
            HAVING count(*)=? AND count(DISTINCT j.seat)=count(*)
               AND count(j.target)=count(*) AND min(j.target)=max(j.target)
               AND count(*) FILTER (WHERE j.result='done')=count(*)
            ORDER BY j.day DESC, max(j.rowid) DESC LIMIT 28
        """, (crew.SAVE, crew.HOST, action, max(0, day-28), day, 2 if paired else 1))
        for date, a, b, target, data in rows:
            place = labels.get(target)
            if type(date) is not int or a not in actors or b not in actors or not place:
                continue
            progress = json.loads(data)
            farmers = progress.get("farmers") if isinstance(progress, dict) else None
            if (isinstance(farmers, dict) and farmers.get(a) == actors[a][0] and farmers.get(b) == actors[b][0]
                    and (not paired or farmers[a] != farmers[b])):
                yield day - date, frozenset((a,b)), place


def _recent(day, actors, action):
    try:
        return list(_verified(day, actors, action))
    except (OSError, sqlite3.Error, ValueError, TypeError, RecursionError):
        # 记忆缺失不影响派工、返程和收工。
        return []


def _when(age):
    return {1:"昨天", 2:"前天"}.get(age, f"{age} 天前")


def walk_recall(day, actors):
    walks = _recent(day, actors, "follow")
    if walks:
        age, (seat,), place = walks[0]
        return seat, f"{_when(age)}你们一起去过{place}。"


class Memories:
    def __init__(self, day, actors):
        self.recent = _recent(day, actors, "outing")

    def recall(self):
        if not self.recent:
            return ""
        age, pair, place = self.recent[0]
        a, b = sorted(pair)
        return f"{_when(age)} {a.upper()} 和 {b.upper()} 一起去过{place}。"

    def choose(self, seats, offset):
        # 三人都空闲时，最近两天的组合先轮休，再优先过去常结伴的两人。平分沿用轮转。
        n = len(seats)
        pairs = ((seats[i%n], seats[(i+1)%n]) for i in range(offset, offset+n))

        def score(pair):
            members = set(pair)
            ages = [age for age, previous, _ in self.recent if previous == members]
            return (min(3, ages[0]) if ages else 3), len(ages)

        return max(pairs, key=score)

    def prepare(self, invite, frame):
        host = _host(frame)
        season = host.get("season") or frame.get("routine", {}).get("farm", {}).get("season")
        facts = ((_SEASON, season), (_WEATHER, host.get("weather")))
        today = "，".join(labels[key] for labels,key in facts if isinstance(key, str) and key in labels)
        pair = set(invite.keys)
        places = dict.fromkeys(place for _, previous, place in self.recent if previous == pair)
        history = "你们最近一起去过" + "、".join(places) + "。" if places else "最近没有你们一起出游的记录。"
        invite.context = (today + "。" if today else "") + history
        invite.places = tuple(p for p in OUTING_MAPS if p != "Saloon" or saloon_open(frame))
