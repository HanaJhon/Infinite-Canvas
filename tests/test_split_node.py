#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""拆分图层节点（smart-split）静态契约测试。

2026-12-14 老板把「拆分图层」从工具栏弹窗改成画布节点：
  · 节点里只有来源图 + 底部浮动条（层数 + 开始拆分），完成态画合并图；
  · 没接带图片的节点 ⇒ 按钮置灰；
  · 双击（仅完成态）展开完整面板，记录与侧栏照旧。
这些是「改了前端但页面没生效/忘了接线」最容易漏的点，用断言把它们钉住。
"""
import io
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
JS = os.path.join(ROOT, "static", "js", "smart-canvas.js")
HTML = os.path.join(ROOT, "static", "smart-canvas.html")
CSS = os.path.join(ROOT, "static", "css", "smart-canvas.css")
I18N = os.path.join(ROOT, "static", "js", "i18n", "smart-canvas.js")


def read(path):
    return io.open(path, encoding="utf-8").read()


def require(cond, message):
    if not cond:
        print("FAIL:", message)
        sys.exit(1)


def main():
    js = read(JS)
    html = read(HTML)
    css = read(CSS)
    i18n = read(I18N)

    # 1) 创建菜单入口
    require('data-create-type="split"' in html, "创建菜单缺『拆分图层』卡片")
    require("type === 'split') created = createSplitNode(" in js, "createNodeFromMenu 缺 split 分支")

    # 2) 节点类型接线
    require("node.type === 'smart-split') return splitNodeBodyHtml(node)" in js, "nodeBodyHtml 缺 smart-split 分支")
    require("node?.type === 'smart-split'" in js, "imageLayout 缺 smart-split 尺寸分支")
    require("${isSplit ? 'split-smart-node' : ''}" in js, "节点根元素缺 split-smart-node 类")
    require("${isSplit ? splitNodeBarHtml(node) : ''}" in js, "节点缺底部浮动条")
    require("${isSplit ? '' : '<div class=\"node-port port-out\"" in js, "拆分节点应只有输入端口")

    # 3) 交互
    require("function bindSplitNodeControls(" in js, "缺 bindSplitNodeControls")
    require("if(nodeForControls?.type === 'smart-split') bindSplitNodeControls(" in js, "bindNodeEvents 没挂拆分节点")
    require("openSplitNodeLayerEditor(node)" in js, "双击没接完整面板")
    require("if(node.splitStatus !== 'done') return;" in js, "非完成态不该允许展开面板")
    require("split['/api/split-layers-tasks']" not in js, "sanity")
    require("fetch('/api/split-layers-tasks'" in js, "缺拆分层任务提交")
    require("engine:'nb3'" in js, "节点拆分应走 nb3 一次出多层")

    # 4) 面板 <-> 节点
    require("splitNodeSyncFromPanel();" in js, "关窗没有把结果写回节点")
    require("splitLayersCompositeTo(ctx, cw, ch, '')" in js, "合并图没复用面板合成实现")

    # 5) 不可用/加载/完成三态样式
    for cls in [".split-node-bar", ".split-node-run:disabled", ".split-node-skeleton",
                ".split-node-spinner", ".split-node-merged-canvas", ".split-node-empty-title"]:
        require(cls in css, "缺样式 %s" % cls)

    # 6) 卡片模板 / 等比缩放 / 图层变换控件（2026-12-14 老板反馈后加的）
    for cls in [".split-card-resize", ".split-node-handle", ".split-node-layer.sel"]:
        require(cls in css, "卡片样式缺 %s" % cls)
    require("function splitNodeResizeHandlesHtml(" in js, "缺卡片缩放热区")
    require("${isSplit ? splitNodeResizeHandlesHtml() : ''}" in js, "节点根元素没挂缩放热区")
    require("if(node.type === 'smart-split' && resizeState.startW > 0 && resizeState.startH > 0){" in js, "缺拆分卡片等比缩放分支")
    require("splitNodeFitBoard(el, node);" in js, "卡片缩放后没重算画板 fit")
    require("async function splitNodeMeasureLayers(" in js, "图层内容盒测量未异步化")
    require("layer.bbox = [ab.x, ab.y, ab.w, ab.h];" in js, "测量完没回写 bbox/box")
    require("splitNodeBindBoard(boardEl, node);" in js, "完成态没绑定图层拖拽/变换")
    require("function splitNodeHitLayer(" in js, "缺图层命中测试")
    require("splitLayersLayerForStorage(" in js, "存储前没剥 _alpha 掩膜")

    # 7) 文案（中英都要有，漏 en 会在英文界面露中文 key）
    keys = ["splitNodeTitle", "splitNodeCardSub", "splitNodeHint", "splitNodeStart",
            "splitNodeLayers", "splitNodeLess", "splitNodeMore", "splitNodeNeedInput",
            "splitNodeNeedInputSub", "splitNodeDoneHint"]
    for key in keys:
        needle = '"smart.%s": { zh: ' % key
        require(needle in i18n, "缺 i18n 键 smart.%s" % key)
    require('zh: "{count} 层"' in i18n and 'en: "{count} layers"' in i18n, "层数文案缺 {count} 占位")

    print("OK split-node-spec")


if __name__ == "__main__":
    main()
