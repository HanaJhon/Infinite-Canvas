"""具体适配器：Codex CLI / Claude Code（两家的非交互入口都是「跑命令 + 读 JSONL」）。

公共脏活都在 CliAgentAdapter 里：起子进程、逐行读、超时、取消、事件归一。
子类只写两件事：命令行怎么拼（build_command）、每行怎么解（parse_line）。

ponytail: 各家 JSONL 的字段名没有稳定公开契约，parse_line 一律「按已知字段尽力解、
解不出就当纯文本」；上游改格式时只需改这一处。
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import time
from pathlib import Path
from typing import ClassVar, Iterator

from . import AgentAdapter, Detection, Event, TurnRequest, register

IS_WIN = os.name == "nt"

#: 权限 → 各家命令行参数（唯一权威表，别让每个适配器自己解释）
CODEX_PERMISSION = {
    "read-only": ["--sandbox", "read-only"],
    "workspace-write": ["--sandbox", "workspace-write"],
    "danger-full-access": ["--dangerously-bypass-approvals-and-sandbox"],
}
CLAUDE_PERMISSION = {
    "read-only": ["--permission-mode", "plan"],
    "workspace-write": ["--permission-mode", "acceptEdits"],
    "danger-full-access": ["--permission-mode", "bypassPermissions"],
}


class CliAgentAdapter(AgentAdapter):
    id: ClassVar[str] = ""
    binary: ClassVar[str] = ""
    extra_paths: ClassVar[tuple[str, ...]] = ()

    def __init__(self) -> None:
        self._procs: dict[str, subprocess.Popen] = {}
        self._counter = 0

    # ---------------------------------------------------------------- 发现
    def find_executable(self) -> str:
        found = shutil.which(self.binary)
        if found:
            return found
        for candidate in self.extra_paths:
            expanded = Path(os.path.expandvars(os.path.expanduser(candidate)))
            if expanded.is_file():
                return str(expanded)
        return ""

    def detect(self) -> Detection | None:
        exe = self.find_executable()
        if not exe:
            return None
        version = ""
        try:
            out = subprocess.run(
                [exe, "--version"], capture_output=True, text=True, timeout=20,
                encoding="utf-8", errors="replace",
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            version = (out.stdout or out.stderr or "").strip().splitlines()[0][:80]
        except (OSError, subprocess.SubprocessError, IndexError):
            pass
        return Detection(
            agent_id=self.id,
            version=version,
            executable=exe,
            config_home=Path(os.path.expanduser("~")),
        )

    def capabilities(self) -> frozenset[str]:
        return frozenset({"mcp", "noninteractive"})

    # ---------------------------------------------------------------- 上下文准备
    def prepare(self, workspace: Path, *, mcp_url: str | None = None) -> list[Path]:
        """在项目里写 MCP 配置（只写工作区内的 .mcp.json，绝不动用户全局配置）。"""
        written: list[Path] = []
        server_rel = "tools/canvas_mcp.py"
        if not (workspace / server_rel).is_file():
            return written
        mcp_file = workspace / ".mcp.json"
        existing: dict = {}
        if mcp_file.is_file():
            try:
                existing = json.loads(mcp_file.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                existing = {}
        servers = existing.setdefault("mcpServers", {})
        servers["infinite-canvas"] = {
            "command": "python",
            "args": [server_rel],
            "env": {"IC_BASE_URL": mcp_url or "http://127.0.0.1:3000"},
        }
        mcp_file.write_text(json.dumps(existing, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        written.append(mcp_file)
        return written

    # ---------------------------------------------------------------- 执行
    def build_command(self, req: TurnRequest) -> list[str]:
        raise NotImplementedError

    def parse_line(self, line: str, turn: str) -> list[Event]:
        raise NotImplementedError

    def run(self, req: TurnRequest) -> Iterator[Event]:
        exe = self.find_executable()
        if not exe:
            yield Event("error", "", {"code": "agent.not_found", "message": f"{self.id} 没有安装"})
            return
        self._counter += 1
        turn = f"t{self._counter}"
        cmd = self.build_command(req)
        if not cmd or cmd[0] != exe:
            cmd = [exe] + ([] if not cmd else cmd[1:])
        env = dict(os.environ)
        env.setdefault("NO_PROXY", "*")  # 本机主程序与控制流不该走系统代理
        try:
            proc = subprocess.Popen(
                cmd, cwd=str(req.workspace), stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                text=True, encoding="utf-8", errors="replace", bufsize=1, env=env,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
        except OSError as exc:
            yield Event("error", turn, {"code": "agent.spawn_failed", "message": str(exc)})
            return

        self._procs[turn] = proc
        yield Event("turn.started", turn, {"agent": self.id, "model": req.model or ""})
        deadline = time.time() + max(1, req.timeout_s)
        try:
            for raw in proc.stdout:
                if time.time() > deadline:
                    proc.kill()
                    yield Event("error", turn, {"code": "agent.timeout", "message": f"超过 {req.timeout_s}s"})
                    return
                line = raw.strip()
                if not line:
                    continue
                for event in self.parse_line(line, turn):
                    yield event
            proc.wait(timeout=30)
        finally:
            self._procs.pop(turn, None)

        if proc.returncode not in (0, None):
            err = (proc.stderr.read() or "").strip()[-800:]
            yield Event("error", turn, {"code": "agent.exit", "message": f"退出码 {proc.returncode}: {err}"})
            return
        yield Event("turn.completed", turn, {"agent": self.id})

    def cancel(self, turn_id: str) -> None:
        proc = self._procs.get(turn_id)
        if not proc:
            return
        try:
            proc.terminate()
            proc.wait(timeout=5)
        except (OSError, subprocess.SubprocessError):
            try:
                proc.kill()
            except OSError:
                pass


def _text_of(obj) -> str:
    if isinstance(obj, str):
        return obj
    if isinstance(obj, dict):
        for key in ("text", "content", "delta", "message", "output", "result"):
            val = obj.get(key)
            if isinstance(val, str) and val:
                return val
    return ""


@register
class CodexAdapter(CliAgentAdapter):
    id = "codex"
    binary = "codex"
    extra_paths = (
        r"%LOCALAPPDATA%\Programs\Codex\app\resources\codex.exe",
        "~/.local/bin/codex",
    )

    def capabilities(self) -> frozenset[str]:
        return frozenset({"mcp", "noninteractive", "sandbox"})

    def build_command(self, req: TurnRequest) -> list[str]:
        cmd = ["codex", "exec", "--json", "--skip-git-repo-check"]
        cmd += CODEX_PERMISSION.get(req.permission, CODEX_PERMISSION["workspace-write"])
        if req.model:
            cmd += ["--model", req.model]
        cmd.append(req.prompt)
        return cmd

    def parse_line(self, line: str, turn: str) -> list[Event]:
        try:
            payload = json.loads(line)
        except ValueError:
            return [Event("text.delta", turn, {"text": line + "\n"})]
        if not isinstance(payload, dict):
            return [Event("text.delta", turn, {"text": str(payload)})]

        kind = str(payload.get("type") or payload.get("msg") or "").lower()
        if "error" in kind:
            return [Event("error", turn, {"code": "agent.runtime", "message": _text_of(payload) or kind})]
        if any(k in kind for k in ("reasoning", "thinking")):
            return [Event("thinking.delta", turn, {"text": _text_of(payload.get("delta") or payload)})]
        if any(k in kind for k in ("command", "exec", "tool", "shell")):
            return [Event("tool.call", turn, {"name": kind, "args": payload})]
        text = _text_of(payload.get("delta") or payload.get("item") or payload)
        return [Event("text.delta", turn, {"text": text})] if text else []


@register
class ClaudeAdapter(CliAgentAdapter):
    id = "claude"
    binary = "claude"
    extra_paths = (
        "~/.claude/local/claude",
        r"%APPDATA%\npm\claude.cmd",
    )

    def capabilities(self) -> frozenset[str]:
        return frozenset({"mcp", "noninteractive", "skills", "sessions"})

    def build_command(self, req: TurnRequest) -> list[str]:
        cmd = ["claude", "-p", req.prompt, "--output-format", "stream-json", "--verbose"]
        cmd += CLAUDE_PERMISSION.get(req.permission, CLAUDE_PERMISSION["workspace-write"])
        if req.model:
            cmd += ["--model", req.model]
        return cmd

    def parse_line(self, line: str, turn: str) -> list[Event]:
        try:
            payload = json.loads(line)
        except ValueError:
            return [Event("text.delta", turn, {"text": line + "\n"})]
        if not isinstance(payload, dict):
            return []

        kind = payload.get("type")
        if kind == "system":
            return []
        if kind == "result":
            return [Event("turn.completed", turn, {
                "agent": self.id,
                "subtype": payload.get("subtype"),
                "usage": payload.get("usage") or {},
                "cost_usd": payload.get("total_cost_usd"),
            })]
        events: list[Event] = []
        blocks = ((payload.get("message") or {}).get("content") or [])
        if isinstance(blocks, str):
            blocks = [{"type": "text", "text": blocks}]
        for block in blocks:
            if not isinstance(block, dict):
                continue
            btype = block.get("type")
            if btype == "text":
                events.append(Event("text.delta", turn, {"text": block.get("text") or ""}))
            elif btype == "thinking":
                events.append(Event("thinking.delta", turn, {"text": block.get("thinking") or ""}))
            elif btype == "tool_use":
                events.append(Event("tool.call", turn, {"name": block.get("name"), "args": block.get("input") or {}}))
            elif btype == "tool_result":
                events.append(Event("tool.result", turn, {
                    "ok": not block.get("is_error"),
                    "summary": _text_of(block.get("content")),
                }))
        return events
