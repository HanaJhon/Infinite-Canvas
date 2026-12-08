# -*- coding: utf-8 -*-
"""质量档位与 alasano/gpt-image-playground 的 src/lib/models.ts 保持一致。

那里声明：2.5 系与 2.6 系（flare / sunburst 都一样）接受 xhigh、max；
gpt-image-2 不接受扩展档。画布与在线生图必须同一套结论。
"""
import io
import os
import re

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def read(rel):
    with io.open(os.path.join(ROOT, rel), encoding="utf-8") as fh:
        return fh.read()


def test_canvas_quality_table():
    src = read("static/js/smart-canvas.js")
    block = src[src.index("const GPT_IMAGE_QUALITY_OPTIONS = {"):]
    block = block[:block.index("};") + 2]
    entries = dict(re.findall(r"'([^']+)':\s*\[([^\]]*)\]", block))
    for name in ("gpt-image-2.5-flare", "gpt-image-2.5-sunburst",
                 "gpt-image-2.6-flare", "gpt-image-2.6-sunburst"):
        tiers = [t.strip().strip("'") for t in entries[name].split(",")]
        assert tiers == ["auto", "low", "medium", "high", "xhigh", "max"], f"{name} 档位不全：{tiers}"
    base = [t.strip().strip("'") for t in entries["gpt-image-2"].split(",")]
    assert base == ["auto"], f"基础款不该有扩展档：{base}"
    vip = [t.strip().strip("'") for t in entries["gpt-image-2-vip"].split(",")]
    assert vip == ["auto", "low", "medium", "high"], f"-vip 保持四档：{vip}"


def test_online_quality_family_rule():
    src = read("static/online.html")
    assert "function onlineQualityOptions(model)" in src
    assert r"if(/^gpt-image-2\.[56]/.test(name)) return ['auto','low','medium','high','xhigh','max'];" in src
    # 选项里真的有两档，且由 updateAdaptivePanel 按型号隐藏
    assert '<option value="xhigh">XHIGH</option>' in src
    assert '<option value="max">MAX</option>' in src
    assert "const qOpts = onlineQualityOptions(selectedModel);" in src
    assert "if(!qOpts.includes(quality)) quality = 'auto';" in src


def test_format_field_spans_last_row():
    """输出格式整行放在最后：否则质量/数量会挤出一个空格子（用户截图看到的那块）。"""
    src = read("static/online.html")
    assert ".size-row > #formatField { grid-column:1/-1; }" in src
    extras = src[src.index('id="adaptiveExtras"'):]
    extras = extras[:extras.index("</div>", extras.index('id="countField"')) ]
    assert extras.index('id="countField"') < extras.index('id="formatField"')


if __name__ == "__main__":
    test_canvas_quality_table()
    test_online_quality_family_rule()
    test_format_field_spans_last_row()
    print("OK quality-tiers")
