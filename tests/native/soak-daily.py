"""用可控时钟运行八小时的日程循环。只用模拟帧，收件槽和账本均在临时目录。"""
from copy import deepcopy
from pathlib import Path
import sys
import time
from unittest.mock import patch
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
if len(sys.argv) == 2:
    package = Path(sys.argv[1]).resolve(strict=True)
    with ZipFile(package) as bundle:
        controller, = (p for p in bundle.namelist() if p.count("/") == 1 and p.endswith("/farm_daily.py"))
    sys.path.insert(0, str(package / Path(controller).parent))

from test_farm_cooperation import Cooperation, d

POLL = d.POLL


def check(ok, msg):
    if not ok:
        raise ValueError(msg)


def main(case):
    if len(sys.argv) == 2:
        check(package in Path(d.__file__).parents, "没有加载指定的控制器包")
    clock = 0
    check(d.POLL == POLL == .5, "必须按正式调度间隔运行")
    polls = int(8 * 3600 / d.POLL)
    openings = set()
    calls = []
    end = lambda day: round((day-3)*polls/28)
    field = {5: "p2", 8: "p3"}
    case.crops[:] = [dict(x=x, y=1, water=True, harvest=False) for x in field]
    case.enterContext(patch.object(d.crew, "STOP", case.root/"crew.stop"))

    def now():
        return 1000 + clock*d.POLL

    def pause(seconds):
        nonlocal clock
        check(seconds == d.POLL, "意外的等待方式")
        clock += 1
        check(clock <= polls+5, "日程超时")
        # 仅在实际有投递时让工作线程运行，其他时刻只推进模拟时钟。
        if 1500 <= clock-end(case.control["day"]-1) < 1506:
            time.sleep(.008)
        return False

    def read():
        with case.lock:
            day = case.control["day"]
            offset = clock - end(day-1)
            if 400 <= offset < 406:
                raise ConnectionResetError("测试断读")
            if 1250 <= offset < 1254:
                return None
            ts = int(now()*1000)
            case.native.update(farmUpdated=ts, seq=case.native["seq"]+1)
            for row in case.rows.values():
                row.update(updated=ts, worldUpdated=ts, grantUntil=ts+30000-(clock%60)*500)
            if clock >= end(day):
                case.frame["time"] = 2200
                case.night["due"] = True
            cells = list("."*(16*14))
            for x in (3, 7):
                for y in range(14):
                    if y != 8 or offset < 1500:
                        cells[y*16+x] = "O"
            case.frame["routine"].update(updated=ts, paths=dict(day=day,started=ts-200,updated=ts,
                                           width=16,height=14,cells="".join(cells)))
            if offset >= 1500:
                openings.add(day)
            return deepcopy(case.frame)

    def received(job, receipt):
        x, y = job["args"]["tile"]
        day = job["day"]
        check(day in openings and job["op"] == "water" and y == 1 and job["seat"] == field[x], "提前或错席作业")
        check(clock < end(day) and case.rows[job["seat"]]["grantUntil"]-now()*1000 > 1000, "临期派单")
        calls.append((day,x))
        next(c for c in case.crops if c["x"] == x)["water"] = False

    def bedtime(frame):
        check(not any(c["water"] for c in case.crops), "当日任务遗漏")
        case.wake(frame)
        for c in case.crops:
            c["water"] = True

    case.after = received
    case.stop.wait = pause
    with patch.object(d.time, "time", now), patch.object(d.time, "monotonic", now), \
            patch.object(d.farm_actions, "_host", read), patch.object(d.Night, "handle", side_effect=bedtime):
        result = d.run(("p2","p3"), days=28, limit=1, report=case.report.append, stop=case.stop)
    state = d.farm_ledger.latest()
    check(state["status"] == "completed" and not state["uncertain"], result)
    check(sorted(calls) == [(day,x) for day in range(4,32) for x in field], "重复或缺失作业")
    check(sum("暂缓派单" in s for s in case.report) == sum("读数已恢复" in s for s in case.report) == 56, "断读次数")
    check(state["revision"] <= 28*10+1, "等候期间反复写账本")
    print(f"模拟 8 小时，{polls} 次半秒轮询，28 天，56 次断读恢复，{len(calls)} 格各完成一次。")
    print(f"账本版本 {state['revision']}，未核实任务为 0。")


if __name__ == "__main__":
    case = Cooperation()
    try:
        case.setUp()
        case.enterContext(patch.object(d, "POLL", POLL))
        main(case)
    finally:
        case.doCleanups()
