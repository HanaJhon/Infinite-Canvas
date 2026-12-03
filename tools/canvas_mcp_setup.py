"""Infinite-Canvas MCP 首次部署引导（交互式）。

解决「第一次部署」的三道门槛：连主程序 → 注册账号 → 配 API 通道。
跑完把结果写进 `data/mcp_agent_config.json`（canvas_mcp.py 会自动读它，
不用再手动设 IC_USER / IC_PASSWORD / IC_BASE_URL 环境变量）。

用法（用项目自带 Python）：

    ./python/python.exe tools/canvas_mcp_setup.py

引导顺序（逐步，回车走默认）：
  1. 主程序地址（默认 http://127.0.0.1:3000，局域网填 http://<ip>:3000）
  2. 账号：注册（用户名 + 密码必填）或登录已有账号
  3. API 通道：API Key 与 Base URL 必填；协议**默认 openai 通用网关**，不追问。
     要用 Gemini 官方协议：跑 `./python/python.exe tools/canvas_mcp_setup.py --gemini`
     （或设环境变量 `IC_MCP_PROTOCOL=gemini`）。

安全：账号密码只写进本机 `data/mcp_agent_config.json`（已被 .gitignore 覆盖），
API Key 通过主程序的 `PUT /api/providers` 写进它的 .env，两者都不入库、不回显。
"""

from __future__ import annotations

import json
import os
import re
import sys
import time
import urllib.error
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CONFIG_PATH = os.path.join(ROOT, "data", "mcp_agent_config.json")

# 本机回环必须绕开系统代理（127.0.0.1:17891 会吞 localhost）
_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def _ask(prompt: str, default: str = "") -> str:
    suffix = f" [{default}]" if default else ""
    raw = input(f"{prompt}{suffix}: ").strip()
    return raw or default


def _ask_required(prompt: str) -> str:
    while True:
        value = input(f"{prompt}: ").strip()
        if value:
            return value
        print("  必填，不能为空。")


def _http(base_url: str, method: str, path: str, body=None, token: str = "") -> dict:
    data = None
    headers = {"Accept": "application/json"}
    if body is not None:
        data = json.dumps(body, ensure_ascii=False).encode("utf-8")
        headers["Content-Type"] = "application/json"
    if token:
        headers["Cookie"] = f"ic_session={token}"
    req = urllib.request.Request(base_url + path, data=data, headers=headers, method=method)
    try:
        with _OPENER.open(req, timeout=60) as resp:
            raw = resp.read()
    except urllib.error.HTTPError as exc:
        raw = exc.read()
        try:
            detail = json.loads(raw.decode("utf-8")) if raw else {}
        except (ValueError, UnicodeDecodeError):
            detail = {"raw": raw[:300].decode("utf-8", "replace")}
        raise RuntimeError(f"{method} {path} -> HTTP {exc.code}: {json.dumps(detail, ensure_ascii=False)}") from None
    except urllib.error.URLError as exc:
        raise RuntimeError(f"连不上 {base_url}（{exc.reason}）。先启动 ./python/python.exe main.py。") from None
    if not raw:
        return {}
    return json.loads(raw.decode("utf-8"))


def _register(base_url: str) -> tuple[str, str, str]:
    print("\n—— 注册账号 ——")
    name = _ask_required("用户名")
    password = _ask_required("密码")
    data = _http(base_url, "POST", "/api/auth/register", {"name": name, "password": password})
    token = str(data.get("token") or "")
    if not token:
        raise RuntimeError("注册成功但没拿到令牌，检查主程序版本")
    role = (data.get("user") or {}).get("role") or "member"
    print(f"  [OK] 注册成功（{name}，角色 {role}）。")
    return name, token, password


def _login(base_url: str) -> tuple[str, str, str]:
    print("\n—— 登录已有账号 ——")
    name = _ask_required("用户名")
    password = _ask_required("密码")
    data = _http(base_url, "POST", "/api/auth/login", {"name": name, "password": password})
    token = str(data.get("token") or "")
    if not token:
        raise RuntimeError("登录失败，检查用户名/密码")
    print(f"  [OK] 登录成功（{name}）。")
    return name, token, password


def _configure_provider(base_url: str, token: str, protocol: str = "openai") -> dict:
    print("\n—— 配置 API 通道（出图/问答都靠它）——")
    api_key = _ask_required("API Key")
    base = _ask_required("Base URL")

    # 协议默认 openai 通用网关，不额外追问；需要 Gemini 官方协议请给 --gemini 或设 IC_MCP_PROTOCOL=gemini
    if protocol == "gemini":
        print("  协议：Gemini 官方（--gemini 已启用）")
    else:
        print("  协议：openai 通用网关（默认；如需 Gemini 官方，重跑时加 --gemini）")

    name = _ask("通道显示名", "Gemini 官方" if protocol == "gemini" else "Agent 网关")
    provider_id = "agent_gemini" if protocol == "gemini" else "agent_openai"

    # 读现有通道（公开列表不含密钥），就地更新/追加，再整份 PUT 回（保留下游已有通道的密钥）
    existing = _http(base_url, "GET", "/api/providers", token=token).get("providers") or []
    providers = []
    replaced = False
    for item in existing:
        if str(item.get("id") or "") == provider_id:
            item = dict(item)
            item.update({"name": name, "base_url": base.rstrip("/"), "protocol": protocol,
                         "enabled": True, "primary": bool(item.get("primary"))})
            item["api_key"] = api_key
            replaced = True
        providers.append(item)
    if not replaced:
        providers.append({
            "id": provider_id, "name": name, "base_url": base.rstrip("/"),
            "protocol": protocol, "enabled": True, "primary": False,
            "image_models": [], "chat_models": [], "api_key": api_key,
        })
    _http(base_url, "PUT", "/api/providers", providers, token=token)
    print(f"  [OK] 通道已保存（{provider_id}，协议 {protocol}）。")
    return {"id": provider_id, "name": name, "base_url": base, "protocol": protocol, "api_key": api_key}


def _ensure_remote_enabled(base_url: str, token: str) -> None:
    """把远程 MCP 开关打开（管理员才有权限；非管理员只提示，不中断）。"""
    try:
        info = _http(base_url, "GET", "/api/mcp/info")
    except RuntimeError:
        return
    if info.get("enabled"):
        return
    try:
        _http(base_url, "PUT", "/api/mcp/settings", {"remote_enabled": True}, token)
        print("  已顺手打开远程 MCP 开关")
    except RuntimeError as exc:
        print(f"  打不开远程 MCP 开关（需要管理员）：{exc}")


def _print_remote_config(base_url: str, token: str) -> None:
    """在线 agent（豆包 / 扣子 / Claude / Cursor）用的远程 MCP 接入信息。"""
    info = {}
    try:
        info = _http(base_url, "GET", "/api/mcp/info")
    except RuntimeError:
        pass
    endpoint = str(info.get("url") or (base_url.rstrip("/") + "/api/mcp"))
    cfg = {
        "mcpServers": {
            "infinite-canvas": {
                "type": "http",
                "url": endpoint,
                "headers": {"Authorization": f"Bearer {token}"},
            }
        }
    }
    print("\n════ 在线 agent（远程 MCP）接入信息 ════")
    if not info:
        print("  注意：读不到 /api/mcp/info，主程序可能不是新版（< 1.4.4）")
    elif not info.get("enabled"):
        print("  注意：本站还没打开远程 MCP。管理员打开后重跑本命令：")
        print("      PUT /api/mcp/settings  {\"remote_enabled\": true}")
    print(f"  MCP 地址：{endpoint}")
    print(f"  认证头：Authorization: Bearer {token}")
    if "127.0.0.1" in endpoint or "localhost" in endpoint:
        print("  注意：这是本机地址，只对这台机器有效。要让同网络的电脑/手机接入，")
        print("     把地址换成内网 IP（ipconfig 里的 IPv4），例如 http://192.168.1.228:3000")
    print("\n  豆包 / 扣子 / Claude / Cursor 直接粘贴：")
    print(json.dumps(cfg, ensure_ascii=False, indent=2))
    print("\n  令牌 30 天有效，过期重跑一次本命令即可。")
    print("  只支持填 URL 的平台可用：<地址>?token=<令牌>（会进访问日志，尽量用请求头）。")


def main() -> int:
    try:
        sys.stdout.reconfigure(errors="replace")  # 老版 Windows 控制台是 GBK，别为一个符号崩掉整个引导
    except Exception:
        pass
    print("Infinite-Canvas MCP 首次部署引导\n")
    protocol = os.environ.get("IC_MCP_PROTOCOL") or ("gemini" if "--gemini" in sys.argv else "openai")
    if protocol not in ("openai", "gemini"):
        protocol = "openai"
    remote = ""
    if "--remote" in sys.argv:
        i = sys.argv.index("--remote")
        remote = (sys.argv[i + 1] if len(sys.argv) > i + 1 else "").strip()
    base_url = _ask("主程序地址", remote or os.environ.get("IC_BASE_URL") or "http://127.0.0.1:3000").rstrip("/")

    # 探活（用公开接口；/api/app-info 需要登录，首次部署时还拿不到）
    try:
        status = _http(base_url, "GET", "/api/auth/status")
    except RuntimeError as exc:
        print(f"\n[错误] {exc}")
        return 1

    first_time = bool(status.get("need_setup"))
    print("  [OK] 已连上主程序" + ("（尚未初始化账号，请注册第一个管理员）" if first_time else ""))
    signup = status.get("signup") or {}
    need_email = bool(signup.get("require_email")) or bool(signup.get("require_email_verify"))
    default_mode = "1" if first_time else "2"
    print(f"\n账号：注册新账号(1) / 登录已有账号(2)（回车 = {default_mode}）")
    if need_email and not first_time:
        print("  注意：本站要求注册时填写邮箱，本引导只收用户名+密码；")
        print("        这种情况请先到网页 /login.html 注册，回来选 2 登录。")
    mode = _ask("选择", default_mode)
    if mode == "2":
        user, token, password = _login(base_url)
    else:
        user, token, password = _register(base_url)

    if remote:
        # 远程站点：API 通道由它的管理员配好，这里只输出在线 agent 的接入信息
        print("\n════ 远程接入 ════")
        print(f"  账号：{user}")
        _ensure_remote_enabled(base_url, token)
        _print_remote_config(base_url, token)
        return 0

    provider = _configure_provider(base_url, token, protocol)

    os.makedirs(os.path.dirname(CONFIG_PATH), exist_ok=True)
    with open(CONFIG_PATH, "w", encoding="utf-8", newline="\n") as fh:
        json.dump({"base_url": base_url, "user": user, "password": password}, fh, ensure_ascii=False, indent=2)

    print("\n════ 部署完成 ════")
    print(f"  账号：{user}")
    print(f"  通道：{provider['id']}（协议 {provider['protocol']}）→ {provider['base_url']}")
    print(f"  配置已写：{CONFIG_PATH}")
    print("\n接下来在任意 agent 的 MCP 配置里加一条命令即可接入：")
    print(f"    python tools/canvas_mcp.py")
    print("（agent 会自动读上面的配置，无需再设环境变量。）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
