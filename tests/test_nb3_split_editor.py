"""拆分图层 2.0：nano-banana-3 一次出 N 层 + 画板上的 PS 式交互。

老板 2026-12-14 的实测口径（见 memory 与对话）：nano-banana-3 一次请求就按提示词
返回 N 张透明 PNG，单次固定扣费，3~10 层耗时 96~244s。老链路是「每层各发一次生图」，
8 层要打十几次上游、花十倍的钱，所以这里钉住三件事：

1. 提示词必须随层数变（不是固定 6 层模板），且明确要求同尺寸、层外透明、按序输出；
2. 分辨率要按原图长边挑 1K/2K/4K（上游只认这三档）；
3. 任务创建要按 engine 分派到 nb3 跑批，别又走回逐层链路。

前端部分只钉源码契约（画板指针交给 alpha 命中测试、控制点只在选中/悬停时可见、
单层下载按钮与提示词栏存在），真实交互用无头 Edge 手验。
"""

import asyncio
import io
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import main  # noqa: E402


def read(rel):
    with io.open(os.path.join(ROOT, rel), encoding="utf-8") as f:
        return f.read()


def test_prompt_scales_with_layer_count():
    p3 = main.nb3_split_prompt(3)
    p8 = main.nb3_split_prompt(8)
    assert "拆成 3 个" in p3 and "一共输出 3 张" in p3
    assert "拆成 8 个" in p8 and "一共输出 8 张" in p8
    for text in (p3, p8):
        assert "透明" in text and "尺寸" in text
        assert "背景" in text
    # 层数越多，提示词里点名的层越多（固定 6 层模板会在这里露馅）
    assert len(p8) > len(p3)
    assert "第 8 层" in p8 and "第 8 层" not in p3


def test_prompt_is_clamped_to_2_10():
    # 用户传 0 或 99 都不能让上游收到离谱张数
    assert "拆成 2 个" in main.nb3_split_prompt(0)
    assert "拆成 10 个" in main.nb3_split_prompt(99)
    assert "一共输出 10 张" in main.nb3_split_prompt(99)


def test_resolution_follows_source_size():
    assert main.nb3_split_resolution(1024, 1024) == "1K"
    assert main.nb3_split_resolution(2048, 1152) == "2K"
    assert main.nb3_split_resolution(4096, 4096) == "4K"
    # 上游只认 1k/2k/4k，前端传来的奇怪值要归一
    assert main.nb3_split_resolution(1024, 1024, "8k") == "4K"
    assert main.nb3_split_resolution(1024, 1024, "3K") == "2K"
    assert main.nb3_split_resolution(1024, 1024, "2k") == "2K"


def test_task_creation_dispatches_by_engine():
    calls = []

    async def fake_nb3(task_id, payload):
        calls.append(("nb3", task_id, payload.engine, payload.layer_count))

    async def fake_legacy(task_id, payload):
        calls.append(("legacy", task_id, payload.engine, payload.layer_count))

    async def scenario(req):
        task = await main.create_split_layers_task(req)
        # 路由里是 asyncio.create_task(...)：这里把挂起的假任务跑完，才能断言分派结果
        await asyncio.sleep(0)
        pending = [t for t in asyncio.all_tasks() if t is not asyncio.current_task()]
        if pending:
            await asyncio.gather(*pending, return_exceptions=True)
        return task

    originals = (main.run_nb3_split_task, main.run_split_layers_task, main.output_file_from_url)
    main.run_nb3_split_task, main.run_split_layers_task = fake_nb3, fake_legacy
    # 路由会先去磁盘找这张图（测试里没有真实文件），这里只验分派逻辑
    main.output_file_from_url = lambda url: "/tmp/fake.png"
    try:
        req_nb3 = main.SplitLayersRequest(image_url="http://x/y.png", engine="nb3",
                                          layer_count=6, provider_id="comfly")
        task = asyncio.run(scenario(req_nb3))
        assert task.get("task_id") or task.get("id")
        assert calls and calls[0][0] == "nb3" and calls[0][3] == 6

        calls.clear()
        req_auto = main.SplitLayersRequest(image_url="http://x/y.png", provider_id="comfly")
        asyncio.run(scenario(req_auto))
        assert calls and calls[0][0] == "legacy"
    finally:
        main.run_nb3_split_task, main.run_split_layers_task, main.output_file_from_url = originals


def test_defaults_keep_old_behaviour():
    req = main.SplitLayersRequest(image_url="http://x/y.png")
    assert req.engine == "auto"
    assert req.layer_count == 0


def test_board_uses_alpha_hit_test_and_hover_handles():
    js = read("static/js/smart-canvas.js")
    assert "function splitLayersHitTest(" in js
    assert "splitLayersSetHover(" in js
    # 控制点必须每层都输出，显隐交给 CSS —— 只有选中才输出的话，悬停根本抓不到
    board_body = js[js.index("function splitLayersRenderBoard("):]
    board_body = board_body[:board_body.index("function splitLayersApplyLiveTransform(")]
    assert "SPLIT_LAYERS_HANDLES.map" in board_body
    assert "hover" in board_body


def test_layer_css_hands_pointer_to_board():
    css = read("static/css/split-layers.css")
    layer = css[css.index(".sl-layer {"):]
    layer = layer[:layer.index("}")]
    assert "pointer-events: none" in layer, "层必须让出指针，改成 alpha 命中测试"
    assert ".sl-layer.sel .sl-handle" in css and ".sl-layer.hover .sl-handle" in css


def test_single_layer_tools_exist():
    html = read("static/smart-canvas.html")
    for el in ("splitLayersPromptBar", "splitLayersPromptInput", "splitLayersPromptRun",
               "splitLayersCandidate", "splitLayersCandidateApply", "splitLayersCandidateDiscard"):
        assert f'id="{el}"' in html, el
    js = read("static/js/smart-canvas.js")
    for fn in ("splitLayersGenerateForSelected", "splitLayersApplyCandidate",
               "splitLayersDownloadLayer"):
        assert f"function {fn}(" in js, fn
    assert "data-split-download" in js
    # 层数上限是老板定的 10
    assert "const SPLIT_LAYERS_MAX_LAYERS = 10;" in js
    # 2.0：有 NB3 通道就开门，不再被「必须有 GPT 对话模型」卡住
    assert "function splitLayersGptGateOpen(){\n    if(splitLayersNb3Pick()) return true;" in js


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
    print("OK nb3-split-editor")
