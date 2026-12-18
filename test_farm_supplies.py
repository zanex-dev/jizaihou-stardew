"""只核对控制器内的分配，不访问箱子或游戏。"""
from concurrent.futures import ThreadPoolExecutor
import json
from threading import Barrier
import unittest

from farm_supplies import Supplies


class SuppliesTest(unittest.TestCase):
    def setUp(self):
        self.book = Supplies()

    def test_two_seats_compete_for_last_bait_or_same_pot(self):
        for stock, pot, reason in ((3, "Beach:5,2", "short"), (4, "Beach:4,2", "claimed")):
            with self.subTest(reason=reason):
                book = Supplies()
                start = Barrier(2)

                def request(seat, target):
                    start.wait(timeout=3)
                    return book.reserve("job-" + seat, seat, target, stock, 2)["status"]

                with ThreadPoolExecutor(max_workers=2) as workers:
                    one = workers.submit(request, "p2", "Beach:4,2")
                    two = workers.submit(request, "p3", pot)
                    self.assertCountEqual([one.result(), two.result()], ["reserved", reason])
                self.assertEqual(book.available(stock, 2), stock - 3)

    def test_replay_cannot_change_owner_target_or_pool(self):
        first = self.book.reserve("a", "p2", "pot1", 4, 2)
        self.assertEqual(first, json.loads(json.dumps(first)))
        self.assertEqual(first, self.book.reserve("a", "p2", "pot1", 2, 2))
        first["status"] = "done"
        self.assertEqual(self.book.available(4, 2), 1)
        for seat, pot, pool in (("p3", "pot1", "bait"), ("p2", "pot2", "bait"), ("p2", "pot1", "other")):
            self.assertEqual(self.book.reserve("a", seat, pot, 4, 2, pool=pool)["status"], "conflict")

    def test_release_restores_one_unit_and_allows_reassignment(self):
        self.book.reserve("a", "p2", "pot1", 3, 2)
        self.assertEqual(self.book.release("a")["status"], "released")
        self.assertEqual(self.book.reserve("a", "p2", "pot1", 3, 2)["status"], "released")
        self.assertEqual(self.book.reserve("b", "p3", "pot1", 3, 2)["status"], "reserved")
        self.book.release("a")
        self.assertEqual(self.book.available(3, 2), 0)

    def test_uncertain_withdrawal_keeps_pot_and_bait_until_confirmed(self):
        self.book.reserve("a", "p2", "pot1", 3, 2)
        self.assertEqual(self.book.mark("a", "in_flight")["status"], "in_flight")
        self.assertEqual(self.book.release("a")["status"], "in_flight")
        self.assertEqual(self.book.reserve("b", "p3", "pot2", 3, 2)["status"], "short")
        self.assertEqual(self.book.reserve("b", "p3", "pot1", 3, 2, pool="other")["status"], "claimed")
        self.assertEqual(self.book.mark("a", "failed")["status"], "failed")
        self.assertEqual(self.book.reserve("b", "p3", "pot1", 3, 2)["status"], "reserved")

    def test_bag_is_out_of_source_stock_but_pot_is_still_claimed(self):
        self.book.reserve("a", "p2", "pot1", 4, 2)
        self.book.mark("a", "in_flight")
        self.assertEqual(self.book.mark("a", "in_bag")["status"], "in_bag")
        self.assertEqual(self.book.release("a")["status"], "in_bag")
        self.assertEqual(self.book.available(3, 2), 1)
        self.assertEqual(self.book.reserve("b", "p3", "pot1", 3, 2)["status"], "claimed")
        self.assertEqual(self.book.reserve("b", "p3", "pot2", 3, 2)["status"], "reserved")
        self.assertEqual(self.book.mark("a", "done")["status"], "done")
        self.assertEqual(self.book.reserve("a", "p2", "pot1", 3, 2)["status"], "done")
        self.assertEqual(self.book.available(3, 2), 0)
        self.assertEqual(self.book.reserve("c", "p3", "pot1", 4, 2)["status"], "reserved")

    def test_stock_refill_and_separate_pools(self):
        self.book.reserve("a", "p2", "pot1", 3, 2)
        self.assertEqual(self.book.available(1, 2), 0)
        self.assertEqual(self.book.reserve("b", "p3", "pot2", 3, 2)["status"], "short")
        self.assertEqual(self.book.reserve("b", "p3", "pot2", 4, 2)["status"], "reserved")
        self.assertEqual(self.book.available(3, 2, pool="other"), 1)

    def test_late_or_out_of_order_receipts_cannot_release_or_reclaim(self):
        self.assertEqual(self.book.release("a")["status"], "missing")
        self.book.reserve("a", "p2", "pot1", 3, 2)
        self.assertEqual(self.book.mark("a", "done")["status"], "reserved")
        self.book.mark("a", "in_flight")
        self.book.mark("a", "in_bag")
        self.assertEqual(self.book.mark("a", "in_flight")["status"], "in_bag")
        self.book.mark("a", "done")
        self.assertEqual(self.book.mark("a", "failed")["status"], "done")
        self.assertEqual(self.book.available(3, 2), 1)

    def test_invalid_input_does_not_claim_a_pot(self):
        for seat, stock, keep in (("p1", 3, 2), ("p2", 3, -1), ("p3", 3.5, 2), ("p2", True, 0)):
            self.assertEqual(self.book.reserve("a", seat, "pot1", stock, keep)["status"], "invalid")
        self.assertEqual(self.book.reserve("a", "p2", "pot1", 3, 2)["status"], "reserved")
