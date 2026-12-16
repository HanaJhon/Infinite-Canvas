"""Agent 生图任务卡片布置：优先视口中心，并存，绝不与已有卡片重叠。"""
import json
import os
import shutil
import subprocess
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, "static", "js", "smart-canvas.js")

js = open(SRC, encoding="utf-8").read()
start = js.index("function agentFindEmptyPosition(count=1, options={}){")
body_start = js.index("){", start) + 1  # 默认参数里的 {} 不能参与函数体配对
depth = 0
end = start
for i in range(body_start, len(js)):
    if js[i] == "{":
        depth += 1
    elif js[i] == "}":
        depth -= 1
        if depth == 0:
            end = i + 1
            break
body = js[start:end]
assert body.rstrip().endswith("}"), body[-80:]

HARNESS = r"""
const SMART_LOG_PREVIEW_NODE_ID = '__log__';
let nodes = [];
function viewportCenter(){ return {x: 600, y: 400}; }
function agentPendingBoxSize(count, options){
  return (options && options.size) || {w: 200, h: 150};
}
function nodeRect(n){
  const imgs = n.images || [];
  const w = Number.isFinite(Number(n.w)) ? Number(n.w) : 200;
  const h = Number.isFinite(Number(n.h)) ? Number(n.h) : 150;
  return {x: n.x, y: n.y, width: w, height: h};
}
const viewport = {x: 0, y: 0, scale: 1};
const shell = {clientWidth: 1200, clientHeight: 800};
__BODY__

function rectOf(pos, size){
  return {x: pos.x - size.w / 2, y: pos.y - size.h / 2, width: size.w, height: size.h};
}
function overlap(a, b){
  return a.x < b.x + b.width && a.x + a.width > b.x && a.y < b.y + b.height && a.y + a.height > b.y;
}
function checkFree(pos, size, label){
  const r = rectOf(pos, size);
  for (const n of nodes){
    if (overlap(r, nodeRect(n))) throw new Error(label + ': 与已有卡片重叠 ' + JSON.stringify({pos, n}));
  }
  return r;
}

const size = {w: 200, h: 150};
const out = {};
out.empty = agentFindEmptyPosition(1, {size});
out.emptyCenter = out.empty.x === 600 && out.empty.y === 400;

// 中心被占用：必须贴着中心找一个不与占位卡片重叠、且在视口内的空位
nodes = [{x: 500, y: 325, w: 200, h: 150}];
out.blocked = agentFindEmptyPosition(1, {size});
const blockedRect = checkFree(out.blocked, size, 'blocked');
out.blockedInView = blockedRect.x >= 12 && blockedRect.y >= 12 && blockedRect.x + blockedRect.width <= 1188 && blockedRect.y + blockedRect.height <= 788;
out.blockedNear = Math.hypot(out.blocked.x - 600, out.blocked.y - 400) < 500;

// 连续创建多张：两两不重叠
nodes = [];
out.multiple = [];
for (let i = 0; i < 5; i++){
  const pos = agentFindEmptyPosition(1, {size});
  const r = checkFree(pos, size, 'multiple#' + i);
  nodes.push({x: r.x, y: r.y, w: size.w, h: size.h});
  out.multiple.push(pos);
}

// 视口被一整张卡片占满：仍返回可用（不与已有卡片重叠）的位置
nodes = [{x: 0, y: 0, w: 1200, h: 800}];
out.full = agentFindEmptyPosition(1, {size});
checkFree(out.full, size, 'full');
out.finite = Number.isFinite(out.full.x) && Number.isFinite(out.full.y);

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

assert res["emptyCenter"], f"空画布应放在视口中心，实际 {res['empty']}"
assert res["blockedInView"], f"中心被占用时应先在视口内找空位，实际 {res['blocked']}"
assert res["blockedNear"], f"新卡片不应被排到远离中心的位置，实际 {res['blocked']}"
assert res["finite"], f"视口占满后仍应返回坐标，实际 {res['full']}"

assert "const placementCenter = viewportCenter();" in js
assert "agentFindEmptyPosition(gen.count, {size: pendingBox, center: placementCenter})" in js
assert "agentFindEmptyPosition(1, {size: box, center: placementCenter})" in js
assert "agentFindEmptyPosition(items.length, {size: agentImagePlacementSize(items), center: placementCenter})" in js
assert "function agentImagePlacementSize(images=[])" in js
assert "placeholderNode.y = topY" not in js
print("OK agent-card-placement")
