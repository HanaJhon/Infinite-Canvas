"""所有账号都能拿到自己的 MCP 接入信息（不再只给管理员）。

只做源码级约定检查：`/api/mcp/info` 后端本来就按调用者返回 url_with_token，
前端必须给每个账号一个入口，且不能把令牌写死或共用同一份。
"""

import io
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def read(rel):
    with io.open(os.path.join(ROOT, rel), encoding="utf-8") as fh:
        return fh.read()


def test_member_entry_exists():
    html = read("static/index.html")
    # 「我的」页 + 账号弹层 两个入口都要有（竖屏/桌面各一个）
    assert 'id="mhomeRowMcp"' in html, "我的页缺少 MCP 接入行"
    assert 'id="accPopMcp"' in html, "账号弹层缺少 MCP 接入按钮"
    assert "openMcpSheet()" in html
    # 走的是按账号返回的接口，而不是写死的常量
    assert "fetch('/api/mcp/info'" in html
    assert "url_with_token" in html
    # 弹层包含复制能力
    assert "copyMcpSheet" in html
    # 曾经把 API 设置整页藏起来的做法仍只针对管理员，但 MCP 入口不能被同样的开关挡掉
    assert "accPopApi').style.display = isAdmin ? '' : 'none'" in html.replace('"', "'")
    assert "accPopMcp').style.display" not in html


def test_no_shared_token_in_frontend():
    for rel in ("static/index.html", "static/js/api-settings.js", "static/js/smart-canvas.js"):
        text = read(rel)
        for bad in ("ic_session=SHARE", "MCP_TOKEN =", "mcp_token = 'sk-"):
            assert bad not in text, f"{rel} 疑似写死共享令牌"


def test_settings_card_merged_into_sheet():
    """API 设置页不再重复一份 MCP 卡片；管理员开关搬进弹层，按 can_manage 显示。"""
    settings_html = read("static/api-settings.html")
    assert "mcpAccessCard" not in settings_html, "API 设置页仍保留 MCP 卡片"
    assert "mcpRemoteToggle" not in settings_html
    settings_js = read("static/js/api-settings.js")
    assert "loadMcpAccess" not in settings_js, "API 设置的 MCP 逻辑没删干净"
    index = read("static/index.html")
    assert 'id="mcpSheetToggle"' in index
    assert "info.can_manage" in index
    main = read("main.py")
    assert '"can_manage"' in main, "/api/mcp/info 必须回 can_manage，否则开关对谁都不显示"


if __name__ == "__main__":
    test_member_entry_exists()
    test_no_shared_token_in_frontend()
    print("OK mcp-member-access")
