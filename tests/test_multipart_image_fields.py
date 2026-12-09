#!/usr/bin/env python3
"""回归：/images/edits 的 multipart 里只能有一个 `image` 段，其余参考图必须是 `image[]`。

2026-12-09 事故：局域网用户带 2 张以上参考图时报
`invalid_request_error: Duplicate parameter: 'image'. You provided multiple values for this parameter`。
根因是构造 multipart 时每张参考图都写 `image`。
"""
import ast
import io
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MAIN = os.path.join(ROOT, "main.py")


def load_helper():
    tree = ast.parse(io.open(MAIN, encoding="utf-8").read())
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef) and node.name == "multipart_image_field":
            ns = {}
            exec(compile(ast.Module(body=[node], type_ignores=[]), "<helper>", "exec"), ns)
            return ns["multipart_image_field"]
    raise AssertionError("main.py 里找不到 multipart_image_field（参考图字段名助手）")


def main():
    field = load_helper()
    assert field(0) == "image", field(0)
    assert field(1) == "image[]", field(1)
    assert field(5) == "image[]", field(5)

    # 用 httpx 真编码一次 multipart，确认线上看到的就是 image + image[] + image[]
    import httpx

    files = [(field(i), (f"ref{i}.png", b"\x89PNG", "image/png")) for i in range(3)]
    req = httpx.Request("POST", "http://127.0.0.1:1/v1/images/edits", files=files)
    body = req.read()
    assert body.count(b'name="image"') == 1, body.count(b'name="image"')
    assert body.count(b'name="image[]"') == 2, body.count(b'name="image[]"')

    # 主流程必须真的用这个助手，否则修了函数也没人调
    src = io.open(MAIN, encoding="utf-8").read()
    assert "files.append((multipart_image_field(ref_index)" in src
    assert 'files.append(("image", (os.path.basename(ref_path)' not in src

    print("OK multipart-image-fields")


if __name__ == "__main__":
    sys.exit(main())
