# -*- coding: utf-8 -*-
"""Pydantic 请求模型字段一致性检查。

2026-12-09 的事故：生图后处理读 `payload.gif_frames`，但 `OnlineImageRequest`
没声明这个字段 → 每次在线生图都 AttributeError（与 provider/模型/尺寸无关）。
静态抓一遍：凡是 `payload.<attr>` 被读、而 payload 的类型模型没声明该字段，直接失败。
"""
import ast
import io
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SOURCE = io.open(os.path.join(ROOT, "main.py"), encoding="utf-8").read()
TREE = ast.parse(SOURCE)


def model_fields():
    """{类名: 字段名集合}，只收 BaseModel 子类。"""
    out = {}
    for node in TREE.body:
        if not isinstance(node, ast.ClassDef):
            continue
        bases = {getattr(b, "id", getattr(b, "attr", "")) for b in node.bases}
        if "BaseModel" not in bases:
            continue
        fields = set()
        for stmt in node.body:
            if isinstance(stmt, ast.AnnAssign) and isinstance(stmt.target, ast.Name):
                fields.add(stmt.target.id)
            elif isinstance(stmt, ast.Assign):
                for tgt in stmt.targets:
                    if isinstance(tgt, ast.Name):
                        fields.add(tgt.id)
        out[node.name] = fields
    return out


FIELDS = model_fields()


def annotated_params(func):
    """{参数名: 模型类名}，只收单参数注解就是模型的。"""
    args = func.args
    pairs = list(zip(args.posonlyargs, args.defaults[-len(args.posonlyargs):] if args.posonlyargs else []))
    names = [a.arg for a in list(args.posonlyargs) + list(args.args)]
    defaults = list(args.defaults)
    ann = {}
    for arg in list(args.posonlyargs) + list(args.args):
        name = getattr(arg.annotation, "id", getattr(arg.annotation, "attr", None))
        if name in FIELDS:
            ann[arg.arg] = name
    return ann


def reads(func, param):
    got = []
    for node in ast.walk(func):
        if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name) and node.value.id == param:
            got.append((node.attr, node.lineno))
    return got


def test_no_missing_fields():
    problems = []
    for func in ast.walk(TREE):
        if not isinstance(func, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        for param, model in annotated_params(func).items():
            declared = FIELDS[model]
            for attr, line in reads(func, param):
                if attr.startswith("__"):
                    continue
                # 模型方法 / 私有属性放过
                if attr in {"dict", "model_dump", "model_copy", "copy", "json", "model_fields_set"}:
                    continue
                if attr not in declared:
                    problems.append(f"main.py:{line} {func.name}({param}: {model}) 读了未声明字段 {param}.{attr}")
    assert not problems, "\n".join(problems)


def test_gif_fields_both_models():
    # 生图后处理无条件读这两项，两个入口模型都必须有
    for model in ("OnlineImageRequest", "ChatRequest"):
        assert "gif_frames" in FIELDS[model], model
        assert "gif_delay_ms" in FIELDS[model], model
    # 前端在线生图确实会发这两个字段（否则模型加了也没用）
    online = io.open(os.path.join(ROOT, "static/online.html"), encoding="utf-8", newline="").read()
    assert "reqBody.gif_frames = gifFrames" in online
    assert "reqBody.gif_delay_ms = gifDelayMs" in online


def test_detector_catches_regression():
    """反向验证：把字段从模型里摘掉，检查器必须报出来（否则它只是摆设）。"""
    FIELDS["OnlineImageRequest"].discard("gif_frames")
    try:
        try:
            test_no_missing_fields()
        except AssertionError as exc:
            assert "payload.gif_frames" in str(exc), str(exc)
        else:
            raise AssertionError("检查器没抓到 OnlineImageRequest.gif_frames 缺失")
    finally:
        FIELDS["OnlineImageRequest"].add("gif_frames")


if __name__ == "__main__":
    test_no_missing_fields()
    test_detector_catches_regression()
    test_gif_fields_both_models()
    print("OK request-model-fields")
