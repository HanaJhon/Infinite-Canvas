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

    # 8) 第二轮：悬停控制件 / 撤销恢复 / 单层提示词 / 图层展开（2026-12-14）
    require("function splitNodeChromeHtml(" in js, "缺悬停控制件（移动 + 撤销/恢复/删除）")
    require("done ? 'expand' : 'run'" in js, "完成态按钮没切到「图层展开」")
    require("smart.splitNodeExpand" in js, "展开按钮缺 i18n 键引用")
    require("function performRedo(" in js, "缺 redo 实现")
    require("const redoStack = [];" in js, "缺 redo 栈")
    require("function splitNodeLayerGenerate(" in js, "缺单层图生图")
    require("function splitNodeExpandLayers(" in js, "缺图层展开（铺到画布）")
    require("function splitNodeSyncLayerUi(" in js, "缺单层提示词条的按需同步")
    # 卡片本体不能有上下栏
    # 卡片宽高比 = 图片宽高比，图片必须铺满卡片（2026-12-14 老板：没有占满整个卡片）
    require("function splitNodeCardRatio(" in js, "缺卡片宽高比来源")
    require("const ratio = splitNodeCardRatio(node);" in js, "imageLayout 没按图片比例算卡片高度")
    require("const SPLIT_NODE_MIN_HEIGHT = 120;" in js, "缺卡片最小高度")
    require("node.splitSourceRatio = ratio;" in js, "未拆分状态没记录源图比例")
    require(".split-smart-node .node-head, .split-smart-node .node-hint { display: none !important; }" in css,
            "卡片仍有 head/hint 上下栏")
    require("background: transparent;" in css and ".image-node.split-smart-node" in css, "卡片仍有白底")
    # 选中图层：柔和静态描边（2026-12-15 老板：循环光效太强，改柔和；图层只允许选中不允许变换）
    require("split-node-edge-glow" in js, "图层没渲染轮廓光晕容器")
    require('class="split-node-edge"' in js, "图层没渲染轮廓描边")
    require("-webkit-mask-image:url(" in js and "mask-image:url(" in js, "轮廓描边没用图层 alpha 当剪影")
    require(".split-node-layer.sel { outline: none; }" in css, "选中图层仍有矩形 outline")
    require(".split-node-layer.text.sel { outline:" in css, "文字图层丢了选中框")
    require("@keyframes split-node-edge-run" not in css and "animation: split-node-edge-run" not in css,
            "轮廓描边还在循环动画（老板要柔和静态）")
    require("rgba(59, 130, 246, .28)" in css, "选中描边不是柔和单色")
    require(".split-node-layer.sel .split-node-edge-glow { opacity: 1; }" in css, "只有选中图层才该亮起轮廓")
    require("mask-size: 100% 100%;" in css, "轮廓剪影没跟图层对齐")
    for key in ["splitNodeExpand", "splitNodeMove", "splitNodeUndo", "splitNodeRedo",
                "splitLayerPromptPh", "splitLayerRun", "splitLayerEdit", "splitLayerGenerating",
                "splitNodeExpanded", "toastRedone"]:
        require('"smart.%s": { zh: ' % key in i18n, "缺 i18n 键 smart.%s" % key)

    # 10) 2026-12-15 追加：图层只允许选中（无变换控件）+ 跟随光标预览窗 + 点外部取消选中
    # 只断言节点卡片渲染函数里没有手柄（完整面板 splitLayersRenderBoard 里的手柄是另一套，保留）
    node_board_fn = js[js.index("function splitNodeBoardHtml("):js.index("function splitNodeFitBoard(")]
    require("data-split-handle" not in node_board_fn, "节点卡片图层仍在渲染变换手柄")
    require("data-split-card-resize=" in js, "卡片等比缩放热区被误删")
    require(".split-node-handle {" in css and "display: none" in css, "图层变换手柄样式没禁用")
    require("function splitNodeGetHoverPreview(" in js and "split-node-hover-preview" in css,
            "缺跟随光标的图层预览悬浮窗")
    require("pointer-events: none" in css and ".split-node-hover-preview" in css, "预览窗没设 pointer-events:none")
    require("function splitNodeShowHoverPreview(" in js and "function splitNodeHideHoverPreview(" in js,
            "缺预览窗显示/隐藏逻辑")
    require("cardEl?.addEventListener('pointerleave'" in js, "光标离开卡片没隐藏预览窗")
    require("splitNodeSelection.clear()" in js, "点卡片以外没清图层选中态")

    # 9) 2026-12-15：右上角三件套 / 拆分前后区分 / 完成态只留居中「图层展开」/ 上传节点式提示词栏 / 顶部功能区
    require("function splitNodeToolbarHtml(" in js, "缺顶部功能区（图3）")
    require('data-split-node-toolbar="1"' in js, "顶部功能区缺标识")
    require("${isSplit ? splitNodeToolbarHtml(node) : smartNodeToolbarHtml(node)}" in js, "节点根元素没挂拆分节点功能区")
    require("function runSplitNodeToolbarAction(" in js, "缺拆分节点功能区动作分发")
    require("if(node.type === 'smart-split'){" in js, "runSmartNodeToolbarAction 没接拆分节点")
    require("function splitNodeCompositeCanvas(" in js, "缺拆分合成 canvas（预览/下载/发送用）")
    require("function splitNodeStateBadgeHtml(" in js, "缺拆分前/后状态徽标")
    require("split-node-state-badge" in js and ".split-node-state-badge" in css, "缺状态徽标样式")
    require("split-node-done" in js and ".split-smart-node.split-node-done" in css, "缺拆分完成态区分类")
    require("split-node-pending" in js and ".split-smart-node:not(.split-node-done)" in css, "缺拆分未完成态区分类")
    require("split-node-bar${done ? ' is-done' : ''}" in js, "完成态胶囊没加 is-done")
    require(".split-smart-node .split-node-bar.is-done" in css, "完成态胶囊没去掉外框")
    require("${done ? '' : `<button class=\"split-node-step\"" in js, "完成态胶囊仍显示层数步进")
    require(".split-card-tools { position:absolute; right:10px; top:10px;" in css, "撤销/恢复/删除没挪到右上角")
    # 2026-12-15 追加：底部输入栏不再自建，直接复用画布现成的 composer（图2）
    require("node.type === 'smart-split'" in js and "|| node?.type === 'smart-split'" in js,
            "smart-split 没纳入 isSmartRunnableNode，composer 打不开")
    require("node.type === 'smart-split'){" in js and "splitNodeLayerGenerate(node, layer, prompt)" in js,
            "运行按钮没接拆分层的图生图替换")
    require("subject.type === 'smart-split'){" in js and "splitLayerDrafts" in js,
            "composer 草稿没按拆分层隔离")
    require("node.type === 'smart-split'){\n        const selId" in js, "composer 参考图没绑定选中层")
    require(".split-node-state-badge" in css and "opacity:0" in css
            and ".split-smart-node:hover .split-node-state-badge" in css,
            "状态徽标没有默认隐藏、悬停/选中才显示")
    for key in ["splitNodeDoneStatus", "splitNodePendingStatus"]:
        require('"smart.%s": { zh: ' % key in i18n, "缺 i18n 键 smart.%s" % key)

    print("OK split-node-spec")


if __name__ == "__main__":
    main()
