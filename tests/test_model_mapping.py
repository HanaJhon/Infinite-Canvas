# -*- coding: utf-8 -*-
"""模型规则映射（per-provider model_map）隔离自动化测试。

语义：model_map[A] = B 仅作为模型能力/参数规则映射（8K、尺寸、画质、视频参数等），
不改变发往上游的 model 字段、页面展示、历史记录与积分计费（这些仍使用原名 A）。

覆盖：
  - 旧配置无 model_map 向下兼容；resolve_model_rule_id 单步命中/未命中/空白/非法输入
  - 非法输入规整、PUT/GET 持久化与原子写、缺字段保留、显式 {} 清空
  - 生图/视频/对话等上游调用点发出的 model 仍为原名或既有派生名（mock httpx，不联网）
  - 后端参数能力判断（8K、gpt 尺寸守卫、图像参数表单、视频规格）按规则目标 B 生效

所有路径都在临时目录；通过替换 main 模块级路径与 store 隔离真实数据。
运行：./python/python.exe tests/test_model_mapping.py
"""
from __future__ import annotations

import asyncio
import base64
import json
import os
import shutil
import sys
import tempfile
import time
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
import httpx  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

PNG_BYTES = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+ip1sAAAAASUVORK5CYII="
)
PNG_B64 = base64.b64encode(PNG_BYTES).decode("ascii")
MP4_BYTES = b"\x00\x00\x00\x18ftypmp42\x00\x00\x00\x00mp42isom" + b"\x00" * 16

class FakeResponse:
    def __init__(self, status=200, json_data=None, content=None, headers=None, text=None):
        self.status_code = status
        self.headers = headers or {"content-type": "application/json"}
        if json_data is not None:
            self._content = json.dumps(json_data, ensure_ascii=False).encode("utf-8")
            self._json = json_data
        elif content is not None:
            self._content = content if isinstance(content, bytes) else str(content).encode("utf-8")
            self._json = None
        else:
            self._content = (text or "").encode("utf-8")
            self._json = None
        self.text = self._content.decode("utf-8", errors="replace")
        self.content = self._content

    def json(self):
        if self._json is not None:
            return self._json
        return json.loads(self._content.decode("utf-8"))

    def raise_for_status(self):
        if self.status_code >= 400:
            req = httpx.Request("POST", "http://fake.local/")
            resp = httpx.Response(self.status_code, headers=self.headers, content=self._content, request=req)
            raise httpx.HTTPStatusError(f"{self.status_code}: {self.text[:200]}", request=req, response=resp)
        return None

    async def aread(self):
        return self._content

    async def aiter_lines(self):
        for line in self.text.splitlines():
            yield line


class FakeStream:
    def __init__(self, response):
        self._response = response

    async def __aenter__(self):
        return self._response

    async def __aexit__(self, exc_type, exc, tb):
        return False


class FakeAsyncClient:
    """Universal mock for main.httpx.AsyncClient. Captures every request."""

    def __init__(self, *args, **kwargs):
        self.calls = []
        self._instance = self

    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc, tb):
        return False

    async def request(self, method, url, **kwargs):
        self.calls.append({"method": method, "url": url, **kwargs})
        return self._respond(method, url, **kwargs)

    async def post(self, url, **kwargs):
        self.calls.append({"method": "POST", "url": url, **kwargs})
        return self._respond("POST", url, **kwargs)

    async def get(self, url, **kwargs):
        self.calls.append({"method": "GET", "url": url, **kwargs})
        return self._respond("GET", url, **kwargs)

    def stream(self, method, url, **kwargs):
        self.calls.append({"method": method, "url": url, **kwargs})
        return FakeStream(self._respond(method, url, **kwargs))

    def _respond(self, method, url, **kwargs):
        u = str(url or "")
        # chat completion (JSON)
        if u.endswith("/chat/completions"):
            return FakeResponse(
                200,
                json_data={
                    "id": "chatcmpl-fake",
                    "choices": [{"message": {"role": "assistant", "content": "fake-chat-ok"}, "finish_reason": "stop"}],
                    "usage": {"prompt_tokens": 1, "completion_tokens": 1},
                },
            )
        # SSE stream chat completion
        if "stream" in u or "event-stream" in str(kwargs.get("headers") or ""):
            pass
        # ModelScope task polling
        if "/tasks/" in u and method == "GET":
            return FakeResponse(200, json_data={"task_status": "SUCCEED", "output_images": ["/output/fake.png"]})
        # RunningHub query / create
        if "/openapi/v2/query" in u or "/task/openapi/query" in u:
            return FakeResponse(200, json_data={"taskId": "rh-task-1", "status": "SUCCESS", "results": ["/output/fake.png"]})
        if "/openapi/v2/" in u and method == "POST":
            return FakeResponse(200, json_data={"taskId": "rh-task-1", "results": ["/output/fake.png"]})
        if "/task/openapi/" in u and method == "POST":
            return FakeResponse(200, json_data={"taskId": "rh-task-1", "results": ["/output/fake.png"]})
        if "/v1/images/" in u or "/images/generations" in u:
            return FakeResponse(200, json_data={"data": [{"url": "/output/fake.png"}]})
        if "/v1beta/models/" in u or "generateContent" in u:
            return FakeResponse(
                200,
                json_data={
                    "candidates": [
                        {"content": {"parts": [{"inlineData": {"mimeType": "image/png", "data": PNG_B64}}]}}
                    ]
                },
            )
        if "/v1/videos" in u or "/video/create" in u or "/videos/generations" in u or "/api/v3/contents" in u:
            return FakeResponse(200, json_data={
                "id": "vid-1",
                "video_id": "vid-1",
                "task_id": "vid-1",
                "status": "SUCCEEDED",
                "videos": ["/output/fake.mp4"],
                "video_url": "/output/fake.mp4",
                "data": {
                    "id": "vid-1",
                    "status": "SUCCEEDED",
                    "videos": ["/output/fake.mp4"],
                    "result": {"video_url": "/output/fake.mp4"},
                },
            })
        if "/v1/api/generate" in u:
            return FakeResponse(200, json_data={"id": "grsai-1", "status": "succeeded", "data": {"url": "/output/fake.png"}})
        if "/v1/api/result" in u:
            return FakeResponse(200, json_data={"status": "succeeded", "data": {"url": "/output/fake.png"}})
        if "/v1/responses" in u:
            return FakeResponse(200, json_data={"data": [{"url": "/output/fake.png"}]})
        if "/v1/models" in u:
            return FakeResponse(200, json_data={"data": [{"id": "upstream-img"}, {"id": "upstream-chat"}]})
        if "/v1/video/create" in u:
            return FakeResponse(200, json_data={"id": "vid-1", "task_id": "vid-1", "status": "SUCCEEDED", "videos": ["/output/fake.mp4"]})
        if "/v1/video/query" in u:
            return FakeResponse(200, json_data={"status": "SUCCEEDED", "videos": ["/output/fake.mp4"]})
        # default
        return FakeResponse(200, json_data={})

    def last_json_body(self):
        for c in reversed(self.calls):
            if isinstance(c.get("json"), dict):
                return c["json"]
        return {}

    def last_model(self):
        return self.last_json_body().get("model")


class IsolatedMappingBase(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.mkdtemp(prefix="ic_map_test_")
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
        self._mapping = {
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
            "RUNNINGHUB_WORKFLOW_STORE_FILE": os.path.join(td, "data", "runninghub_workflows.json"),
            "TEAM_ASSET_LIBRARY_PATH": os.path.join(td, "data", "asset_library_team.json"),
            "SHARED_FOLDERS_FILE": os.path.join(td, "data", "shared_folders.json"),
            "STORAGE_SETTINGS_FILE": os.path.join(td, "data", "storage_settings.json"),
            "TEAM_ASSETS_DIR": os.path.join(td, "assets", "library"),
            "SKILLS_MARKET_I18N_CACHE": os.path.join(td, "data", "skills_market_i18n.json"),
            "AGENT_PROFILE_FILE": os.path.join(td, "data", "agent_profile.json"),
            "AGENT_SKILLS_DIR": os.path.join(td, "data", "agent_skills"),
            "AGENT_SKILLS_INDEX": os.path.join(td, "data", "agent_skills", "index.json"),
            "CODEX_PERMISSION_FILE": os.path.join(td, "data", "codex_permissions.json"),
            "AGENT_TOOLS_FILE": os.path.join(td, "data", "agent_tools.json"),
        }
        self._saved_attrs = {}
        for key, value in self._mapping.items():
            self._saved_attrs[key] = getattr(main, key)
            setattr(main, key, value)
        self.addCleanup(self._restore_attrs)
        main._auth_store = auth.AuthStore(os.path.join(td, "data"))
        main._credits_store = credits.CreditsStore(os.path.join(td, "data"), main._auth_store)
        main._email_codes = mailer.code_store(os.path.join(td, "data"))
        main.GLOBAL_LOOP = None
        main._API_ENV_CACHE["key"] = None
        main._API_ENV_CACHE["values"] = {}
        main._HISTORY_READ_CACHE["key"] = None
        main._HISTORY_READ_CACHE["data"] = None
        self.admin = main._auth_store.create_user("admin1", "secret123", role="admin")
        self.token = main._auth_store.create_session(self.admin["id"])
        self.member = main._auth_store.create_user("member1", "secret123", role="member")
        self.member_token = main._auth_store.create_session(self.member["id"])
        self.client = TestClient(main.app)

    def _restore_attrs(self):
        for key, value in self._saved_attrs.items():
            try:
                setattr(main, key, value)
            except Exception:
                pass

    def admin_headers(self):
        return {"X-IC-Session": self.token}

    def member_headers(self):
        return {"X-IC-Session": self.member_token}

    def write_env(self, text):
        defaults = {
            "API_PROVIDER_STUB_KEY": "sk-stub",
            "API_PROVIDER_TUDOU_KEY": "sk-tudou",
            "API_PROVIDER_LINGJING_KEY": "sk-lingjing",
            "API_PROVIDER_YULI_KEY": "sk-yuli",
            "API_PROVIDER_APIMART_KEY": "sk-apimart",
            "API_PROVIDER_GRSAI_KEY": "sk-grsai",
            "RUNNINGHUB_API_KEY": "sk-rh",
            "RUNNINGHUB_WALLET_API_KEY": "sk-rh-wallet",
            "ARK_API_KEY": "sk-ark",
            "MODELSCOPE_API_KEY": "sk-ms",
        }
        lines = [ln for ln in str(text or "").splitlines() if ln.strip()]
        present = {ln.split("=", 1)[0].strip() for ln in lines if "=" in ln}
        for k, v in defaults.items():
            if k not in present:
                lines.append(f"{k}={v}")
        Path(main.API_ENV_FILE).parent.mkdir(parents=True, exist_ok=True)
        Path(main.API_ENV_FILE).write_text("\n".join(lines) + "\n", encoding="utf-8")
        main._API_ENV_CACHE["key"] = None
        main._API_ENV_CACHE["values"] = {}

    def write_provider(self, **overrides):
        provider = {
            "id": "stub",
            "name": "Stub",
            "base_url": "http://stub.example/v1",
            "protocol": "openai",
            "image_request_mode": "openai",
            "enabled": True,
            "primary": True,
            "image_models": ["img-logical", "gpt-image-2", "gpt-image-2-1k"],
            "chat_models": ["chat-logical"],
            "video_models": ["veo3-fast", "veo3.1", "seedance-2.0-fast", "grok-imagine-image", "grok-imagine-video", "agnes-video-2.5"],
        }
        provider.update(overrides)
        Path(main.API_PROVIDERS_FILE).write_text(
            json.dumps([provider], ensure_ascii=False), encoding="utf-8"
        )
        return main.normalize_provider(provider)

    def install_fake_client(self):
        fake = FakeAsyncClient()
        patcher = patch.object(main.httpx, "AsyncClient", lambda *a, **k: fake)
        patcher.start()
        self.addCleanup(patcher.stop)
        return fake

class TestNormalizeAndResolve(IsolatedMappingBase):
    def test_old_provider_without_model_map_defaults_to_empty(self):
        p = main.normalize_provider(
            {
                "id": "legacy",
                "name": "Legacy",
                "base_url": "http://legacy.example/v1",
                "image_models": ["img-1"],
                "chat_models": ["chat-1"],
            }
        )
        self.assertEqual(p["model_map"], {})
        self.assertEqual(main.resolve_model_rule_id(p, "img-1"), "img-1")
        self.assertEqual(main.resolve_model_rule_id({"id": "x"}, "anything"), "anything")
        self.assertEqual(main.resolve_model_rule_id(None, "m"), "m")

    def test_normalize_model_map_validates_and_drops_invalid_entries(self):
        raw = {
            "  a  ": "  up-a  ",
            "": "x",
            "b": "",
            "   ": "y",
            "c": "  ",
            "bad\nkey": "v",
            "badvalue": "v\n1",
            "tab\t": "v",
            "x" * 241: "v",
            "longval": "y" * 241,
            "ok": "up-ok",
            "a": "up-a-2",
        }
        out = main.normalize_model_map(raw)
        self.assertEqual(out, {"a": "up-a-2", "ok": "up-ok"})
        self.assertEqual(main.normalize_model_map(None), {})
        self.assertEqual(main.normalize_model_map(["a"]), {})
        self.assertEqual(main.normalize_model_map("a=b"), {})
        self.assertEqual(main.normalize_model_map({"k": None}), {})
        self.assertEqual(main.normalize_model_map({"k": 123}), {"k": "123"})

    def test_resolve_model_rule_id_hit_miss_whitespace_and_one_step(self):
        p = {"model_map": {"img-1": "nano-banana-3", "chat-1": "upstream-chat"}}
        self.assertEqual(main.resolve_model_rule_id(p, "img-1"), "nano-banana-3")
        self.assertEqual(main.resolve_model_rule_id(p, " img-1 "), "nano-banana-3")
        self.assertEqual(main.resolve_model_rule_id(p, "missing"), "missing")
        self.assertEqual(main.resolve_model_rule_id({"model_map": {"a": "b"}}, None), "")
        self.assertEqual(main.resolve_model_rule_id({"model_map": {}}, "raw"), "raw")
        self.assertEqual(main.resolve_model_rule_id({"model_map": "bad"}, "raw"), "raw")
        # 单步映射：不递归解析 B 再映射到 C
        self.assertEqual(main.resolve_model_rule_id({"model_map": {"a": "b", "b": "c"}}, "a"), "b")


class TestProviderPersistence(IsolatedMappingBase):
    def test_get_providers_returns_model_map_for_legacy_file(self):
        self.write_env("API_PROVIDER_STUB_KEY=sk-stub\n")
        self.write_provider()
        r = self.client.get("/api/providers", headers=self.admin_headers())
        self.assertEqual(r.status_code, 200, r.text)
        p = r.json()["providers"][0]
        self.assertEqual(p["model_map"], {})
        self.assertNotIn("api_key", p)

    def test_put_persists_model_map_atomically_and_get_reads_back(self):
        self.write_env("API_PROVIDER_STUB_KEY=sk-stub\n")
        base = self.write_provider()
        payload = dict(base)
        payload["model_map"] = {" img-logical ": " nano-banana-3 ", "chat-logical": "gpt-image-2"}
        r = self.client.put("/api/providers", json=[payload], headers=self.admin_headers())
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(
            r.json()["providers"][0]["model_map"],
            {"img-logical": "nano-banana-3", "chat-logical": "gpt-image-2"},
        )
        disk = json.loads(Path(main.API_PROVIDERS_FILE).read_text(encoding="utf-8"))
        self.assertEqual(disk[0]["model_map"], {"img-logical": "nano-banana-3", "chat-logical": "gpt-image-2"})
        leftovers = [n for n in os.listdir(os.path.dirname(main.API_PROVIDERS_FILE)) if n.endswith(".tmp")]
        self.assertEqual(leftovers, [])
        r2 = self.client.get("/api/providers", headers=self.admin_headers())
        self.assertEqual(r2.json()["providers"][0]["model_map"], {"img-logical": "nano-banana-3", "chat-logical": "gpt-image-2"})
        loaded = main.load_api_providers()
        self.assertEqual(loaded[0]["model_map"], {"img-logical": "nano-banana-3", "chat-logical": "gpt-image-2"})

    def test_put_without_model_map_preserves_existing_and_explicit_empty_clears(self):
        self.write_env("API_PROVIDER_STUB_KEY=sk-stub\n")
        base = self.write_provider()
        payload = dict(base)
        payload["model_map"] = {"img-logical": "nano-banana-3"}
        r = self.client.put("/api/providers", json=[payload], headers=self.admin_headers())
        self.assertEqual(r.status_code, 200, r.text)

        old_payload = dict(base)
        old_payload.pop("model_map", None)
        r2 = self.client.put("/api/providers", json=[old_payload], headers=self.admin_headers())
        self.assertEqual(r2.status_code, 200, r2.text)
        self.assertEqual(r2.json()["providers"][0]["model_map"], {"img-logical": "nano-banana-3"})

        clear_payload = dict(base)
        clear_payload["model_map"] = {}
        r3 = self.client.put("/api/providers", json=[clear_payload], headers=self.admin_headers())
        self.assertEqual(r3.status_code, 200, r3.text)
        self.assertEqual(r3.json()["providers"][0]["model_map"], {})

    def test_put_invalid_entries_are_dropped_not_crashing(self):
        self.write_env("API_PROVIDER_STUB_KEY=sk-stub\n")
        base = self.write_provider()
        payload = dict(base)
        payload["model_map"] = {"good": "up", "bad\nkey": "v", "": "x", "k": "", "x" * 241: "v"}
        r = self.client.put("/api/providers", json=[payload], headers=self.admin_headers())
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(r.json()["providers"][0]["model_map"], {"good": "up"})

    def test_member_cannot_save_providers_but_can_read(self):
        self.write_env("API_PROVIDER_STUB_KEY=sk-stub\n")
        base = self.write_provider(model_map={"img-logical": "nano-banana-3"})
        r = self.client.get("/api/providers", headers=self.member_headers())
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(r.json()["providers"][0]["model_map"], {"img-logical": "nano-banana-3"})
        payload = dict(base)
        payload["model_map"] = {"img-logical": "hacked"}
        r2 = self.client.put("/api/providers", json=[payload], headers=self.member_headers())
        self.assertEqual(r2.status_code, 403, r2.text)


class TestUpstreamModelUnchanged(IsolatedMappingBase):
    def _stub_with_map(self, model_map, **extra):
        self.write_env("API_PROVIDER_STUB_KEY=sk-stub\n")
        return self.write_provider(model_map=model_map, **extra)

    def test_connection_test_and_fetch_models_do_not_require_or_send_model_map(self):
        self.write_env("API_PROVIDER_STUB_KEY=sk-stub\n")
        self.write_provider(model_map={"img-logical": "nano-banana-3"})
        fake = self.install_fake_client()
        r = self.client.post(
            "/api/providers/test-connection",
            json={"base_url": "http://stub.example/v1", "api_key": "sk-test", "protocol": "openai"},
            headers=self.admin_headers(),
        )
        self.assertEqual(r.status_code, 200, r.text)
        self.assertTrue(r.json()["ok"], r.text)
        self.assertTrue(any(c["url"].endswith("/v1/models") for c in fake.calls))
        r2 = self.client.get("/api/providers/stub/fetch-models", headers=self.admin_headers())
        self.assertEqual(r2.status_code, 200, r2.text)
        self.assertTrue(any(c["url"].endswith("/v1/models") for c in fake.calls))

    def test_generate_ai_image_generic_openai_keeps_original_model(self):
        self._stub_with_map({"img-logical": "nano-banana-3"})
        fake = self.install_fake_client()
        data, raw = asyncio.run(
            main.generate_ai_image("hello", "1024x1024", "auto", "img-logical", None, "stub")
        )
        self.assertEqual(data["type"], "url")
        post = next(c for c in fake.calls if c["method"] == "POST" and c["url"].endswith("/images/generations"))
        self.assertEqual(post["json"]["model"], "img-logical")

    def test_generate_ai_image_miss_keeps_original_model(self):
        self._stub_with_map({"other": "nano-banana-3"})
        fake = self.install_fake_client()
        asyncio.run(main.generate_ai_image("hello", "1024x1024", "auto", "img-logical", None, "stub"))
        post = next(c for c in fake.calls if c["method"] == "POST" and c["url"].endswith("/images/generations"))
        self.assertEqual(post["json"]["model"], "img-logical")

    def test_generate_ai_image_gpt2_edits_multipart_keeps_original_model(self):
        self._stub_with_map({"gpt-image-2": "gpt-image-2.6-sunburst"})
        fake = self.install_fake_client()
        ref = {"url": "data:image/png;base64," + PNG_B64, "role": "reference"}
        asyncio.run(main.generate_ai_image("edit me", "1024x1024", "auto", "gpt-image-2", [ref], "stub"))
        post = next(c for c in fake.calls if c["method"] == "POST")
        self.assertIn(post["url"], ("http://stub.example/v1/images/edits", "http://stub.example/v1/images/generations"))
        if "data" in post and post["data"]:
            self.assertEqual(post["data"]["model"], "gpt-image-2")
        else:
            self.assertEqual(post["json"]["model"], "gpt-image-2")

    def test_generate_modelscope_provider_image_keeps_original_model(self):
        self.write_env("MODELSCOPE_API_KEY=ms-key\n")
        provider = {"id": "modelscope", "name": "ModelScope", "base_url": "https://api-inference.modelscope.cn/v1", "protocol": "openai", "model_map": {"Qwen/Qwen-Image-Edit-2511": "nano-banana-3"}}
        fake = self.install_fake_client()
        data, raw = asyncio.run(
            main.generate_modelscope_provider_image("hi", "1024x1024", "Qwen/Qwen-Image-Edit-2511", None, provider)
        )
        self.assertEqual(data["type"], "url")
        post = next(c for c in fake.calls if c["method"] == "POST")
        self.assertEqual(post["json"]["model"], "Qwen/Qwen-Image-Edit-2511")

    def test_generate_gemini_provider_image_keeps_original_url_model(self):
        self.write_env("API_PROVIDER_STUB_KEY=sk-stub\n")
        provider = self.write_provider(model_map={"gemini-logical": "nano-banana-3"}, protocol="gemini", base_url="http://stub.example")
        fake = self.install_fake_client()
        data, raw = asyncio.run(
            main.generate_gemini_provider_image("hi", "1024x1024", "gemini-logical", None, provider)
        )
        self.assertEqual(data["type"], "b64")
        post = next(c for c in fake.calls if c["method"] == "POST")
        self.assertIn("/models/gemini-logical:generateContent", post["url"])
        fake2 = self.install_fake_client()
        asyncio.run(main.generate_gemini_provider_image("hi", "1024x1024", "models/gemini-logical", None, provider))
        post2 = next(c for c in fake2.calls if c["method"] == "POST")
        self.assertIn("/models/gemini-logical:generateContent", post2["url"])

    def test_generate_volcengine_provider_image_keeps_original_model(self):
        self.write_env("ARK_API_KEY=ark-key\n")
        provider = self.write_provider(model_map={"volc-logical": "nano-banana-3"}, protocol="volcengine", base_url="http://stub.example/api/v3")
        fake = self.install_fake_client()
        asyncio.run(main.generate_volcengine_provider_image("hi", "1024x1024", "volc-logical", None, provider))
        post = next(c for c in fake.calls if c["method"] == "POST")
        self.assertEqual(post["json"]["model"], "volc-logical")

    def test_tudou_async_image_keeps_fixed_upstream_name(self):
        self.write_env("API_PROVIDER_STUB_KEY=sk-stub\n")
        provider = self.write_provider(id="tudou", name="Tudou", base_url="https://api.ai-tudou.net", image_request_mode="tudou-async", model_map={"gpt-image-2": "nano-banana-3", "unknown-model": "nano-banana-3"})
        fake = self.install_fake_client()
        asyncio.run(main.generate_tudou_async_image("hi", "1024x1024", "auto", "gpt-image-2", None, provider))
        post = next(c for c in fake.calls if c["method"] == "POST")
        self.assertEqual(post["json"]["model"], "gpt-image-2-all")
        fake2 = self.install_fake_client()
        asyncio.run(main.generate_tudou_async_image("hi", "1024x1024", "auto", "unknown-model", None, provider))
        post2 = next(c for c in fake2.calls if c["method"] == "POST")
        self.assertEqual(post2["json"]["model"], "gpt-image-2-all")

    def test_tudou_grok_image_generation_and_edit_keep_original_models(self):
        self.write_env("API_PROVIDER_STUB_KEY=sk-stub\n")
        provider = self.write_provider(id="tudou", name="Tudou", base_url="https://api.ai-tudou.net", model_map={"grok-imagine-image": "nano-banana-3", "grok-imagine-image-edit": "nano-banana-3"})
        fake = self.install_fake_client()
        asyncio.run(main.generate_tudou_grok_image("hi", "1024x1024", "grok-imagine-image", None, provider))
        post = next(c for c in fake.calls if c["method"] == "POST")
        self.assertEqual(post["json"]["model"], "grok-imagine-image")
        provider_edit = self.write_provider(id="tudou", name="Tudou", base_url="https://api.ai-tudou.net", model_map={"grok-imagine-image-edit": "nano-banana-3"})
        fake2 = self.install_fake_client()
        ref = {"url": "data:image/png;base64," + PNG_B64}
        asyncio.run(main.generate_tudou_grok_image("edit", "1024x1024", "grok-imagine-image", [ref], provider_edit))
        post2 = next(c for c in fake2.calls if c["method"] == "POST")
        self.assertTrue(post2["url"].endswith("/images/edits"))
        files = post2.get("files") or []
        model_fields = [v for k, v in files if k == "model"]
        self.assertTrue(model_fields)
        self.assertEqual(model_fields[0][1], "grok-imagine-image-edit")

    def test_runninghub_provider_image_keeps_regular_model_and_pseudo(self):
        self.write_env("RUNNINGHUB_API_KEY=rh-key\n")
        provider = self.write_provider(id="runninghub", name="RunningHub", base_url="http://stub.example", protocol="runninghub", model_map={"rh-logical": "nano-banana-3"})
        async def fake_def(p, m):
            return {"name_en": m, "endpoint": f"/openapi/v2/{m}", "params": []}
        with patch.object(main, "runninghub_model_definition", fake_def):
            fake = self.install_fake_client()
            asyncio.run(main.generate_runninghub_provider_image("hi", "1024x1024", "rh-logical", None, provider))
            posts = [c for c in fake.calls if c["method"] == "POST"]
            self.assertTrue(posts)
            self.assertIn("rh-logical", posts[0]["url"])
            fake2 = self.install_fake_client()
            asyncio.run(main.generate_runninghub_provider_image("hi", "1024x1024", "app:123", None, provider))
            posts2 = [c for c in fake2.calls if c["method"] == "POST"]
            self.assertTrue(posts2)
            self.assertIn("app:123", posts2[0]["url"])

    def test_video_generators_keep_original_model(self):
        self.write_env("API_PROVIDER_STUB_KEY=sk-stub\n")
        self.write_provider(model_map={"veo3-fast": "agnes-video-2.5"})
        fake = self.install_fake_client()
        payload = main.CanvasVideoRequest(prompt="hi", provider_id="stub", model="veo3-fast")
        asyncio.run(main.canvas_video(payload))
        post = next(c for c in fake.calls if c["method"] == "POST")
        self.assertEqual(post["json"]["model"], "veo3-fast")

    def test_agnes_video_keeps_original_model(self):
        self.write_env("API_PROVIDER_STUB_KEY=sk-stub\n")
        self.write_provider(model_map={"agnes-video-v2.0": "agnes-video-2.5"})
        fake = self.install_fake_client()
        payload = main.CanvasVideoRequest(prompt="hi", provider_id="stub", model="agnes-video-v2.0")
        asyncio.run(main.canvas_video(payload))
        post = next(c for c in fake.calls if c["method"] == "POST")
        self.assertEqual(post["json"]["model"], "agnes-video-v2.0")

    def test_grsai_video_rule_mapping_keeps_model_and_uses_target_spec(self):
        self.write_env("API_PROVIDER_STUB_KEY=sk-stub\n")
        self.write_provider(id="grsai", name="Grsai", base_url="https://grsai.example", model_map={"my-video": "agnes-video-2.5"})
        fake = self.install_fake_client()
        payload = main.CanvasVideoRequest(prompt="hi", provider_id="grsai", model="my-video", resolution="2k", duration=99)
        asyncio.run(main.canvas_video(payload))
        post = next(c for c in fake.calls if c["method"] == "POST")
        self.assertEqual(post["json"]["model"], "my-video")
        self.assertEqual(post["json"]["resolution"], "2k")
        self.assertEqual(post["json"]["duration"], 12)

    def test_lingjing_yuli_and_apimart_video_keep_legacy_derived_names(self):
        self.write_env("API_PROVIDER_STUB_KEY=sk-stub\n")
        self.write_provider(id="lingjing", name="Lingjing", base_url="http://stub.example", protocol="openai", model_map={"veo3.1-fast": "veo3.1"})
        fake = self.install_fake_client()
        asyncio.run(main.canvas_video(main.CanvasVideoRequest(prompt="hi", provider_id="lingjing", model="veo3.1-fast")))
        post = next(c for c in fake.calls if c["method"] == "POST")
        self.assertIn("veo_3_1-fast", str(post.get("files") or post.get("data")))

        self.write_provider(id="yuli", name="Yuli", base_url="https://yuli.host", protocol="openai", model_map={"veo3.1": "veo3.1-fast"})
        fake2 = self.install_fake_client()
        asyncio.run(main.canvas_video(main.CanvasVideoRequest(prompt="hi", provider_id="yuli", model="veo3.1")))
        post2 = next(c for c in fake2.calls if c["method"] == "POST")
        files2 = post2.get("files") or {}
        if isinstance(files2, dict):
            self.assertEqual(files2["model"][1], "veo_3_1")
        else:
            self.assertIn("veo_3_1", str(files2))

        self.write_provider(id="apimart", name="APIMart", base_url="https://apimart.ai", protocol="apimart", model_map={"veo3.1": "veo3.1-quality"})
        fake3 = self.install_fake_client()
        asyncio.run(main.canvas_video(main.CanvasVideoRequest(prompt="hi", provider_id="apimart", model="veo3.1")))
        post3 = next(c for c in fake3.calls if c["method"] == "POST")
        self.assertEqual(post3["json"]["model"], "veo3.1-fast")

    def test_volcengine_video_keeps_original_model(self):
        self.write_env("ARK_API_KEY=ark-key\n")
        self.write_provider(id="volcengine", name="Volcengine", base_url="http://stub.example", protocol="volcengine", model_map={"doubao-seedance-2-0-fast-260128": "seedance-2.0-fast"})
        fake = self.install_fake_client()
        asyncio.run(main.canvas_video(main.CanvasVideoRequest(prompt="hi", provider_id="volcengine", model="doubao-seedance-2-0-fast-260128")))
        post = next(c for c in fake.calls if c["method"] == "POST")
        self.assertEqual(post["json"]["model"], "doubao-seedance-2-0-fast-260128")

    def test_generate_ai_image_openai_json_and_responses_keep_original_model(self):
        self.write_env("API_PROVIDER_STUB_KEY=sk-stub\n")
        self.write_provider(model_map={"img-logical": "nano-banana-3"}, image_request_mode="openai-json")
        fake = self.install_fake_client()
        asyncio.run(main.generate_ai_image("hello", "1024x1024", "auto", "img-logical", None, "stub"))
        post = next(c for c in fake.calls if c["method"] == "POST")
        self.assertTrue(post["url"].endswith("/images/generations"))
        self.assertEqual(post["json"]["model"], "img-logical")
        self.write_provider(model_map={"img-logical": "nano-banana-3"}, image_request_mode="openai-responses")
        fake2 = self.install_fake_client()
        asyncio.run(main.generate_ai_image("hello", "1024x1024", "auto", "img-logical", None, "stub"))
        post2 = next(c for c in fake2.calls if c["method"] == "POST")
        self.assertTrue(post2["url"].endswith("/v1/responses"))
        self.assertEqual(post2["json"]["model"], "img-logical")

    def test_generate_ai_image_apimart_and_video_proxy_keep_original_model(self):
        self.write_env("API_PROVIDER_STUB_KEY=sk-stub\n")
        self.write_provider(id="apimart", name="APIMart", base_url="https://apimart.ai", protocol="apimart", model_map={"img-logical": "nano-banana-3"})
        fake = self.install_fake_client()
        asyncio.run(main.generate_ai_image("hello", "1024x1024", "auto", "img-logical", None, "apimart"))
        post = next(c for c in fake.calls if c["method"] == "POST")
        self.assertEqual(post["json"]["model"], "img-logical")
        self.write_provider(model_map={"img-logical": "nano-banana-3"}, image_request_mode="openai-video-proxy")
        fake2 = self.install_fake_client()
        fake2._respond = lambda method, url, **kw: FakeResponse(200, json_data={"data": [{"url": "/output/fake.png"}]})
        asyncio.run(main.generate_ai_image("hello", "1024x1024", "auto", "img-logical", None, "stub"))
        post2 = next(c for c in fake2.calls if c["method"] == "POST")
        self.assertEqual(post2["json"]["model"], "img-logical")

    def test_generate_ai_image_gpt2_and_grsai_nano_keep_original_model(self):
        self.write_env("API_PROVIDER_STUB_KEY=sk-stub\n")
        self.write_provider(model_map={"gpt-image-2": "gpt-image-2.6-sunburst"})
        fake = self.install_fake_client()
        asyncio.run(main.generate_ai_image("hello", "1024x1024", "auto", "gpt-image-2", None, "stub"))
        post = next(c for c in fake.calls if c["method"] == "POST")
        self.assertTrue(post["url"].endswith("/images/generations"))
        self.assertEqual(post["json"]["model"], "gpt-image-2")
        # Grsai nano route: A 是自定义模型名，规则映射到 nano-banana-3，上游仍发 A
        self.write_provider(id="grsai", name="Grsai", base_url="https://grsai.example", image_models=["my-nano"], model_map={"my-nano": "nano-banana-3"})
        fake2 = self.install_fake_client()
        asyncio.run(main.generate_ai_image("hello", "1024x1024", "auto", "my-nano", None, "grsai", resolution="8k"))
        post2 = next(c for c in fake2.calls if c["method"] == "POST")
        self.assertTrue(post2["url"].endswith("/v1/api/generate"))
        self.assertEqual(post2["json"]["model"], "my-nano")
        self.assertEqual(post2["json"].get("thinking_level"), "high")
        self.assertEqual(post2["json"].get("imageSize"), "4K")

    def test_tudou_video_keeps_original_model_and_uses_rule_family(self):
        self.write_env("API_PROVIDER_STUB_KEY=sk-stub\n")
        self.write_provider(id="tudou", name="Tudou", base_url="https://api.ai-tudou.net", model_map={"seedance-2.0-fast": "seedance-2.0"})
        fake = self.install_fake_client()
        asyncio.run(main.canvas_video(main.CanvasVideoRequest(prompt="hi", provider_id="tudou", model="seedance-2.0-fast")))
        post = next(c for c in fake.calls if c["method"] == "POST")
        self.assertEqual(post["json"]["model"], "seedance-2.0-fast")

    def test_runninghub_video_keeps_regular_model_and_pseudo(self):
        self.write_env("RUNNINGHUB_API_KEY=sk-rh\n")
        provider = self.write_provider(id="runninghub", name="RunningHub", base_url="http://stub.example", protocol="runninghub", model_map={"rh-video-logical": "veo3-fast"})
        async def fake_def(p, m):
            return {"name_en": m, "endpoint": f"/openapi/v2/{m}", "params": []}
        with patch.object(main, "runninghub_model_definition", fake_def):
            fake = self.install_fake_client()
            asyncio.run(main.canvas_video(main.CanvasVideoRequest(prompt="hi", provider_id="runninghub", model="rh-video-logical")))
            posts = [c for c in fake.calls if c["method"] == "POST"]
            self.assertTrue(posts)
            self.assertIn("rh-video-logical", posts[0]["url"])
            fake2 = self.install_fake_client()
            asyncio.run(main.canvas_video(main.CanvasVideoRequest(prompt="hi", provider_id="runninghub", model="app:123")))
            posts2 = [c for c in fake2.calls if c["method"] == "POST"]
            self.assertTrue(posts2)
            self.assertIn("app:123", posts2[0]["url"])

    def test_modelscope_direct_endpoints_keep_original_models(self):
        self.write_env("MODELSCOPE_API_KEY=sk-ms\n")
        self.write_provider(id="modelscope", name="ModelScope", base_url="https://api-inference.modelscope.cn/v1", protocol="openai", model_map={
            "Qwen/Qwen-Image-Edit-2511": "nano-banana-3",
            "Tongyi-MAI/Z-Image-Turbo": "nano-banana-3",
            "black-forest-labs/FLUX.2-klein-9B": "nano-banana-3",
        })
        fake = self.install_fake_client()
        asyncio.run(main.generate_angle_cloud(main.CloudGenRequest(prompt="hi", model="Qwen/Qwen-Image-Edit-2511", image_urls=[])))
        post = next(c for c in fake.calls if c["method"] == "POST")
        self.assertEqual(post["json"]["model"], "Qwen/Qwen-Image-Edit-2511")
        fake2 = self.install_fake_client()
        asyncio.run(main.generate_cloud(main.CloudGenRequest(prompt="hi")))
        post2 = next(c for c in fake2.calls if c["method"] == "POST")
        self.assertEqual(post2["json"]["model"], "Tongyi-MAI/Z-Image-Turbo")
        fake3 = self.install_fake_client()
        asyncio.run(main.ms_generate(main.MsGenerateRequest(prompt="hi", model="black-forest-labs/FLUX.2-klein-9B")))
        post3 = next(c for c in fake3.calls if c["method"] == "POST")
        self.assertEqual(post3["json"]["model"], "black-forest-labs/FLUX.2-klein-9B")

    def test_legacy_no_mapping_derived_names_stay_unchanged(self):
        self.write_env("API_PROVIDER_STUB_KEY=sk-stub\n")
        self.write_provider(id="lingjing", name="Lingjing", base_url="http://stub.example")
        fake = self.install_fake_client()
        asyncio.run(main.canvas_video(main.CanvasVideoRequest(prompt="hi", provider_id="lingjing", model="veo3.1-fast")))
        post = next(c for c in fake.calls if c["method"] == "POST")
        self.assertIn("veo_3_1-fast", str(post.get("files") or post.get("data")))
        self.write_provider(id="yuli", name="Yuli", base_url="https://yuli.host")
        fake2 = self.install_fake_client()
        asyncio.run(main.canvas_video(main.CanvasVideoRequest(prompt="hi", provider_id="yuli", model="veo3.1")))
        post2 = next(c for c in fake2.calls if c["method"] == "POST")
        files2 = post2.get("files") or {}
        if isinstance(files2, dict):
            self.assertEqual(files2["model"][1], "veo_3_1")
        else:
            self.assertIn("veo_3_1", str(files2))
        self.write_provider(id="apimart", name="APIMart", base_url="https://apimart.ai", protocol="apimart")
        fake3 = self.install_fake_client()
        asyncio.run(main.canvas_video(main.CanvasVideoRequest(prompt="hi", provider_id="apimart", model="veo3.1")))
        post3 = next(c for c in fake3.calls if c["method"] == "POST")
        self.assertEqual(post3["json"]["model"], "veo3.1-fast")
        provider_tudou = self.write_provider(id="tudou", name="Tudou", base_url="https://api.ai-tudou.net", image_request_mode="tudou-async")
        fake4 = self.install_fake_client()
        asyncio.run(main.generate_tudou_async_image("hi", "1024x1024", "auto", "gpt-image-2-1k", None, provider_tudou))
        post4 = next(c for c in fake4.calls if c["method"] == "POST")
        self.assertEqual(post4["json"]["model"], "gpt-image-2-all")
        self.write_provider(id="tudou", name="Tudou", base_url="https://api.ai-tudou.net")
        fake5 = self.install_fake_client()
        asyncio.run(main.canvas_video(main.CanvasVideoRequest(prompt="hi", provider_id="tudou", model="seedance-2.0-fast")))
        post5 = next(c for c in fake5.calls if c["method"] == "POST")
        self.assertEqual(post5["json"]["model"], "seedance-2.0-fast")
        self.write_provider(id="tudou", name="Tudou", base_url="https://api.ai-tudou.net")
        provider_edit = main.get_api_provider("tudou")
        fake6 = self.install_fake_client()
        ref = {"url": "data:image/png;base64," + PNG_B64}
        asyncio.run(main.generate_tudou_grok_image("edit", "1024x1024", "grok-imagine-image", [ref], provider_edit))
        post6 = next(c for c in fake6.calls if c["method"] == "POST")
        model_fields = [v for k, v in (post6.get("files") or []) if k == "model"]
        self.assertTrue(model_fields)
        self.assertEqual(model_fields[0][1], "grok-imagine-image-edit")
        provider_gem = self.write_provider(id="stub", name="Stub", base_url="http://stub.example", protocol="gemini")
        fake7 = self.install_fake_client()
        asyncio.run(main.generate_gemini_provider_image("hi", "1024x1024", "gemini-3-pro-image-preview", None, provider_gem))
        post7 = next(c for c in fake7.calls if c["method"] == "POST")
        self.assertIn("/models/gemini-3-pro-image-preview:generateContent", post7["url"])


class TestCapabilityRuleMapping(IsolatedMappingBase):
    def test_grsai_image_size_8k_uses_rule_id_not_original(self):
        provider = {"id": "custom", "name": "Custom", "base_url": "http://custom.example/v1", "model_map": {"my-nano": "nano-banana-3"}}
        rule = main.resolve_model_rule_id(provider, "my-nano")
        self.assertEqual(rule, "nano-banana-3")
        self.assertEqual(main.grsai_image_size("8k", "1024x1024", rule, provider), "8K")
        self.assertEqual(main.grsai_image_size("8k", "1024x1024", "my-nano", provider), "4K")
        grsai = {"id": "grsai", "name": "Grsai", "base_url": "https://grsai.example", "model_map": {"my-nano": "nano-banana-3"}}
        self.assertEqual(main.grsai_image_size("8k", "1024x1024", main.resolve_model_rule_id(grsai, "my-nano"), grsai), "4K")

    def test_guard_size_for_model_uses_rule_id_but_reports_original_model(self):
        provider = {"id": "custom", "name": "Custom", "base_url": "http://custom.example/v1", "model_map": {"my-gpt": "gpt-image-2"}}
        fixed, note = main.guard_size_for_model("my-gpt", "5000x5000", provider)
        self.assertNotEqual(fixed, "5000x5000")
        self.assertIn("my-gpt 不支持", note)
        self.assertNotIn("gpt-image-2", note)
        raw, empty = main.guard_size_for_model("my-gpt", "5000x5000", {"model_map": {}})
        self.assertEqual((raw, empty), ("5000x5000", ""))
        self.assertEqual(main.guard_size_for_model("gpt-image-2", "5000x5000", provider)[0], fixed)

    def test_build_image_param_fields_uses_rule_id_for_gpt_auto_size(self):
        provider = {"id": "custom", "name": "Custom", "base_url": "http://custom.example/v1", "model_map": {"my-gpt": "gpt-image-2"}}
        fields = main.build_image_param_fields("api", provider, "my-gpt")
        resolutions = [r["value"] for r in fields[0]["resolutions"]]
        self.assertIn("auto", resolutions)
        self.assertEqual(fields[0]["default"]["resolution"], "auto")
        fields2 = main.build_image_param_fields("api", {"id": "custom", "model_map": {}}, "my-gpt")
        self.assertNotIn("auto", [r["value"] for r in fields2[0]["resolutions"]])

    def test_split_layers_accepts_rule_mapped_nano_banana_3_and_sends_original_model(self):
        self.write_env("API_PROVIDER_STUB_KEY=sk-stub\n")
        self.write_provider(image_models=["my-layer"], model_map={"my-layer": "nano-banana-3"})
        fake = self.install_fake_client()
        r = self.client.post(
            "/api/nano-banana-3/split-layers",
            json={"image_url": "data:image/png;base64," + PNG_B64, "provider_id": "stub", "model": "my-layer", "resolution": "2k"},
            headers=self.admin_headers(),
        )
        self.assertEqual(r.status_code, 200, r.text)
        posts = [c for c in fake.calls if c["method"] == "POST"]
        self.assertTrue(posts)
        body = posts[0].get("data") or posts[0].get("json") or {}
        self.assertEqual(body.get("model"), "my-layer")


class TestChatAndBilling(IsolatedMappingBase):
    def test_chat_route_keeps_original_model_but_returns_logical_model(self):
        self.write_env("API_PROVIDER_STUB_KEY=sk-stub\n")
        self.write_provider(model_map={"chat-logical": "nano-banana-3"})
        fake = self.install_fake_client()
        with patch.object(main, "load_agent_tools_settings", lambda: {"enabled": False, "max_rounds": 8}):
            r = self.client.post(
                "/api/chat",
                json={"message": "hello", "provider": "stub", "model": "chat-logical", "mode": "chat"},
                headers=self.member_headers(),
            )
        self.assertEqual(r.status_code, 200, r.text)
        body = r.json()
        self.assertEqual(body["message"]["model"], "chat-logical")
        post = next(c for c in fake.calls if c["method"] == "POST" and c["url"].endswith("/chat/completions"))
        self.assertEqual(post["json"]["model"], "chat-logical")

    def test_canvas_llm_keeps_original_model_and_returns_logical(self):
        self.write_env("API_PROVIDER_STUB_KEY=sk-stub\n")
        self.write_provider(model_map={"chat-logical": "nano-banana-3"})
        fake = self.install_fake_client()
        payload = main.CanvasLLMRequest(message="hello", provider="stub", model="chat-logical", messages=[])
        with patch.object(main, "load_agent_tools_settings", lambda: {"enabled": False, "max_rounds": 8}), \
             patch.object(main, "agent_needs_web_lookup", lambda *_: False), \
             patch.object(main, "agent_always_on_tool_schemas", lambda: []), \
             patch.object(main, "installed_skills_prompt_block", lambda *a, **k: ""):
            result = asyncio.run(main.canvas_llm(payload))
        self.assertEqual(result["model"], "chat-logical")
        self.assertEqual(result["text"], "fake-chat-ok")
        post = next(c for c in fake.calls if c["method"] == "POST" and c["url"].endswith("/chat/completions"))
        self.assertEqual(post["json"]["model"], "chat-logical")

    def test_canvas_llm_stream_keeps_original_model(self):
        self.write_env("API_PROVIDER_STUB_KEY=sk-stub\n")
        self.write_provider(model_map={"chat-logical": "nano-banana-3"})
        fake = self.install_fake_client()
        def stream_resp(method, url, **kwargs):
            body = b'data: {"choices":[{"delta":{"content":"hi"}}]}\n\ndata: [DONE]\n\n'
            return FakeResponse(200, content=body, headers={"content-type": "text/event-stream"})
        fake._respond = stream_resp
        payload = main.CanvasLLMRequest(message="hello", provider="stub", model="chat-logical", messages=[])
        with patch.object(main, "load_agent_tools_settings", lambda: {"enabled": False, "max_rounds": 8}), \
             patch.object(main, "agent_needs_web_lookup", lambda *_: False), \
             patch.object(main, "installed_skills_prompt_block", lambda *a, **k: ""):
            result = asyncio.run(main.canvas_llm_stream("task-1", payload))
        self.assertEqual(result["text"], "hi")
        self.assertEqual(result["model"], "chat-logical")
        post = next(c for c in fake.calls if c["method"] == "POST" and c["url"].endswith("/chat/completions"))
        self.assertEqual(post["json"]["model"], "chat-logical")

    def test_chat_stream_route_keeps_original_model(self):
        self.write_env("API_PROVIDER_STUB_KEY=sk-stub\n")
        self.write_provider(model_map={"chat-logical": "nano-banana-3"})
        fake = self.install_fake_client()
        def stream_resp(method, url, **kwargs):
            body = b'data: {"choices":[{"delta":{"content":"stream-ok"}}]}\n\ndata: [DONE]\n\n'
            return FakeResponse(200, content=body, headers={"content-type": "text/event-stream"})
        fake._respond = stream_resp
        r = self.client.post(
            "/api/chat/stream",
            json={"message": "hello", "provider": "stub", "model": "chat-logical", "mode": "chat"},
            headers=self.member_headers(),
        )
        self.assertEqual(r.status_code, 200, r.text[:300])
        text = r.text
        self.assertIn('"delta": "stream-ok"', text)
        self.assertIn('"model": "chat-logical"', text)
        post = next(c for c in fake.calls if c["method"] == "POST" and c["url"].endswith("/chat/completions"))
        self.assertEqual(post["json"]["model"], "chat-logical")

    def test_caption_image_with_provider_keeps_original_model(self):
        self.write_env("API_PROVIDER_STUB_KEY=sk-stub\n")
        self.write_provider(model_map={"chat-logical": "nano-banana-3"})
        fake = self.install_fake_client()
        img_path = os.path.join(self.td, "assets", "output", "test.png")
        with open(img_path, "wb") as f:
            f.write(PNG_BYTES)
        text, resolved = asyncio.run(main.caption_image_with_provider(img_path, "describe", "stub", "chat-logical"))
        self.assertEqual(resolved, "chat-logical")
        post = next(c for c in fake.calls if c["method"] == "POST" and c["url"].endswith("/chat/completions"))
        self.assertEqual(post["json"]["model"], "chat-logical")

    def test_llm_summarize_keeps_original_model(self):
        self.write_env("API_PROVIDER_STUB_KEY=sk-stub\n")
        self.write_provider(model_map={"chat-logical": "nano-banana-3"})
        fake = self.install_fake_client()
        payload = main.CanvasLLMRequest(message="hello", provider="stub", model="chat-logical")
        out = asyncio.run(main.llm_summarize("some text", payload))
        self.assertEqual(out, "fake-chat-ok")
        post = next(c for c in fake.calls if c["method"] == "POST" and c["url"].endswith("/chat/completions"))
        self.assertEqual(post["json"]["model"], "chat-logical")

    def test_decide_chat_agent_action_keeps_original_model_and_logical_router_model(self):
        self.write_env("API_PROVIDER_STUB_KEY=sk-stub\n")
        self.write_provider(model_map={"chat-logical": "nano-banana-3"})
        fake = self.install_fake_client()
        payload = main.ChatRequest(message="hello", provider="stub", model="chat-logical")
        conv = {"id": "c1", "messages": []}
        decision = asyncio.run(main.decide_chat_agent_action(payload, conv, []))
        self.assertEqual(decision["router_model"], "chat-logical")
        post = next(c for c in fake.calls if c["method"] == "POST" and c["url"].endswith("/chat/completions"))
        self.assertEqual(post["json"]["model"], "chat-logical")

    def test_build_chat_text_reply_and_tools_keep_original_model(self):
        self.write_env("API_PROVIDER_STUB_KEY=sk-stub\n")
        self.write_provider(model_map={"chat-logical": "nano-banana-3"})
        fake = self.install_fake_client()
        payload = main.ChatRequest(message="hello", provider="stub", model="chat-logical")
        conv = {"id": "c1", "messages": []}
        with patch.object(main, "load_agent_tools_settings", lambda: {"enabled": False, "max_rounds": 8}), \
             patch.object(main, "agent_needs_web_lookup", lambda *_: False), \
             patch.object(main, "installed_skills_prompt_block", lambda *a, **k: ""):
            reply = asyncio.run(main.build_chat_text_reply(payload, conv))
        self.assertEqual(reply["model"], "chat-logical")
        post = next(c for c in fake.calls if c["method"] == "POST" and c["url"].endswith("/chat/completions"))
        self.assertEqual(post["json"]["model"], "chat-logical")
        provider_cfg = main.get_api_provider("stub")
        fake2 = self.install_fake_client()
        conv2 = {"id": "c2", "messages": []}
        with patch.object(main, "load_agent_tools_settings", lambda: {"enabled": True, "max_rounds": 1}), \
             patch.object(main, "installed_skills_prompt_block", lambda *a, **k: ""), \
             patch.object(main, "agent_always_on_tool_schemas", lambda: []), \
             patch.object(main, "agent_tool_schemas", lambda *a, **k: []), \
             patch.object(main, "maybe_auto_compress", lambda *a, **k: asyncio.sleep(0, result=([], False))):
            res = asyncio.run(main.build_chat_text_reply_with_tools(payload, conv2, provider_cfg, True, "http://stub.example/v1", {"Authorization": "Bearer x"}, "chat-logical", {"enabled": True, "max_rounds": 1}))
        self.assertEqual(res["model"], "chat-logical")
        post2 = next(c for c in fake2.calls if c["method"] == "POST" and c["url"].endswith("/chat/completions"))
        self.assertEqual(post2["json"]["model"], "chat-logical")

    def test_translate_skill_summaries_keeps_original_model(self):
        self.write_env("API_PROVIDER_STUB_KEY=sk-stub\n")
        self.write_provider(model_map={"chat-logical": "nano-banana-3"})
        fake = self.install_fake_client()
        def resp(method, url, **kwargs):
            if url.endswith("/chat/completions"):
                return FakeResponse(200, json_data={"choices": [{"message": {"content": json.dumps({"skill-a": "中文简介"})}}]})
            return FakeResponse(200, json_data={})
        fake._respond = resp
        with patch.object(main, "load_skills_i18n", lambda: {}), \
             patch.object(main, "pick_translate_provider", lambda: main.get_api_provider("stub")):
            out = asyncio.run(main.translate_skill_summaries([{"id": "skill-a", "summary": "english summary"}]))
        self.assertTrue(out["ok"], out)
        post = next(c for c in fake.calls if c["method"] == "POST" and c["url"].endswith("/chat/completions"))
        self.assertEqual(post["json"]["model"], "chat-logical")

    def test_skill_zip_repair_markdown_keeps_original_model_and_returns_logical(self):
        self.write_env("API_PROVIDER_STUB_KEY=sk-stub\n")
        self.write_provider(model_map={"chat-logical": "nano-banana-3"})
        fake = self.install_fake_client()
        def resp(method, url, **kwargs):
            if url.endswith("/chat/completions"):
                return FakeResponse(200, json_data={"choices": [{"message": {"content": "# Fixed\n"}}]})
            return FakeResponse(200, json_data={})
        fake._respond = resp
        with patch.object(main, "pick_translate_provider", lambda: main.get_api_provider("stub")):
            cleaned, model, err = asyncio.run(main._skill_zip_repair_markdown("# bad", ["missing frontmatter"], ""))
        self.assertEqual(model, "chat-logical")
        self.assertEqual(cleaned, "# Fixed")
        self.assertEqual(err, "")
        post = next(c for c in fake.calls if c["method"] == "POST" and c["url"].endswith("/chat/completions"))
        self.assertEqual(post["json"]["model"], "chat-logical")

    def test_credits_and_history_use_logical_model_and_upstream_keeps_original(self):
        self.write_env("API_PROVIDER_STUB_KEY=sk-stub\n")
        self.write_provider(model_map={"img-logical": "nano-banana-3"})
        store = main._credits_store
        store.save_settings({
            "enforce_balance": True,
            "auto_deduct": True,
            "models": {"stub::img-logical": {"kind": "image", "per_image": 1.0}},
        })
        uid = self.member["id"]
        store.adjust(uid, 5.0, "topup", "admin", "topup")
        est_logical = store.estimate({"model": "img-logical", "provider": "stub", "kind": "image", "count": 1})
        est_upstream = store.estimate({"model": "nano-banana-3", "provider": "stub", "kind": "image", "count": 1})
        self.assertTrue(est_logical.get("configured"))
        self.assertFalse(est_upstream.get("configured"))
        spend = store.spend(uid, {"model": "img-logical", "provider": "stub", "kind": "image", "count": 1})
        self.assertTrue(spend.get("charged"))
        self.assertEqual(spend.get("credits"), 1.0)
        fake = self.install_fake_client()
        result = asyncio.run(main.build_online_image_result(main.OnlineImageRequest(prompt="hi", provider_id="stub", model="img-logical", size="1024x1024")))
        self.assertEqual(result["model"], "img-logical")
        self.assertEqual(result["params"]["model"], "img-logical")
        post = next(c for c in fake.calls if c["method"] == "POST" and c["url"].endswith("/images/generations"))
        self.assertEqual(post["json"]["model"], "img-logical")
        saved = main._load_history_records()
        self.assertTrue(any(r.get("model") == "img-logical" for r in saved))
        self.assertFalse(any(r.get("model") == "nano-banana-3" for r in saved))


class _ModelNotFoundClient(FakeAsyncClient):
    """模拟上游拒绝请求：上游只看到原名 A。"""

    def _respond(self, method, url, **kwargs):
        if "/images/" in str(url):
            return FakeResponse(
                404,
                json_data={"error": {"message": "model_not_found: model gemini-nano-banana-3 is not available", "type": "model_not_found"}},
            )
        return super()._respond(method, url, **kwargs)


class TestImageErrorModelName(IsolatedMappingBase):
    def test_model_not_found_message_uses_original_model_name(self):
        self.write_env("API_PROVIDER_CUSTOM_API_KEY=sk-custom\n")
        self.write_provider(
            id="custom-api",
            name="Moyuuimage",
            base_url="https://moyuu.cc/v1",
            protocol="openai",
            image_request_mode="openai",
            image_models=["gemini-nano-banana-3", "gpt-image-2.6-sunburst", "seedream-v5.5"],
            chat_models=[],
            video_models=[],
            model_map={"gemini-nano-banana-3": "nano-banana-3"},
        )
        fake = _ModelNotFoundClient()
        with patch.object(main.httpx, "AsyncClient", lambda *a, **k: fake):
            r = self.client.post(
                "/api/online-image",
                json={
                    "prompt": "hello",
                    "provider_id": "custom-api",
                    "model": "gemini-nano-banana-3",
                    "size": "1024x1024",
                },
                headers=self.admin_headers(),
            )
        post = next(c for c in fake.calls if c["method"] == "POST" and c["url"].endswith("/images/generations"))
        self.assertEqual(post["json"]["model"], "gemini-nano-banana-3")
        self.assertEqual(r.status_code, 404, r.text)
        detail = r.json().get("detail", "")
        self.assertIn("「gemini-nano-banana-3」", detail)


if __name__ == "__main__":
    unittest.main(verbosity=2)
