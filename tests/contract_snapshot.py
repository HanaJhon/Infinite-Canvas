# -*- coding: utf-8 -*-
"""生成/对比 HTTP 契约规范快照（改前 vs 改后）。

用法：
    ./python/python.exe tests/contract_snapshot.py write output/baseline/contract_snapshot.json
    ./python/python.exe tests/contract_snapshot.py diff  output/baseline/contract_snapshot.json

快照会归一化随机 ID 与时间戳，只保留状态码、Cache-Control 和响应字段结构/值。
所有数据来自临时目录，不触碰真实 data/。
"""
from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import auth  # noqa: E402
import credits  # noqa: E402
import mailer  # noqa: E402
import main  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402


def _setup(td: str):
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
        os.makedirs(os.path.join(td, rel), exist_ok=True)
    main.DATA_DIR = os.path.join(td, "data")
    main.ASSETS_DIR = os.path.join(td, "assets")
    main.OUTPUT_DIR = os.path.join(td, "output")
    main.OUTPUT_INPUT_DIR = os.path.join(td, "assets", "input")
    main.OUTPUT_OUTPUT_DIR = os.path.join(td, "assets", "output")
    main.ASSET_LIBRARY_DIR = os.path.join(td, "assets", "library")
    main.LOCAL_UPLOAD_DIR = os.path.join(td, "assets", "uploads")
    main.AGENT_FILES_DIR = os.path.join(td, "output", "agent")
    main.HISTORY_FILE = os.path.join(td, "history.json")
    main.API_ENV_FILE = os.path.join(td, "API", ".env")
    main.API_PROVIDERS_FILE = os.path.join(td, "data", "api_providers.json")
    main.RUNNINGHUB_WORKFLOW_STORE_FILE = os.path.join(
        td, "data", "runninghub_workflows.json"
    )
    main.TEAM_ASSET_LIBRARY_PATH = os.path.join(
        td, "data", "asset_library_team.json"
    )
    main.SHARED_FOLDERS_FILE = os.path.join(td, "data", "shared_folders.json")
    main.STORAGE_SETTINGS_FILE = os.path.join(td, "data", "storage_settings.json")
    main.TEAM_ASSETS_DIR = os.path.join(td, "assets", "library")
    main._auth_store = auth.AuthStore(os.path.join(td, "data"))
    main._credits_store = credits.CreditsStore(
        os.path.join(td, "data"), main._auth_store
    )
    main._email_codes = mailer.code_store(os.path.join(td, "data"))
    main.GLOBAL_LOOP = None


def _norm(value):
    if isinstance(value, dict):
        out = {}
        for k, v in value.items():
            if k in ("created_at", "updated_at", "ts", "timestamp") and isinstance(v, int) and v > 10**11:
                out[k] = "__TS__"
            elif k == "id" and isinstance(v, str) and (len(v) == 32 or v.startswith("u_")):
                out[k] = "__ID__"
            else:
                out[k] = _norm(v)
        return out
    if isinstance(value, list):
        return [_norm(x) for x in value]
    return value


def generate():
    td = tempfile.mkdtemp(prefix="ic_contract_snapshot_")
    try:
        _setup(td)
        admin = main._auth_store.create_user("admin1", "secret123", role="admin")
        token = main._auth_store.create_session(admin["id"])
        c = TestClient(main.app)
        h = {"X-IC-Session": token}
        snap = {}

        def rec(name, resp):
            body = (
                resp.json()
                if resp.headers.get("content-type", "").startswith("application/json")
                else resp.text
            )
            snap[name] = {
                "status": resp.status_code,
                "cache_control": resp.headers.get("cache-control"),
                "body": body,
            }

        rec("canvases_empty", c.get("/api/canvases", headers=h))
        r = c.post("/api/canvases", headers=h, json={"title": "snapshot", "kind": "smart"})
        cid = r.json()["canvas"]["id"]
        snap["canvas_created_id_len"] = len(cid)
        cid = "__CID__"
        rec("canvases_list", c.get("/api/canvases", headers=h))
        rec("projects_list", c.get("/api/projects", headers=h))
        rec("providers_list", c.get("/api/providers", headers=h))
        rec("canvas_assets", c.get("/api/canvas-assets", headers=h))
        rec("history_empty", c.get("/api/history", headers=h))
        rec("inspire_local_empty", c.get("/api/inspire-local", headers=h))
        rec("auth_status", c.get("/api/auth/status", headers=h))
        rec("credits_balance", c.get("/api/credits/balance", headers=h))
        return _norm(snap)
    finally:
        shutil.rmtree(td, ignore_errors=True)


def main_cli():
    if len(sys.argv) < 3 or sys.argv[1] not in ("write", "diff"):
        print(__doc__)
        return 2
    mode, path = sys.argv[1], Path(sys.argv[2])
    current = generate()
    if mode == "write":
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            json.dumps(current, ensure_ascii=False, indent=2, sort_keys=True),
            encoding="utf-8",
        )
        print(f"WROTE {path} ({path.stat().st_size} bytes)")
        return 0
    if not path.exists():
        print(f"MISSING {path}")
        return 2
    expected = json.loads(path.read_text(encoding="utf-8"))
    if expected == current:
        print("SNAPSHOT MATCH")
        return 0
    print("SNAPSHOT DIFF")
    for key in sorted(set(expected) | set(current)):
        if expected.get(key) != current.get(key):
            print(f"--- {key}")
            print("before:", json.dumps(expected.get(key), ensure_ascii=False)[:800])
            print("after :", json.dumps(current.get(key), ensure_ascii=False)[:800])
    return 1


if __name__ == "__main__":
    sys.exit(main_cli())
