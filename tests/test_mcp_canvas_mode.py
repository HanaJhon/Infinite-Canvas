"""MCP 画布模式（?mcp=1）的接线检查。

守住「agent 出图后自动打开的画布页要隐藏小抽AI」这条需求的三处接线：
  1. canvas_mcp.py 生成的 URL 带 mcp=1；
  2. smart-canvas.js 读到 mcp=1 时给 html/body 加 is-mcp 类；
  3. smart-canvas.css 用 .is-mcp 隐藏 agent-panel / agent-toggle / #xvai-entry。
任何一处被改掉，这里就会失败。纯文本断言，不依赖浏览器。
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)


def read(rel: str) -> str:
    with open(os.path.join(ROOT, rel), encoding="utf-8") as fh:
        return fh.read()


def test_mcp_url_carries_flag():
    import tools.canvas_mcp as mcp

    url = mcp._open_canvas_url("abc123")
    assert "mcp=1" in url and "id=abc123" in url, url
    assert "/static/smart-canvas.html" in url, url
    # 没有 canvas_id 时退回画布列表页，别开一张空画布
    assert mcp._open_canvas_url("").endswith("/static/canvas-list.html"), mcp._open_canvas_url("")


def test_js_adds_is_mcp_class():
    js = read("static/js/smart-canvas.js")
    assert "params.get('mcp') === '1'" in js, "smart-canvas.js 没读 mcp 参数"
    assert "is-mcp" in js, "smart-canvas.js 没加 is-mcp 类"


def test_css_hides_xvai_surfaces():
    css = read("static/css/smart-canvas.css")
    for selector in (".is-mcp .agent-panel", ".is-mcp .agent-toggle", ".is-mcp #xvai-entry"):
        assert selector in css, selector


def main() -> int:
    test_mcp_url_carries_flag()
    test_js_adds_is_mcp_class()
    test_css_hides_xvai_surfaces()
    print("OK mcp-canvas-mode")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
