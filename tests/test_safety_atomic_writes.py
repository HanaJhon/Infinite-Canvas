# -*- coding: utf-8 -*-
"""问题 1 原子写回归测试（改前必失败 / 改后必通过）。

覆盖：save_canvas / save_to_history / /api/history/delete 改为同目录临时文件 +
os.replace 原子写；并发读期间不再出现半截 JSON / 空列表。
运行：./python/python.exe tests/test_safety_atomic_writes.py
"""
from __future__ import annotations

import asyncio
import json
import os
import shutil
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import auth  # noqa: E402
import credits  # noqa: E402
import mailer  # noqa: E402
import main  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402


class AtomicWriteSafetyTests(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.mkdtemp(prefix="ic_safety_atomic_")
        self.addCleanup(shutil.rmtree, self.td, True)
        for rel in (
            "data/canvases",
            "data/conversations",
            "data/media_previews",
            "assets/input",
            "assets/output",
            "assets/library",
            "assets/uploads",
            "output/agent",
        ):
            os.makedirs(os.path.join(self.td, rel), exist_ok=True)
        td = self.td
        for key, value in {
            "DATA_DIR": os.path.join(td, "data"),
            "ASSETS_DIR": os.path.join(td, "assets"),
            "OUTPUT_DIR": os.path.join(td, "output"),
            "OUTPUT_INPUT_DIR": os.path.join(td, "assets", "input"),
            "OUTPUT_OUTPUT_DIR": os.path.join(td, "assets", "output"),
            "ASSET_LIBRARY_DIR": os.path.join(td, "assets", "library"),
            "LOCAL_UPLOAD_DIR": os.path.join(td, "assets", "uploads"),
            "AGENT_FILES_DIR": os.path.join(td, "output", "agent"),
            "HISTORY_FILE": os.path.join(td, "history.json"),
            "API_ENV_FILE": os.path.join(td, "API", ".env"),
            "API_PROVIDERS_FILE": os.path.join(td, "data", "api_providers.json"),
            "RUNNINGHUB_WORKFLOW_STORE_FILE": os.path.join(
                td, "data", "runninghub_workflows.json"
            ),
            "TEAM_ASSET_LIBRARY_PATH": os.path.join(
                td, "data", "asset_library_team.json"
            ),
            "SHARED_FOLDERS_FILE": os.path.join(td, "data", "shared_folders.json"),
            "STORAGE_SETTINGS_FILE": os.path.join(td, "data", "storage_settings.json"),
            "TEAM_ASSETS_DIR": os.path.join(td, "assets", "library"),
        }.items():
            setattr(main, key, value)
        main._auth_store = auth.AuthStore(os.path.join(td, "data"))
        main._credits_store = credits.CreditsStore(
            os.path.join(td, "data"), main._auth_store
        )
        main._email_codes = mailer.code_store(os.path.join(td, "data"))
        main.GLOBAL_LOOP = None
        self.admin = main._auth_store.create_user("admin1", "secret123", role="admin")
        self.token = main._auth_store.create_session(self.admin["id"])
        self.client = TestClient(main.app)

    def _admin_headers(self):
        return {"X-IC-Session": self.token}

    def test_save_canvas_atomic_writer_uses_temp_and_os_replace(self):
        r = self.client.post(
            "/api/canvases",
            json={"title": "atomic", "kind": "smart"},
            headers=self._admin_headers(),
        )
        self.assertEqual(r.status_code, 200, r.text)
        cid = r.json()["canvas"]["id"]
        canvas_file = os.path.join(
            self.td, "data", "users", self.admin["id"], "canvases", f"{cid}.json"
        )
        self.assertTrue(os.path.exists(canvas_file), "画布文件应存在于用户 canvases 目录")

        seen = []
        real_replace = os.replace

        def spy(src, dst):
            seen.append((os.path.abspath(src), os.path.abspath(dst)))
            return real_replace(src, dst)

        os.replace = spy
        try:
            r = self.client.post(
                f"/api/canvases/{cid}/touch", headers=self._admin_headers()
            )
        finally:
            os.replace = real_replace
        self.assertEqual(r.status_code, 200, r.text)
        self.assertTrue(
            any(dst == os.path.abspath(canvas_file) for _, dst in seen),
            f"save_canvas 应走 os.replace 到目标文件，实际调用: {seen}",
        )
        self.assertTrue(
            all(
                os.path.dirname(src) == os.path.dirname(os.path.abspath(canvas_file))
                for src, _ in seen
            ),
            f"临时文件应与目标文件同目录: {seen}",
        )
        self.assertEqual(
            json.loads(Path(canvas_file).read_text(encoding="utf-8"))["id"], cid
        )

    def test_save_canvas_concurrent_reads_never_get_invalid_json(self):
        c = main.new_canvas("atomic-read", "smart")
        cid = c["id"]
        stop = threading.Event()
        errors = []
        reads = [0]

        def writer():
            i = 0
            while not stop.is_set():
                i += 1
                c["nodes"] = [{"id": f"n{j}", "x": j} for j in range(40)]
                c["updated_at"] = i
                main.save_canvas(c)

        def reader():
            while not stop.is_set():
                try:
                    data = main.load_canvas_any(cid)
                    reads[0] += 1
                    if not isinstance(data, dict) or data.get("id") != cid:
                        errors.append(data)
                except Exception as exc:
                    errors.append(repr(exc))

        threads = [threading.Thread(target=writer)]
        threads += [threading.Thread(target=reader) for _ in range(4)]
        for t in threads:
            t.start()
        time.sleep(1.5)
        stop.set()
        for t in threads:
            t.join(timeout=5)
        self.assertGreater(reads[0], 0)
        self.assertEqual(
            errors, [], f"并发读期间出现 {len(errors)} 次读取异常: {errors[:3]}"
        )

    def test_save_to_history_atomic_writer_and_concurrent_reads(self):
        main.save_to_history(
            {"type": "zimage", "prompt": "seed", "images": ["/output/s.png"], "timestamp": 1.0}
        )
        stop = threading.Event()
        empty = [0]

        def writer():
            i = 0
            while not stop.is_set():
                i += 1
                main.save_to_history(
                    {"type": "zimage", "prompt": f"p{i}", "images": [f"/output/a{i}.png"], "timestamp": float(i)}
                )

        def reader():
            while not stop.is_set():
                if main._load_history_records() == []:
                    empty[0] += 1

        threads = [threading.Thread(target=writer)]
        threads += [threading.Thread(target=reader) for _ in range(4)]
        for t in threads:
            t.start()
        time.sleep(1.5)
        stop.set()
        for t in threads:
            t.join(timeout=5)
        self.assertEqual(empty[0], 0, f"并发读历史出现 {empty[0]} 次空列表")

    def test_delete_history_atomic_write_and_concurrent_reads(self):
        # 保留一条永久记录：文件永远不会合法为空，读者得到 [] 只可能是读到半截 JSON
        main.save_to_history(
            {"type": "zimage", "prompt": "keep", "images": ["/output/keep.png"], "timestamp": 999.0}
        )
        for i in range(1, 4):
            main.save_to_history(
                {"type": "zimage", "prompt": f"p{i}", "images": [f"/output/d{i}.png"], "timestamp": float(i)}
            )
        stop = threading.Event()
        empty = [0]

        def deleter():
            while not stop.is_set():
                try:
                    asyncio.run(
                        main.delete_history(main.DeleteHistoryRequest(timestamp=1.0))
                    )
                except Exception:
                    pass
                main.save_to_history(
                    {"type": "zimage", "prompt": "refill", "images": ["/output/r.png"], "timestamp": 1.0}
                )

        def reader():
            while not stop.is_set():
                if main._load_history_records() == []:
                    empty[0] += 1

        threads = [threading.Thread(target=deleter)]
        threads += [threading.Thread(target=reader) for _ in range(4)]
        for t in threads:
            t.start()
        time.sleep(1.5)
        stop.set()
        for t in threads:
            t.join(timeout=5)
        self.assertEqual(empty[0], 0, f"删除期间并发读历史出现 {empty[0]} 次空列表")
        self.assertTrue(
            any(r.get("prompt") == "keep" for r in main._load_history_records()),
            "永久记录不应丢失",
        )


if __name__ == "__main__":
    unittest.main(verbosity=2)
