# Infinite-Canvas · AI Agent · Lochou 版
AI 无限画布：聊天驱动画图 / 图片编辑 / 视频生成 / 灵感库，支持 OpenAI 协议、即梦等。
> 基于 [hero8152/Infinite-Canvas](https://github.com/hero8152/Infinite-Canvas) 二次开发，独立维护，不跟随上游（上游已于 2026-08 停更）。

## 近期更新 & 使用须知

当前版本 **1.5.1**。完整更新记录见 [Releases](https://github.com/HanaJhon/Infinite-Canvas/releases) 与软件内「更新说明」。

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

## 拆分图层（1.5.1 重点）

这次把「拆分图层」从独立弹窗改成了画布上的一条完整工作流：拆前、拆中、拆后都在同一张卡片里完成，不需要来回切窗口。

### 使用方法

1. **入口**：选中图片卡片，点顶部工具栏的「**拆分图层**」，画布会在图片右侧自动创建并连接一个「拆分图层」节点（同一张图已有拆分节点时直接定位过去，不重复建卡）。
2. **选择模型与层数**：选中拆分节点，在底部输入栏的模型胶囊里切换通道/模型，设置要拆的层数（2~10 层），点「**开始拆分**」。
   - 默认优先 **nano-banana-3**（一次请求直接返回全部透明图层）；
   - 想换其他模型，直接在同一个模型胶囊切换即可：选 nano-banana-3 走一次出多层，选其他生图模型走「分析画面 → 逐层提取」链路；
   - 模型下面对应的尺寸、比例、质量、输出格式、高级参数会自动按该模型的规则显示，与主输入栏完全一致。
3. **图层编辑**：拆分完成后**双击卡片**进入工作台：
   - 多图层状态下左上角只保留「**图层展开**」和撤销/恢复，画面更干净；
   - 左侧图层列表可勾选、显隐、排序；选中图层后会出现原来的单行提示词输入栏；
   - 标题栏「适应窗口」右侧直接复用模型参数条，改参数或换模型后，对单层生成和重新拆分都生效；
   - 在提示词栏输入修改要求并点「生成」，**进度动画和实时进度会直接叠在当前图层上**，完成后按该层原来的位置/缩放/旋转变换直接替换当前图层，不再先弹候选预览。
4. **导入画布**：左侧底部「**导入画布**」只导入你勾选的图层（未勾选会提示先选择），每个图层按当前变换烘焙成独立 PNG 放到来源卡片右侧；需要整组展开时点左上角「**图层展开**」。

### 效果与修复

- 选中的图层恢复**沿图片内容轮廓循环流动的描边光效**（图片盖住内部，只保留轮廓一圈流光 + 光晕）；图层只允许选中，不允许误拖动/缩放/旋转，卡片本身仍可等比缩放。
- 选中图层后光标旁显示**跟随光标的裁切预览窗**，尺寸缩小为卡片 2/3，不再遮挡画面。
- 修复部分图层重开画布后不显示内容的问题（alpha 内容盒不再叠加旧 bbox 反复偏移）。
- 修复导出/导入画布时图层整体错位的问题（整幅画布坐标直接绘制，不再重复减少 box 偏移）。
- 单层生图补齐**画布生图进度卡**和任务状态，面板模型参数改为复用 composer 的同一套动态参数控件与 `runApiGeneration` 规则。
- 新手引导改为**按账号永久只触发一次**（服务端 `tour_done` 原子占用，清缓存、重登、换设备都不再重复弹出）。

## 接入 AI Agent（MCP）

![在 API 设置页勾选「允许局域网 / 公网 agent 接入」并复制令牌](https://raw.githubusercontent.com/HanaJhon/Infinite-Canvas/main/docs/images/mcp-access-card.jpg)

**最快接法**：管理员在 API 设置页勾选「允许局域网 / 公网 agent 接入」（如上图），从卡片里复制**局域网地址**或**令牌**，然后把对应那段 JSON 直接发给 agent 即可。三种场景只差一个 `url`：

**本地版**（agent 和无限画布在同一台电脑）

0. 手动启动 Infinite-Canvas 并配置好 API，达到可运行使用的状态
1. 使用管理员账号进入 API 设置，勾选「允许局域网 / 公网 agent 接入」（如图），复制令牌内容
2. 打开 agent 发送以下内容（`【】` 符号需要删除）：

```json
{ "mcpServers": { "infinite-canvas": {
  "type": "http",
  "url": "http://127.0.0.1:3000/api/mcp",
  "headers": { "Authorization": "Bearer 【填入令牌内容】" } } } }
```

**局域网版**（agent 在同一局域网的别的电脑 / 手机上）

0. 管理员需手动启动 Infinite-Canvas 并配置好 API，达到可运行使用的状态，进入 API 设置勾选「允许局域网 / 公网 agent 接入」（如图）
1. 复制管理员提供的令牌号，打开 agent 发送以下内容（`【】` 符号需要删除）：

```json
{ "mcpServers": { "infinite-canvas": {
  "type": "http",
  "url": "http://【填局域网IP】:3000/api/mcp",
  "headers": { "Authorization": "Bearer 【填入令牌内容】" } } } }
```

**公网版**（云端 agent：豆包 / 扣子 / 网页版 Claude 等）

0. 管理员需手动启动 Infinite-Canvas 并配置好 API，达到可运行使用的状态，进入 API 设置勾选「允许局域网 / 公网 agent 接入」（如图）
1. 复制管理员提供的令牌号，打开 agent 发送以下内容（`【】` 符号需要删除）：

```json
{ "mcpServers": { "infinite-canvas": {
  "type": "https",
  "url": "https://【填公网域名】/api/mcp",
  "headers": { "Authorization": "Bearer 【填入令牌内容】" } } } }
```

> 公网域名怎么来、开关怎么关、排错看哪张表，见下面「第 5 步：局域网 / 公网部署」。
> 想更省事（同一台电脑、不用贴令牌）：见「一条命令接入（推荐）」——它用 stdio，不占端口。


先厘清一件事：**不是把整个项目「装进」agent**，而是三样东西各就各位：

1. 你本机跑着无限画布（网页服务，默认 `3000` 端口）；
2. 项目自带一个 MCP 小程序 `tools/canvas_mcp.py`，它是「翻译器」——agent 说一句，它替 agent 调无限画布的接口；
3. 在 agent 的配置里登记这个翻译器（一条命令 + 一个参数），agent 就多出 9 个画布工具。

所以只有三步：**启动服务 → 跑一次引导 → 把两条路径填进 agent**。

> **只想快点接上？** 服务起来后跑一条命令 `canvas_mcp_setup.py --install`，它会把账号、API 通道、agent 配置一次办完，
> 连下面的手动步骤都不用看 —— 见「一条命令接入（推荐）」。

Windows 与 macOS 的唯一区别是「python 从哪来」：Windows 用仓库自带的 `python\python.exe`，macOS 用系统 `python3`。

### 一条命令接入（推荐）

服务已经在跑（第 0 步）的前提下，在项目根目录执行：

```bash
# Windows
.\python\python.exe tools\canvas_mcp_setup.py --install

# macOS
python3 tools/canvas_mcp_setup.py --install
```

它一次做完四件事：

1. 问必填项（本站地址 / 用户名+密码；**API Key+Base URL 只在站内还没有可用通道时才问**），协议默认 OpenAI 通用网关不追问；
2. 把结果写进 `data/mcp_agent_config.json`（本机、已进 `.gitignore`）；
3. **把 MCP 配置自动写进本机已装的 agent**：Claude Code（当前目录 `.mcp.json`）、Cursor（`.cursor/mcp.json`）、
   Codex CLI（`~/.codex/config.toml`）、Gemini CLI（`~/.gemini/settings.json`）；其它 agent（DSH / Cline / Windsurf / Copilot）会打印一段可直接粘贴的 JSON；
4. 提示你重启 agent（重启后能看到 9 个画布工具）。

**已经配过一次**的机器，重跑同一条命令 = 只补写 agent 配置，不再问账号密码（要重配设 `IC_MCP_FORCE=1`）。

**对方站点已经配好 API 通道**（局域网 / 公网上的现成站点）时，脚本会直接复用站内那个通道，**不会再向你要 API Key 和 Base URL**；
只有站内一个可用生图通道都没有，才要求填。想强行覆盖成自己的通道：设 `IC_MCP_FORCE_PROVIDER=1`。

**不想手动敲键盘**（也方便让 agent 自己跑），全部用环境变量给：

```bash
set IC_MCP_BASE_URL=http://127.0.0.1:3000
set IC_MCP_USER=你的用户名
set IC_MCP_PASSWORD=你的密码
set IC_MCP_KEY=sk-xxxx
set IC_MCP_API_BASE=https://你的网关地址/v1
set IC_MCP_MODE=2
.\python\python.exe tools\canvas_mcp_setup.py --install
```

其它可选：`IC_MCP_PROTOCOL=gemini`（改 Gemini 官方协议）、`IC_MCP_PROVIDER_NAME=通道显示名`、`IC_MCP_FORCE=1`（忽略已有配置重跑）。
不设环境变量时会正常交互提问；管道里没有输入也不会卡住，会走默认值或直接报错说明缺什么。

### 手动方式（不想让脚本改你的配置文件，就看下面 0–4 步）

### 第 0 步：启动无限画布（窗口要一直开着）

| 系统 | 怎么启动 |
|---|---|
| Windows（推荐） | 双击根目录 **`Lochou启动器.exe`**，点「启动」 |
| Windows（命令行） | 在项目根目录执行 `.\python\python.exe main.py` |
| macOS | 在项目根目录执行 `python3 main.py` |

浏览器打开 <http://127.0.0.1:3000/>，能看到登录 / 注册页就说明服务正常。
**MCP 依赖这个服务一直开着**，关掉服务 agent 就调不动画布（会报连接失败）。

### 第 1 步：跑一次引导（只跑一次）

```bash
# Windows
.\python\python.exe tools\canvas_mcp_setup.py

# macOS
python3 tools/canvas_mcp_setup.py
```

它会依次问你：

| 问什么 | 填什么 |
|---|---|
| 本站地址 | 直接回车 = `http://127.0.0.1:3000`；连局域网其它机器才改 |
| 用户名 / 密码 | 已在网页注册过就选「登录」，没有就选「注册」（注册即时生效，第一个账号自动是管理员） |
| API Key / Base URL | agent 出图时用；协议默认 **OpenAI 通用网关**，不会追问。站点已有可用通道时**跳过不问**，直接复用 |

想用 Gemini 官方协议，加参数重跑：`--gemini`。
结果写进 `data/mcp_agent_config.json`（只在本机，已被 `.gitignore` 覆盖），
MCP 启动时自动读取 —— **agent 的配置里不用再写账号密码**。

### 第 2 步：准备两条路径

后面每个 agent 都要填这两个值，**必须是绝对路径**（把目录换成你自己的）：

| | Windows 示例 | macOS 示例 |
|---|---|---|
| python | `D:\工作\无限画布\Infinite-Canvas\python\python.exe` | `python3` |
| 脚本 | `D:\工作\无限画布\Infinite-Canvas\tools\canvas_mcp.py` | `/Users/你/Infinite-Canvas/tools/canvas_mcp.py` |

> 为什么 Windows 不用裸 `python`？安装包自带解释器（`python\python.exe`），
> 很多机器又没有系统 Python 或版本不对，直接指过去最省事、不会踩坑。

### 第 3 步：把 MCP 登记进 agent（挑你用的那一个照抄）

**Claude Code** —— 一条命令（`-s user` 表示对所有项目生效）：

```bash
claude mcp add infinite-canvas -s user -- "D:\工作\无限画布\Infinite-Canvas\python\python.exe" "D:\工作\无限画布\Infinite-Canvas\tools\canvas_mcp.py"
```

也可以手写项目根目录的 `.mcp.json`（macOS 把 `command` 换成 `python3`）：

```json
{ "mcpServers": { "infinite-canvas": {
  "command": "D:\\工作\\无限画布\\Infinite-Canvas\\python\\python.exe",
  "args": ["D:\\工作\\无限画布\\Infinite-Canvas\\tools\\canvas_mcp.py"] } } }
```

**Codex CLI** —— 写进 `~/.codex/config.toml`：

```toml
[mcp_servers.infinite-canvas]
command = "D:/工作/无限画布/Infinite-Canvas/python/python.exe"
args = ["D:/工作/无限画布/Infinite-Canvas/tools/canvas_mcp.py"]
```

**Cursor** —— `.cursor/mcp.json`（项目级）或 `~/.cursor/mcp.json`（全局），同一份 `mcpServers` JSON。

**Gemini CLI** —— `~/.gemini/settings.json` 里加同样的 `mcpServers` 段。

**DeepSeek Harness** —— 设置 → MCP（或在 profile 的 cordis 配置里加 MCP 条目），同样填 `command` + `args` 两项。

**Cline / Windsurf / Copilot** —— 都是 `mcpServers` JSON，字段名一模一样，粘贴即可。

**豆包、扣子、网页版 Claude 这类云端 agent** 连不到你的本机进程，走下面的「远程接入」。

### 第 4 步：确认接通了

1. **重启 agent**（改完配置必须重启，否则读不到新工具）；
2. 让它「列出画布」，等价于调用 `canvas_list`；
3. 看到画布名字就成了，接着可以正常使唤。

不想开 agent 也可以手测一行（粘进去回车，应回 `"name": "infinite-canvas"`）：

```bash
echo {"jsonrpc":"2.0","id":1,"method":"initialize","params":{}} | .\python\python.exe tools\canvas_mcp.py
```

### 说人话就行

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

**产物留档**：每次工具调用都会自动写一行账本到 `data/mcp_runs/YYYY-MM-DD.jsonl`（工具名、参数、`canvas_id`、`task_id`、产出图片 URL、耗时、错误）。agent 用完画布**不要 purge**，出图文件也留在 `assets/output/` —— 想追溯某张图是怎么来的，查账本比翻画布 JSON 快得多。要换目录可用 `IC_MCP_JOURNAL_DIR`。

### 出问题了先看这张表

| 现象 | 原因 / 解法 |
|---|---|
| agent 里看不到工具 | 配置里的路径写错，或改完没重启 agent；先跑「第 4 步」的手测命令 |
| 手测报 `can't open file` | 脚本路径不对，用绝对路径 |
| agent 报「项目文件不存在 / 没挂载」 | agent 跑在它自己的沙箱里，看不到你的磁盘。要么在你自己终端跑一条命令，要么改用远程 MCP（`/api/mcp?token=…`）——云端 agent 不需要项目文件 |
| 手测报 `No module named` | 用了系统 python 而不是自带 `python\python.exe` |
| 报「未登录」 | 账号密码没传对：重跑第 1 步引导；或换账号时设 `IC_USER` / `IC_PASSWORD` |
| 报「冲突」 | 画布同时被网页改过：重新 `canvas_load` 再来 |
| 出图没反应 | 主程序没开，或 Base URL / Key 配错：回网页「API 设置」里点测速确认 |

想覆盖引导里的配置（换账号、指别的服务器），用环境变量：`IC_USER` / `IC_PASSWORD` / `IC_BASE_URL`
（或 `IC_COOKIE="ic_session=<令牌>"` / `IC_SESSION=<令牌>`），优先级高于引导配置。

需要把外部 CLI 当执行器反向调度（画布 / 小抽AI 里直接跑 `codex exec`、`claude -p`）时，用适配层 `agent_layer/`：`A.available()` 列出已安装的 agent，`A.resolve("claude").run(TurnRequest(...))` 拿到统一事件流。设计文档在仓库内 `docs/agent-adapter-design.md`（开发向，不随安装包分发）。

### 第 5 步：局域网 / 公网部署（给别的设备、别的电脑、云端 agent 用）

同一台机器上的 agent 用前面第 3 步的 stdio 就行，什么都不用开。
要让**别的机器**或**云端 agent** 接入，改用 HTTP 传输，动作固定四步：**开开关 → 拿 URL + 令牌 → 贴进 agent → 验证**。

先选路线：

| 你的 agent 在哪 | 走哪条 | 需要准备什么 |
|---|---|---|
| 同一台电脑（Claude Code / Codex / DSH / Cursor） | 第 3 步 stdio | 无（不用开开关） |
| 同一局域网的另一台电脑 / 手机 | **A. 局域网** | 内网 IP，HTTP 即可 |
| 豆包 / 扣子 / 网页版 Claude 等云端 agent | **B. 公网** | 公网 HTTPS 地址（没域名用 Cloudflare Tunnel） |

> 云端 agent 跑在别人的服务器上，**永远连不到 `192.168.x.x` 或 `127.0.0.1`**，必须给公网地址。

#### A. 局域网（最省事，两分钟配好）

1. 查本机内网 IP：命令行执行 `ipconfig`，取以太网 / Wi-Fi 那张网卡的「IPv4 地址」，例如 `192.168.1.228`。
   服务本来就监听 `0.0.0.0`，**启动参数不用改**。
2. 用对方设备（另一台电脑 / 手机浏览器）打开 `http://192.168.1.228:3000/`，能看到登录页就通了。
   打不开就是防火墙：管理员 PowerShell 执行一次即可：

   ```powershell
   netsh advfirewall firewall add rule name="Infinite-Canvas 3000" dir=in action=allow protocol=TCP localport=3000
   ```

3. 生成接入配置 —— 在**装项目这台机器**上跑（需要管理员账号，脚本会登录一次并顺手打开远程开关）：

   ```powershell
   .\python\python.exe tools\canvas_mcp_setup.py --remote http://192.168.1.228:3000
   ```

   它会打印一段 `mcpServers` JSON，里面已经带好 `url` 和 `Authorization: Bearer <令牌>`。

4. 把这段 JSON 粘进 agent 的 MCP 配置（注意是 **HTTP 传输**，不是 stdio）；
   Claude Code 也可以一条命令：

   ```bash
   claude mcp add --transport http infinite-canvas http://192.168.1.228:3000/api/mcp --header "Authorization: Bearer <令牌>"
   ```

5. 验证：访问 `http://192.168.1.228:3000/api/mcp/info`，回 `"enabled": true` 就说明开通了；再让 agent「列出画布」。

#### B. 公网（云端 agent 用）

**不要**把 `http://` 的 3000 端口裸暴露到公网：令牌明文过网，家宽一般也没有固定 IP。三条路任选：

| 方式 | 适合 | 怎么弄 |
|---|---|---|
| Cloudflare Tunnel | 没域名、不想开端口（推荐） | `cloudflared tunnel --url http://127.0.0.1:3000`，得到 `https://xxx.trycloudflare.com` |
| Caddy 反代 | 有域名 + 云服务器 | `canvas.example.com { reverse_proxy 127.0.0.1:3000 }`，证书自动签 |
| 路由器端口映射 | 有公网 IP 的老手 | 不推荐，证书和安全都得自己扛 |

拿到 `https://你的地址` 之后：

1. 生成配置（管理员账号会自动打开远程开关；非管理员会提示去找管理员）：

   ```powershell
   .\python\python.exe tools\canvas_mcp_setup.py --remote https://your-domain
   ```

2. 贴到云端 agent 的 MCP 配置里：

   ```json
   { "mcpServers": { "infinite-canvas": {
     "type": "http",
     "url": "https://your-domain/api/mcp",
     "headers": { "Authorization": "Bearer <令牌>" } } } }
   ```

   只允许填 URL 的平台（豆包、扣子常见）改用 `https://your-domain/api/mcp?token=<令牌>` —— 令牌会进访问日志，能用请求头就别用它。
   懒得拼：用浏览器**登录后**打开 `https://your-domain/api/mcp/info`，返回里的 `url_with_token` 就是现成的完整地址，复制即用。

3. 验证：`curl https://your-domain/api/mcp/info` 回 `"enabled": true`。

#### 开关、令牌与关闭

- **不想敲命令就用网页**：登录后进「API 设置」页，拉到底部 **「MCP 接入（局域网 / 云端）」** 卡片，打开开关即可。卡片里直接给三行可复制地址：内网地址（给同网段的电脑 / 手机）、本机地址（给同一台电脑）、令牌本身（平台只认 URL 时用）。关掉开关地址立刻失效。
- 开关存在 `data/mcp_settings.json` 的 `remote_enabled`，**默认关闭**，只有管理员能改。
  手动关闭（Windows PowerShell）：

  ```powershell
  $t = (Invoke-RestMethod -Method Post http://127.0.0.1:3000/api/auth/login -ContentType 'application/json' -Body '{"name":"用户名","password":"密码"}').token
  Invoke-RestMethod -Method Put http://127.0.0.1:3000/api/mcp/settings -Headers @{Authorization="Bearer $t"} -ContentType 'application/json' -Body '{"remote_enabled":false}'
  ```

- 令牌就是登录会话，30 天有效；过期重跑一次上面的 `--remote` 命令就能换新。
- 只在同一台电脑用，就永远别开 `remote_enabled`；局域网用完记得关（同网段抓包能拿到令牌 = 该账号全部画布与积分）。
- 云端 agent 出图是异步的：让它传 `wait_seconds=0` 拿 `task_id`，再调 `open_canvas` 把结果页推给你看。

#### 排错

| 现象 | 原因 |
|---|---|
| `GET /api/mcp/info` 回 `"enabled": false` | 开关没开，或刚才登录的不是管理员 |
| 401 / 「未授权」 | 令牌过期，或请求头漏了 `Bearer ` 前缀 |
| 别的设备打不开 3000 | 防火墙没放行，或地址填成了 `127.0.0.1` |
| 云端 agent 连不上 | 地址不是公网 HTTPS，或 Tunnel 已关闭 |
| 能连上但出图没反应 | 服务端 API 通道没配 → 回网页「API 设置」里测速 |

## 自动更新
版本号是三段式，从 `1.1.1` 起算，末段满 10 自动进位（`1.1.9` → `1.2.0`、`1.9.9` → `2.0`、`9.9` → `10`）。
升版本请用 `python tools/bump_version.py`，**不要手改 `VERSION`**（手写 `1.1.10` 这类非规范式会让更新检测陷入死循环）。
升完 commit → push，软件内版本徽章与启动器会自动检测新版本；启动器首页版本胶囊即更新入口，点开即可一键更新。
⚠️ 更新只覆盖程序文件，`data/` 与 `assets/` 里的画布、通道与密钥都会保留（更新前会自动备份到 `data/update_backups/`）；目前**没有界面上一键回滚**，需要回退请手动用备份目录里的副本覆盖。

## 爱发电
已入驻爱发电：https://afdian.com/a/Infinite-Canvas?utm_source=copylink&utm_medium=link
