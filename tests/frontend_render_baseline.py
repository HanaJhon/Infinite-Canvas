# -*- coding: utf-8 -*-
"""前端渲染行为基线（headless Edge + 临时隔离服务）。

目的：
- 在临时目录、临时账号、临时画布上加载真实 static/smart-canvas.html；
- 记录当前 DOM 指纹与 render() 耗时，供后续纯结构/性能改动做改前/改后 diff；
- 不触碰仓库里的 data/、static/*.html（不运行 startup_event，避免重写 ?v= 版本号）。

运行：
    ./python/python.exe tests/frontend_render_baseline.py
"""
from __future__ import annotations

import asyncio
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import auth  # noqa: E402
import credits  # noqa: E402
import mailer  # noqa: E402
import main  # noqa: E402
import uvicorn  # noqa: E402
import websockets  # noqa: E402

EDGE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"


def _free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


def _wait_port(port, timeout=30):
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=0.3):
                return True
        except OSError:
            time.sleep(0.1)
    return False


class IsolatedServer:
    def __init__(self, nodes_count=50):
        self.td = tempfile.mkdtemp(prefix="ic_fe_baseline_")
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
        main.DATA_DIR = os.path.join(self.td, "data")
        main.ASSETS_DIR = os.path.join(self.td, "assets")
        main.OUTPUT_DIR = os.path.join(self.td, "output")
        main.OUTPUT_INPUT_DIR = os.path.join(self.td, "assets", "input")
        main.OUTPUT_OUTPUT_DIR = os.path.join(self.td, "assets", "output")
        main.ASSET_LIBRARY_DIR = os.path.join(self.td, "assets", "library")
        main.LOCAL_UPLOAD_DIR = os.path.join(self.td, "assets", "uploads")
        main.AGENT_FILES_DIR = os.path.join(self.td, "output", "agent")
        main.HISTORY_FILE = os.path.join(self.td, "history.json")
        main.API_ENV_FILE = os.path.join(self.td, "API", ".env")
        main.API_PROVIDERS_FILE = os.path.join(self.td, "data", "api_providers.json")
        main.RUNNINGHUB_WORKFLOW_STORE_FILE = os.path.join(
            self.td, "data", "runninghub_workflows.json"
        )
        main.TEAM_ASSET_LIBRARY_PATH = os.path.join(
            self.td, "data", "asset_library_team.json"
        )
        main.SHARED_FOLDERS_FILE = os.path.join(self.td, "data", "shared_folders.json")
        main.STORAGE_SETTINGS_FILE = os.path.join(
            self.td, "data", "storage_settings.json"
        )
        main.TEAM_ASSETS_DIR = os.path.join(self.td, "assets", "library")
        main._auth_store = auth.AuthStore(os.path.join(self.td, "data"))
        main._credits_store = credits.CreditsStore(
            os.path.join(self.td, "data"), main._auth_store
        )
        main._email_codes = mailer.code_store(os.path.join(self.td, "data"))
        main.GLOBAL_LOOP = None

        self.admin = main._auth_store.create_user(
            "admin1", "secret123", role="admin"
        )
        self.token = main._auth_store.create_session(self.admin["id"])
        self.canvas = main.new_canvas("fe-baseline", "smart")
        nodes = []
        for i in range(nodes_count):
            nodes.append(
                {
                    "id": f"n{i}",
                    "type": "smart-image",
                    "x": (i % 10) * 260,
                    "y": (i // 10) * 220,
                    "title": f"Node {i}",
                    "images": [],
                    "created_at": 1,
                }
            )
        self.canvas["nodes"] = nodes
        # new_canvas() 在无 current_uid 时会写到 data/canvases/；
        # 页面按登录用户读取 data/users/<uid>/canvases/，这里显式写入用户目录。
        user_canvases = os.path.join(
            self.td, "data", "users", self.admin["id"], "canvases"
        )
        os.makedirs(user_canvases, exist_ok=True)
        with open(
            os.path.join(user_canvases, f"{self.canvas['id']}.json"),
            "w",
            encoding="utf-8",
        ) as f:
            json.dump(self.canvas, f, ensure_ascii=False, indent=2)

        self.port = _free_port()
        cfg = uvicorn.Config(
            main.app,
            host="127.0.0.1",
            port=self.port,
            log_level="error",
            lifespan="off",
        )
        self.server = uvicorn.Server(cfg)
        self.thread = threading.Thread(target=self.server.run, daemon=True)
        self.thread.start()
        if not _wait_port(self.port):
            raise RuntimeError("isolated server did not start")

    def close(self):
        try:
            self.server.should_exit = True
            self.thread.join(timeout=5)
        except Exception:
            pass
        shutil.rmtree(self.td, ignore_errors=True)


class EdgeCDP:
    def __init__(self):
        self.profile = tempfile.mkdtemp(prefix="ic_edge_profile_")
        self.port = _free_port()
        args = [
            EDGE,
            "--headless=new",
            "--disable-gpu",
            "--no-sandbox",
            "--disable-background-networking",
            "--disable-component-update",
            "--disable-default-apps",
            "--disable-sync",
            "--metrics-recording-only",
            "--no-service-autorun",
            "--disable-features=msEdgeFirstRunExperience,msEdgeIdentitySignin,msSmartScreenProtection",
            f"--user-data-dir={self.profile}",
            f"--remote-debugging-port={self.port}",
            "--window-size=1400,900",
            "about:blank",
        ]
        self.proc = subprocess.Popen(
            args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
        )
        version = None
        deadline = time.time() + 30
        while time.time() < deadline:
            try:
                version = json.loads(
                    urllib.request.urlopen(
                        f"http://127.0.0.1:{self.port}/json/version"
                    ).read()
                )
                break
            except Exception:
                time.sleep(0.2)
        if not version:
            raise RuntimeError("Edge CDP did not start")
        self.ws_url = version["webSocketDebuggerUrl"]

    def close(self):
        try:
            self.proc.terminate()
            self.proc.wait(timeout=5)
        except Exception:
            pass
        shutil.rmtree(self.profile, ignore_errors=True)


async def collect(srv: IsolatedServer, edge: EdgeCDP):
    tid = json.loads(
        urllib.request.urlopen(
            urllib.request.Request(
                f"http://127.0.0.1:{edge.port}/json/new?about:blank", method="PUT"
            )
        ).read()
    )["id"]
    async with websockets.connect(edge.ws_url) as ws:
        counter = [0]

        async def cmd(method, params=None, sid=None):
            counter[0] += 1
            my_id = counter[0]
            msg = {"id": my_id, "method": method, "params": params or {}}
            if sid:
                msg["sessionId"] = sid
            await ws.send(json.dumps(msg))
            while True:
                m = json.loads(await ws.recv())
                if m.get("id") == my_id:
                    return m

        r = await cmd("Target.attachToTarget", {"targetId": tid, "flatten": True})
        sid = r["result"]["sessionId"]
        await cmd("Page.enable", {}, sid)
        await cmd("Runtime.enable", {}, sid)
        await cmd("Network.enable", {}, sid)
        await cmd(
            "Network.setCookie",
            {
                "name": "ic_session",
                "value": srv.token,
                "domain": "127.0.0.1",
                "path": "/",
            },
            sid,
        )
        url = f"http://127.0.0.1:{srv.port}/static/smart-canvas.html?id={srv.canvas['id']}"
        await cmd("Page.navigate", {"url": url}, sid)

        async def evaluate(expr, await_promise=False):
            r = await cmd(
                "Runtime.evaluate",
                {
                    "expression": expr,
                    "returnByValue": True,
                    "awaitPromise": await_promise,
                },
                sid,
            )
            res = r.get("result", {}).get("result", {})
            if r.get("result", {}).get("exceptionDetails"):
                raise RuntimeError(json.dumps(r["result"]["exceptionDetails"], ensure_ascii=False))
            return res.get("value")

        # 等画布节点加载完（loadCanvas 是异步的）
        deadline = time.time() + 40
        ready = False
        while time.time() < deadline:
            try:
                state = await evaluate(
                    "JSON.stringify({nodes: (typeof nodes!=='undefined' ? nodes.length : -1),"
                    "dom: document.querySelectorAll('.image-node').length,"
                    "ready: document.readyState,"
                    "hasRender: typeof render==='function'})"
                )
                st = json.loads(state or "{}")
                if st.get("nodes") == len(srv.canvas["nodes"]) and st.get("dom") == len(srv.canvas["nodes"]) and st.get("hasRender"):
                    ready = True
                    break
            except Exception:
                pass
            await asyncio.sleep(0.25)
        if not ready:
            raise RuntimeError(f"canvas page not ready: {await evaluate('document.body.innerText.slice(0,200)')}")

        # DOM 指纹（不含随机 id / 时间 / 动态图标路径）
        snapshot_js = r"""
(() => {
  const nodes = [...document.querySelectorAll('.image-node')].map(el => ({
    id: el.dataset.id,
    cls: el.className,
    title: (el.querySelector('.node-head .node-title') || {}).textContent || '',
    left: el.style.left, top: el.style.top, width: el.style.width, height: el.style.height,
    bodyClass: (el.querySelector('.node-body') || {}).className || ''
  }));
  const svg = document.querySelector('svg.connection-layer');
  return JSON.stringify({
    nodeCount: nodes.length,
    nodes,
    connPathCount: svg ? svg.querySelectorAll('path').length : 0,
    minimapNodes: document.querySelectorAll('#minimapContent .minimap-node').length,
    composerOpen: !!(document.getElementById('composer') || {}).classList?.contains('open'),
    selectedCount: document.querySelectorAll('.image-node.selected').length
  });
})()
"""
        dom_before = json.loads(await evaluate(snapshot_js))

        # 计时：连续 render() N 次（先预热一次）
        timing = json.loads(
            await evaluate(
                r"""
(() => {
  render();
  const out = {nodeCount: nodes.length, runs: []};
  for (let i = 0; i < 20; i++) {
    const t0 = performance.now();
    render();
    out.runs.push(+(performance.now() - t0).toFixed(2));
  }
  out.sorted = out.runs.slice().sort((a,b)=>a-b);
  out.median = out.sorted[Math.floor(out.sorted.length/2)];
  return JSON.stringify(out);
})()
"""
            )
        )

        # 选中第一个节点后 render() 的 DOM 指纹
        dom_selected = json.loads(
            await evaluate(
                r"""
(() => {
  if (!nodes.length) return JSON.stringify({nodeCount:0});
  selectedId = nodes[0].id;
  selectedIds = [];
  selectedImage = {nodeId:'', index:-1};
  render();
  const el = document.querySelector('.image-node[data-id="' + CSS.escape(nodes[0].id) + '"]');
  return JSON.stringify({
    selected: !!el && el.classList.contains('selected'),
    selectedCount: document.querySelectorAll('.image-node.selected').length,
    composerOpen: !!(document.getElementById('composer') || {}).classList?.contains('open')
  });
})()
"""
            )
        )

        # 取消选中，恢复初始态，避免影响后续步骤
        await evaluate("selectedId=''; selectedIds=[]; selectedImage={nodeId:'',index:-1}; render(); 'ok';")
        return {
            "url": url,
            "dom_before": dom_before,
            "timing": timing,
            "dom_selected": dom_selected,
        }


def main_run():
    srv = IsolatedServer(nodes_count=50)
    edge = None
    try:
        edge = EdgeCDP()
        result = asyncio.run(collect(srv, edge))
    finally:
        if edge:
            edge.close()
        srv.close()

    out_dir = ROOT / "output" / "baseline"
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "frontend_snapshot.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(
        json.dumps(
            {
                "nodeCount": result["timing"]["nodeCount"],
                "renderMedianMs": result["timing"]["median"],
                "renderMinMs": min(result["timing"]["runs"]),
                "renderMaxMs": max(result["timing"]["runs"]),
                "domNodeCount": result["dom_before"]["nodeCount"],
                "minimapNodes": result["dom_before"]["minimapNodes"],
                "selectedOk": result["dom_selected"].get("selected"),
            },
            ensure_ascii=False,
        )
    )


if __name__ == "__main__":
    main_run()
