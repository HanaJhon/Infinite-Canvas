# -*- coding: utf-8 -*-
"""行为表征测试（characterization test）。

本文件只钉住「当前行为」，不修改任何业务代码。
所有测试在临时目录中运行；通过替换 main 模块级路径与 store，保证不触碰仓库里的 data/、assets/、output/、history.json。

运行：
    ./python/python.exe tests/test_behavior_baseline.py
"""
from __future__ import annotations

import asyncio
import copy
import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import auth  # noqa: E402
import credits  # noqa: E402
import mailer  # noqa: E402
import main  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402


class IsolatedMain(unittest.TestCase):
    """每个测试独立临时目录 + 独立 Auth/Credits store。"""

    def setUp(self):
        self.td = tempfile.mkdtemp(prefix="ic_behavior_")
        self.addCleanup(shutil.rmtree, self.td, True)
        self._setup_dirs()
        self._patch_main()
        self.client = TestClient(main.app)
        self.admin = main._auth_store.create_user(
            "admin1", "secret123", role="admin"
        )
        self.admin_token = main._auth_store.create_session(self.admin["id"])
        self.member = main._auth_store.create_user(
            "member1", "secret123", role="member"
        )
        self.member_token = main._auth_store.create_session(self.member["id"])

    def _setup_dirs(self):
        for rel in (
            "data",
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

    def _patch_main(self):
        td = self.td
        mapping = {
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
            "STORAGE_SETTINGS_FILE": os.path.join(
                td, "data", "storage_settings.json"
            ),
            "TEAM_ASSETS_DIR": os.path.join(td, "assets", "library"),
        }
        for key, value in mapping.items():
            setattr(main, key, value)
        main._auth_store = auth.AuthStore(os.path.join(td, "data"))
        main._credits_store = credits.CreditsStore(
            os.path.join(td, "data"), main._auth_store
        )
        main._email_codes = mailer.code_store(os.path.join(td, "data"))
        main.GLOBAL_LOOP = None

    # ---- helpers -----------------------------------------------------
    def admin_headers(self):
        return {"X-IC-Session": self.admin_token}

    def member_headers(self):
        return {"X-IC-Session": self.member_token}

    def get_json(self, path, headers=None, expect=200):
        r = self.client.get(path, headers=headers or self.admin_headers())
        self.assertEqual(r.status_code, expect, r.text[:500])
        return r.json()

    def post_json(self, path, payload=None, headers=None, expect=200):
        r = self.client.post(
            path,
            json=payload or {},
            headers=headers or self.admin_headers(),
        )
        self.assertEqual(r.status_code, expect, r.text[:500])
        return r.json()

    def create_canvas(self, title="t1", kind="smart", project=None):
        payload = {"title": title, "kind": kind}
        if project is not None:
            payload["project"] = project
        return self.post_json("/api/canvases", payload)["canvas"]

    # ================================================================
    # 1. 鉴权与中间件
    # ================================================================
    def test_auth_required_statuses_and_headers(self):
        # 未登录 API：401 + need_login
        r = self.client.get("/api/canvases")
        self.assertEqual(r.status_code, 401)
        self.assertEqual(r.json(), {"detail": "未登录", "need_login": True})
        self.assertIsNone(r.headers.get("cache-control"))

        # 未登录页面：302 -> /login.html?next=...
        r = self.client.get("/accounts.html", follow_redirects=False)
        self.assertEqual(r.status_code, 302)
        self.assertEqual(r.headers["location"], "/login.html?next=/accounts.html")

        # 媒体未登录：401 + Cache-Control: no-store
        r = self.client.get("/assets/nope.png", follow_redirects=False)
        self.assertEqual(r.status_code, 401)
        self.assertEqual(r.headers.get("cache-control"), "no-store")

        # 公开静态资源与登录页放行
        self.assertEqual(
            self.client.get("/login.html", follow_redirects=False).status_code, 200
        )
        self.assertEqual(
            self.client.get("/static/js/i18n.js", follow_redirects=False).status_code,
            200,
        )

        # /api/auth/me 走 _current_user_or_401：只有 detail，没有 need_login
        r = self.client.get("/api/auth/me")
        self.assertEqual(r.status_code, 401)
        self.assertEqual(r.json(), {"detail": "未登录"})

    def test_admin_only_pages_and_writes(self):
        # 管理员页面：未登录 302，成员 403，管理员 200
        for path in ("/static/api-settings.html", "/accounts.html", "/credits-admin.html"):
            r = self.client.get(path, follow_redirects=False)
            self.assertEqual(r.status_code, 302, path)
            r = self.client.get(path, headers=self.member_headers(), follow_redirects=False)
            self.assertEqual(r.status_code, 403, path)
            self.assertIn("仅管理员可访问", r.text)

        # 站点级写接口：成员 403（管理员专属文案）
        r = self.client.put(
            "/api/providers", json=[], headers=self.member_headers()
        )
        self.assertEqual(r.status_code, 403)
        self.assertEqual(
            r.json(),
            {"detail": "该操作仅管理员可执行（站点级设置）", "admin_only": True},
        )
        # 未登录 401
        r = self.client.put("/api/providers", json=[])
        self.assertEqual(r.status_code, 401)

    def test_token_delivery_cookie_header_bearer(self):
        # 登录返回 token + Set-Cookie；cookie / X-IC-Session / Bearer 等价
        r = self.client.post(
            "/api/auth/login",
            json={"name": "member1", "password": "secret123"},
        )
        self.assertEqual(r.status_code, 200)
        body = r.json()
        self.assertTrue(body["ok"])
        token = body["token"]
        self.assertTrue(token)
        self.assertIn(auth.SESSION_COOKIE, r.cookies)

        for headers in (
            {"Cookie": f"{auth.SESSION_COOKIE}={token}"},
            {"X-IC-Session": token},
            {"Authorization": f"Bearer {token}"},
        ):
            r = self.client.get("/api/auth/me", headers=headers)
            self.assertEqual(r.status_code, 200, headers)
            self.assertEqual(r.json()["user"]["name"], "member1")

        # 错密码 401
        r = self.client.post(
            "/api/auth/login",
            json={"name": "member1", "password": "wrong"},
        )
        self.assertEqual(r.status_code, 401)
        self.assertEqual(r.json(), {"detail": "用户名或密码错误"})

    def test_session_expiry_and_external_file_change(self):
        # 过期 token 会被清理，后续返回 401
        expired = main._auth_store.create_session(self.admin["id"])
        sessions_path = os.path.join(self.td, "data", "sessions.json")
        raw = json.loads(Path(sessions_path).read_text(encoding="utf-8"))
        raw[expired]["expires_at"] = 1
        Path(sessions_path).write_text(json.dumps(raw), encoding="utf-8")

        r = self.client.get("/api/auth/me", headers={"X-IC-Session": expired})
        self.assertEqual(r.status_code, 401)
        raw2 = json.loads(Path(sessions_path).read_text(encoding="utf-8"))
        self.assertNotIn(expired, raw2)

        # 外部直接修改 users.json 后，下一次请求立即可见（钉死“必须 stat 失效”）
        users_path = os.path.join(self.td, "data", "users.json")
        data = json.loads(Path(users_path).read_text(encoding="utf-8"))
        for u in data["users"]:
            if u["id"] == self.admin["id"]:
                u["name"] = "admin_renamed"
        Path(users_path).write_text(json.dumps(data), encoding="utf-8")
        r = self.client.get("/api/auth/me", headers=self.admin_headers())
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["user"]["name"], "admin_renamed")

    def test_ensure_user_dirs_restores_missing_directories(self):
        # 删除用户目录后，已登录请求应自动补建
        uid = self.admin["id"]
        base = os.path.join(self.td, "data", "users", uid)
        shutil.rmtree(base, ignore_errors=True)
        self.assertFalse(os.path.exists(base))
        r = self.client.get("/api/canvases", headers=self.admin_headers())
        self.assertEqual(r.status_code, 200)
        for sub in ("canvases", "conversations", "media_previews"):
            self.assertTrue(os.path.isdir(os.path.join(base, sub)), sub)

    # ================================================================
    # 2. 画布生命周期与输出契约
    # ================================================================
    def test_canvas_list_contract_and_ordering(self):
        c1 = self.create_canvas("B", "smart")
        c2 = self.create_canvas("A", "classic")
        # 置顶的排前
        self.post_json(
            f"/api/canvases/{c2['id']}/meta",
            {"pinned": True},
        )
        out = self.get_json("/api/canvases")
        # 记住真实文件路径（临时目录下按 uid 隔离）
        path1 = os.path.join(self.td, "data", "users", self.admin["id"], "canvases", f"{c1['id']}.json")
        path2 = os.path.join(self.td, "data", "users", self.admin["id"], "canvases", f"{c2['id']}.json")
        self.assertTrue(os.path.exists(path1))
        self.assertTrue(os.path.exists(path2))
        self.assertEqual(
            list(out["canvases"][0].keys()),
            [
                "id", "title", "icon", "kind", "owner", "color", "pinned",
                "project", "board_x", "board_y", "created_at", "updated_at",
                "deleted_at", "node_count",
            ],
        )
        self.assertEqual([x["id"] for x in out["canvases"]], [c2["id"], c1["id"]])
        self.assertEqual(out["canvases"][0]["pinned"], True)

        # 空目录
        os.remove(path1)
        os.remove(path2)
        self.assertEqual(self.get_json("/api/canvases"), {"canvases": []})

    def test_canvas_crud_save_tombstone_conflict_and_trash(self):
        c = self.create_canvas("t1", "smart")
        cid = c["id"]

        # GET 详情 / meta
        got = self.get_json(f"/api/canvases/{cid}")["canvas"]
        self.assertEqual(got["id"], cid)
        meta = self.get_json(f"/api/canvases/{cid}/meta")
        self.assertEqual(
            list(meta.keys()), ["id", "updated_at", "title", "icon", "kind"]
        )

        # PUT 全量保存（base 正确）
        nodes = [
            {"id": "A", "type": "smart-image", "x": 1, "y": 2},
            {"id": "B", "type": "smart-prompt", "x": 3, "y": 4},
        ]
        r = self.client.put(
            f"/api/canvases/{cid}",
            headers=self.admin_headers(),
            json={
                "title": "t1-new",
                "icon": "sparkles",
                "nodes": nodes,
                "connections": [{"from": "A", "to": "B"}],
                "viewport": {"x": 10, "y": 20, "scale": 1.5},
                "logs": [{"id": "l1"}],
                "settings": {"model": "m"},
                "base_updated_at": got["updated_at"],
                "deleted_node_ids": [],
            },
        )
        self.assertEqual(r.status_code, 200, r.text)
        saved = r.json()["canvas"]
        self.assertEqual(saved["title"], "t1-new")
        self.assertEqual(len(saved["nodes"]), 2)
        self.assertEqual(saved["logs"], [{"id": "l1"}])
        self.assertEqual(saved["viewport"], {"x": 10, "y": 20, "scale": 1.5})
        updated = saved["updated_at"]
        self.assertGreater(updated, got["updated_at"])

        # 旧 base -> 409
        r = self.client.put(
            f"/api/canvases/{cid}",
            headers=self.admin_headers(),
            json={
                "title": "stale",
                "nodes": nodes,
                "base_updated_at": got["updated_at"],
            },
        )
        self.assertEqual(r.status_code, 409)
        detail = r.json()["detail"]
        self.assertIn("canvas", detail)
        self.assertIn("updated_at", detail)

        # 删节点、base=0（客户端无法证明见过当前版本）且不带墓碑 -> 409
        r = self.client.put(
            f"/api/canvases/{cid}",
            headers=self.admin_headers(),
            json={
                "title": "drop",
                "nodes": [{"id": "A"}],
                "base_updated_at": 0,
                "deleted_node_ids": [],
            },
        )
        self.assertEqual(r.status_code, 409)
        self.assertIn("dropped_node_ids", r.json()["detail"])

        # 带墓碑 -> 200，墓碑落盘
        r = self.client.put(
            f"/api/canvases/{cid}",
            headers=self.admin_headers(),
            json={
                "title": "drop-ok",
                "nodes": [{"id": "A"}],
                "base_updated_at": updated,
                "deleted_node_ids": ["B"],
            },
        )
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["canvas"]["deleted_node_ids"], ["B"])

        # meta 只改元数据，不刷新 updated_at
        before = self.get_json(f"/api/canvases/{cid}")["canvas"]["updated_at"]
        self.post_json(
            f"/api/canvases/{cid}/meta",
            {"title": "renamed", "color": "red", "pinned": True},
        )
        after = self.get_json(f"/api/canvases/{cid}")["canvas"]
        self.assertEqual(after["title"], "renamed")
        self.assertEqual(after["color"], "red")
        self.assertEqual(after["updated_at"], before)

        # 软删除 -> trash；列表不含它，回收站含它
        r = self.client.delete(
            f"/api/canvases/{cid}", headers=self.admin_headers()
        )
        self.assertEqual(r.status_code, 200)
        self.assertEqual(self.get_json("/api/canvases")["canvases"], [])
        trash = self.get_json("/api/canvases/trash")
        self.assertEqual(trash["retention_days"], 30)
        self.assertEqual([x["id"] for x in trash["canvases"]], [cid])

        # 恢复
        r = self.client.post(
            f"/api/canvases/{cid}/restore", headers=self.admin_headers()
        )
        self.assertEqual(r.status_code, 200)
        self.assertEqual(len(self.get_json("/api/canvases")["canvases"]), 1)

        # purge
        r = self.client.delete(
            f"/api/canvases/{cid}/purge", headers=self.admin_headers()
        )
        self.assertEqual(r.status_code, 200)
        self.assertFalse(
            os.path.exists(
                os.path.join(self.td, "data", "users", self.admin["id"], "canvases", f"{cid}.json")
            )
        )

    def test_canvas_assets_index_contract(self):
        c = self.create_canvas("assets", "smart")
        cid = c["id"]
        nodes = [
            {
                "id": "n1",
                "type": "smart-image",
                "title": "封面",
                "images": [
                    {
                        "url": "/output/a.png",
                        "kind": "image",
                        "width": 640,
                        "height": 480,
                    },
                    {"url": "/assets/b.mp4", "kind": "video"},
                    {"url": "/output/note.txt", "kind": "text"},
                ],
            },
            {
                "id": "n2",
                "type": "smart-llm",
                "outputText": "忽略我",
                "run": {"url": "/output/ignored.png"},
            },
        ]
        got = self.get_json(f"/api/canvases/{cid}")["canvas"]
        r = self.client.put(
            f"/api/canvases/{cid}",
            headers=self.admin_headers(),
            json={
                "title": "assets",
                "nodes": nodes,
                "connections": [],
                "base_updated_at": got["updated_at"],
            },
        )
        self.assertEqual(r.status_code, 200)

        out = self.get_json("/api/canvas-assets")
        self.assertEqual(
            [c["id"] for c in out["categories"]], ["all", "smart", "classic"]
        )
        self.assertEqual(
            list(out["categories"][0].keys()), ["id", "name", "count", "canvas_count"]
        )
        self.assertEqual(out["categories"][0]["canvas_count"], 1)
        urls = [x["url"] for x in out["items"]]
        self.assertEqual(urls, ["/output/a.png", "/assets/b.mp4", "/output/note.txt"])
        self.assertTrue(out["items"][0]["id"])
        self.assertEqual(out["items"][0]["canvas_id"], cid)
        self.assertEqual(out["items"][0]["node_id"], "n1")
        self.assertEqual(out["items"][0]["node_title"], "封面")
        self.assertEqual(out["items"][0]["width"], 640)
        self.assertEqual(out["items"][0]["height"], 480)

    def test_canvas_list_skips_broken_json_and_cleans_expired_trash(self):
        good = self.create_canvas("good", "smart")
        user_canvases = os.path.join(self.td, "data", "users", self.admin["id"], "canvases")
        broken = os.path.join(user_canvases, "broken.json")
        Path(broken).write_text("{not json", encoding="utf-8")
        expired = {
            "id": "expired1",
            "title": "old",
            "kind": "smart",
            "deleted_at": 1,
            "created_at": 1,
            "updated_at": 1,
            "nodes": [],
        }
        Path(os.path.join(user_canvases, "expired1.json")).write_text(
            json.dumps(expired), encoding="utf-8"
        )
        out = self.get_json("/api/canvases")
        self.assertEqual([x["id"] for x in out["canvases"]], [good["id"]])
        self.assertFalse(os.path.exists(os.path.join(user_canvases, "expired1.json")))
        # 坏文件仍在但被跳过
        self.assertTrue(os.path.exists(broken))

    def test_projects_contract_and_trash(self):
        out = self.get_json("/api/projects")
        self.assertEqual(out["projects"][0]["id"], "default")
        self.assertEqual(
            list(out["projects"][0].keys()),
            ["id", "name", "order", "created_at", "updated_at", "deleted_at", "canvas_count"],
        )
        p = self.post_json("/api/projects", {"name": "新项目"})["project"]
        self.assertEqual(p["name"], "新项目")
        c = self.create_canvas("in-project", "smart", project=p["id"])
        self.assertEqual(self.get_json("/api/projects")["projects"][-1]["canvas_count"], 1)

        # 默认项目不可删除
        r = self.client.delete("/api/projects/default", headers=self.admin_headers())
        self.assertEqual(r.status_code, 400)
        # 删除项目 -> 画布一并进回收站
        r = self.client.delete(f"/api/projects/{p['id']}", headers=self.admin_headers())
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["moved"], 1)
        self.assertEqual(self.get_json("/api/canvases")["canvases"], [])
        self.assertIn(c["id"], [x["id"] for x in self.get_json("/api/canvases/trash")["canvases"]])
        self.assertEqual([x["id"] for x in self.get_json("/api/projects/trash")["projects"]], [p["id"]])

        # 恢复项目 -> 画布恢复
        r = self.client.post(f"/api/projects/{p['id']}/restore", headers=self.admin_headers())
        self.assertEqual(r.status_code, 200)
        self.assertEqual([x["id"] for x in self.get_json("/api/canvases")["canvases"]], [c["id"]])

    # ================================================================
    # 3. 通道配置与外部修改失效
    # ================================================================
    def test_providers_contract_and_external_env_change(self):
        Path(main.API_ENV_FILE).parent.mkdir(parents=True, exist_ok=True)
        Path(main.API_ENV_FILE).write_text(
            "API_PROVIDER_STUB_KEY=old-secret\n", encoding="utf-8"
        )
        Path(main.API_PROVIDERS_FILE).write_text(
            json.dumps(
                [
                    {
                        "id": "stub",
                        "name": "Stub",
                        "base_url": "http://127.0.0.1:9/v1",
                        "protocol": "openai",
                        "enabled": True,
                        "primary": True,
                        "image_models": ["img-1"],
                        "chat_models": ["chat-1"],
                        "video_models": [],
                    }
                ],
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop("API_PROVIDER_STUB_KEY", None)
            out = self.get_json("/api/providers")
            self.assertEqual([p["id"] for p in out["providers"]], ["stub"])
            p = out["providers"][0]
            self.assertTrue(p["has_key"])
            self.assertEqual(p["key_preview"], "••••••••cret")
            self.assertEqual(p["key_env"], "API_PROVIDER_STUB_KEY")
            self.assertEqual(p["image_models"], ["img-1"])
            self.assertEqual(p["chat_models"], ["chat-1"])

            # 外部修改 .env 后下一次请求立即生效
            Path(main.API_ENV_FILE).write_text(
                "API_PROVIDER_STUB_KEY=new-secret\n", encoding="utf-8"
            )
            out2 = self.get_json("/api/providers")
            p2 = out2["providers"][0]
            self.assertEqual(p2["key_preview"], "••••••••cret")
            self.assertTrue(p2["has_key"])

            # 外部修改 api_providers.json 后下一次请求立即生效
            Path(main.API_PROVIDERS_FILE).write_text(
                json.dumps(
                    [
                        {
                            "id": "stub",
                            "name": "Stub2",
                            "base_url": "http://127.0.0.1:9/v1",
                            "protocol": "openai",
                            "enabled": True,
                            "primary": True,
                            "image_models": ["img-2"],
                            "chat_models": ["chat-2"],
                            "video_models": [],
                        }
                    ],
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )
            out3 = self.get_json("/api/providers")
            self.assertEqual(out3["providers"][0]["name"], "Stub2")
            self.assertEqual(out3["providers"][0]["image_models"], ["img-2"])

    def test_read_api_env_value_semantics(self):
        # .env 解析语义：同键多行取第一条；去引号；注释跳过；外部改写/删除立即生效。
        Path(main.API_ENV_FILE).parent.mkdir(parents=True, exist_ok=True)
        Path(main.API_ENV_FILE).write_text(
            'A=first\nA=second\nB="quoted"\n# C=3\nD=\'sq\'\nE=val=with=eq\n',
            encoding="utf-8",
        )
        self.assertEqual(main.read_api_env_value("A"), "first")
        self.assertEqual(main.read_api_env_value("B"), "quoted")
        self.assertEqual(main.read_api_env_value("C"), "")
        self.assertEqual(main.read_api_env_value("D"), "sq")
        self.assertEqual(main.read_api_env_value("E"), "val=with=eq")
        self.assertEqual(main.read_api_env_value(""), "")
        self.assertEqual(main.read_api_env_value("missing"), "")

        Path(main.API_ENV_FILE).write_text("A=changed\n", encoding="utf-8")
        self.assertEqual(main.read_api_env_value("A"), "changed")

        os.remove(main.API_ENV_FILE)
        self.assertEqual(main.read_api_env_value("A"), "")

    def test_load_api_providers_monkeypatch_entry_stays(self):
        # 现有测试会直接替换 main.load_api_providers，这里钉住这个可替换入口
        original = main.load_api_providers
        try:
            main.load_api_providers = lambda: [
                {
                    "id": "patched",
                    "name": "Patched",
                    "base_url": "http://127.0.0.1:9",
                    "protocol": "openai",
                    "enabled": True,
                    "primary": True,
                    "image_models": [],
                    "chat_models": [],
                    "video_models": [],
                }
            ]
            out = self.get_json("/api/providers")
            self.assertEqual([p["id"] for p in out["providers"]], ["patched"])
        finally:
            main.load_api_providers = original

    # ================================================================
    # 4. 积分原子性与返回契约
    # ================================================================
    def test_credits_spend_refund_and_migration(self):
        store = main._credits_store
        # 设置单价并启用余额拦截
        store.save_settings(
            {
                "enforce_balance": True,
                "auto_deduct": True,
                "models": {
                    "stub::img-1": {"kind": "image", "per_image": 0.5},
                },
            }
        )
        uid = self.member["id"]
        # 充值 10
        store.adjust(uid, 10.0, "topup", "admin", "topup")
        self.assertEqual(store.balance(uid), 10.0)

        # 费用足够 -> 扣款
        r = store.spend(uid, {"model": "img-1", "provider": "stub", "kind": "image", "count": 2})
        self.assertEqual(r, {"charged": True, "credits": 1.0, "balance": 9.0, "reason": "ok"})

        # 退款
        r = store.refund(uid, 1.0, "失败退款")
        self.assertEqual(r, {"refunded": True, "credits": 1.0, "balance": 10.0, "reason": "ok"})

        # 余额不足 -> blocked 且不扣款
        store.adjust(uid, -9.9, "drain", "admin", "adjust")
        before = store.balance(uid)
        r = store.spend(uid, {"model": "img-1", "provider": "stub", "kind": "image", "count": 1})
        self.assertTrue(r.get("blocked"))
        self.assertFalse(r["charged"])
        self.assertEqual(store.balance(uid), before)

        # 无定价 -> no_pricing
        r = store.spend(uid, {"model": "nope", "provider": "stub", "kind": "image", "count": 1})
        self.assertEqual(r, {"charged": False, "credits": 0, "reason": "no_pricing"})

        # 关掉 auto_deduct
        store.save_settings({"auto_deduct": False})
        r = store.spend(uid, {"model": "img-1", "provider": "stub", "kind": "image", "count": 1})
        self.assertEqual(r, {"charged": False, "credits": 0, "reason": "auto_deduct_off"})

        # 旧配置一次性迁移：enforce_balance=false 且无迁移标记 -> 写回 True + 标记
        settings_path = os.path.join(self.td, "data", "credits_settings.json")
        Path(settings_path).write_text(
            json.dumps({"enforce_balance": False, "auto_deduct": True, "models": {}}),
            encoding="utf-8",
        )
        s = store.settings()
        self.assertTrue(s["enforce_balance"])
        self.assertTrue(s["enforce_balance_migrated"])
        on_disk = json.loads(Path(settings_path).read_text(encoding="utf-8"))
        self.assertTrue(on_disk["enforce_balance"])
        self.assertTrue(on_disk["enforce_balance_migrated"])

    def test_credits_concurrent_spend_atomic(self):
        # Bug Fix（预期中的行为修正）：spend() 的查余额、扣款、落账改为同一把锁内原子完成；
        # 余额只够 5 次时并发 10 次应恰好 5 次成功、5 次 blocked，余额归 0 且不为负。
        # 修复前该测试会失败（旧行为：10 次全部 charged=True，余额被夹到 0）。
        import threading

        store = main._credits_store
        store.save_settings(
            {
                "enforce_balance": True,
                "auto_deduct": True,
                "models": {"p::img": {"kind": "image", "per_image": 1.0}},
            }
        )
        uid = self.member["id"]
        store.adjust(uid, 5.0, "topup", "admin", "topup")
        results = []
        barrier = threading.Barrier(10)

        def worker():
            barrier.wait()
            results.append(
                store.spend(
                    uid,
                    {"model": "img", "provider": "p", "kind": "image", "count": 1},
                )
            )

        threads = [threading.Thread(target=worker) for _ in range(10)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        charged = sum(1 for r in results if r.get("charged"))
        blocked = sum(1 for r in results if r.get("blocked"))
        self.assertEqual(charged, 5)
        self.assertEqual(blocked, 5)
        self.assertEqual(store.balance(uid), 0.0)

    def test_credits_http_balance_and_ledger(self):
        out = self.get_json("/api/credits/balance", headers=self.member_headers())
        self.assertEqual(list(out.keys()), ["balance"])
        self.assertEqual(out["balance"], 0.0)
        me = self.get_json("/api/credits/me", headers=self.member_headers())
        self.assertEqual(
            list(me.keys()), ["user", "balance", "ledger", "topups", "public"]
        )
        self.assertEqual(me["user"]["name"], "member1")
        self.assertFalse(me["user"]["is_admin"] if "is_admin" in me["user"] else False)

    # ================================================================
    # 5. 历史记录与灵感库本地
    # ================================================================
    def test_history_read_write_delete_contract(self):
        # 写入两条记录（save_to_history 会按 timestamp 倒序插入）
        main.save_to_history(
            {
                "type": "zimage",
                "prompt": "p1",
                "images": ["/output/a.png"],
                "timestamp": 100.0,
            }
        )
        main.save_to_history(
            {
                "type": "zimage",
                "prompt": "p2",
                "images": ["/output/b.png"],
                "timestamp": 200.0,
            }
        )
        # 再插入一条无 images 的，应被 /api/history 过滤
        main.save_to_history({"type": "zimage", "prompt": "no-img", "images": [], "timestamp": 300.0})

        out = self.get_json("/api/history")
        self.assertEqual([x["prompt"] for x in out], ["p2", "p1"])
        out_t = self.get_json("/api/history?type=zimage")
        self.assertEqual([x["prompt"] for x in out_t], ["p2", "p1"])
        out_other = self.get_json("/api/history?type=other")
        self.assertEqual(out_other, [])

        # 外部直接改 history.json 后下一次请求立即可见
        history_path = main.HISTORY_FILE
        data = json.loads(Path(history_path).read_text(encoding="utf-8"))
        data.insert(0, {"type": "zimage", "prompt": "p3", "images": ["/output/c.png"], "timestamp": 400.0})
        Path(history_path).write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        out2 = self.get_json("/api/history")
        self.assertEqual([x["prompt"] for x in out2], ["p3", "p2", "p1"])

        # 删除 p2 后文件与接口都不含它
        r = self.client.post(
            "/api/history/delete",
            json={"timestamp": 200.0},
            headers=self.admin_headers(),
        )
        self.assertEqual(r.status_code, 200)
        out3 = self.get_json("/api/history")
        self.assertEqual([x["prompt"] for x in out3], ["p3", "p1"])

        # 非法 JSON: 两个接口都返回空（缓存不得把一次坏文件永久缓存住）
        Path(history_path).write_text("{not json", encoding="utf-8")
        self.assertEqual(self.get_json("/api/history"), [])
        self.assertEqual(self.get_json("/api/inspire-local"), {"items": [], "total": 0})
        # 文件被修好后下一次请求立即可见（mtime/size 变化失效）
        Path(history_path).write_text(
            json.dumps([{"type": "zimage", "prompt": "fixed", "images": ["/output/f.png"], "timestamp": 1}]),
            encoding="utf-8",
        )
        out4 = self.get_json("/api/history")
        self.assertEqual([x["prompt"] for x in out4], ["fixed"])
        # 文件被删除 -> 返回空；缓存不得返回旧内容
        os.remove(history_path)
        self.assertEqual(self.get_json("/api/history"), [])
        self.assertEqual(self.get_json("/api/inspire-local"), {"items": [], "total": 0})
        # 调用方不得污染缓存：返回的列表是浅拷贝，排序/过滤不影响下一次读取
        Path(history_path).write_text(
            json.dumps(
                [
                    {"type": "zimage", "prompt": "a", "images": ["/output/a.png"], "timestamp": 1},
                    {"type": "zimage", "prompt": "b", "images": ["/output/b.png"], "timestamp": 2},
                ]
            ),
            encoding="utf-8",
        )
        first = self.get_json("/api/history")
        first.clear()
        again = self.get_json("/api/history")
        self.assertEqual([x["prompt"] for x in again], ["b", "a"])

    def test_inspire_local_filters_missing_files(self):
        # 真实存在文件应出现；不存在的被过滤；重复 url 去重
        output_dir = os.path.join(self.td, "assets", "output")
        Path(output_dir, "a.png").write_bytes(b"\x89PNG\r\n\x1a\n")
        Path(output_dir, "b.png").write_bytes(b"\x89PNG\r\n\x1a\n")
        Path(main.HISTORY_FILE).write_text(
            json.dumps(
                [
                    {
                        "prompt": "first",
                        "model": "m1",
                        "provider_name": "P",
                        "timestamp": 10,
                        "image_items": [
                            {"url": "/output/a.png", "width": 10, "height": 20},
                            {"url": "/output/missing.png", "width": 1, "height": 1},
                        ],
                    },
                    {
                        "prompt": "second",
                        "model": "m2",
                        "timestamp": 20,
                        "image_items": [{"url": "/output/b.png"}, {"url": "/output/a.png"}],
                    },
                ]
            ),
            encoding="utf-8",
        )
        out = self.get_json("/api/inspire-local")
        self.assertEqual(out["total"], 2)
        self.assertEqual([x["image"] for x in out["items"]], ["/output/b.png", "/output/a.png"])
        self.assertEqual(out["items"][0]["prompt"], "second")
        self.assertEqual(out["items"][0]["sourceLabel"], "m2")
        self.assertEqual(
            list(out["items"][0].keys()),
            [
                "id", "title", "prompt", "category", "styles", "scenes",
                "image", "thumb", "width", "height", "sourceLabel",
                "sourceUrl", "ts", "local",
            ],
        )


if __name__ == "__main__":
    unittest.main(verbosity=2)
