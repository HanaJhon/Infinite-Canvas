# -*- coding: utf-8 -*-
"""本地自建 Skill ZIP 导入：解析 / 校验 / AI 修复重试 / 安装入库。"""
import asyncio
import io
import json
import os
import sys
import tempfile
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import main  # noqa: E402


def make_zip(files):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for name, content in files.items():
            zf.writestr(name, content)
    return buf.getvalue()


def run_task(task_id, filename, raw):
    main.SKILL_IMPORT_TASKS[task_id] = {
        "id": task_id, "status": "queued", "progress": 0, "stage": "queued",
        "message": "", "attempts": [], "error": "", "result": None,
    }
    asyncio.run(main.run_skill_zip_import_task(task_id, filename, raw))
    return main.SKILL_IMPORT_TASKS[task_id]


def with_temp_skills(fn):
    old_dir, old_index = main.AGENT_SKILLS_DIR, main.AGENT_SKILLS_INDEX
    old_repair = main._skill_zip_repair_markdown
    with tempfile.TemporaryDirectory() as td:
        main.AGENT_SKILLS_DIR = os.path.join(td, "agent_skills")
        main.AGENT_SKILLS_INDEX = os.path.join(main.AGENT_SKILLS_DIR, "index.json")
        os.makedirs(main.AGENT_SKILLS_DIR, exist_ok=True)
        try:
            return fn()
        finally:
            main.AGENT_SKILLS_DIR, main.AGENT_SKILLS_INDEX = old_dir, old_index
            main._skill_zip_repair_markdown = old_repair


def main_test():
    assert main._skill_zip_validate_markdown("# My Skill\n\nUse this skill to do useful things step by step.") == []
    bad = main._skill_zip_validate_markdown("just some text without heading and with ``` odd fence")
    assert any("一级标题" in x for x in bad)
    assert any("代码块" in x for x in bad)

    def valid_flow():
        raw = make_zip({
            "my-skill/SKILL.md": "# 车内饰改色\n\n把米色内饰改成黑色，保持透视与材质细节。",
            "my-skill/assets/ref.txt": "demo",
        })
        task = run_task("skill_valid", "my-skill.zip", raw)
        assert task["status"] == "succeeded", task
        result = task["result"]
        assert result["skill"]["title"] == "车内饰改色"
        assert result["skill"]["source"] == "custom"
        assert result["repaired"] is False
        skill_dir = os.path.join(main.AGENT_SKILLS_DIR, result["skill"]["id"])
        assert os.path.isfile(os.path.join(skill_dir, "SKILL.md"))
        assert os.path.isfile(os.path.join(skill_dir, "assets", "ref.txt"))
        index = json.load(io.open(main.AGENT_SKILLS_INDEX, encoding="utf-8"))
        assert any(s["id"] == result["skill"]["id"] for s in index["skills"])
    with_temp_skills(valid_flow)

    def repair_flow():
        raw = make_zip({"SKILL.md": "没有标题，代码块也没闭合 ```"})
        async def fake_repair(text, issues, context_text=""):
            assert issues
            return "# 修复后的技能\n\n这是修复后的完整说明，按步骤执行即可。", "test-model", ""
        main._skill_zip_repair_markdown = fake_repair
        task = run_task("skill_repair", "broken.zip", raw)
        assert task["status"] == "succeeded", task
        assert task["result"]["repaired"] is True
        assert len(task["attempts"]) == 1 and task["attempts"][0]["ok"] is True
        assert task["attempts"][0]["model"] == "test-model"
    with_temp_skills(repair_flow)

    def repair_still_bad():
        raw = make_zip({"SKILL.md": "没有标题"})
        async def fake_bad(text, issues, context_text=""):
            return "还是没有标题的内容", "test-model", ""
        main._skill_zip_repair_markdown = fake_bad
        task = run_task("skill_bad", "bad.zip", raw)
        assert task["status"] == "failed", task
        assert "AI 修复后仍存在问题" in task["error"]
        assert len(task["attempts"]) == main.SKILL_ZIP_MAX_REPAIR_ATTEMPTS
    with_temp_skills(repair_still_bad)

    def unsafe_zip():
        raw = make_zip({"../evil.md": "x", "SKILL.md": "# A\n\nValid body content here."})
        task = run_task("skill_unsafe", "unsafe.zip", raw)
        assert task["status"] == "failed" and "非法路径" in task["error"], task
    with_temp_skills(unsafe_zip)
    print("OK skill-zip-import")


if __name__ == "__main__":
    main_test()