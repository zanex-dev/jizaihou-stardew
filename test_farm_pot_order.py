"""在隔离临时目录模拟游戏读标记和发布回执。"""
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

from farm_pot_order import tend


class PotOrderTest(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch("farm_pot_order.tempfile.gettempdir", return_value=str(self.root)))
        self.sleep = self.enterContext(patch("farm_pot_order.time.sleep"))
        self.ticket = {"id": "1234abcd" * 4, "to": "auto", "at": {"map": "Farm", "x": 3, "y": 8},
                       "pot": {"x": 4, "y": 9}}
        self.receipt = {"id": self.ticket["id"], "seat": "p3", "text": "已补鱼饵 ×1"}
        self.marker = self.root / f"stardew-trio-{self.ticket['id']}-p3.ready"
        self.current = Mock(return_value=True)
        self.read = Mock(return_value={"potReceipt": self.receipt})

    def test_only_matching_receipt_is_reported(self):
        snapshots = iter([None, dict(self.receipt, id="a" * 32),
                          dict(self.receipt, seat="p2"), dict(self.receipt, text=""), self.receipt])

        def read():
            self.assertEqual(self.marker.read_bytes(), b"")
            return {"help": self.ticket, "potReceipt": next(snapshots)}

        result = tend("p3", self.ticket, self.current, read)
        self.assertEqual(result, {"status": "reported", "text": self.receipt["text"]})
        self.assertEqual(self.sleep.call_count, 5)
        self.assertFalse(self.marker.exists())

    def test_direct_order_reports_game_refusal_verbatim(self):
        self.read.return_value = {"potReceipt": dict(self.receipt, seat="p2", text="背包放不下渔获，已留在笼内")}
        result = tend("p2", dict(self.ticket, to="p2"), self.current, self.read)
        self.assertEqual(result, {"status": "reported", "text": "背包放不下渔获，已留在笼内"})
        self.assertEqual(list(self.root.iterdir()), [])

    def test_invalid_signals_are_rejected_before_touch(self):
        cases = [("p1", {}), ("p4", {}), ("p3", {"to": "p2"}), ("p3", {"to": "p4"}),
                 ("p3", {"id": "../bad"}), ("p3", {"id": "F" * 32}), ("p3", {"id": "0" * 31}),
                 ("p3", {"pot": None}), ("p3", {"pot": {"x": 3, "y": 8}}),
                 ("p3", {"pot": {"x": 20, "y": 8}}), ("p3", {"at": None})]
        with patch.object(Path, "touch") as touch:
            for seat, changed in cases:
                with self.subTest(seat=seat, changed=changed):
                    result = tend(seat, dict(self.ticket, **changed), self.current, self.read)
                    self.assertEqual(result["status"], "cancelled")
            self.current.return_value = False
            self.assertEqual(tend("p3", self.ticket, self.current, self.read)["status"], "cancelled")
            touch.assert_not_called()
            self.read.assert_not_called()

    def test_withdrawal_during_wait_and_replacement_in_snapshot(self):
        self.current.side_effect = [True, False]
        self.assertEqual(tend("p3", self.ticket, self.current, self.read)["status"], "cancelled")
        self.read.assert_not_called()
        self.assertFalse(self.marker.exists())
        self.current.side_effect = None
        self.read.return_value = {"help": dict(self.ticket, id="a" * 32), "potReceipt": self.receipt}
        self.assertEqual(tend("p3", self.ticket, self.current, self.read)["status"], "cancelled")
        self.assertFalse(self.marker.exists())

    def test_timeout_never_resends(self):
        def read():
            if self.read.call_count == 1:
                self.marker.unlink()
            self.assertFalse(self.marker.exists())
            return {"potReceipt": dict(self.receipt, seat="p2")}

        self.read.side_effect = read
        result = tend("p3", self.ticket, self.current, self.read)
        self.assertEqual(result["status"], "unknown")
        self.assertEqual(self.read.call_count, 20)
        self.assertEqual([c.args[0] for c in self.sleep.call_args_list], [0.25] * 20)
        self.assertFalse(self.marker.exists())

    def test_existing_marker_is_never_overwritten_or_deleted(self):
        self.marker.write_bytes(b"another caller")
        self.assertEqual(tend("p3", self.ticket, self.current, self.read)["status"], "unknown")
        self.read.assert_not_called()
        self.assertEqual(self.marker.read_bytes(), b"another caller")

    def test_replaced_marker_is_not_ours_to_remove(self):
        def read():
            other = self.root / "another"
            other.write_bytes(b"another caller")
            other.replace(self.marker)
            return {"help": None}

        self.assertEqual(tend("p3", self.ticket, self.current, read)["status"], "cancelled")
        self.assertEqual(self.marker.read_bytes(), b"another caller")

    def test_cleanup_on_network_error_and_listener_exit(self):
        self.read.side_effect = TimeoutError()
        self.assertEqual(tend("p3", self.ticket, self.current, self.read)["status"], "unknown")
        self.assertFalse(self.marker.exists())
        self.read.side_effect = SystemExit()
        with self.assertRaises(SystemExit):
            tend("p3", self.ticket, self.current, self.read)
        self.assertFalse(self.marker.exists())
