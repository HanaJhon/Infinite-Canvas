# Infinite-Canvas · AI Agent · Lochou 版
AI 无限画布：聊天驱动画图 / 图片编辑 / 视频生成 / 灵感库，支持 OpenAI 协议、即梦等。
> 基于 [hero8152/Infinite-Canvas](https://github.com/hero8152/Infinite-Canvas) 二次开发，独立维护，不跟随上游（上游已于 2026-08 停更）。

## 近期更新 & 使用须知

当前版本 **1.1.1**。完整更新记录见 [Releases](https://github.com/HanaJhon/Infinite-Canvas/releases) 与软件内「更新说明」。

- 🧭 **从 `1.3.8` 版本开始，建议搭配 ego 浏览器使用**：小抽AI / 画布 Agent 的联网搜索、网页读取与浏览器操作类 Skill（ego-browser）都依赖它，用系统默认浏览器时这些能力会降级。
- **版本号改为三段式**：从 `1.1.1` 起算，末段满 10 自动进位（`1.1.9` → `1.2.0`、`1.9.9` → `2.0`）。启动器版本胶囊与画布内的版本徽章都按新规则显示，不再使用日期式版本号。
- **启动器新增软件更新入口**：首页版本胶囊可点击查看更新（或「设置 → 软件更新」），检测到新版本时胶囊右上角显示红点；启动器启动后会自动检查更新。胶囊上的版本号改为读取本地 `VERSION` 文件，不再写死。
- **修复 Grsai 通道的内置模型清单**：补回 `gpt-6-astra` / `gpt-5.6-terra` / `gpt-5.6-sol` / `gpt-5.5` 四个 GPT 对话模型（此前因把上游抖动误判为「模型不存在」而剔除，导致启动器拉取不到任何 GPT 对话模型）。
- **自动更新源修正**：检查更新改为比对本仓库 `HanaJhon/Infinite-Canvas`，修复原先指向第三方 fork 导致「改了版本号、软件内却检测不到新版本」的问题。
- **移除上游遗留的迁移推广内容**，更新面板不再出现第三方引流信息。
- **发布包改为干净打包**：剔除 `.git`、画布数据、历史记录、API 密钥等私有内容，安装包体积由约 798 MB 降至约 111 MB。
- ⚠️ **若手上还是日期式版本号（如 `2026.09.20`）的旧包，软件内可能提示不到这次更新，请手动下载覆盖一次**，之后即可正常自动更新。用户数据都在 `data/`、`assets/` 目录下、不在发布包内，覆盖安装不会动它们。
- ⚠️ 关闭弹窗时若选择「记住习惯」，以后将不会再弹出，请谨慎选择！
- ⚠️ 使用后请谨慎分享，存在泄露 API 密钥风险！
- 感谢 hero8152 的开源。

## 快速开始
```bash
pip install -r requirements.txt   # macOS 可直接运行 mac-安装依赖.command，Windows 运行 安装依赖.bat
python3 main.py
# 浏览器打开 http://127.0.0.1:3000/
```
Windows 用户也可直接双击根目录的 **`Lochou启动器.exe`**：图形界面，自动检查环境与依赖、一键启动 / 停止本地服务，并可管理 API 通道与软件更新。

## 功能
- 多协议生图 / 生视频：OpenAI、Gemini、火山方舟、即梦 CLI
- 智能画布 Agent：LLM 意图路由、流式回复、360 全景预览、视频帧抽取、循环节点
- **3D 预览节点**：three.js 实时舞台，上游接「上传」出图、下游可把当前画面截图回灌生图，支持拖拽 / 缩放与失败态提示
- **Windows 一键启动器**：环境与依赖检测、启停服务、API 通道配置（含模型拉取与测速）、创建快捷方式、软件一键更新
- 灵感库：[awesome-gpt-image-2](https://github.com/freestylefly/awesome-gpt-image-2) 541 个提示词案例 + 本地生成图，自动跟随上游更新
- tools：Chrome 批量采集素材插件、PS 直连画布插件

## 接入 AI Agent（MCP）

本仓库自带一个 **MCP server**（`tools/canvas_mcp.py`），把画布能力包成 9 个工具，任何支持 MCP 的 agent 都能直接读写画布 —— Codex CLI、Claude Code、DeepSeek Harness、Gemini CLI、Cursor 等。手写 JSON-RPC，**不需要装任何依赖**。

### 1. 启动主程序

```bash
python main.py          # Windows 用 ./python/python.exe main.py
```

### 2. 首次部署引导（注册账号 + 配 API 通道）

第一次部署只需要跑一次交互式引导，它会一步步带你完成「连主程序 → 注册账号 → 配 API 通道」：

```bash
./python/python.exe tools/canvas_mcp_setup.py
```

- **账号必填项**：用户名 + 密码（注册新账号，或登录已有账号）。
- **API 必填项**：API Key + Base URL。协议默认 **openai 通用网关**，不追问；
  只有想用 Gemini 官方协议时才重跑 `./python/python.exe tools/canvas_mcp_setup.py --gemini`。
- 引导会把结果写进 `data/mcp_agent_config.json`（本机、已被 .gitignore 覆盖），
  MCP server 启动时自动读取 —— **之后各 agent 的 MCP 配置里都不用再写账号密码**。

### 3. 把 MCP 加进你的 agent

引导跑完后，各 agent 只需一条 `command + args`，无需 env（会自动读上面的配置）：

**Claude Code** —— 二选一（手动加，或用 `agent_layer` 的 `prepare()` 自动写项目级 `.mcp.json`）：

```bash
claude mcp add infinite-canvas -- python tools/canvas_mcp.py
```

```json
{ "mcpServers": { "infinite-canvas": {
  "command": "python", "args": ["tools/canvas_mcp.py"] } } }
```

**Codex CLI** —— 写进 `~/.codex/config.toml`：

```toml
[mcp_servers.infinite-canvas]
command = "python"
args = ["D:/工作/无限画布/Infinite-Canvas/tools/canvas_mcp.py"]
```

**DeepSeek Harness / Gemini CLI / Cursor** —— 同样的 `command + args` 两个字段：DSH 在插件与 MCP 面板里添加；Gemini CLI 写 `~/.gemini/settings.json` 的 `mcpServers`；Cursor 写 `.cursor/mcp.json`。

> 想覆盖引导配置（换账号、指别的服务器），用环境变量：`IC_USER` / `IC_PASSWORD` / `IC_BASE_URL`
> （或 `IC_COOKIE="ic_session=<令牌>"` / `IC_SESSION=<令牌>`）。环境变量优先级高于引导配置。

### 4. 对 agent 说人话

> 用 canvas_list 找到「分镜」这张画布，canvas_load 看一下，然后把三个提示词节点各复制一份，标题加「-备选」。

### 工具清单

| 工具 | 作用 |
|---|---|
| `canvas_list` / `canvas_load` | 列画布 / 读整张画布（含 `updated_at`） |
| `canvas_apply_ops` | 批量增改删节点。服务端自动读整份再写回，**保留 logs/settings**，强制乐观锁（别人改过就报冲突，不覆盖），删除自动写墓碑 |
| `image_generate` / `video_generate` | 提交生图 / 生视频任务（`wait_seconds` 可等结果） |
| `llm_chat` | 调画布的文本模型，参数同「LLM 节点」 |
| `skill_read` | 读项目内置 Skill（项目红线都在里面） |
| `credits_estimate` | 花钱前先估积分 |
| `open_canvas` | 在用户浏览器打开画布页（`mcp=1` 隐藏小抽AI），方便实时看结果、协同 |

**出图自动跳转**：`image_generate` 成功后默认会自动在浏览器打开画布页（带 `mcp=1`，隐藏小抽AI 面板与入口，只留画布本身），让你实时看到结果、和 agent 协同。要关掉设 `IC_MCP_AUTO_OPEN=0`。

排错：`[canvas-mcp]` 日志走 stderr；报「未登录」= 账号密码没传对（重跑一次引导）；报「冲突」= 画布同时被页面改过，重新 `canvas_load` 再来。

**产物留档**：每次工具调用都会自动写一行账本到 `data/mcp_runs/YYYY-MM-DD.jsonl`（工具名、参数、`canvas_id`、`task_id`、产出图片 URL、耗时、错误）。agent 用完画布**不要 purge**，出图文件也留在 `assets/output/` —— 想追溯某张图是怎么来的，查账本比翻画布 JSON 快得多。要换目录可用 `IC_MCP_JOURNAL_DIR`。

需要把外部 CLI 当执行器反向调度（画布/小抽AI 里直接跑 `codex exec`、`claude -p`）时，用适配层 `agent_layer/`：`A.available()` 列出已安装的 agent，`A.resolve("claude").run(TurnRequest(...))` 拿到统一事件流。设计见 [docs/agent-adapter-design.md](docs/agent-adapter-design.md)。

### 5. 远程接入（公网 / 局域网，给豆包、扣子这类在线 agent）

本地 stdio 版只适合装在你电脑上的 agent。**豆包、扣子、网页版 Claude** 这类跑在云端的 agent 拿不到
你的本地进程，走 HTTP：

1. **把站点暴露出去**：反代到 HTTPS（Caddy / Nginx / Cloudflare Tunnel 都行）。
   ⚠️ 不要用裸露的 `http://` 公网地址 —— 令牌会明文过网。
2. **管理员打开开关**（默认关闭）：

   ```bash
   curl -X PUT https://canvas.example.com/api/mcp/settings \
        -H  "Content-Type: application/json" \
        -H  "Cookie: ic_session=<你的会话令牌>" \
        -d  '{"remote_enabled": true}'
   ```

3. **拿接入信息**（登录一次，换出令牌并打印可直接粘贴的配置）：

   ```bash
   ./python/python.exe tools/canvas_mcp_setup.py --remote https://canvas.example.com
   ```

4. **粘进在线 agent 的 MCP 配置**（豆包 / 扣子 / Claude / Cursor 通用）：

   ```json
   { "mcpServers": { "infinite-canvas": {
     "type": "http",
     "url": "https://canvas.example.com/api/mcp",
     "headers": { "Authorization": "Bearer <会话令牌>" } } } }
   ```

   只允许填 URL 的平台可用 `https://canvas.example.com/api/mcp?token=<会话令牌>`（会进访问日志，尽量用请求头）。

- 传输：MCP Streamable HTTP（`POST /api/mcp`，单条或批量 JSON-RPC）；`GET /api/mcp/info` 公开返回是否启用。
- 令牌就是登录会话（30 天），过期重跑第 3 步；随时 `PUT /api/mcp/settings {"remote_enabled": false}` 关掉。
- 在线 agent 出图是异步的：让它传 `wait_seconds=0` 拿 `task_id`，再调 `open_canvas` 把结果页推给你看。

#### 局域网（同一 Wi-Fi / 办公室，最省事）

不用 HTTPS、不用反代，把「公网地址」换成内网 IP 即可（服务本来就监听 `0.0.0.0`）：

```bash
./python/python.exe tools/canvas_mcp_setup.py --remote http://192.168.1.228:3000
```

```json
{ "mcpServers": { "infinite-canvas": {
  "type": "http",
  "url": "http://192.168.1.228:3000/api/mcp",
  "headers": { "Authorization": "Bearer <会话令牌>" } } } }
```

| 谁在用 | 填什么地址 |
|---|---|
| 同一网络里的 agent（另一台电脑的 Claude Code / Codex / DSH、手机上的 agent） | `http://<内网IP>:3000/api/mcp` ✅ |
| 豆包网页版 / 扣子 / 网页版 Claude（跑在云上） | 必须是公网 HTTPS 地址 —— 内网 IP 它们**永远连不到** |

- 内网 IP 用 `ipconfig` 看（有线/Wi-Fi 那条 `IPv4 地址`），别填 `127.0.0.1`（只在本机有效）。
- 首次从别的设备连会弹 Windows 防火墙，点「允许」；没弹又连不上就补一条入站规则：
  `netsh advfirewall firewall add rule name="Infinite-Canvas 3000" dir=in action=allow protocol=TCP localport=3000`
- 内网是明文 HTTP：同网段抓包能拿到令牌（= 该账号全部画布与积分）。自家 / 小办公室可接受，公共 Wi-Fi 不要用；不用时把 `remote_enabled` 关掉。

## 自动更新
版本号是三段式，从 `1.1.1` 起算，末段满 10 自动进位（`1.1.9` → `1.2.0`、`1.9.9` → `2.0`、`9.9` → `10`）。
升版本请用 `python tools/bump_version.py`，**不要手改 `VERSION`**（手写 `1.1.10` 这类非规范式会让更新检测陷入死循环）。
升完 commit → push，软件内版本徽章与启动器会自动检测新版本；启动器首页版本胶囊即更新入口，点开即可一键更新。
⚠️ 更新只覆盖程序文件，`data/` 与 `assets/` 里的画布、通道与密钥都会保留（更新前会自动备份到 `data/update_backups/`）；目前**没有界面上一键回滚**，需要回退请手动用备份目录里的副本覆盖。

## 爱发电
已入驻爱发电：https://afdian.com/a/Infinite-Canvas?utm_source=copylink&utm_medium=link
