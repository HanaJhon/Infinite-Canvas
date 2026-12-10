"""Nano Banana 3 参数表与官方文档一致性（Gemini API 文档 2026-12-09 抓取）。

官方要点：
- 模型 id：`gemini-nano-banana-3`（Grsai 上叫 `nano-banana-3`）
- 分辨率：1K / 2K / 4K / 8K（8K ≈ 6700 万像素，只有 NB3 有）
- 比例：14 个预设（含 1:4 / 4:1 / 1:8 / 8:1）
- 每个比例每档都是**写死的像素值**，跟 2 系那张表不是同一组数

跑法：./python/python.exe tests/test_nano_banana_3_spec.py
"""
import io
import json
import os
import re
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# 官方 Preset output sizes（1K / 2K / 4K / 8K）
OFFICIAL = {
    "1:1": ["1024x1024", "2048x2048", "4096x4096", "8192x8192"],
    "16:9": ["1344x756", "2720x1530", "5440x3060", "10880x6120"],
    "9:16": ["756x1344", "1530x2720", "3060x5440", "6120x10880"],
    "4:3": ["1152x864", "2336x1752", "4672x3504", "9344x7008"],
    "3:4": ["864x1152", "1752x2336", "3504x4672", "7008x9344"],
    "3:2": ["1248x832", "2496x1664", "4992x3328", "9984x6656"],
    "2:3": ["832x1248", "1664x2496", "3328x4992", "6656x9984"],
    "5:4": ["1120x895", "2272x1817", "4544x3634", "9088x7268"],
    "4:5": ["895x1120", "1817x2272", "3634x4544", "7268x9088"],
    "21:9": ["1493x640", "3061x1312", "6122x2624", "12244x5248"],
    "1:4": ["512x2048", "1024x4096", "2048x8192", "4096x16384"],
    "4:1": ["2048x512", "4096x1024", "8192x2048", "16384x4096"],
    "1:8": ["352x2816", "704x5632", "1408x11264", "2816x22528"],
    "8:1": ["2816x352", "5632x704", "11264x1408", "22528x2816"],
}

NODE_HARNESS = r"""
const fs = require('fs');
const src = fs.readFileSync(process.argv[2], 'utf8');

function grabDecl(kind, name) {
  const start = src.indexOf(kind + ' ' + name);
  if (start < 0) throw new Error('missing ' + name);
  let depth = 0, i = src.indexOf('{', start);
  const from = i;
  for (; i < src.length; i++) {
    const c = src[i];
    if (c === '{' || c === '[') depth++;
    else if (c === '}' || c === ']') { depth--; if (depth === 0) { i++; break; } }
  }
  return src.slice(start, i);
}
function grabFunc(name) {
  const start = src.indexOf('function ' + name + '(');
  if (start < 0) throw new Error('missing fn ' + name);
  let depth = 0, i = src.indexOf('{', start);
  for (; i < src.length; i++) {
    const c = src[i];
    if (c === '{') depth++;
    else if (c === '}') { depth--; if (depth === 0) { i++; break; } }
  }
  return src.slice(start, i);
}

const parts = [
  grabDecl('const', 'API_RATIO_VALUES'),
  grabDecl('const', 'NANO_BANANA_SIZES'),
  grabDecl('const', 'NANO_BANANA_EXTREME_SIZES'),
  grabDecl('const', 'NANO_BANANA_3_SIZES'),
].join('\n')
  + '\n' + grabFunc('isNanoBananaAutoRatioModel')
  + '\n' + grabFunc('isNanoBanana2SeriesModel')
  + '\n' + grabFunc('isNanoBanana3Model')
  + '\n' + grabFunc('isGeminiImageModel')
  + '\n' + grabFunc('nanoBananaFamilySize');

const mod = { exports: {} };
new Function('module', parts + '\nmodule.exports = {NANO_BANANA_3_SIZES, nanoBananaFamilySize, isNanoBanana3Model};')(mod);

const table = {};
for (const k of Object.keys(mod.exports.NANO_BANANA_3_SIZES)) table[k] = mod.exports.NANO_BANANA_3_SIZES[k];
const NB3 = 'nano-banana-3';
const out = {
  table,
  eightK: mod.exports.nanoBananaFamilySize('wide', '8k', NB3),
  sixteenNine1k: mod.exports.nanoBananaFamilySize('wide', '1k', NB3),
  nano2EightK: mod.exports.nanoBananaFamilySize('wide', '8k', 'nano-banana-2.1'),
  extreme1by8: mod.exports.nanoBananaFamilySize('1:8', '4k', NB3),
  nano2Extreme1by8: mod.exports.nanoBananaFamilySize('1:8', '4k', 'nano-banana-2.1'),
  is3: mod.exports.isNanoBanana3Model(NB3),
  is3Gemini: mod.exports.isNanoBanana3Model('gemini-nano-banana-3'),
  is3Slash: mod.exports.isNanoBanana3Model('nano-banana/nano-banana-3'),
  is3OnNano2: mod.exports.isNanoBanana3Model('nano-banana-2.1'),
};
console.log(JSON.stringify(out));
"""


def run_node_check():
    path = os.path.join(ROOT, "static", "js", "smart-canvas.js")
    with tempfile.NamedTemporaryFile("w", suffix=".js", delete=False, encoding="utf-8") as fh:
        fh.write(NODE_HARNESS)
        harness = fh.name
    try:
        res = subprocess.run(
            ["node", harness, path], capture_output=True, text=True, encoding="utf-8"
        )
    finally:
        os.unlink(harness)
    assert res.returncode == 0, res.stderr
    return json.loads(res.stdout.strip().splitlines()[-1])


def check_provider_resolution():
    """拆分只带模型时，必须落到 image_models 里真的有这个模型的通道。"""
    import sys
    sys.path.insert(0, ROOT)
    import main as app
    providers = [
        {"id": "ep_gem", "name": "AizzzGemini", "enabled": True,
         "image_models": ["gemini-3-pro-image-preview"], "protocol": "gemini"},
        {"id": "ep_grsai", "name": "Grsai", "enabled": True,
         "image_models": ["nano-banana-3", "nano-banana-2.1"], "protocol": "openai"},
    ]
    real = app.load_api_providers
    app.load_api_providers = lambda: [dict(p) for p in providers]
    try:
        assert app.resolve_image_provider_id_for_model("nano-banana-3", "") == "ep_grsai"
        assert app.resolve_image_provider_id_for_model("nano-banana-3", "ep_gem") == "ep_grsai"
        assert app.resolve_image_provider_id_for_model("gemini-3-pro-image-preview", "") == "ep_gem"
        assert app.resolve_image_provider_id_for_model("unknown-model", "ep_gem") == "ep_gem"
    finally:
        app.load_api_providers = real


def main():
    check_provider_resolution()
    out = run_node_check()

    # 1) 表与官方逐格一致（两处副本：画布 + 在线生图）
    assert out["table"] == OFFICIAL, out["table"]
    online = io.open(os.path.join(ROOT, "static", "online.html"), encoding="utf-8").read()
    nb3_start = online.index("ONLINE_NANO3_SIZES")
    nb3_block = online[nb3_start:online.index("};", nb3_start)]
    for ratio, tiers in OFFICIAL.items():
        m = re.search(r"'%s'\s*:\s*\[([^\]]+)\]" % re.escape(ratio), nb3_block)
        assert m, "online.html 缺少 %s 的官方尺寸表" % ratio
        assert re.findall(r"\d+x\d+", m.group(1)) == tiers, "online.html 的 %s 与官方不一致" % ratio

    # 2) 8K 只属于 NB3
    assert out["eightK"] == "10880x6120", out["eightK"]
    assert out["sixteenNine1k"] == "1344x756", out["sixteenNine1k"]
    assert out["nano2EightK"] == "5504x3072", out["nano2EightK"]  # 2 系没有 8K，落到 4K 档

    # 3) 极端比例：NB3 也能用 1:4/4:1/1:8/8:1
    assert out["extreme1by8"] == "1408x11264", out["extreme1by8"]
    assert out["nano2Extreme1by8"] == "1536x12288", out["nano2Extreme1by8"]

    # 4) 模型识别：带 "/" 的通道名不算
    assert out["is3"] and out["is3Gemini"]
    assert not out["is3Slash"] and not out["is3OnNano2"]

    # 5) 后端：8K 门控 + 比例白名单
    sys.path.insert(0, ROOT)
    import main as backend

    assert backend.is_nano_banana_3_model("nano-banana-3")
    assert backend.is_nano_banana_3_model("gemini-nano-banana-3")
    assert not backend.is_nano_banana_3_model("nano-banana-2.1")
    assert not backend.is_nano_banana_3_model("nano-banana/nano-banana-3")
    assert backend.grsai_image_size("8k", "", "nano-banana-3") == "8K"
    assert backend.grsai_image_size("8k", "", "nano-banana-2.1") == "4K"
    # 8K 按通道关：Grsai 渠道没 8K（渠道公告），其他通道按官方保留
    grsai = {"id": "grsai", "name": "Grsai", "base_url": "https://grsai.dakka.com.cn"}
    assert backend.provider_is_grsai_channel(grsai)
    assert backend.grsai_image_size("8k", "", "nano-banana-3", grsai) == "4K"
    assert backend.grsai_image_size("8k", "", "nano-banana-3", {"name": "官方", "base_url": "https://generativelanguage.googleapis.com"}) == "8K"
    assert backend.grsai_thinking_level("nano-banana-3") == "high"
    assert backend.grsai_thinking_level("nano-banana-2.1") == ""
    assert backend.grsai_aspect_ratio("1:8", "", "nano-banana-3") == "1:8"
    assert backend.grsai_aspect_ratio("1:8", "", "nano-banana-pro") != "1:8"

    # 6) 两个前端的 8K 选项都只对 NB3 放开
    canvas = io.open(os.path.join(ROOT, "static", "js", "smart-canvas.js"), encoding="utf-8").read()
    assert "nanoBanana3Has8k()" in canvas and "providerIsGrsaiChannel" in canvas
    # NB3 只开放「背景=透明」这一行，拆分图层入口也放给 NB3
    assert "const nb3Only = isNanoBanana3Model(runSettings?.model);" in canvas
    # 项目里的 GPT 式「拆分图层」门禁保持原样；NB3 走独立的官方图层拆分链路
    assert "if(isNanoBanana3Model(settings.model)) return true;" not in canvas
    assert "/api/nano-banana-3/split-layers" in canvas
    online_page = io.open(os.path.join(ROOT, "static", "online.html"), encoding="utf-8").read()
    assert 'id="splitSubjectBtn"' in online_page and '/api/nano-banana-3/split-layers' in online_page
    assert 'function syncOnlineSplitBtn' in online_page and 'onlineFirstRefImage' in online_page
    # 只在「nano-banana-3 + 有参考图」时出现；模型/参考图变化都要重判
    assert "onlineIsNano3Model(selectedModel) && !!onlineFirstRefImage()" in online_page
    assert 'try { syncOnlineSplitBtn(); } catch(e) {}' in online_page
    # NB3 在在线页也要能看到「格式/背景」：格式固定 PNG（只读档位），背景=透明走提示词
    assert "if(onlineIsNano3Model(name)) return ['png'];" in online_page
    assert 'id="nb3BgField"' in online_page and 'nb3Background' in online_page
    assert "背景必须透明（PNG，无任何背景）。" in online_page
    assert "outputFormat = options.includes('auto') ? 'auto' : options[0];" in online_page
    # 顶部菜单不再挂 NB3 入口，只在运行按钮左边留「主体拆分」
    assert "key:'nb3SplitLayers'" not in canvas
    i18n_src = io.open(os.path.join(ROOT, "static", "js", "i18n", "smart-canvas.js"), encoding="utf-8").read()
    assert '"smart.nb3SplitLayers": { zh: "主体拆分"' in i18n_src
    nb3_prompt = getattr(backend, "NB3_LAYER_SPLIT_PROMPT", "")
    # 2026-12-10 实测：同一通道上自然语言一句话能出多层，分条命令式反而失败
    assert nb3_prompt == "帮我把该图片里面的主要对象单独拆分出来，并且透明背景。"
    assert "prompt: ''," in canvas
    # 拆分为图层贴在运行按钮左边，只在 NB3 + 带图节点时出现
    page = io.open(os.path.join(ROOT, "static", "smart-canvas.html"), encoding="utf-8").read()
    assert page.index('id="nb3SplitBtn"') < page.index('id="runBtn"')
    assert "function syncNb3SplitButton" in canvas and "nb3SplitBtn.disabled = !visible" in canvas
    # 换模型/换通道后要立刻刷新按钮，否则选完 nano-banana-3 还是看不到它
    assert "try { syncNb3SplitButton(selectedNode()); } catch(e) {}" in canvas
    css = io.open(os.path.join(ROOT, "static", "css", "smart-canvas.css"), encoding="utf-8").read()
    assert ".nb3-split-btn" in css, "拆分请求不应再带输入框里的旧提示词"

    # 8) syncNb3SplitButton 不能引用未声明的 runSettings（2026-12-10 事故：输入栏整块消失）
    import subprocess
    probe = os.path.join(ROOT, "output", "_btn_probe.js")
    js_src = canvas[canvas.index("function syncNb3SplitButton"):canvas.index("function mergeSmartNode")]
    io.open(probe, "w", encoding="utf-8").write(
        "const settings={model:'nano-banana-3'};"
        "const isNanoBanana3Model=m=>/nano-banana-3/i.test(String(m||''));"
        "const selectedNode=()=>({id:'a',images:[{url:'/assets/x.png'}]});"
        "const nb3SplitBtn={style:{},dataset:{},disabled:false};"
        + js_src + "syncNb3SplitButton(selectedNode());"
        "if(nb3SplitBtn.style.display!=='inline-flex') throw new Error('display');"
        "console.log('ok');"
    )
    node_bin = "node"
    res = subprocess.run([node_bin, probe], capture_output=True, text=True, cwd=ROOT)
    assert res.returncode == 0 and "ok" in (res.stdout or ""), res.stderr[-400:]
    os.remove(probe)

    # 7) 图层拆分接口：一次请求要把上游返回的每一层都吐出来（背景 + 透明前景）
    import asyncio

    async def fake_generate(prompt, size, quality, model, reference_images=None, provider_id="", resolution="", advanced=None, **kw):
        assert "拆分" in prompt, prompt
        assert advanced.get("background") == "transparent", advanced
        raw = {"data": {"result": {"images": ["https://x/bg.png", "https://x/l1.png", "https://x/l2.png"]}}}
        return {"type": "url", "value": "https://x/bg.png"}, raw

    original = backend.generate_ai_image
    backend.generate_ai_image = fake_generate
    try:
        req = backend.NanoBanana3SplitLayersRequest(image_url="https://x/src.png", model="nano-banana-3")
        out = asyncio.run(backend.nano_banana_3_split_layers(req))
        assert out["images"] == ["https://x/bg.png", "https://x/l1.png", "https://x/l2.png"], out
        assert out["background"] == "https://x/bg.png" and out["layers"] == ["https://x/l1.png", "https://x/l2.png"]
        try:
            asyncio.run(backend.nano_banana_3_split_layers(
                backend.NanoBanana3SplitLayersRequest(image_url="https://x/src.png", model="nano-banana-2.1")))
            raise AssertionError("非 NB3 模型应该被拒绝")
        except backend.HTTPException as exc:
            assert exc.status_code == 400
        # 上游把链接放在字符串数组里（真实 Grsai/中转结构）也要逐层捞出
        raw = {"data": {"result": {"images": ["https://x/bg.png", "https://x/a.png"]}}, "extra": "noise"}
        got = backend.nano_banana_3_collect_image_urls(raw)
        assert got == ["https://x/bg.png", "https://x/a.png"], got
    finally:
        backend.generate_ai_image = original

    # 8) 菜单标签走 i18n，不能把 key 直接画到按钮上
    i18n = io.open(os.path.join(ROOT, "static", "js", "i18n", "smart-canvas.js"), encoding="utf-8").read()
    assert '"smart.nb3SplitLayers"' in i18n, "缺少 smart.nb3SplitLayers 的中英文案"
    assert "onlineNano3Has8k(model) ? ['1k', '2k', '4k', '8k']" in online
    # 默认模型就是 NB3 时，分辨率行也要随之重画（renderProviderControls 直接改 selectedModel）
    assert "if(typeof renderResRows === 'function') renderResRows();" in online

    print("OK nano-banana-3-spec")


if __name__ == "__main__":
    main()
