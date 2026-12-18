"""原生菜单选择只允许使用当前游戏端发给该席位的按钮。"""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import farm_actions as a


class TestActions(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.multiple(a.crew, SAVE="trial", HOST="host"))
        self.dir = TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        p = patch.object(a.tempfile, "gettempdir", return_value=self.dir.name)
        p.start()
        self.addCleanup(p.stop)
        self.path = Path(self.dir.name)/("stardew-trio-" + "f"*32 + "-p2.action")
        self.screen = dict(name="Codex", buttons=[dict(id="a", label="做一件衬衫", op="craft.start", confirm=True)])
        self.view = dict(save=a.crew.SAVE, paused=False, control=dict(session="f"*32, players={"p2":self.screen, "p1":dict(name=a.crew.HOST)}))

    def read(self):
        return self.view

    def test_panel_identity(self):
        self.assertEqual(a.list_actions("p2", read=self.read)["name"], "Codex")
        self.assertRaises(RuntimeError, a.list_actions,"p3", read=self.read)
        self.view["control"]["players"]["p1"]["name"]="unrelated"
        self.assertRaises(RuntimeError, a.list_actions,"p2", read=self.read)
        self.view["control"]["players"]["p1"]["name"]=a.crew.HOST
        self.screen["name"] = "Gemini"
        self.assertRaises(RuntimeError, a.list_actions,"p2", read=self.read)

    def test_old_button_and_pause(self):
        self.assertRaises(RuntimeError, a.submit, "p2", "b", True, read=self.read)
        self.view["paused"] = True
        self.assertRaises(RuntimeError, a.submit, "p2", "a", True, read=self.read)
        self.view["save"] = "other"
        self.assertRaises(RuntimeError, a.list_actions,"p2", read=self.read)
        self.assertFalse(self.path.exists())

    def test_confirmation_required(self):
        self.assertRaises(ValueError, a.submit,"p2","a", read=self.read)
        self.assertRaises(ValueError, a.submit,"p2","a","true",read=self.read)
        self.assertFalse(self.path.exists())

    def test_do_not_overwrite_pending(self):
        self.path.write_text("existing",encoding="utf8")
        with self.assertRaises(RuntimeError):
            a.submit("p2","a",True,read=self.read)
        self.assertEqual(self.path.read_text("utf8"),"existing")
        self.assertEqual(list(self.path.parent.iterdir()),[self.path])

    def test_reply_matches_request(self):
        def tick(seconds):
            data=json.loads(self.path.read_text("utf8"))
            self.assertEqual(set(data), {"request","expires","id","confirmed"})
            self.assertTrue(data["confirmed"])
            self.screen["receipt"]=dict(request=data["request"],result="ok")
        self.screen["receipt"] = dict(request="old",result="last")
        with patch.object(a.time, "sleep",side_effect=tick) as delay:
            self.assertEqual(a.submit("p2","a",True,read=self.read)["result"],"ok")
            delay.assert_called_once()

    def test_day_changed_no_retry(self):
        def tick(seconds):
            self.view["control"]["session"]="b"*32
        with patch.object(a.time,"sleep",side_effect=tick), self.assertRaisesRegex(RuntimeError, "未收到"):
            a.submit("p2","a",True,read=self.read)
        self.assertTrue(self.path.is_file())
