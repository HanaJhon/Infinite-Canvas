# -*- coding: utf-8 -*-
"""GPT Image 自定义尺寸实时校验：16 的倍数 / 单边 ≤3840 / 长边比 ≤3:1 / 65.5 万–829 万像素。"""
import io
import json
import os
import subprocess

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def read(path):
    return io.open(os.path.join(ROOT, path), encoding="utf-8", newline="").read()


def canvas_block():
    src = read("static/js/smart-canvas.js")
    start = src.index("const GPT_CUSTOM_SIZE_STEP = 16;")
    end = src.index("function gptCustomSizeHintHtml(")
    return src[start:end]


def test_rules():
    stub = """
const tr = k => k;
const cases = [[1024,1024],[1000,1024],[3072,2048],[3840,1280],[4096,1024],[3072,512],[512,512],[8000,2000],[0,1024]];
console.log(JSON.stringify(cases.map(([w,h]) => [w, h, gptCustomSizeIssue(w,h)])));
"""
    out = subprocess.run(["node", "-e", canvas_block() + stub], capture_output=True,
                         text=True, encoding="utf-8", errors="replace", cwd=ROOT)
    assert out.returncode == 0, out.stderr
    got = {f"{w}x{h}": issue for w, h, issue in json.loads(out.stdout)}
    assert got["1024x1024"] == ""                      # 标准 1K
    assert got["1000x1024"] == "smart.sizeStep16"      # 不是 16 的倍数
    assert got["3072x2048"] == ""                      # 官方 3:2 2K 预设
    assert got["3840x1280"] == ""                      # 3:1 边界、像素刚好 4.9M
    assert got["4096x1024"] == "smart.sizeMaxSide"     # 4096 超单边（单边先于比例判断）
    assert got["3072x512"] == "smart.sizeAspect3"      # 6:1
    assert got["512x512"] == "smart.sizeTooSmall"      # 26 万像素
    assert got["8000x2000"] == "smart.sizeMaxSide"     # 单边 8000
    assert got["0x1024"] == ""                         # 没填完不报错


def test_wiring():
    canvas = read("static/js/smart-canvas.js")
    assert "${gptCustomSizeHintHtml(prefix)}" in canvas
    assert "if(issue){ toast(issue); return; }" in canvas

    online = read("static/online.html")
    assert 'id="customSizeHint"' in online
    assert "function onlineCustomSizeIssue(" in online
    assert "syncCustomSizeHint();" in online
    assert "if(issue){ syncCustomSizeHint(); alert(issue); return; }" in online
    for key in ("online.sizeStep16", "online.sizeMaxSide", "online.sizeAspect3",
                "online.sizeTooSmall", "online.sizeTooLarge", "online.sizeRule"):
        assert key in read("static/js/i18n/studio.js"), key
    css = read("static/css/smart-canvas.css")
    assert ".size-custom-hint.bad" in css


if __name__ == "__main__":
    test_rules()
    test_wiring()
    print("OK custom-size-validation")
