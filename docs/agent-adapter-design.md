# 统一 Agent 适配层设计方案

> 目标：让 Infinite-Canvas 与主流 agent（Codex / Claude Code / WorkBuddy / DeepSeek Harness / Gemini CLI 等）双向互通。
> 本文只定协议与目录，不含实现代码。事实依据：本机已装 `~/.codex`、`~/.claude`、`~/.workbuddy-ai`、`~/.dsh`、`~/.gemini` 的实际目录结构 + 本仓库现有 233 条路由。

## 0. 结论先行

两条总线，一套能力清单：

| 方向 | 形态 | 谁受益 | 成本 |
|---|---|---|---|
| **A. 对外（推荐先做）** | 一个 stdio MCP server，把画布现有 `/api/*` 包成工具 | 所有支持 MCP 的 agent 立刻能操作画布 | 一个文件，不引依赖 |
| **B. 对内** | `AgentAdapter` 协议 + 每家一个适配器，把外部 CLI 当执行器 | 在画布/小抽AI 界面里直接调度外部 agent | 每家 ~80 行 |

关键判断：**不要先写 5 个适配器**。MCP 是这 5 家唯一共同的工具协议，先把 A 做出来，B 只补「没有 MCP 或需要在 UI 内编排」的缺口。

## 1. 协议差异对比表

| 维度 | OpenAI Codex CLI | Claude Code | WorkBuddy | DeepSeek Harness (DSH) | Gemini CLI |
|---|---|---|---|---|---|
| 项目上下文注入 | `AGENTS.md`（逐级） | `CLAUDE.md`（逐级） | 导出的 `AGENTS.md` + `.workbuddy-ai/memory/` 记忆库 | `AGENTS.md` 指令链（`$DSH_HOME` → 项目 → 子目录） | `GEMINI.md` |
| 工具扩展 | MCP（`config.toml` 的 `[mcp_servers.*]`） | MCP（`.mcp.json` / `claude mcp add`） | 插件/连接器市场（`.connectors-marketplace.meta.json`） | MCP + 插件（`bundles/`、`cordis.patch.yml`） | MCP（`settings.json` 的 `mcpServers`） |
| 过程化能力 | 无 skills，靠 AGENTS.md 叙述 | **Skills**：`skills/<name>/SKILL.md`（name/description frontmatter） | 技能列表缓存（`.skill-list-cache.json`） | **Skills**：`~/.dsh/skills/<name>/SKILL.md`，会话内按需加载 | 技能目录 `~/.gemini/skills` |
| 非交互入口 | `codex exec` | `claude -p`（`--output-format stream-json`） | GUI 会话（`.workbuddy-ai/projects/<slug>/*.jsonl`） | Web GUI + 会话（`~/.dsh/sessions`）+ profile/preset | `gemini -p` |
| 输出流 | 文本 / `--json` 事件 | `stream-json`（逐行 JSON） | 会话 jsonl 落盘 | 事件流（thinking / tool_start / tool_end） | 文本 |
| 权限模型 | sandbox + approval 模式 | `--permission-mode` + hooks | 会话级授权弹窗 | 会话 preset（本机默认 `danger-full-access`） | 每次确认 |
| 配置根 | `~/.codex/config.toml` | `~/.claude/settings.json` | `~/.workbuddy-ai/settings.json` | `~/.dsh/profiles/*` | `~/.gemini/settings.json` |
| 会话持久化 | sqlite（`.codex-global-state.sqlite`） | `~/.claude/projects`、`sessions` | `projects/<slug>/*.jsonl` | `~/.dsh/sessions` | 无（一次性） |
| 本项目可复用点 | 我们的 `AGENTS.md` 已是标准格式 | Skills 语法与 DSH 相同 | AGENTS.md 即其导出物 | 已有 skill 市场 + 内置 skill | MCP 足以覆盖 |

差异归纳成三条抽象：

1. **上下文**：全是「Markdown 文件 + 逐级查找」——统一为一份 `manifest` 生成的上下文包，按各家文件名落盘。
2. **工具**：五家都吃 MCP —— 统一为一个 MCP server，不必写出 5 套工具。
3. **执行**：只有 CLI 类（codex/claude/gemini）能非交互调用；GUI 类（WorkBuddy/DSH）只能通过「生成任务描述让人/面板去跑」的降级路径。

## 2. 统一事件模型

所有适配器把各家输出归一成同一种事件（SSE 或 `application/x-ndjson` 均可，前端已有 SSE 消费经验）：

```json
{"type":"turn.started","turn":"t1","agent":"codex","model":"gpt-6.2-sol"}
{"type":"thinking.delta","turn":"t1","text":"..."}
{"type":"text.delta","turn":"t1","text":"..."}
{"type":"tool.call","turn":"t1","callId":"c1","name":"canvas.apply_ops","args":{}}
{"type":"tool.result","turn":"t1","callId":"c1","ok":true,"summary":"改 3 个节点"}
{"type":"turn.completed","turn":"t1","usage":{"in":1,"out":2},"credits":0.0031}
{"type":"error","turn":"t1","code":"agent.not_found","message":"codex 未安装"}
```

## 3. 接口定义（Python，协议层）

```python
# agent_layer/model.py
from dataclasses import dataclass, field
from typing import Iterator, Literal, Protocol, ClassVar
from pathlib import Path

Permission = Literal["read-only", "workspace-write", "danger-full-access"]

@dataclass(frozen=True)
class TurnRequest:
    prompt: str
    workspace: Path                    # 仓库根
    model: str | None = None
    system_extra: str = ""
    attachments: list[str] = field(default_factory=list)
    permission: Permission = "workspace-write"
    timeout_s: int = 1800

@dataclass(frozen=True)
class Detection:
    agent_id: str
    version: str
    executable: str
    config_home: Path

@dataclass(frozen=True)
class Event:
    type: str          # turn.started / text.delta / tool.call / tool.result / turn.completed / error
    turn: str
    data: dict

class AgentAdapter(Protocol):
    id: ClassVar[str]

    def detect(self) -> Detection | None: ...          # 找不到可执行文件返回 None，不抛异常
    def capabilities(self) -> frozenset[str]: ...      # {"mcp","skills","noninteractive","sessions"}
    def prepare(self, workspace: Path, *, mcp_url: str | None) -> list[Path]: ...
    def run(self, req: TurnRequest) -> Iterator[Event]: ...
    def cancel(self, turn_id: str) -> None: ...
```

注册与发现：

```python
# agent_layer/registry.py
REGISTRY: dict[str, type[AgentAdapter]] = {}      # 装饰器注册
def available() -> list[Detection]                 # detect() 全跑一遍，失败的过滤掉
def resolve(agent_id: str) -> AgentAdapter         # 未安装 → 抛 AgentNotFound
```

权限映射（写死一张表，别让每家自己解释）：

| 本层 | Codex | Claude Code | DSH |
|---|---|---|---|
| `read-only` | `--sandbox read-only` | `--permission-mode plan` | preset `read-only` |
| `workspace-write` | `--sandbox workspace-write` | `--permission-mode acceptEdits` | 默认 preset |
| `danger-full-access` | `--dangerously-bypass-approvals-and-sandbox` | `--permission-mode bypassPermissions` | `danger-full-access` |

## 4. MCP 工具清单（对外总线）

只包 `main.py` 已有的能力，**不新增业务逻辑**；工具名即 REST 路由的薄封装：

| 工具 | 后端 | 说明 |
|---|---|---|
| `canvas_list` | `GET /api/canvases` | 列画布（含 updated_at） |
| `canvas_load` | `GET /api/canvases/{id}` | 取节点 + `updated_at` |
| `canvas_apply_ops` | `PUT /api/canvases/{id}` | **必须带 `base_updated_at`**；全量替换由本层做 diff 组装，ops 语义对 agent 友好 |
| `image_generate` | `POST /api/canvas-image-tasks` + 轮询 | 出图 |
| `video_generate` | `POST /api/canvas-video` | 出视频 |
| `llm_chat` | `POST /api/canvas-llm` | 文本/提示词 |
| `skill_read` | `GET /api/skills/builtin` + `/{id}/content` | 让 agent 读项目内置 skill |
| `credits_estimate` | `POST /api/credits/estimate` | 花钱前先算账 |

安全约束（在 MCP 层强制，不交给 agent 自觉）：`canvas_apply_ops` 的乐观锁冲突返回 `409` 语义错误而不是重试；禁止 `DELETE /purge`；只允许 `__test__` 之外的画布被删除。

## 5. 目录结构建议

```
agent_layer/
├─ model.py            # TurnRequest / Event / Detection / Permission
├─ registry.py         # 装饰器注册 + available()/resolve()
├─ manifest.py         # 能力清单单一来源（工具、skill、红线）
├─ prepare.py          # 生成上下文包：AGENTS.md 段落 / CLAUDE.md / GEMINI.md / .mcp.json
└─ adapters/
   ├─ base.py          # 子进程、行读取、事件归一、超时的公共实现（只写一遍）
   ├─ codex.py         # codex exec --json
   ├─ claude.py        # claude -p --output-format stream-json
   ├─ gemini.py        # 可选
   ├─ dsh.py           # 走 DSH 会话（无 CLI 非交互则降级为任务描述）
   └─ workbuddy.py     # 同上，降级路径
mcp_server/
├─ server.py           # 手写 JSON-RPC 2.0 over stdio（不引 mcp SDK：无外网、包体 126MB）
└─ tools.py            # 8 个工具 → 复用 main.py 的既有 API（localhost:3000）
skills/
└─ infinite-canvas-agent/
   └─ SKILL.md         # 唯一一份；prepare() 复制/软链到各家 skills 目录
docs/agent-adapter-design.md
```

要点：

- `adapters/base.py` 承担全部脏活（`subprocess.Popen` + 逐行解析 + `NO_PROXY` + `CREATE_NO_WINDOW`），子类只写「命令行怎么拼 + 每行怎么解」。
- `manifest.py` 是唯一事实来源：MCP 工具表、skill 描述、项目红线（全量 PUT、端口 3000、行尾、发版流程）都从这里生成，避免 5 份 AGENTS.md 各自漂移。
- Skill 只写**一份** `SKILL.md`，由 `prepare()` 分发：Claude/DSH 用软链，Codex 无 skills → 把摘要写进 `AGENTS.md` 的托管段（`<!-- agent-layer:begin/end -->` 包裹，避免覆盖人工内容）。

## 6. 落地顺序（每步都能独立交付）

1. **MCP server + 8 工具**（1 文件）：`python tools/canvas_mcp.py` 写进各家的 MCP 配置，立刻可用。验收：在 Claude Code 里 `canvas_list` 能列出老板真实画布（只读）。
2. **manifest + skill 一份**：把红线沉淀成 `skills/infinite-canvas-agent/SKILL.md`，`prepare()` 生成 `.mcp.json` 与 AGENTS.md 托管段。
3. **adapters：先 codex + claude**：只做 `detect / run / cancel` 三件事，事件直接转发给现有 SSE 通道（小抽AI 的 `chat_agent_events` 已有同类结构）。
4. 视需要补 `dsh / workbuddy`：这两家没有稳定的非交互 CLI，先用「生成 `.task/` 任务描述 + 提示用户在面板执行」的降级路径，别伪造调用。

## 7. 风险与红线

- 画布是**无回收站、无版本**的用户数据：MCP 层写操作一律要求 `base_updated_at`，冲突即失败，绝不自动重试覆盖。
- 不引入新依赖（`mcp` SDK、`anthropic`、`openai` 都不加）：JSON-RPC 手写约 120 行，成本低于维护一条外网依赖。
- 端口固定 3000：MCP server 通过 `http://127.0.0.1:3000` 访问主程序；调试时用环境变量 `IC_BASE_URL` 覆盖到 3011。
- 认证：主程序有多账号中间件，MCP server 需带会话 cookie 或 `IC_TOKEN`（服务端已在 `/api/*` 做 401），不能假设本地就是管理员。
