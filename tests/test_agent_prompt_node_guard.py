"""applyAgentCanvasOps 的提示词节点守卫：空 text 的 create_node type=prompt 不能建节点。

做法：把 smart-canvas.js 里的 applyAgentCanvasOps 整段切出来，在 node 里配好桩函数直接调用。
"""
import json
import os
import re
import shutil
import subprocess
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, "static", "js", "smart-canvas.js")

js = open(SRC, encoding="utf-8").read()
start = js.index("function applyAgentCanvasOps(ops){")
# 花括号配对切出函数体（不能按下一个 "\nfunction " 切：中间还有别的函数）
depth = 0
end = start
for i in range(start + len("function applyAgentCanvasOps(ops)"), len(js)):
    ch = js[i]
    if ch == "{":
        depth += 1
    elif ch == "}":
        depth -= 1
        if depth == 0:
            end = i + 1
            break
body = js[start:end]
assert body.rstrip().endswith("}"), body[-80:]

HARNESS = r"""
const created = [];
let nodeSeq = 0;
function pushUndo(){}
function commitPendingUndo(){}
function discardPendingUndo(){}
function scheduleSave(){}
function render(){}
function toast(){}
function viewportCenter(){ return {x: 800, y: 600}; }
function findNodeByRef(){ return null; }
function isSmartGroupNode(){ return false; }
function fileNameFromUrl(){ return ''; }
function mediaKindForFile(){ return 'image'; }
function createPromptNode(x, y){
  const n = {id: 'n' + (++nodeSeq), type: 'smart-prompt', x, y, title: 'Prompt', text: '', w: 316, h: 240};
  created.push(n); return n;
}
function createLoopNode(){ throw new Error('loop 不该被调用'); }
function createMinimaxNode(){ throw new Error('minimax 不该被调用'); }
function createHy3dNode(){ throw new Error('hy3d 不该被调用'); }
function create3DNode(){ throw new Error('3d 不该被调用'); }
function createSmartGroupNode(){ throw new Error('group 不该被调用'); }
function createImageNodeAt(){ throw new Error('image 不该被调用'); }
// 其余被调用但本测试走不到的函数统一兜底，避免 ReferenceError
for (const name of ['addConnection', 'addNodeToSmartGroup', 'arrangeSmartGroupMembers',
  'arrangeSmartIdsByConnections', 'clearNodeInpaint', 'connectInputNode', 'deleteNode',
  'focusNodeInViewport', 'smartArrangeAtomicIds', 'ungroupNode']) {
  globalThis[name] = () => undefined;
}
const nodes = [];
__BODY__

const out = {};
out.emptyPrompt = applyAgentCanvasOps([{op:'create_node', type:'prompt', title:'一只猫'}]);
out.emptyPromptNodes = created.length;

created.length = 0;
out.whitespacePrompt = applyAgentCanvasOps([{op:'create_node', type:'prompt', title:'空白', text:'   '}]);
out.whitespacePromptNodes = created.length;

created.length = 0;
out.withText = applyAgentCanvasOps([{op:'create_node', type:'prompt', title:'猫', text:'一只橘猫趴在窗台'}]);
out.withTextBoxes = created.map(n => ({title: n.title, text: n.text}));

created.length = 0;
out.promptAlias = applyAgentCanvasOps([{op:'create_node', type:'prompt', prompt:'用 prompt 字段兜底'}]);
out.promptAliasText = created.map(n => n.text);

console.log(JSON.stringify(out));
"""

with tempfile.TemporaryDirectory() as tmp:
    script = os.path.join(tmp, "run.js")
    with open(script, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(HARNESS.replace("__BODY__", body))
    node = shutil.which("node") or "node"
    proc = subprocess.run([node, script], capture_output=True, text=True, encoding="utf-8")
    assert proc.returncode == 0, proc.stderr
    res = json.loads(proc.stdout.strip().splitlines()[-1])

assert res["emptyPrompt"] == 0, f"空 text 的 prompt 节点不该建，实际 applied={res['emptyPrompt']}"
assert res["emptyPromptNodes"] == 0, "空 text 的 prompt 节点被创建了"
assert res["whitespacePrompt"] == 0 and res["whitespacePromptNodes"] == 0, "纯空白的 text 也不能建节点"
assert res["withText"] == 1 and res["withTextBoxes"] == [{"title": "猫", "text": "一只橘猫趴在窗台"}], res["withTextBoxes"]
assert res["promptAlias"] == 1 and res["promptAliasText"] == ["用 prompt 字段兜底"], res

# 协议提示词也要写明硬规则，否则模型还会继续发空 op
assert '"text":"提示词文本(prompt 节点必填)"' in js
assert "type 为 prompt 的 create_node 必须带非空 text" in js
print("OK agent-prompt-node-guard")
