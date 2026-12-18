#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""拆分任务轮询不抢整画布交互；点击连线 × 不被框选 mousedown 吞掉。"""
import io
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
JS = os.path.join(ROOT, "static", "js", "smart-canvas.js")


def require(cond, message):
    if not cond:
        print("FAIL:", message)
        sys.exit(1)


def main():
    js = io.open(JS, encoding="utf-8").read()

    poll = js[js.index("function splitNodePoll("):js.index("function splitNodeSyncProgressUi(")]
    require("live.splitProgressText = progress.message" in poll, "拆分轮询缺进度文本更新")
    require("live.splitProgressRatio = ratio;" in poll and "splitNodeSyncProgressUi(live);" in poll,
            "拆分轮询进度应只更新该卡片，不能整画布 render()")
    require("live.splitProgressRatio = ratio;\n            render();" not in poll,
            "拆分轮询每 1.2s 整画布 render()，会打断其他卡片的拖拽/编辑/新任务")
    require("if(task.status === 'succeeded')" in poll and "render();" in poll,
            "拆分任务终态仍应整画布渲染一次结果")

    sync = js[js.index("function splitNodeSyncProgressUi("):]
    require("split-node-skeleton" in sync and "split-node-loading > span:last-child" in sync,
            "拆分进度就地更新缺骨架/文字节点")
    require("skeleton.style.setProperty('--split-node-progress'" in sync,
            "拆分进度没写入 CSS 变量")

    down = js[js.index("shell.onmousedown = e => {"):js.index("shell.oncontextmenu =") ]
    require(".image-node,.composer,.smart-back,.connection-layer," in down,
            "连线层 mousedown 仍被画布框选拦截，点击 × 前 render() 会把旧节点移除")
    require("disconnectConnections(el.dataset.connIndex)" in js,
            "连线 × 的 click 处理仍缺失")

    print("OK split-inflight-conn")


if __name__ == "__main__":
    main()
