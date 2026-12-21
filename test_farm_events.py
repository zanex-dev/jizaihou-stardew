"""事件前因、后续与隔离。只使用临时账本和模拟田况。"""
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import farm_crew as crew
import farm_events as events
import farm_journal
import farm_ledger


class EventTests(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.multiple(crew, ROOT=root, SAVE="save", HOST="host"))
        self.enterContext(patch.object(tempfile,"tempdir",str(root)))
        self.session = "1"*32
        self.path = root / f"stardew-trio-{self.session}.journal"
        self.people = {"p2":["-15",1],"p3":["22",2]}
        self.farmers = {s:v[0] for s,v in self.people.items()}
        self.line = ((1,3,"a"*32),(2,3,"b"*32),(3,3,"c"*32))
        self.book = self.enterContext(farm_ledger.recording(None))

    def save(self,day,event=None,roster=None,**kw):
        self.book.save(dict(day=day,farmers=self.farmers),event=event,roster=roster,**kw)

    def test_confirmed_pick_links_two_dates_and_exports_no_plant_tokens(self):
        self.save(2, events.Event("row","p2",plants=self.line), memory=("water","p2",None))
        past = events.load(6,self.people)
        self.assertEqual(past.rows["p2"], [(2,self.line)])
        self.save(6,events.Event("picked","p2",2))
        self.save(6,events.Event("picked","p2",2))
        self.assertTrue(farm_journal.publish(self.session,6,self.people))
        self.assertEqual(self.path.read_bytes(),b"6 picked -15 0 2\n2 water -15 0\n")
        self.assertFalse(events.load(7,self.people).rows)

    def test_missing_wrong_or_future_root_never_makes_a_sequel(self):
        self.save(2,events.Event("cast","p2"))
        for event in (events.Event("picked","p2",2),events.Event("rainfish","p3",2),
                      events.Event("rainfish","p2",4),events.Event("welcome","p2",2,other="p3")):
            self.save(4,event)
        self.assertEqual(farm_journal.entries(4,self.people),[])
        self.assertFalse(events.load(1,self.people).casts)
        self.assertEqual(events.load(4,self.people).casts,{"p2":2})
        self.save(4,events.Event("rainfish","p2",2))
        self.assertEqual(farm_journal.entries(4,self.people),[(4,"rainfish","-15","0",2)])
        self.assertEqual(farm_journal.entries(3,self.people),[])

    def test_names_seats_team_host_and_new_round(self):
        self.save(9,events.Event("cast","p2"))
        self.save(9,events.Event("row","p2",plants=self.line))
        self.assertEqual(events.load(10,{"p3":["-15",3]}).casts,{"p3":9})
        self.assertFalse(events.load(10,{"p2":["22",2]}).rows)
        self.assertFalse(events.load(40,self.people).casts)
        for field in ("SAVE","HOST"):
            with patch.object(crew,field,"other"):
                self.assertFalse(events.load(10,self.people).rows)
        self.save(10,events.Event("rain","p2",9))
        self.assertFalse(events.load(11,self.people).casts)
        self.save(11,events.Event("cast","p2"))
        self.assertEqual(events.load(12,self.people).casts,{"p2":11})

    def test_unknown_or_failed_job_is_never_part_of_history(self):
        self.save(2, start=("p2",dict(action="follow")), event=events.Event("cast","p2"))
        self.save(2, finish=("p2","unknown"),event=events.Event("cast","p2"))
        self.assertFalse(events.load(3,self.people).casts)

    def test_part_day_presence_and_missing_days(self):
        for day in (1,2,3,5):
            self.save(day,roster=("-15",) if day in (2,3) else ("-15","22"))
        self.assertNotIn(4,events.load(5,self.people).history)
        self.save(5,roster=("-15",))
        self.assertEqual(events.load(5,self.people).history[5],{"-15","22"})
        self.assertFalse(events.load(5,self.people).history.get(0))

    def test_replant_and_unobserved_match_are_rejected(self):
        frame = {"routine":{"farm":{"plants":list(self.line)}}}
        hit = dict(x=1,y=3,plant="a"*32)
        line = [(x,y) for x,y,_ in self.line]
        self.assertEqual(events.bind_row(frame,line,hit),self.line)
        self.assertIsNone(events.bind_row(frame,line,dict(hit,plant="9"*32)))
        frame["routine"]["farm"]["plants"].pop()
        self.assertIsNone(events.bind_row(frame,line,hit))
        self.assertIsNone(events.bind_row(frame,line,{}))

    def test_broken_optional_history_does_not_lose_the_job(self):
        self.book.db.execute("CREATE TABLE team_events(bad)")
        self.save(2,start=("p2",dict(action="follow")))
        self.save(2,finish=("p2","done"),event=events.Event("cast","p2"))
        self.assertEqual(farm_ledger.latest()["recent"][0][-1],"done")
        self.assertFalse(events.load(4,self.people).casts)
