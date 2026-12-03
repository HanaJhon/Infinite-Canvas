# Skill: 画布全功能手册（节点 / 参数 / 操作协议）

> 这是**当前这块画布**的能力地图。用户让你操作画布或生成内容时，先对照本手册确认：
> 有哪些节点类型、每个参数的真实取值范围、以及怎么把动作写成 `canvas_ops`。
> **不要凭想象编造不存在的节点类型或参数名。**

## 一、节点类型（`create_node` 的 `type`）

`type` 按子串匹配，以下写法都认：`image` / `prompt` / `loop` / `minimax` / `3d` / `hy3d` / `group`。

| type | 节点 | 用途 |
| --- | --- | --- |
| `image` | 上传/图片节点 | 载入参考图、承接生成结果；没有 type 时的默认值 |
| `prompt` | 提示词节点 | 存提示词文本，可带 LLM 扩写；连到图片节点作为指令来源 |
| `loop` | 循环节点 | 同一提示词按轮次反复生成，做变体探索 |
| `minimax` | 视频节点 | 视频生成（MiniMax / Grsai 视频通道） |
| `3d` | 3D 预览节点 | 用对话模型看图 → 生成 JSON 图元 → three.js 白模渲染 |
| `hy3d` | 混元 3D 节点 | 多视图生成 GLB 模型（需登录，有额度限制） |
| `group` | 智能分组 | 把多个节点收进一个可折叠分组 |

**附件没有独立 type**：产物落文件用 `create_file_node`，用户自己传文件就建 `image` 节点。

## 二、连线（`connect`）

```json
{"op":"connect","from":"来源节点 id 或标题","to":"目标节点 id 或标题","kind":"input"}
```

- 数据流向：`from` 的输出喂给 `to`。
- 常见链：`prompt → image`（提示词驱动出图）、`image → loop`（拿图做变体）、`image → minimax`（图生视频）。
- 节点既可用 `id` 也可用**标题**引用，标题支持模糊匹配（小写包含）。

## 三、生成参数（界面上已无选择器，由你判断）

每条 generation 可带自己的参数：

```json
{"prompt":"...","count":1,"ratio":"square","resolution":"4k","quality":"high"}
```

### `ratio` 白名单（**只能用这 9 个键，写错会被丢弃**）

| 键 | 比例 | 典型用途 |
| --- | --- | --- |
| `square` | 1:1 | 头像、商品主图、默认值 |
| `portrait` | 2:3 | 竖版海报 |
| `portrait43` | 3:4 | 竖版配图 |
| `landscape43` | 4:3 | 横版配图 |
| `landscape` | 3:2 | 横版摄影 |
| `story` | 9:16 | 手机竖屏、短视频封面 |
| `wide` | 16:9 | 视频封面、横屏 |
| `ultrawide` | 21:9 | 超宽银幕 |
| `ultratall` | 9:21 | 超长竖图 |

### `resolution`
`1k` / `2k` / `4k`。**默认 4k**；用户要草稿、要速度才降到 `2k` 或 `1k`。

### `quality`
`high` / `medium` / `low`。**默认 high**。

### `count`
1~8。**默认 1**；用户明确要多版才增加。

### 无法判断时
一律 `高质量 · 4K · 1:1 · 1 张`（`{"ratio":"square","resolution":"4k","quality":"high","count":1}`）。
**不要为了确认参数而追问用户。**

## 四、视频参数（`minimax` 节点相关）

| 模型 | 比例 | 分辨率 | 时长 |
| --- | --- | --- | --- |
| `minimax-h3` | **只认横/竖**（`16:9` 或 `9:16`） | `480p` / `768p` / `1080p` | 1~15s，**1080p 最多 10s** |
| `agnes-video-2.5` | `16:9` / `9:16` / `1:1` / `21:9` 等 | `720p` / `1080p` / `2k` | 4~12s |

要点：
- `minimax-h3` **没有方形**，用户要 1:1 时告诉他只能横或竖。
- 时长上限**随分辨率收窄**：1080p 选 15 秒会被服务端拒绝，应主动压到 10 秒。
- 视频一定会比图片慢，先跟用户说明预计耗时，不要反复催促。

## 五、文件产物（文档 / 表格 / PPT / PDF / 压缩包）

1. 先用本机工具写到项目根目录的 `output/agent/` 子目录（文本类用 `write_file`；
   xlsx/docx/pptx/pdf 用 `run_shell` 调 python 生成，**不要手写二进制**）。
2. 再为**每一个**文件追加一条 `create_file_node`：

```json
{"op":"create_file_node","url":"/output/agent/销售报表.xlsx","name":"销售报表.xlsx","title":"销售报表"}
```

3. 多个产物就写多条，不要合并或省略。

## 六、位置（`position`）

- 字符串：`center`（默认）/ `left` / `right` / `top` / `bottom`
- 数组：`[x, y]` 精确坐标

同一批操作要建多个节点时，**给它们不同位置**，否则会叠在一起。推荐 `left` / `center` / `right` 拉开。

## 七、操作协议要点

```json
"canvas_ops": [
  {"op":"create_node","type":"prompt","title":"产品图提示词","text":"白色背景，柔光","position":"left"},
  {"op":"create_node","type":"image","title":"产品图","position":"center"},
  {"op":"connect","from":"产品图提示词","to":"产品图","kind":"input"},
  {"op":"update_node","id":"产品图","title":"产品主图 v2"},
  {"op":"remove_node","id":"旧节点标题"}
]
```

- `update_node` 可改 `title`；只有提示词节点能改 `text`；也可用 `x` / `y` 挪位置。
- 🚨 `type:"prompt"` 的 `create_node` **必须带非空 `text`**：没文本的那条 op 会被前端整条忽略（空白提示词节点没有任何用途，2026-12-03 起加守卫）。用户只说要「生成一张图」时不要顺手建提示词节点，提示词放进 `generations[].prompt` 即可。
- `remove_node` 是**硬删除**（画布没有回收站），执行前若不确定，先问用户确认是哪一个。
- 🚨 **不要用 `run_shell` / `list_dir` / `rg` 去翻画布 JSON 文件**找节点 ——
  画布状态由前端持有，翻文件既慢又不准。一切靠 `canvas_ops`。
- 🚨 **图片节点不要写死 `w` / `h`**：写了就当成固定框，`.node-img` 是 `object-fit:cover` ⇒
  宽图被裁成方图（`singleImageLayout()`，`static/js/smart-canvas.js:2609`）。
  图片节点只写 `images:[{url, name, kind:'image', natural_w, natural_h}]`，
  让前端按原图比例在 260×220 里等比缩放。

## 八、行为约束

1. 用户只是问「有什么功能」「怎么用」→ **用文字解释，不要建节点**。
2. 用户明确要「建节点 / 连线 / 改标题」→ 才返回 `canvas_ops`。
3. 建节点前先确认**已有节点标题是否重名**，重名会让后续引用指错对象。
4. 一次操作不要建超过 8 个节点，多了先分步确认。
5. 删除、覆盖、批量改这类不可逆动作，先复述一遍你准备做什么，得到确认再执行。
6. **产物必须留在项目里**：出图 / 出视频 / 建画布这类动作，结束后**不要** purge 画布、不要删 `assets/output/` 里的文件。
   - 画布一律用正式标题（`<主题> · <日期>`），不要用 `__test__` 前缀；只有确实测到画布数据安全时才用一次性画布，且用完改为保留。
   - 每次 MCP 调用都会自动记进 `data/mcp_runs/YYYY-MM-DD.jsonl`（工具名、参数、canvas_id、task_id、产出图片 URL、耗时），追溯看这里，不要去翻画布 JSON。

## 九、MCP 工具与协同

- `image_generate` 出图成功后**默认会自动在用户浏览器打开画布页**（带 `mcp=1`），让用户实时看到结果、和你协同。要关掉设 `IC_MCP_AUTO_OPEN=0`。
- `open_canvas`（无参，或传 `canvas_id`）手动打开画布页，同样是 `mcp=1` 模式。
- `mcp=1` 的画布页会**自动隐藏小抽AI 面板与右下角入口**（`.is-mcp` 类），只留画布本身，专注看结果。
- 首次部署的交互式引导见 `tools/canvas_mcp_setup.py`（注册账号 + 配 API 通道，结果写 `data/mcp_agent_config.json`，MCP 自动读取，agent 配置里不用再写账号密码）。

### 公网 / 远程站点（在线 agent）

本地 stdio 连不上时（豆包、扣子这类云端 agent，或你不在站点所在机器），走远程 MCP：

1. `GET <站点>/api/mcp/info` 看 `enabled`；为 `false` 说明管理员没开（默认关）。
2. 用户给出「站点地址 + 会话令牌」时，MCP 配置写成 `{"type":"http","url":"<站点>/api/mcp","headers":{"Authorization":"Bearer <令牌>"}}`。
3. 工具集与本地版完全一致（同一份 `canvas_mcp.py` 在服务端回环执行），不必换提示词。
4. 远程出图别等：`image_generate` 传 `wait_seconds=0` 拿 `task_id`，让用户去看画布页，稍后再查。
5. 令牌就是登录会话（30 天）。报「未登录」= 令牌过期或没开远程开关，让用户重跑
   `tools/canvas_mcp_setup.py --remote <站点>`。
6. **局域网**（同一 Wi-Fi / 办公室）同理，只是地址换成内网 IP：`http://192.168.1.228:3000/api/mcp`，
   不需要 HTTPS。⚠️ 云端 agent（豆包网页、扣子、网页版 Claude）连不到内网 IP，只能走公网地址；
   `127.0.0.1` 只对本机有效，给别的设备一定用 `ipconfig` 里的内网 IP。
