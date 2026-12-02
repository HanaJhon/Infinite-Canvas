"""适配层（agent_layer/）的契约测试：注册表、权限映射、命令拼装、事件解析、
真实子进程跑通一次 turn、失败路径。不依赖任何 agent 真的装在机器上。
"""
import os
import sys
import tempfile
from pathlib import Path

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)

import agent_layer as A  # noqa: E402
from agent_layer import adapters as AD  # noqa: E402


class FakeAdapter(AD.CliAgentAdapter):
    """把二进制换成当前 Python，输出固定的 codex 风格 JSONL。"""

    id = "fake"
    binary = "fake-agent"

    script = (
        "import json,sys\n"
        "print(json.dumps({'type':'item.completed','item':{'text':'hello'}}))\n"
        "print(json.dumps({'type':'reasoning','text':'planning'}))\n"
        "print(json.dumps({'type':'exec_command','command':'ls'}))\n"
        "print('plain line')\n"
        "sys.exit(int(sys.argv[1]) if len(sys.argv) > 1 else 0)\n"
    )

    exit_code = "0"
    parse_line = AD.CodexAdapter.parse_line  # 复用 codex 的 JSONL 解析

    def find_executable(self):
        return sys.executable

    def build_command(self, req):
        return [sys.executable, "-u", "-c", self.script, self.exit_code]


def main():
    # ① 注册表
    assert set(A.REGISTRY) >= {"codex", "claude"}, A.REGISTRY
    for det in A.available():  # 没装就返回空列表，不能抛
        assert det.agent_id in A.REGISTRY
        assert isinstance(det.version, str)
    try:
        A.resolve("no-such-agent")
    except A.AgentNotFound as exc:
        assert "未知 agent" in str(exc)
    else:
        raise AssertionError("未注册的 agent 必须抛 AgentNotFound")
    try:
        A.resolve("codex")  # 本机没装 codex 时也要抛，而不是返回半残对象
    except A.AgentNotFound:
        pass

    # ② 权限映射表（两边必须同名同义）
    assert AD.CODEX_PERMISSION["read-only"] == ["--sandbox", "read-only"]
    assert AD.CLAUDE_PERMISSION["danger-full-access"] == ["--permission-mode", "bypassPermissions"]
    assert set(AD.CODEX_PERMISSION) == set(AD.CLAUDE_PERMISSION) == {"read-only", "workspace-write", "danger-full-access"}

    # ③ 命令拼装
    req = A.TurnRequest(prompt="画一只猫", workspace=Path(ROOT), model="gpt-6.2-sol", permission="read-only")
    codex_cmd = AD.CodexAdapter().build_command(req)
    assert codex_cmd[:2] == ["codex", "exec"], codex_cmd
    assert "--json" in codex_cmd and "--model" in codex_cmd and "gpt-6.2-sol" in codex_cmd
    assert codex_cmd[codex_cmd.index("--sandbox") + 1] == "read-only", codex_cmd
    assert codex_cmd[-1] == "画一只猫", codex_cmd  # prompt 永远在最后
    claude_cmd = AD.ClaudeAdapter().build_command(A.TurnRequest(
        prompt="x", workspace=Path(ROOT), permission="danger-full-access"))
    assert claude_cmd[:2] == ["claude", "-p"] and "stream-json" in claude_cmd
    assert "--permission-mode" in claude_cmd and "bypassPermissions" in claude_cmd

    # ④ 事件解析：codex 的 JSONL
    codex = AD.CodexAdapter()
    assert [e.type for e in codex.parse_line('{"type":"item.completed","item":{"text":"hi"}}', "t1")] == ["text.delta"]
    assert [e.type for e in codex.parse_line('{"type":"reasoning","text":"why"}', "t1")] == ["thinking.delta"]
    assert [e.type for e in codex.parse_line('{"type":"exec_command","command":"ls"}', "t1")] == ["tool.call"]
    assert codex.parse_line("not json", "t1")[0].data["text"].startswith("not json")
    assert "error" in codex.parse_line('{"type":"error","message":"boom"}', "t1")[0].type

    # ⑤ 事件解析：claude 的 stream-json
    claude = AD.ClaudeAdapter()
    assistant = ('{"type":"assistant","message":{"content":[{"type":"text","text":"好"},'
                 '{"type":"tool_use","name":"canvas_list","input":{}}]}}')
    events = claude.parse_line(assistant, "t2")
    assert [e.type for e in events] == ["text.delta", "tool.call"], events
    assert claude.parse_line('{"type":"system","subtype":"init"}', "t2") == []
    done = claude.parse_line('{"type":"result","subtype":"success","usage":{"in":1}}', "t2")
    assert done[0].type == "turn.completed" and done[0].data["usage"] == {"in": 1}
    tool_result = claude.parse_line('{"type":"user","message":{"content":[{"type":"tool_result","content":"ok"}]}}', "t2")
    assert tool_result[0].type == "tool.result" and tool_result[0].data["ok"] is True

    # ⑥ 真跑一遍：子进程 → 逐行 → 事件流
    fake = FakeAdapter()
    stream = list(fake.run(A.TurnRequest(prompt="p", workspace=Path(ROOT), timeout_s=30)))
    types = [e.type for e in stream]
    assert types[0] == "turn.started" and types[-1] == "turn.completed", types
    assert "text.delta" in types and "thinking.delta" in types and "tool.call" in types, types

    # ⑦ 非零退出 → error 事件（带退出码）
    FakeAdapter.exit_code = "3"
    bad = list(FakeAdapter().run(A.TurnRequest(prompt="p", workspace=Path(ROOT), timeout_s=30)))
    assert bad[-1].type == "error" and "退出码 3" in bad[-1].data["message"], bad[-1]

    # ⑧ 未安装 → error 事件，不抛异常
    class Missing(FakeAdapter):
        id = "missing"

        def find_executable(self):
            return ""

    err = list(Missing().run(A.TurnRequest(prompt="p", workspace=Path(ROOT))))
    assert err[0].type == "error" and err[0].data["code"] == "agent.not_found", err

    # ⑨ prepare 只写工作区内的 .mcp.json，不动用户全局配置
    with tempfile.TemporaryDirectory() as tmp:
        ws = Path(tmp)
        (ws / "tools").mkdir()
        (ws / "tools" / "canvas_mcp.py").write_text("# stub\n", encoding="utf-8")
        written = AD.ClaudeAdapter().prepare(ws, mcp_url="http://127.0.0.1:3011")
        assert written == [ws / ".mcp.json"], written
        import json as _json
        cfg = _json.loads((ws / ".mcp.json").read_text(encoding="utf-8"))
        assert cfg["mcpServers"]["infinite-canvas"]["env"]["IC_BASE_URL"] == "http://127.0.0.1:3011"
        # 再跑一次不能把已有的其它 server 冲掉
        cfg["mcpServers"]["other"] = {"command": "x"}
        (ws / ".mcp.json").write_text(_json.dumps(cfg), encoding="utf-8")
        AD.ClaudeAdapter().prepare(ws)
        again = _json.loads((ws / ".mcp.json").read_text(encoding="utf-8"))
        assert "other" in again["mcpServers"] and "infinite-canvas" in again["mcpServers"]

    print("OK agent-layer")


if __name__ == "__main__":
    main()
