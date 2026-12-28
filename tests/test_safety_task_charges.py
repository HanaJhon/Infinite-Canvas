# -*- coding: utf-8 -*-
"""问题 3 _TASK_CHARGES 成功任务清理/有界回归测试（改前必失败 / 改后必通过）。"""
from __future__ import annotations

import os
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import main  # noqa: E402


class TaskChargesBoundedTests(unittest.TestCase):
    def setUp(self):
        main._TASK_CHARGES.clear()
        self.addCleanup(main._TASK_CHARGES.clear)

    def test_task_charges_do_not_grow_unbounded_for_successful_tasks(self):
        # 大量成功任务只调用 _remember_task_charge、不失败也不退款：
        # _TASK_CHARGES 不该无限增长（有上限或清理机制）。
        for i in range(5000):
            main._remember_task_charge(
                f"t{i}", "u1", 1.0, "/api/canvas-image-tasks"
            )
        self.assertLessEqual(
            len(main._TASK_CHARGES),
            1000,
            f"_TASK_CHARGES 持续增长到 {len(main._TASK_CHARGES)} 条",
        )


if __name__ == "__main__":
    unittest.main(verbosity=2)
