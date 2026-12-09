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
import sys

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
  ['gpt-image-2', 'webp', '', 'webp'],       // 基础款也认 png/jpeg/webp（压缩质量靠它）
  ['gpt-image-2', 'gif', '', ''],            // 基础款不认 gif
  ['gpt-image-2.6-flare', 'gif', '', 'gif'],
  ['gpt-image-2.6-flare', 'svg', '', 'svg'],   // 2.6 系 gif 与 svg 都有
  ['gpt-image-2.6-sunburst', 'svg', '', 'svg'],
  ['gpt-image-2.5-sunburst', 'jpeg', '', 'jpeg'],
  ['gpt-image-2.5-sunburst', 'gif', '', ''],   // 2.5 系 gif/svg 都不认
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


def backend_advanced_block():
    """抠出后端高级参数那一段（常量 + 两个函数），在隔离命名空间里直接求值。"""
    src = read("main.py")
    start = src.index("GPT_ADV_BACKGROUNDS = {")
    end = src.index("# GIF 节奏重排", start)
    return src[start:end]


def test_advanced_controls_stay_discoverable():
    """压缩质量对 png/gif 无效，但入口不能凭空消失（用户会以为功能缺失）。"""
    online = read("static/online.html")
    assert "data-caption=\"online.capCompression\"" in online
    assert "chip-caption" in online
    assert "compressionField: isGpt" in online          # 不再按格式整体隐藏
    assert "compSel.disabled = !compOn" in online
    for key in ("online.capQuality", "online.capCount", "online.capFormat",
                "online.capBackground", "online.capModeration",
                "online.capComplexity", "online.capCompression"):
        assert key in read("static/js/i18n/studio.js"), key

    # 格式=自动 时压缩质量必须可用（选值顺手切 JPG），不能被置灰挡死
    assert "fmt === 'jpeg' || fmt === 'webp' || fmt === 'auto'" in online
    assert "!['jpeg','webp'].includes(outputFormat)) setOutputFormat('jpeg')" in online

    canvas = read("static/js/smart-canvas.js")
    # 画布与在线生图的格式清单必须一致（GPT 系 png/jpeg/webp，2.6 系再加 gif/svg）
    assert "const list = ['auto', 'png', 'jpeg', 'webp'];" in canvas
    assert ".format-control .compact-popover { min-width:270px;" in read("static/css/smart-canvas.css")
    assert "' · 仅 JPG/WEBP'" in canvas
    assert " · 选值自动切 JPG" in canvas
    assert "normalizeOutputFormat(settings.outputFormat) === 'auto') settings.outputFormat = 'jpeg'" in canvas
    assert "disabled ? ' disabled' : ''" in canvas
    assert ".adv-row.is-off" in read("static/css/smart-canvas.css")


def test_advanced_params_gated_by_model_and_format():
    """background / moderation / complexity / output_compression：只有 gpt 系认，且要跟格式搭得上。"""
    block = canvas_block()
    script = block + """
const base = {model:'gpt-image-2.6-sunburst'};
const cases = [
  [Object.assign({}, base, {outputFormat:'png', background:'transparent'}), {background:'transparent'}],
  [Object.assign({}, base, {outputFormat:'jpeg', background:'transparent'}), {}],      // jpeg 没有透明通道
  [Object.assign({}, base, {outputFormat:'webp', background:'transparent'}), {background:'transparent'}],
  [Object.assign({}, base, {outputFormat:'png', background:'opaque', moderation:'low'}), {background:'opaque', moderation:'low'}],
  [Object.assign({}, base, {outputFormat:'jpeg', outputCompression:'85'}), {output_compression:85}],
  [Object.assign({}, base, {outputFormat:'webp', outputCompression:'50'}), {output_compression:50}],
  [Object.assign({}, base, {outputFormat:'png', outputCompression:'85'}), {}],         // png 无损，压缩率无意义
  [Object.assign({}, base, {outputFormat:'png', complexity:'high'}), {complexity:'high'}],
  [{model:'gpt-image-2.5-sunburst', outputFormat:'png', complexity:'high'}, {}],        // 只有 2.6 系有 complexity
  [{model:'gpt-image-2', outputFormat:'png', background:'transparent', moderation:'low', complexity:'low'}, {background:'transparent', moderation:'low'}],
  [{model:'nano-banana-pro', outputFormat:'png', background:'transparent', complexity:'high'}, {}],
  [{model:'gemini-3-pro-image', outputFormat:'jpeg', outputCompression:'70'}, {}],
];
const bad = [];
for(const [s, want] of cases){
  const got = gptAdvancedPayload(s);
  const ok = JSON.stringify(Object.entries(got).sort()) === JSON.stringify(Object.entries(want).sort());
  if(!ok) bad.push({model:s.model, fmt:s.outputFormat, got, want});
}
console.log(JSON.stringify({bad}));
if (bad.length) process.exit(1);
"""
    out = subprocess.run(["node", "-e", script], capture_output=True, text=True, cwd=ROOT)
    assert out.returncode == 0, f"画布高级参数夹取失败：{out.stdout}{out.stderr}"
    data = json.loads(out.stdout.strip().splitlines()[-1])
    assert not data["bad"], data["bad"]

    # 后端同一套规矩（前端夹过一遍，后端必须再夹一遍）
    code = ("import re\n"
            "def is_grsai_gpt_image_model_name(model):\n"
            "    name = str(model or '').strip().lower()\n"
            "    return bool(name) and '/' not in name and name.startswith('gpt-image-')\n"
            + backend_advanced_block())
    script = code + """
assert grsai_gpt_advanced_params('gpt-image-2.6-flare', 'jpeg', background='transparent') == {}
assert grsai_gpt_advanced_params('gpt-image-2.6-flare', 'webp', background='transparent') == {'background': 'transparent'}
assert grsai_gpt_advanced_params('gpt-image-2.6-flare', 'png', output_compression=85) == {}
assert grsai_gpt_advanced_params('gpt-image-2.6-flare', 'jpeg', output_compression=85) == {'output_compression': 85}
assert grsai_gpt_advanced_params('gpt-image-2.6-flare', 'jpeg', output_compression=150) == {}
assert grsai_gpt_advanced_params('gpt-image-2.5-sunburst', 'png', complexity='high') == {}
assert grsai_gpt_advanced_params('gpt-image-2.6-sunburst', 'png', complexity='high') == {'complexity': 'high'}
assert grsai_gpt_advanced_params('nano-banana-pro', 'png', background='transparent', moderation='low') == {}
assert grsai_gpt_advanced_params('gemini-3-pro-image', 'jpeg', output_compression=70) == {}
print('backend advanced ok')
"""
    out = subprocess.run([sys.executable, "-c", script], capture_output=True, text=True, cwd=ROOT)
    assert out.returncode == 0, f"后端高级参数夹取失败：{out.stdout}{out.stderr}"

    html = read("static/online.html")
    for fid in ('id="bgSelect"', 'id="moderationSelect"', 'id="complexitySelect"', 'id="compressionSelect"'):
        assert fid in html, fid
    assert "function syncAdvancedFields()" in html
    assert "reqBody.output_compression = Number(outputCompression);" in html
    assert "reqBody.background = background;" in html

    src = read("main.py")
    assert "background: str = \"\"" in src and "output_compression: int = -1" in src
    assert "body.update(grsai_gpt_advanced_params(" in src
    assert "extra_body.update(_adv)" in src
    css = read("static/css/smart-canvas.css")
    assert ".adv-control .seg-row { grid-template-columns:repeat(3" in css


if __name__ == "__main__":
    test_canvas_payload_clamped_per_model()
    test_online_page_gates_format_by_model()
    test_backend_svg_only_for_grsai_26()
    test_gif_rhythm_params_gated_by_format_and_model()
    test_advanced_params_gated_by_model_and_format()
    print("OK output-format-gpt-only")
