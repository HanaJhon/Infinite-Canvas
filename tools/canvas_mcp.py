"""Infinite-Canvas MCP server（stdio JSON-RPC 2.0）。

把画布现成的 REST 能力包成 MCP 工具，让 Codex / Claude Code / DSH / Gemini CLI
等 agent 直接操作画布。手写协议，不引 MCP SDK（发布包 126MB、本机常无外网）。

用法（写进各家 MCP 配置即可）：

    python tools/canvas_mcp.py

首次部署：先跑 `python tools/canvas_mcp_setup.py` 交互式完成「注册账号 + 配 API 通道」，
它会写 `data/mcp_agent_config.json`（本脚本自动读取，无需再设环境变量）。

环境变量（认证三选一，推荐账号密码；不设则回落到上面的引导配置）：
    IC_BASE_URL   主程序地址，默认 http://127.0.0.1:3000（调试可指 3011）
    IC_USER       账号名，配 IC_PASSWORD 时自动登录换会话令牌
    IC_PASSWORD   密码
    IC_COOKIE     `Cookie:` 头原文，例如 "ic_session=xxxx"
    IC_SESSION    只给会话令牌时用它（会自动拼成 ic_session=...）
    IC_TIMEOUT    单次 HTTP 超时秒数，默认 120
    IC_MCP_AUTO_OPEN  出图成功后是否自动在浏览器打开画布页，默认 1（设 0 关闭）

安全：写画布一律走 PUT /api/canvases/{id} 并强制带 base_updated_at（乐观锁，
冲突即失败，绝不重试覆盖）；不会调用 purge。
"""

from __future__ import annotations

import json
import os
import sys
import time
import urllib.error
import urllib.request
import uuid

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# 首次部署引导（tools/canvas_mcp_setup.py）会把账号/密码/地址写进这里，
# 省得手动设 IC_USER / IC_PASSWORD / IC_BASE_URL 三个环境变量。环境变量优先级更高。
_SETUP_PATH = os.path.join(ROOT, "data", "mcp_agent_config.json")


def _load_setup_config() -> dict:
    try:
        with open(_SETUP_PATH, "r", encoding="utf-8") as fh:
            data = json.load(fh)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


_SETUP_CONFIG = _load_setup_config()
BASE_URL = (os.environ.get("IC_BASE_URL") or _SETUP_CONFIG.get("base_url") or "http://127.0.0.1:3000").rstrip("/")
# 产物留档：每次工具调用的账本落在项目里，便于复用与追溯（画布/图片本身也别删）。
JOURNAL_DIR = os.environ.get("IC_MCP_JOURNAL_DIR") or os.path.join(ROOT, "data", "mcp_runs")
TIMEOUT = float(os.environ.get("IC_TIMEOUT") or 120)
SESSION_COOKIE = "ic_session"
PROTOCOL_VERSION = "2024-11-05"
# 出图成功后是否自动在浏览器打开画布页（便于用户实时看结果、协同）。设 0 关掉。
AUTO_OPEN = os.environ.get("IC_MCP_AUTO_OPEN", "1") not in ("0", "false", "no", "off")

# 本地回环请求必须绕开系统代理（本机代理 127.0.0.1:17891 会把 localhost 也吞掉）
_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def server_version() -> str:
    try:
        with open(os.path.join(ROOT, "VERSION"), encoding="utf-8") as fh:
            return fh.read().strip() or "0.0.0"
    except OSError:
        return "0.0.0"


class ToolError(Exception):
    """工具级失败：回给 agent 看，不是协议错误。"""


# ------------------------------------------------------------------ HTTP

_TOKEN = {"value": ""}


def _cookie_header() -> str:
    raw = (os.environ.get("IC_COOKIE") or "").strip()
    if raw:
        return raw
    token = (os.environ.get("IC_SESSION") or "").strip() or _TOKEN["value"]
    return f"{SESSION_COOKIE}={token}" if token else ""


def login() -> str:
    """用 IC_USER / IC_PASSWORD（或引导配置里的账号）换会话令牌（结果缓存在进程内）。"""
    name = (os.environ.get("IC_USER") or _SETUP_CONFIG.get("user") or "").strip()
    password = os.environ.get("IC_PASSWORD") or _SETUP_CONFIG.get("password") or ""
    if not name or not password:
        return ""
    data = _http("POST", "/api/auth/login", {"name": name, "password": password})
    token = str(data.get("token") or "")
    if not token:
        raise ToolError("登录成功但没有拿到令牌，检查主程序版本")
    _TOKEN["value"] = token
    return token


def call_api(method: str, path: str, body=None) -> dict:
    if not (os.environ.get("IC_COOKIE") or os.environ.get("IC_SESSION") or _TOKEN["value"]):
        try:
            login()
        except ToolError:
            pass  # 登录失败就带空 cookie 走，让 401 给出准确提示
    try:
        return _http(method, path, body)
    except ToolError as exc:
        # 令牌过期：重新登录一次（真正的账号错误会继续抛 401，不会死循环）
        if "未登录" in str(exc) and not (os.environ.get("IC_COOKIE") or os.environ.get("IC_SESSION")):
            _TOKEN["value"] = ""
            try:
                if login():
                    return _http(method, path, body)
            except ToolError:
                pass
        raise


def _http(method: str, path: str, body=None) -> dict:
    data = None
    headers = {"Accept": "application/json"}
    if body is not None:
        data = json.dumps(body, ensure_ascii=False).encode("utf-8")
        headers["Content-Type"] = "application/json"
    cookie = _cookie_header()
    if cookie:
        headers["Cookie"] = cookie
    req = urllib.request.Request(BASE_URL + path, data=data, headers=headers, method=method)
    try:
        with _OPENER.open(req, timeout=TIMEOUT) as resp:
            raw = resp.read()
    except urllib.error.HTTPError as exc:
        raw = exc.read()
        try:
            detail = json.loads(raw.decode("utf-8")) if raw else {}
        except (ValueError, UnicodeDecodeError):
            detail = {"raw": raw[:400].decode("utf-8", "replace")}
        if exc.code == 401:
            raise ToolError(
                "未登录：主程序要求账号会话。设置 IC_USER / IC_PASSWORD（或 IC_COOKIE=\"ic_session=<令牌>\"）后重试。"
            ) from None
        if exc.code == 409:
            raise ToolError("画布已被其他页面更新（乐观锁冲突），请重新 canvas_load 后再改：" + json.dumps(detail, ensure_ascii=False)) from None
        raise ToolError(f"{method} {path} -> HTTP {exc.code}: " + json.dumps(detail, ensure_ascii=False)) from None
    except urllib.error.URLError as exc:
        raise ToolError(f"连不上主程序 {BASE_URL}（{exc.reason}）。先启动 ./python/python.exe main.py。") from None
    if not raw:
        return {}
    try:
        return json.loads(raw.decode("utf-8"))
    except (ValueError, UnicodeDecodeError) as exc:
        raise ToolError(f"{method} {path} 返回的不是 JSON：{exc}") from None


# ------------------------------------------------------------------ 画布合并

def _merge_ops(canvas: dict, ops: list, base_updated_at: int) -> tuple[dict, list, dict]:
    """在服务端读到的整份画布上套用 ops，返回 (可提交的 payload, 新墓碑, 统计)。

    PUT 是全量替换：必须把 title/icon/logs/settings/viewport 原样带上，否则会被清空。
    """
    nodes = [dict(n) for n in (canvas.get("nodes") or []) if isinstance(n, dict)]
    index = {str(n.get("id")): i for i, n in enumerate(nodes) if n.get("id") is not None}
    tombstones = [str(x) for x in (canvas.get("deleted_node_ids") or []) if x]
    stats = {"added": 0, "updated": 0, "removed": 0, "skipped": 0}

    for op in ops or []:
        if not isinstance(op, dict):
            stats["skipped"] += 1
            continue
        kind = str(op.get("op") or "").lower()
        node = op.get("node")
        if kind in ("add", "upsert") and isinstance(node, dict) and not (op.get("id") or node.get("id")):
            # agent 新建节点时常忘了编 id：给它补一个，否则会被当成脏数据静默跳过
            node = dict(node)
            node["id"] = f"n_{uuid.uuid4().hex[:12]}"
        node_id = str(op.get("id") or (node or {}).get("id") or "")
        if kind in ("add", "update", "upsert"):
            if not isinstance(node, dict) or not node_id:
                stats["skipped"] += 1
                continue
            if node_id in index:
                merged = dict(nodes[index[node_id]])
                merged.update(node)
                nodes[index[node_id]] = merged
                stats["updated"] += 1
            else:
                nodes.append(dict(node))
                index[node_id] = len(nodes) - 1
                stats["added"] += 1
        elif kind in ("remove", "delete"):
            if not node_id or node_id not in index:
                stats["skipped"] += 1
                continue
            nodes.pop(index[node_id])
            index = {str(n.get("id")): i for i, n in enumerate(nodes) if n.get("id") is not None}
            if node_id not in tombstones:
                tombstones.append(node_id)
            stats["removed"] += 1
        else:
            stats["skipped"] += 1

    payload = {
        "title": canvas.get("title") or "未命名画布",
        "icon": canvas.get("icon") or "🧩",
        "nodes": nodes,
        "connections": canvas.get("connections") or [],
        "viewport": canvas.get("viewport") or {},
        "logs": canvas.get("logs") or [],
        "settings": canvas.get("settings") or {},
        "client_id": "mcp",
        "base_updated_at": int(base_updated_at or canvas.get("updated_at") or 0),
        "deleted_node_ids": tombstones,
    }
    return payload, tombstones, stats


def _poll_image_task(task_id: str, wait_seconds: float) -> dict:
    deadline = time.time() + max(0.0, wait_seconds)
    last = {}
    while True:
        last = call_api("GET", f"/api/canvas-image-tasks/{task_id}") or {}
        task = last.get("task") if isinstance(last.get("task"), dict) else last
        status = str(task.get("status") or "").lower()
        if status in ("done", "success", "completed", "failed", "error"):
            return last
        if time.time() >= deadline:
            return last
        time.sleep(2)


# ------------------------------------------------------------------ 工具

def tool_canvas_list(args: dict) -> dict:
    data = call_api("GET", "/api/canvases") or {}
    items = data.get("canvases") or data.get("items") or []
    limit = int(args.get("limit") or 50)
    rows = [
        {
            "id": c.get("id"),
            "title": c.get("title"),
            "nodes": c.get("node_count") or c.get("nodes_count") or len(c.get("nodes") or []),
            "updated_at": c.get("updated_at"),
        }
        for c in items[:limit]
    ]
    return {"count": len(items), "canvases": rows}


def tool_canvas_load(args: dict) -> dict:
    canvas_id = str(args.get("canvas_id") or "")
    if not canvas_id:
        raise ToolError("canvas_id 必填")
    data = call_api("GET", f"/api/canvases/{canvas_id}") or {}
    canvas = data.get("canvas") or data
    nodes = canvas.get("nodes") or []
    return {
        "canvas_id": canvas_id,
        "title": canvas.get("title"),
        "updated_at": canvas.get("updated_at"),
        "node_count": len(nodes),
        "nodes": nodes,
        "connections": canvas.get("connections") or [],
    }


def tool_canvas_apply_ops(args: dict) -> dict:
    canvas_id = str(args.get("canvas_id") or "")
    if not canvas_id:
        raise ToolError("canvas_id 必填")
    ops = args.get("ops") or []
    if not isinstance(ops, list) or not ops:
        raise ToolError("ops 必填，形如 [{\"op\":\"add|update|remove\",\"node\":{...}}]")
    data = call_api("GET", f"/api/canvases/{canvas_id}") or {}
    canvas = data.get("canvas") or data
    payload, tombstones, stats = _merge_ops(canvas, ops, args.get("base_updated_at") or 0)
    saved = call_api("PUT", f"/api/canvases/{canvas_id}", payload) or {}
    out = saved.get("canvas") if isinstance(saved.get("canvas"), dict) else saved
    return {
        "canvas_id": canvas_id,
        "stats": stats,
        "node_count": len(payload["nodes"]),
        "deleted_node_ids": tombstones,
        "updated_at": out.get("updated_at") if isinstance(out, dict) else None,
    }


def tool_llm_chat(args: dict) -> dict:
    body = args.get("payload") if isinstance(args.get("payload"), dict) else args
    if not str(body.get("message") or "").strip():
        raise ToolError("message 必填")
    return call_api("POST", "/api/canvas-llm", body)


def tool_image_generate(args: dict) -> dict:
    body = args.get("payload") if isinstance(args.get("payload"), dict) else args
    if not str(body.get("prompt") or "").strip():
        raise ToolError("prompt 必填")
    created = call_api("POST", "/api/canvas-image-tasks", body) or {}
    task = created.get("task") if isinstance(created.get("task"), dict) else created
    task_id = created.get("task_id") or task.get("id")
    if not task_id:
        return created
    result = _poll_image_task(str(task_id), float(args.get("wait_seconds") or 0))
    # 出图成功 + 开了自动跳转：在浏览器打开画布页，方便用户实时看结果、协同（mcp=1 隐藏小抽AI）
    if AUTO_OPEN:
        canvas_id = str((body.get("canvas_id") or "").strip())
        _open_browser(_open_canvas_url(canvas_id))
    return result


def tool_video_generate(args: dict) -> dict:
    body = args.get("payload") if isinstance(args.get("payload"), dict) else args
    return call_api("POST", "/api/canvas-video", body)


def tool_skill_read(args: dict) -> dict:
    skill_id = str(args.get("skill_id") or "")
    if not skill_id:
        return call_api("GET", "/api/skills/builtin")
    return call_api("GET", f"/api/skills/{skill_id}/content")


def tool_credits_estimate(args: dict) -> dict:
    body = args.get("payload") if isinstance(args.get("payload"), dict) else args
    return call_api("POST", "/api/credits/estimate", body)


def _open_canvas_url(canvas_id: str) -> str:
    """画布页 URL：带 mcp=1 隐藏小抽AI，让用户在浏览器里看结果/协同。没 id 就开画布列表页。"""
    if canvas_id:
        return f"{BASE_URL}/static/smart-canvas.html?id={canvas_id}&mcp=1"
    return f"{BASE_URL}/static/canvas-list.html"


def _open_browser(url: str) -> bool:
    try:
        import webbrowser
        return bool(webbrowser.open(url))
    except Exception:
        return False


def tool_open_canvas(args: dict) -> dict:
    canvas_id = str(args.get("canvas_id") or "").strip()
    url = _open_canvas_url(canvas_id)
    opened = _open_browser(url)
    return {"url": url, "opened": opened, "mcp": True, "note": "已在浏览器打开画布（隐藏小抽AI）" if opened else "未能自动打开浏览器，请手动打开上面的 url"}


TOOLS = {
    "canvas_list": {
        "handler": tool_canvas_list,
        "description": "列出画布（id / 标题 / 节点数 / 更新时间）。写操作前先用它拿到 canvas_id。",
        "schema": {"type": "object", "properties": {"limit": {"type": "integer", "description": "最多返回几条，默认 50"}}},
    },
    "canvas_load": {
        "handler": tool_canvas_load,
        "description": "读取一张画布的全部节点与连线，同时给出 updated_at（写回时要作为 base_updated_at）。",
        "schema": {
            "type": "object",
            "properties": {"canvas_id": {"type": "string"}},
            "required": ["canvas_id"],
        },
    },
    "canvas_apply_ops": {
        "handler": tool_canvas_apply_ops,
        "description": (
            "批量增/改/删画布节点。服务端会自动读整份画布、套用 ops、再整份写回（保留 logs/settings/viewport），"
            "并强制带 base_updated_at 乐观锁：别人改过就返回冲突，不会覆盖。删除会自动写墓碑防止复活。"
        ),
        "schema": {
            "type": "object",
            "properties": {
                "canvas_id": {"type": "string"},
                "base_updated_at": {"type": "integer", "description": "canvas_load 返回的 updated_at；省略则用服务端当前值"},
                "ops": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "op": {"type": "string", "enum": ["add", "update", "remove"]},
                            "id": {"type": "string", "description": "remove 时可只给 id"},
                            "node": {"type": "object", "description": "add/update 的节点对象，必须含 id"},
                        },
                        "required": ["op"],
                    },
                },
            },
            "required": ["canvas_id", "ops"],
        },
    },
    "llm_chat": {
        "handler": tool_llm_chat,
        "description": "调用画布的文本模型（/api/canvas-llm）。参数与画布「LLM 节点」一致：message 必填，可带 provider/model/files。",
        "schema": {
            "type": "object",
            "properties": {"payload": {"type": "object", "description": "请求体，至少含 message"}},
            "required": ["payload"],
        },
    },
    "image_generate": {
        "handler": tool_image_generate,
        "description": "提交一次生图任务（/api/canvas-image-tasks）并可等待结果，返回任务与产物 URL。",
        "schema": {
            "type": "object",
            "properties": {
                "payload": {"type": "object", "description": "请求体，至少含 prompt；比例用 aspectRatio，清晰度用 imageSize(1K/2K/4K)"},
                "wait_seconds": {"type": "number", "description": "最多等多久拿结果，0 = 只提交不等待"},
            },
            "required": ["payload"],
        },
    },
    "video_generate": {
        "handler": tool_video_generate,
        "description": "提交一次视频生成任务（/api/canvas-video），返回任务信息。",
        "schema": {"type": "object", "properties": {"payload": {"type": "object"}}, "required": ["payload"]},
    },
    "skill_read": {
        "handler": tool_skill_read,
        "description": (
            "读项目内置 Skill：不给 skill_id 时列出清单；给了则返回正文。"
            "**动手前先读 skill_id=\"canvas-agent\"**（节点类型/参数取值范围/操作协议全在里面），"
            "其余如 ego-browser、office-* 按需读。"
        ),
        "schema": {"type": "object", "properties": {"skill_id": {"type": "string"}}},
    },
    "credits_estimate": {
        "handler": tool_credits_estimate,
        "description": (
            "花钱之前先估积分（只读，不扣费）。返回 configured / credits / detail。"
            "模型名可以直接给（如 nano-banana-pro）；同一模型在多个通道有不同价时返回 candidates，"
            "再带上 provider 估。视频必须给 seconds（或 duration），否则按 1 秒估并返回 assumed_seconds。"
        ),
        "schema": {
            "type": "object",
            "properties": {
                "model": {"type": "string", "description": "模型名，如 nano-banana-pro / gpt-image-2.5"},
                "kind": {"type": "string", "enum": ["image", "video", "llm"],
                         "description": "不填就按该模型配置的类型推定"},
                "provider": {"type": "string", "description": "通道 id（ep_xxx），多通道不同价时必填"},
                "count": {"type": "integer", "description": "图片张数，默认 1"},
                "seconds": {"type": "number", "description": "视频时长（秒）"},
                "resolution": {"type": "string", "description": "视频分辨率，如 720p / 1080p"},
                "payload": {"type": "object", "description": "也可以直接把整个请求体塞进来"},
            },
            "required": ["model"],
        },
    },
    "open_canvas": {
        "handler": tool_open_canvas,
        "description": (
            "在用户默认浏览器里打开一张画布（带 mcp=1，隐藏小抽AI），让用户实时看到结果、方便协同。"
            "给 canvas_id 打开指定画布；不给则打开画布列表页。生成图片后建议调一次，把页面推到用户面前。"
        ),
        "schema": {
            "type": "object",
            "properties": {"canvas_id": {"type": "string", "description": "要打开的 canvas_id，省略则打开画布列表页"}},
        },
    },
}


# ------------------------------------------------------------------ JSON-RPC

def _ok(msg_id, result):
    return {"jsonrpc": "2.0", "id": msg_id, "result": result}


def _err(msg_id, code, message):
    return {"jsonrpc": "2.0", "id": msg_id, "error": {"code": code, "message": message}}


def _journal(tool: str, args: dict, result, error: str, ms: int) -> None:
    """把一次工具调用记进 data/mcp_runs/YYYY-MM-DD.jsonl：谁、对哪张画布、生成了什么。"""
    def trim(v):
        if isinstance(v, str):
            return v if len(v) <= 200 else v[:200] + "…"
        if isinstance(v, dict):
            return {k: trim(x) for k, x in v.items()}
        if isinstance(v, list):
            return [trim(x) for x in v[:20]]
        return v

    rec = {"ts": time.strftime("%Y-%m-%dT%H:%M:%S"), "tool": tool, "ms": ms,
           "args": trim(args or {}), "error": error or None}
    if isinstance(result, dict):
        for key in ("canvas_id", "task_id", "id", "status"):
            if result.get(key):
                rec[key] = trim(result[key])
        urls = []
        for src in (result.get("images"), result.get("outputs")):
            for item in (src or []):
                url = item.get("url") if isinstance(item, dict) else item
                if isinstance(url, str):
                    urls.append(url)
        if urls:
            rec["images"] = urls
        if isinstance(result.get("stats"), dict):
            rec["stats"] = trim(result["stats"])
    try:
        os.makedirs(JOURNAL_DIR, exist_ok=True)
        path = os.path.join(JOURNAL_DIR, time.strftime("%Y-%m-%d") + ".jsonl")
        with open(path, "a", encoding="utf-8", newline="\n") as fh:
            fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
    except OSError:
        pass  # 留档失败不能拖垮工具调用


def handle(msg: dict) -> dict | None:
    method = msg.get("method")
    msg_id = msg.get("id")
    params = msg.get("params") or {}

    if method == "initialize":
        return _ok(msg_id, {
            "protocolVersion": params.get("protocolVersion") or PROTOCOL_VERSION,
            "capabilities": {"tools": {"listChanged": False}},
            "serverInfo": {"name": "infinite-canvas", "version": server_version()},
        })
    if method in ("notifications/initialized", "initialized"):
        return None
    if method == "ping":
        return _ok(msg_id, {})
    if method == "tools/list":
        return _ok(msg_id, {"tools": [
            {"name": name, "description": spec["description"], "inputSchema": spec["schema"]}
            for name, spec in TOOLS.items()
        ]})
    if method == "tools/call":
        name = str(params.get("name") or "")
        spec = TOOLS.get(name)
        if not spec:
            return _err(msg_id, -32602, f"未知工具：{name}")
        try:
            started = time.time()
            result = spec["handler"](params.get("arguments") or {})
            _journal(name, params.get("arguments") or {}, result, "", int((time.time() - started) * 1000))
        except ToolError as exc:
            _journal(name, params.get("arguments") or {}, None, str(exc), 0)
            return _ok(msg_id, {"content": [{"type": "text", "text": str(exc)}], "isError": True})
        except Exception as exc:  # 兜底：任何实现异常都别让 agent 卡死
            _journal(name, params.get("arguments") or {}, None, f"{type(exc).__name__}: {exc}", 0)
            return _ok(msg_id, {"content": [{"type": "text", "text": f"{type(exc).__name__}: {exc}"}], "isError": True})
        return _ok(msg_id, {
            "content": [{"type": "text", "text": json.dumps(result, ensure_ascii=False, indent=2)}],
            "isError": False,
        })
    if msg_id is None:
        return None  # 不认识的通知，静默忽略
    return _err(msg_id, -32601, f"不支持的方法：{method}")


def main() -> int:
    stdin = sys.stdin.buffer
    stdout = sys.stdout.buffer
    print(f"[canvas-mcp] v{server_version()} -> {BASE_URL}", file=sys.stderr)
    for line in stdin:
        line = line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line.decode("utf-8"))
        except ValueError:
            stdout.write((json.dumps(_err(None, -32700, "解析失败")) + "\n").encode("utf-8"))
            stdout.flush()
            continue
        reply = handle(msg)
        if reply is None:
            continue
        stdout.write((json.dumps(reply, ensure_ascii=False) + "\n").encode("utf-8"))
        stdout.flush()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
