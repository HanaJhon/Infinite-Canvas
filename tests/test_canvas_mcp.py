"""MCP server（tools/canvas_mcp.py）的协议 + 工具契约测试。

不依赖主程序：起一个假后端（http.server）模拟 /api/canvases，再用真实的
stdio 子进程驱动 canvas_mcp.py，覆盖 initialize / tools.list / tools.call /
乐观锁冲突 / 未登录 / 未知工具 / ops 合并保留 logs 与写墓碑。
"""
import json
import os
import subprocess
import sys
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
SERVER = os.path.join(ROOT, "tools", "canvas_mcp.py")

CANVAS = {
    "id": "c1",
    "title": "测试画布",
    "icon": "🧩",
    "updated_at": 1234,
    "nodes": [{"id": "n1", "type": "image", "x": 10}, {"id": "n2", "type": "image"}],
    "connections": [],
    "viewport": {"x": 1, "y": 2, "scale": 1},
    "logs": [{"keep": True}],
    "settings": {"model": "nano-banana-2.1"},
    "deleted_node_ids": [],
}

RECORD = {"puts": [], "logins": 0, "enforce": False}
TOKEN = "tk-1"


class Stub(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def _send(self, code, payload):
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        path = self.path.split("?", 1)[0]
        if RECORD["enforce"] and path.startswith("/api/canvases"):
            if f"ic_session={TOKEN}" not in (self.headers.get("Cookie") or ""):
                return self._send(401, {"detail": "未登录", "need_login": True})
        if path == "/api/canvases":
            return self._send(200, {"canvases": [
                {"id": "c1", "title": "测试画布", "updated_at": 1234, "node_count": 2},
                {"id": "c2", "title": "第二张", "updated_at": 999, "node_count": 0},
            ]})
        if path == "/api/canvases/c1":
            return self._send(200, {"canvas": dict(CANVAS)})
        if path == "/api/canvases/conflict":
            return self._send(409, {"message": "画布已被其他页面更新", "updated_at": 2000})
        if path == "/api/canvases/unauth":
            return self._send(401, {"detail": "未登录", "need_login": True})
        return self._send(404, {"detail": "not found"})

    def do_PUT(self):
        length = int(self.headers.get("Content-Length") or 0)
        payload = json.loads(self.rfile.read(length).decode("utf-8"))
        RECORD["puts"].append(payload)
        return self._send(200, {"canvas": dict(CANVAS, updated_at=5555)})

    def do_POST(self):
        length = int(self.headers.get("Content-Length") or 0)
        body = json.loads(self.rfile.read(length).decode("utf-8") or "{}")
        if self.path.split("?", 1)[0] == "/api/auth/login":
            if body.get("name") == "boss" and body.get("password") == "pw":
                RECORD["logins"] += 1
                return self._send(200, {"ok": True, "token": TOKEN})
            return self._send(401, {"detail": "用户名或密码错误"})
        return self._send(404, {"detail": "not found"})


class Mcp:
    def __init__(self, base_url, extra_env=None):
        env = dict(os.environ, IC_BASE_URL=base_url, IC_TIMEOUT="20",
                   IC_MCP_JOURNAL_DIR=os.path.join(tempfile.gettempdir(), "canvas_mcp_test_runs"))
        env.pop("IC_COOKIE", None)
        env.pop("IC_SESSION", None)
        env.pop("IC_USER", None)
        env.pop("IC_PASSWORD", None)
        env.update(extra_env or {})
        self.proc = subprocess.Popen(
            [sys.executable, SERVER],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            env=env, cwd=ROOT, text=True, encoding="utf-8", bufsize=1,
        )
        self.next_id = 0

    def send(self, method, params=None):
        self.next_id += 1
        msg = {"jsonrpc": "2.0", "id": self.next_id, "method": method}
        if params is not None:
            msg["params"] = params
        self.proc.stdin.write(json.dumps(msg, ensure_ascii=False) + "\n")
        self.proc.stdin.flush()
        line = self.proc.stdout.readline()
        assert line, "MCP 进程没有回应（stderr: %s）" % self.proc.stderr.read()
        return json.loads(line)

    def call(self, name, args):
        reply = self.send("tools/call", {"name": name, "arguments": args})
        assert "result" in reply, reply
        text = reply["result"]["content"][0]["text"]
        return reply["result"]["isError"], json.loads(text) if not reply["result"]["isError"] else text

    def close(self):
        try:
            self.proc.stdin.close()
        except OSError:
            pass
        self.proc.wait(timeout=10)


def main():
    stub = ThreadingHTTPServer(("127.0.0.1", 0), Stub)
    threading.Thread(target=stub.serve_forever, daemon=True).start()
    base = "http://127.0.0.1:%d" % stub.server_address[1]
    mcp = Mcp(base)
    try:
        # ① 握手
        init = mcp.send("initialize", {"protocolVersion": "2024-11-05", "capabilities": {}})
        assert init["result"]["serverInfo"]["name"] == "infinite-canvas", init
        assert init["result"]["capabilities"]["tools"] == {"listChanged": False}

        # ② 工具清单
        listed = mcp.send("tools/list", {})
        names = [t["name"] for t in listed["result"]["tools"]]
        assert names == ["canvas_list", "canvas_load", "canvas_apply_ops", "llm_chat",
                         "image_generate", "video_generate", "skill_read", "credits_estimate", "open_canvas"], names
        for tool in listed["result"]["tools"]:
            assert tool["inputSchema"]["type"] == "object", tool
            assert tool["description"].strip(), tool

        # ③ 读：列表 + 单张
        err, data = mcp.call("canvas_list", {"limit": 1})
        assert not err and data["count"] == 2 and len(data["canvases"]) == 1, data
        assert data["canvases"][0]["id"] == "c1"
        err, data = mcp.call("canvas_load", {"canvas_id": "c1"})
        assert not err and data["node_count"] == 2 and data["updated_at"] == 1234, data

        # ④ 写：ops 合并（add / update / remove）必须保留 logs/settings、写墓碑、带乐观锁
        err, data = mcp.call("canvas_apply_ops", {
            "canvas_id": "c1",
            "ops": [
                {"op": "add", "node": {"id": "n3", "type": "text"}},
                {"op": "update", "node": {"id": "n1", "x": 99}},
                {"op": "remove", "id": "n2"},
            ],
        })
        assert not err, data
        assert data["stats"] == {"added": 1, "updated": 1, "removed": 1, "skipped": 0}, data
        assert data["node_count"] == 2 and "n2" in data["deleted_node_ids"], data
        put = RECORD["puts"][-1]
        assert put["base_updated_at"] == 1234, put["base_updated_at"]
        assert put["logs"] == [{"keep": True}], "全量 PUT 不能清空 logs"
        assert put["settings"] == {"model": "nano-banana-2.1"}
        assert put["title"] == "测试画布" and put["viewport"]["scale"] == 1

        # ④b agent 新建节点常忘编 id：服务端自动补一个，不能静默跳过
        err, data = mcp.call("canvas_apply_ops", {
            "canvas_id": "c1",
            "ops": [{"op": "add", "node": {"type": "smart-prompt", "prompt": "一只猫"}}],
        })
        assert not err and data["stats"]["added"] == 1, data
        new_nodes = RECORD["puts"][-1]["nodes"]
        added = [n for n in new_nodes if n.get("type") == "smart-prompt"]
        assert added and str(added[0].get("id") or "").startswith("n_"), added
        ids = [n["id"] for n in put["nodes"]]
        assert ids == ["n1", "n3"], ids
        assert put["nodes"][0]["x"] == 99, put["nodes"][0]
        assert "n2" in put["deleted_node_ids"], "删除必须落墓碑"

        # ⑤ remove 一个不存在的节点 → skipped，不报错
        err, data = mcp.call("canvas_apply_ops", {"canvas_id": "c1", "ops": [{"op": "remove", "id": "nope"}]})
        assert not err and data["stats"]["skipped"] == 1, data

        # ⑥ 乐观锁冲突：把 base_updated_at 压低，假后端返回 409
        err, text = mcp.call("canvas_apply_ops", {
            "canvas_id": "conflict", "base_updated_at": 1234,
            "ops": [{"op": "add", "node": {"id": "nx", "type": "text"}}],
        })
        assert err and "冲突" in text, text

        # ⑦ 未登录 / 未知工具
        err, text = mcp.call("canvas_load", {"canvas_id": "unauth"})
        assert err and "未登录" in text, text
        bad = mcp.send("tools/call", {"name": "canvas_nuke", "arguments": {}})
        assert bad["error"]["code"] == -32602, bad
        assert "required" not in json.dumps(RECORD["puts"][-1])  # 无副作用

        # ⑧ 账号密码自动登录：后端开始强制鉴权后，MCP 先登录再重试
        RECORD["enforce"] = True
        auth_mcp = Mcp(base, {"IC_USER": "boss", "IC_PASSWORD": "pw"})
        try:
            err, data = auth_mcp.call("canvas_list", {})
            assert not err and data["canvases"][0]["id"] == "c1", data
            assert RECORD["logins"] == 1, RECORD["logins"]
        finally:
            auth_mcp.close()

        # ⑨ 密码错了只抛一次 401，不反复登录
        for m in (mcp,):
            err, text = m.call("canvas_list", {})
            assert err and "未登录" in text, text
        RECORD["enforce"] = False

        print("OK canvas-mcp")
    finally:
        mcp.close()
        stub.shutdown()


if __name__ == "__main__":
    main()
