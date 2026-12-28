# -*- coding: utf-8 -*-
"""问题 2 credits.spend() 跨线程原子回归测试（改前必失败 / 改后必通过）。"""
from __future__ import annotations

import os
import shutil
import sys
import tempfile
import threading
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import auth  # noqa: E402
import credits  # noqa: E402
import main  # noqa: E402


class CreditsAtomicSpendTests(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.mkdtemp(prefix="ic_safety_credits_")
        self.addCleanup(shutil.rmtree, self.td, True)
        data_dir = os.path.join(self.td, "data")
        os.makedirs(data_dir, exist_ok=True)
        self.auth_store = auth.AuthStore(data_dir)
        self.store = credits.CreditsStore(data_dir, self.auth_store)
        self.user = self.auth_store.create_user("u1", "secret123")

    def test_credits_concurrent_spend_never_overspends(self):
        self.store.save_settings(
            {
                "enforce_balance": True,
                "auto_deduct": True,
                "models": {"p::img": {"kind": "image", "per_image": 1.0}},
            }
        )
        uid = self.user["id"]
        self.store.adjust(uid, 5.0, "topup", "admin", "topup")
        results = []
        barrier = threading.Barrier(10)

        def worker():
            barrier.wait()
            results.append(
                self.store.spend(
                    uid,
                    {"model": "img", "provider": "p", "kind": "image", "count": 1},
                )
            )

        threads = [threading.Thread(target=worker) for _ in range(10)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(timeout=10)
        charged = sum(1 for r in results if r.get("charged"))
        blocked = sum(1 for r in results if r.get("blocked"))
        balance = self.store.balance(uid)
        self.assertEqual(len(results), 10)
        self.assertLessEqual(charged, 5, f"并发超扣: charged={charged}, results={results}")
        self.assertEqual(charged, 5)
        self.assertEqual(blocked, 5)
        self.assertEqual(balance, 0.0)
        ledger = self.store.ledger(uid, 50)
        spend_entries = [e for e in ledger if e.get("kind") == "spend"]
        self.assertEqual(len(spend_entries), charged)


if __name__ == "__main__":
    unittest.main(verbosity=2)
