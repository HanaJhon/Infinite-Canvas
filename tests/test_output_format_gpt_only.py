# -*- coding: utf-8 -*-
"""输出格式（png/jpeg/webp/gif/svg）只对 GPT Image 系生效，别的模型走原有逻辑。

guarded by: static/js/smart-canvas.js 的 outputFormatPayload / static/online.html 的
outputFormatOptions + 提交体，以及 main.py 里 SVG 只给 Grsai gpt-image-2.6。
"""
import io
import json
import os
import re
import subprocess

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def read(rel):
    with io.open(os.path.join(ROOT, rel), encoding="utf-8") as fh:
        return fh.read()


def canvas_block():
    """抠出画布的输出格式那一段纯逻辑，交给 node 直接求值（不拉起整个画布）。"""
    src = read("static/js/smart-canvas.js")
    start = src.index("// 输出格式：auto=不传")
    end = src.index("function renderOutputFormatControl", start)
    return src[start:end]


def test_canvas_payload_clamped_per_model():
    block = canvas_block()
    assert "outputFormatOptionsForModel(runSettings?.model)" in block, "payload 没有按模型夹一次"
    script = block + """
const cases = [
  ['gpt-image-2.6', 'svg', '', 'svg'],
  ['gpt-image-2', 'webp', '', ''],          // GPT 系只认 png/gif/svg，webp 会被夹掉
  ['gpt-image-2', 'gif', '', ''],            // 基础款不认 gif
  ['gpt-image-2.6-flare', 'gif', '', 'gif'],
  ['gpt-image-2.6-flare', 'svg', '', 'svg'],   // 2.6 系 gif 与 svg 都有
  ['gpt-image-2.6-sunburst', 'svg', '', 'svg'],
  ['gpt-image-2.5-sunburst', 'gif', '', ''],   // 2.5 系两个都不认
  ['gpt-image-2.5-sunburst', 'svg', '', ''],
  ['gpt-image-2.6', 'auto', '画个 gif 动图', 'gif'],   // 提示词兜底仍然生效
  ['nano-banana-pro', 'svg', '', ''],        // 换模型后的残留必须被夹掉
  ['nano-banana-pro', 'png', '', 'png'],     // 其余模型保持原有透传行为
  ['nano-banana-pro', 'auto', '画个 gif 动图', ''],    // 提示词兜底不污染 nano
  ['gemini-3-pro-image', 'svg', '', ''],
];
const results = cases.map(([model, fmt, prompt, want]) => {
  const got = outputFormatPayload({model, outputFormat: fmt}, prompt);
  return {model, fmt, prompt, got, want, ok: got === want};
});
const bad = results.filter(r => !r.ok);
console.log(JSON.stringify({bad, results}));
if (bad.length) process.exit(1);
"""
    out = subprocess.run(["node", "-e", script], capture_output=True, text=True, cwd=ROOT)
    assert out.returncode == 0, f"画布输出格式夹取失败：{out.stdout}{out.stderr}"
    data = json.loads(out.stdout.strip().splitlines()[-1])
    assert not data["bad"]


def test_online_page_gates_format_by_model():
    html = read("static/online.html")
    assert 'id="formatField"' in html and 'id="formatSelect"' in html
    assert "function outputFormatOptions(model)" in html
    assert "if(!isGptImageModel(name)) return [];" in html
    # 控件显隐与提交都由模型判定
    assert "syncOutputFormatField()" in html
    assert "if(outputFormat !== 'auto' && outputFormatOptions(selectedModel).includes(outputFormat)) reqBody.output_format = outputFormat;" in html
    # GIF 只给 2.6 系、SVG 只给 gpt-image-2.6（与后端白名单一致）
    assert r"if(/^gpt-image-2\.6/.test(name)) list.push('gif', 'svg');" in html


def test_backend_svg_only_for_grsai_26():
    src = read("main.py")
    assert 'if output_format == "svg" and not (is_grsai_nano and is_grsai_gpt_image_model_name(model)):' in src
    assert 'GRSAI_GPT_SVG_MODELS = {"gpt-image-2.6", "gpt-image-2.6-flare", "gpt-image-2.6-sunburst"}' in src
    assert 'GRSAI_GPT_GIF_MODELS = {"gpt-image-2.6", "gpt-image-2.6-flare", "gpt-image-2.6-sunburst"}' in src


def test_gif_rhythm_params_gated_by_format_and_model():
    """GIF 帧数/时长：选了 GIF 且模型认 GIF 才发；png/svg/nano 一个字段都不许带。"""
    block = canvas_block()
    script = block + """
const cases = [
  [{model:'gpt-image-2.6-flare', outputFormat:'gif', gifFrames:'4', gifDelay:'400'}, 4, 400],
  [{model:'gpt-image-2.6-flare', outputFormat:'png', gifFrames:'4', gifDelay:'400'}, 0, 0],
  [{model:'nano-banana-pro', outputFormat:'gif', gifFrames:'4', gifDelay:'400'}, 0, 0],
  [{model:'gpt-image-2.5-sunburst', outputFormat:'gif', gifFrames:'4', gifDelay:'400'}, 0, 0],
  [{model:'gpt-image-2.6-flare', outputFormat:'gif', gifFrames:'20', gifDelay:'5'}, 0, 0],
];
const bad = cases.filter(([s, frames, delay]) =>
  gifFramesForRun(s) !== frames || gifDelayForRun(s) !== delay);
const visible = cases.map(([s]) => gifControlActive(s));
console.log(JSON.stringify({bad: bad.length, visible}));
if (bad.length) process.exit(1);
"""
    out = subprocess.run(["node", "-e", script], capture_output=True, text=True, cwd=ROOT)
    assert out.returncode == 0, f"画布 GIF 节奏参数夹取失败：{out.stdout}{out.stderr}"
    data = json.loads(out.stdout.strip().splitlines()[-1])
    assert data["visible"] == [True, False, False, False, True], data["visible"]
    html = read("static/online.html")
    assert 'id="gifFramesSelect"' in html and 'id="gifDelaySelect"' in html
    assert "const on = outputFormat === 'gif' && outputFormatOptions(selectedModel).includes('gif');" in html
    assert "reqBody.gif_frames = gifFrames;" in html
    css = read("static/css/smart-canvas.css")
    # 184px 的 compact-popover 会把「1500 ms」截成「150 …」⇒ GIF 弹层单独放宽成 3 列
    assert ".gif-control .seg-row { grid-template-columns:repeat(3" in css
    assert ".gif-control .compact-popover { min-width:268px;" in css
    src = read("main.py")
    assert "gif_frames: int = 0" in src and "gif_delay_ms: int = 0" in src
    assert "elif" not in src.split("GIF_FRAME_LIMIT = 9")[0][-40:]
    assert "await asyncio.to_thread(" in src and "retime_gif_file" in src


if __name__ == "__main__":
    test_canvas_payload_clamped_per_model()
    test_online_page_gates_format_by_model()
    test_backend_svg_only_for_grsai_26()
    test_gif_rhythm_params_gated_by_format_and_model()
    print("OK output-format-gpt-only")
