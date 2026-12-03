"""远程 MCP（公网/局域网在线 agent）的接线检查。

需求：豆包、扣子这类在线 agent 拿不到本地 stdio，要能凭「站点地址 + 会话令牌」连过来；
默认关闭、管理员显式打开；令牌走 Authorization: Bearer。

守住四处接线：
  1. main.py 的 POST /api/mcp 端点、Bearer 解析、remote_enabled 默认关闭；
  2. 回环中继用 IC_SESSION 传身份、且清掉系统代理（本机 127.0.0.1:17891 会吞回环）；
  3. /api/mcp 与 /api/mcp/info 在免鉴权白名单里（自己校验令牌），PUT 开关是管理员专属；
  4. 引导脚本 --remote 能打印可直接粘贴的 mcpServers 配置。
纯文本断言 + 一个 stdout 单测，不依赖浏览器、不起服务。
"""
import io
import os
import sys
from contextlib import redirect_stdout

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)


def read(rel: str) -> str:
    with open(os.path.join(ROOT, rel), encoding="utf-8") as fh:
        return fh.read()


def test_endpoint_and_gate():
    src = read("main.py")
    assert 'MCP_ENDPOINT = "/api/mcp"' in src
    assert "@app.post(MCP_ENDPOINT)" in src
    assert "remote_enabled" in src
    # 关闭时回 404，别把「有这个功能」暴露出去
    assert '本站未启用远程 MCP' in src
    # 认证只认会话令牌
    assert 'raw.lower().startswith("bearer ")' in src
    assert "_auth_store.session_user(token)" in src


def test_relay_identity_and_proxy():
    src = read("main.py")
    assert '"IC_SESSION": token' in src
    assert '"IC_BASE_URL": f"http://127.0.0.1:{port}"' in src
    assert '"IC_MCP_AUTO_OPEN": "0"' in src
    for key in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY"):
        assert key in src, key
    # 端口来自 --port（启动器可能临时挑端口）
    assert "app.state.port = _port" in src


def test_auth_whitelist_and_admin_gate():
    src = read("main.py")
    assert '"/api/mcp", "/api/mcp/info"}' in src, "MCP 端点没进免 cookie 白名单"
    assert '("PUT", "/api/mcp/settings")' in src, "MCP 开关没设成管理员专属"


def test_setup_prints_pasteable_config():
    import tools.canvas_mcp_setup as setup

    original = setup._http
    setup._http = lambda base, method, path, body=None, token="": {
        "enabled": True,
        "url": "https://canvas.example.com/api/mcp",
    }
    try:
        buf = io.StringIO()
        with redirect_stdout(buf):
            setup._print_remote_config("https://canvas.example.com", "tok123")
        out = buf.getvalue()
    finally:
        setup._http = original
    assert '"type": "http"' in out, out
    assert "https://canvas.example.com/api/mcp" in out
    assert "Bearer tok123" in out


def main() -> int:
    test_endpoint_and_gate()
    test_relay_identity_and_proxy()
    test_auth_whitelist_and_admin_gate()
    test_setup_prints_pasteable_config()
    print("OK mcp-remote")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
