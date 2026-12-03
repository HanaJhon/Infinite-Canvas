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


def _ask(prompt: str, default: str = "", env: str = "") -> str:
    """读一行输入；有同名环境变量就直接用，非交互（管道/agent）时回落到默认值。"""
    if env and os.environ.get(env):
        return os.environ[env].strip()
    suffix = f" [{default}]" if default else ""
    try:
        raw = input(f"{prompt}{suffix}: ").strip()
    except EOFError:
        return default
    return raw or default


def _ask_required(prompt: str, env: str = "") -> str:
    """必填项；非交互模式下没有输入就明确报错，别卡住。"""
    if env and os.environ.get(env):
        return os.environ[env].strip()
    while True:
        try:
            value = input(f"{prompt}: ").strip()
        except EOFError:
            sys.exit("[错误] " + prompt + " 没有输入；非交互模式请改用环境变量（见 README 第 2 步）")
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
    name = _ask_required("用户名", env="IC_MCP_USER")
    password = _ask_required("密码", env="IC_MCP_PASSWORD")
    data = _http(base_url, "POST", "/api/auth/register", {"name": name, "password": password})
    token = str(data.get("token") or "")
    if not token:
        raise RuntimeError("注册成功但没拿到令牌，检查主程序版本")
    role = (data.get("user") or {}).get("role") or "member"
    print(f"  [OK] 注册成功（{name}，角色 {role}）。")
    return name, token, password


def _login(base_url: str) -> tuple[str, str, str]:
    print("\n—— 登录已有账号 ——")
    name = _ask_required("用户名", env="IC_MCP_USER")
    password = _ask_required("密码", env="IC_MCP_PASSWORD")
    data = _http(base_url, "POST", "/api/auth/login", {"name": name, "password": password})
    token = str(data.get("token") or "")
    if not token:
        raise RuntimeError("登录失败，检查用户名/密码")
    print(f"  [OK] 登录成功（{name}）。")
    return name, token, password


def _pick_existing_provider(existing: list) -> dict | None:
    """本站已经有启用的、带生图模型的通道 → 直接复用，别再让人填 Key。"""
    for item in existing or []:
        if not isinstance(item, dict):
            continue
        if item.get("enabled", True) and (item.get("image_models") or []):
            return item
    return None


def _configure_provider(base_url: str, token: str, protocol: str = "openai") -> dict:
    print("\n—— 配置 API 通道（出图/问答都靠它）——")

    # 读现有通道（公开列表不含密钥），就地更新/追加，再整份 PUT 回（保留下游已有通道的密钥）
    existing = _http(base_url, "GET", "/api/providers", token=token).get("providers") or []

    ready = _pick_existing_provider(existing)
    force = os.environ.get("IC_MCP_FORCE_PROVIDER") in ("1", "true", "yes") or "--reconfigure-provider" in sys.argv
    if ready and not force:
        models = ready.get("image_models") or []
        print(f"  [OK] 本站已有可用通道：{ready.get('name') or ready.get('id')}"
              f"（{models[0]} 等 {len(models)} 个生图模型）")
        print("  [OK] 直接复用，不必再填 API Key / Base URL（要重配设 IC_MCP_FORCE_PROVIDER=1）")
        return {"id": ready.get("id"), "name": ready.get("name"),
                "base_url": ready.get("base_url"), "protocol": ready.get("protocol") or "openai",
                "reused": True}

    api_key = _ask_required("API Key", env="IC_MCP_KEY")
    base = _ask_required("Base URL", env="IC_MCP_API_BASE")

    # 协议默认 openai 通用网关，不额外追问；需要 Gemini 官方协议请给 --gemini 或设 IC_MCP_PROTOCOL=gemini
    if protocol == "gemini":
        print("  协议：Gemini 官方（--gemini 已启用）")
    else:
        print("  协议：openai 通用网关（默认；如需 Gemini 官方，重跑时加 --gemini）")

    name = _ask("通道显示名", "Gemini 官方" if protocol == "gemini" else "Agent 网关", env="IC_MCP_PROVIDER_NAME")
    provider_id = "agent_gemini" if protocol == "gemini" else "agent_openai"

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


import io

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _stdio_entry() -> dict:
    """agent 配置里那段 command + args（用当前解释器，避免系统没装 python）。"""
    return {
        "command": sys.executable,
        "args": [os.path.join(PROJECT_ROOT, "tools", "canvas_mcp.py")],
    }


def _merge_json_server(path: str, entry: dict) -> str:
    """把 mcpServers.infinite-canvas 合并进 json 配置，返回结果说明。"""
    data = {}
    if os.path.exists(path):
        try:
            with io.open(path, "r", encoding="utf-8") as fh:
                text = fh.read().strip()
            data = json.loads(text) if text else {}
            if not isinstance(data, dict):
                return "跳过（不是 JSON 对象）"
        except (ValueError, OSError, UnicodeDecodeError):
            return "跳过（已有文件不是合法 JSON，没敢改）"
    data.setdefault("mcpServers", {})["infinite-canvas"] = entry
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with io.open(path, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(data, fh, ensure_ascii=False, indent=2)
        fh.write("\n")
    return "已写入"


def _append_codex_toml(path: str, entry: dict) -> str:
    """Codex CLI 的 ~/.codex/config.toml（没有就建，已有同名段就不动）。"""
    text = ""
    if os.path.exists(path):
        with io.open(path, "r", encoding="utf-8", errors="replace") as fh:
            text = fh.read()
        if "[mcp_servers.infinite-canvas]" in text:
            return "已存在，没动"
    block = (
        "\n[mcp_servers.infinite-canvas]\n"
        f'command = {json.dumps(entry["command"], ensure_ascii=False)}\n'
        f'args = [{json.dumps(entry["args"][0], ensure_ascii=False)}]\n'
    )
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with io.open(path, "a", encoding="utf-8", newline="\n") as fh:
        fh.write(block)
    return "已追加"


def _install_agent_configs() -> None:
    """把 stdio 配置写进本机能找到的 agent，别让人手动抄 JSON。"""
    entry = _stdio_entry()
    home = os.path.expanduser("~")
    cwd = os.getcwd()
    targets = [
        ("Claude Code", os.path.join(cwd, ".mcp.json"), "json", True),
        ("Cursor", os.path.join(cwd, ".cursor", "mcp.json"), "json", True),
        ("Codex CLI", os.path.join(home, ".codex", "config.toml"), "toml", os.path.isdir(os.path.join(home, ".codex"))),
        ("Gemini CLI", os.path.join(home, ".gemini", "settings.json"), "json", os.path.isdir(os.path.join(home, ".gemini"))),
    ]
    print("\n════ 自动写入本机 agent 配置 ════")
    for name, path, kind, enabled in targets:
        if not enabled:
            print(f"  {name:<12} 跳过（没检测到）")
            continue
        try:
            result = _append_codex_toml(path, entry) if kind == "toml" else _merge_json_server(path, entry)
        except OSError as exc:
            result = f"失败：{exc}"
        print(f"  {name:<12} {path} → {result}")
    cfg = {"mcpServers": {"infinite-canvas": entry}}
    print("\n  其它 agent（DSH / Cline / Windsurf / Copilot）粘贴这段即可：")
    print(json.dumps(cfg, ensure_ascii=False, indent=2))


def main() -> int:
    try:
        sys.stdout.reconfigure(errors="replace")  # 老版 Windows 控制台是 GBK，别为一个符号崩掉整个引导
    except Exception:
        pass
    print("Infinite-Canvas MCP 首次部署引导\n")
    if ("--install" in sys.argv and os.path.exists(CONFIG_PATH)
            and "--remote" not in sys.argv and not os.environ.get("IC_MCP_FORCE")):
        print("（检测到已有部署配置，这次只写 agent 配置；要重新配账号/通道设 IC_MCP_FORCE=1）")
        _install_agent_configs()
        print("\n重启 agent 后就能看到 9 个画布工具。")
        return 0
    protocol = os.environ.get("IC_MCP_PROTOCOL") or ("gemini" if "--gemini" in sys.argv else "openai")
    if protocol not in ("openai", "gemini"):
        protocol = "openai"
    install = "--install" in sys.argv
    remote = ""
    if "--remote" in sys.argv:
        i = sys.argv.index("--remote")
        remote = (sys.argv[i + 1] if len(sys.argv) > i + 1 else "").strip()
    saved = {}
    if os.path.exists(CONFIG_PATH):
        try:
            with io.open(CONFIG_PATH, "r", encoding="utf-8") as fh:
                saved = json.load(fh)
        except (ValueError, OSError, UnicodeDecodeError):
            saved = {}
    base_url = _ask("主程序地址",
                    remote or os.environ.get("IC_BASE_URL") or str(saved.get("base_url") or "")
                    or "http://127.0.0.1:3000",
                    env="IC_MCP_BASE_URL").rstrip("/")

    # 探活（用公开接口；/api/app-info 需要登录，首次部署时还拿不到）
    try:
        status = _http(base_url, "GET", "/api/auth/status")
    except RuntimeError as exc:
        print(f"\n[错误] {exc}")
        return 1

    if str(saved.get("base_url") or "").rstrip("/") == base_url:
        # 同一台机器重跑：用上次的账号直接登录，不再问
        if saved.get("user"):
            os.environ.setdefault("IC_MCP_USER", str(saved.get("user")))
        if saved.get("password"):
            os.environ.setdefault("IC_MCP_PASSWORD", str(saved.get("password")))

    first_time = bool(status.get("need_setup"))
    print("  [OK] 已连上主程序" + ("（尚未初始化账号，请注册第一个管理员）" if first_time else ""))
    signup = status.get("signup") or {}
    need_email = bool(signup.get("require_email")) or bool(signup.get("require_email_verify"))
    default_mode = "1" if first_time else "2"
    print(f"\n账号：注册新账号(1) / 登录已有账号(2)（回车 = {default_mode}）")
    if need_email and not first_time:
        print("  注意：本站要求注册时填写邮箱，本引导只收用户名+密码；")
        print("        这种情况请先到网页 /login.html 注册，回来选 2 登录。")
    mode = _ask("选择", default_mode if first_time else "2", env="IC_MCP_MODE")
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
    print(f"  通道：{provider['id']}（协议 {provider['protocol']}）→ {provider['base_url']}"
          + ("（复用本站已有通道）" if provider.get("reused") else ""))
    print(f"  配置已写：{CONFIG_PATH}")
    if install:
        _install_agent_configs()
        print("\n重启 agent 后就能看到 9 个画布工具（Claude Code / Cursor 直接读上面写的文件）。")
        return 0

    print("\n接下来在任意 agent 的 MCP 配置里加一条命令即可接入：")
    print(f"    python tools/canvas_mcp.py")
    print("（agent 会自动读上面的配置，无需再设环境变量。）")
    print("嫌麻烦就加 --install 重跑一次：脚本会直接写进 Claude Code / Cursor / Codex / Gemini CLI 的配置。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
