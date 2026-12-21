"""共同日记只用临时账本和临时会话文件。"""

from itertools import combinations, permutations
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

import farm_crew as crew
import farm_journal as journal
import farm_ledger as ledger


class JournalTest(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.multiple(crew, ROOT=root, SAVE="test-save", HOST="test-host"))
        self.enterContext(patch.object(tempfile, "tempdir", str(root)))
        self.session = "ab01" * 8
        self.path = root / f"stardew-trio-{self.session}.journal"
        self.actors = {"p2":["-11",1], "p3":["2",2], "p4":["30",3]}
        self.state = dict(day=0, farmers={s:v[0] for s,v in self.actors.items()}, note="私人信息")

    def write(self, *memories):
        with ledger.recording(None) as book:
            for memory in memories:
                book.save(self.state, memory=memory)

    def test_firsts_across_rounds_same_day_order_and_direction(self):
        self.write(("water","p2",None), ("Forest","p3","p2"), ("relay","p3","p2"))
        old = ledger.latest()
        self.state["day"] = 34
        with ledger.recording(old) as book:
            book.save(self.state, memory=("gate","p3",None))
        self.write(("relay","p2","p3"), ("Forest","p2","p3"), ("water","p2",None))
        self.assertEqual(journal.entries(34, self.actors), [
            (34,"relay","-11","2"), (34,"gate","2","0"), (0,"relay","2","-11"),
            (0,"Forest","-11","2"), (0,"water","-11","0")])
        self.assertEqual(len(journal.entries(0, self.actors)), 3)

    def test_scope_uses_current_ids_not_seats_or_screens(self):
        self.write(("follow","p3",None), ("Town","p2","p3"))
        self.assertEqual(journal.entries(0, {"p4":["2",3]}), [(0,"follow","2","0")])
        for scope in (dict(HOST="other"), dict(SAVE="other"), dict(HOST=""), dict(SAVE="")):
            with patch.multiple(crew, **scope):
                self.assertFalse(journal.entries(0, self.actors))
        for actors in (None, {}, {"p3":["3",2]}, {"p3":[]}, {"p1":["2",1]}, {"p3":"2"}):
            self.assertFalse(journal.entries(0, actors))
        for day in (-1, True, "2", 2**31):
            self.assertFalse(journal.entries(day, self.actors))

    def test_bad_mementos_and_failed_or_pending_jobs_do_not_change_progress(self):
        with ledger.recording(None) as book:
            for bad in ((), ([], "p2", None), ("secret","p2",None), ("path",[],"p3"),
                        ("water","p2","p3"), ("Town","p2",None), ("relay","p2","p2"), ("gate","p1",None)):
                book.save(self.state, memory=bad)
            m = ("water","p2",None)
            book.save(self.state, start=("p2",dict(action="water")), memory=m)
            book.save(self.state, finish=("p2","blocked"), memory=m)
        self.assertFalse(journal.entries(0, self.actors))
        self.assertEqual(ledger.latest()["recent"], [(0,"p2","water","","blocked")])
        self.assertEqual(ledger.latest()["revision"], 10)

    def test_ids_are_canonical_nonzero_signed_longs_on_write_and_read(self):
        lo, hi = str(-(1<<63)), str((1<<63)-1)
        actors = {"p2":[lo,1], "p3":[hi,2]}
        with ledger.recording(None) as book:
            for bad in ("", "0", "-0", "+1", "02", "２", "2\n", str(1<<63), str(-(1<<63)-1), 2, None):
                book.save(dict(self.state, farmers={"p2":bad}), memory=("path","p2",None))
            book.save(dict(self.state, farmers={"p2":lo,"p3":hi}), memory=("Saloon","p2","p3"))
            self.assertEqual(book.db.execute("SELECT count(*) FROM journal").fetchone(), (1,))
            with book.db:
                book.db.executemany("INSERT INTO journal VALUES(?,?,?,?,?,?)", [
                    (crew.SAVE,crew.HOST,0,code,lo,b) for code,b in (
                        ("private\nevent","0"), ("gate",hi), ("water","03"), ("relay",lo), ("BusStop","0"))])
        self.assertTrue(journal.publish(self.session, 0, actors))
        self.assertEqual(self.path.read_bytes(), f"0 Saloon {lo} {hi}\n".encode("ascii"))

    def test_bound_applies_after_identity_filter(self):
        self.write(*((c,a,None) for c in ("water","gate","path","follow","greet") for a in self.actors),
                   *(("relay",a,b) for a,b in permutations(self.actors,2)),
                   *((c,a,b) for c in ("BusStop","Town","Forest","Saloon") for a,b in combinations(self.actors,2)))
        self.assertEqual(len(journal.entries(0, self.actors)), 24)
        self.assertEqual(len(journal.entries(0, {"p2":self.actors["p2"]})), 5)

    def test_missing_empty_and_atomic_replacement(self):
        self.path.write_bytes(b"old")
        for session in ("../file", self.session.upper(), self.session+"\n", None):
            self.assertFalse(journal.publish(session, 0, self.actors))
        self.assertEqual(self.path.read_bytes(), b"old")
        with patch.object(Path, "replace", side_effect=PermissionError):
            self.assertFalse(journal.publish(self.session, 0, self.actors))
        self.assertEqual(list(crew.ROOT.iterdir()), [self.path])
        self.assertEqual(self.path.read_bytes(), b"old")
        self.assertTrue(journal.publish(self.session, 0, self.actors))
        self.assertEqual(self.path.read_bytes(), b"")
        self.assertFalse(ledger._path().exists())

    def test_failed_write_leaves_no_partial_or_temp_file(self):
        self.path.write_bytes(b"old")
        self.write(("gate","p2",None))
        files = set(crew.ROOT.iterdir())
        create = tempfile.NamedTemporaryFile

        def fail(**options):
            tmp = create(**options)
            tmp.write(b"partial")
            tmp.write = Mock(side_effect=OSError)
            return tmp

        with patch.object(tempfile, "NamedTemporaryFile", side_effect=fail):
            self.assertFalse(journal.publish(self.session, 0, self.actors))
        self.assertEqual(set(crew.ROOT.iterdir()), files)
        self.assertEqual(self.path.read_bytes(), b"old")

    def test_stale_round_cannot_publish_an_uncommitted_milestone(self):
        self.write(("path","p3",None))
        previous = ledger.latest()
        with ledger.recording(previous) as book:
            book.save(self.state, memory=("gate","p2",None))
        with ledger.recording(previous) as stale, self.assertRaises(RuntimeError):
            stale.save(self.state, memory=("water","p2",None))
        self.assertTrue(journal.publish(self.session, 0, self.actors))
        self.assertEqual(self.path.read_bytes(), b"0 gate -11 0\n0 path 2 0\n")

    def test_unusable_journal_never_blocks_a_receipt(self):
        with ledger.recording(None) as book:
            book.db.execute("CREATE TABLE journal(wrong TEXT)")
            book.save(self.state, start=("p3",dict(action="water")))
            book.save(self.state, finish=("p3","done"), memory=("water","p3",None))
        self.assertEqual(ledger.latest()["recent"], [(0,"p3","water","","done")])
        self.assertFalse(journal.entries(0, self.actors))

    def test_old_receipts_are_read_only_until_first_new_memory(self):
        def old(day, *jobs):
            state = dict(self.state, day=day)
            with ledger.recording(None) as book:
                for seat,op,target,status in jobs:
                    book.save(state, start=(seat,dict(action=op,target=target)))
                    book.save(state, finish=(seat,status))

        a, b = ("p2","outing","森林","done"), ("p3","outing","森林","done")
        old(0, ("p2","follow","Beach","done"), ("p3","greet","一起浇水","done"), a, b)
        old(1, a)
        old(1, ("p4","outing","森林","done"))
        old(2, a, ("p4","outing","酒吧","done"))
        old(3, a, ("p4","outing","森林","returned"))
        old(4, ("p4","follow","private","done"), ("p4","greet","一起浇水","unknown"),
            ("p4","greet","岸边碰头","done"))
        expected = [(0,"Forest","-11","2"), (0,"greet","2","0"), (0,"follow","-11","0")]
        self.assertEqual(journal.entries(4, self.actors), expected)
        self.state["day"] = 5
        self.write(("gate","p4",None), ("Forest","p2","p3"))
        self.assertEqual(journal.entries(5, self.actors), [(5,"gate","30","0"), *expected])
