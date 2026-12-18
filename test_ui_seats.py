"""离线覆盖实际席位配置、隐藏派单台和单次请求，不连接游戏。"""
import contextlib
from importlib.util import module_from_spec, spec_from_file_location
import io
from itertools import combinations
import json
import os
from pathlib import Path
import sys
import tempfile
import tkinter as tk
from types import SimpleNamespace
import unittest
from unittest.mock import patch


def load(name):
    spec = spec_from_file_location(name, Path(__file__).with_name(name + ".py"))
    module = module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class ConfiguredSeats(unittest.TestCase):
    def setUp(self):
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.config = self.folder / "co-op.json"
        self.enterContext(patch.dict(os.environ, STARDEW_TRIO_CONFIG=str(self.config)))
        self.enterContext(patch.object(tempfile, "tempdir", str(self.folder)))

    def configured(self, names):
        data = {s: dict(name=name, backend="codex", model="offline") for s, name in names.items()}
        self.config.write_text(json.dumps(dict(seats=data), ensure_ascii=False), encoding="utf8")
        seats = load("farm_seats")
        crew = SimpleNamespace(SEATS=seats.SEATS, SAVE="demo", HOST="玩家")
        with patch.dict(sys.modules, farm_crew=crew, farm_seats=seats):
            return load("farm_actions"), load("farm_panel")

    def test_every_nonempty_subset_and_disabled_seats(self):
        names = {"p4": "夏禾", "p3": "青梅", "p2": "小麦"}
        for n in (1, 2, 3):
            for subset in combinations(names, n):
                with self.subTest(subset=subset):
                    a, ui = self.configured({s: names[s] for s in subset})
                    self.assertEqual(a.SEATS, ("p1", *sorted(subset)))
                    self.assertEqual(tuple(ui.SEATS), a.SEATS)
                    for seat, name in names.items():
                        label = ui.order_lines({"ticket": {"to": seat}})[0]
                        if seat in subset:
                            self.assertIn(name, label)
                        else:
                            self.assertIn("未启用", label)
                            with self.assertRaises(ValueError):
                                a.list_actions(seat, read=lambda: self.fail("read disabled seat"))

    def test_p4_tab_and_cli_roundtrip(self):
        a, ui = self.configured({"p4": "夏禾"})
        players = {s: dict(name=n, map="Farm", menu=None, receipt=None, buttons=[])
                   for s, n in (("p1","玩家"),("p4","夏禾"))}
        players["p4"]["buttons"] = [dict(id="slot", op="craft.start", label="确认制作", confirm=True)]
        frame = dict(save="demo", paused=False, control=dict(players=players, session="a"*32))
        a._host = lambda: frame
        root = tk.Tk()
        root.withdraw()
        panel = ui.FarmPanel(root, a)
        self.addCleanup(panel.close)
        self.assertEqual(tuple(panel.seats), ("p1","p4"))
        self.assertIn("夏禾", panel.seats["p4"].cget("text"))
        panel.seats["p4"].invoke()
        panel.switch("p3")
        self.assertEqual(panel.seat, "p4")
        with patch.object(sys, "argv", ["farm_actions.py","p4"]), contextlib.redirect_stdout(io.StringIO()) as out:
            a.main()
        self.assertEqual(json.loads(out.getvalue())["name"], "夏禾")
        def receive(_):
            request = json.loads((self.folder / ("stardew-trio-"+"a"*32+"-p4.action")).read_text())
            players["p4"]["receipt"] = dict(request=request["request"], result="ok")
        with patch.object(a.time, "sleep", side_effect=receive):
            self.assertEqual(a.submit("p4","slot",True)["result"],"ok")
        players["p4"]["name"]="别的玩家"
        with self.assertRaises(RuntimeError):
            a.list_actions("p4")


if __name__ == "__main__":
    unittest.main()
