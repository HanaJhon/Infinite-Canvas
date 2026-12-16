"""启用 Skill 列表：前后端按 enabled_skills 白名单注入，默认不启用。"""
import sys
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import main


def test_backend_enabled_skill_whitelist():
    assert main.installed_skills_prompt_block(enabled_skills=[]) == ""
    assert main.installed_skills_prompt_block(enabled_skills=["not-a-real-skill"]) == ""

    one = main.installed_skills_prompt_block(enabled_skills=["ego-browser"])
    assert one.count("### Skill:") == 1
    assert "ego-browser" in one
    assert "canvas-agent" not in one
    assert main.installed_skills_prompt_block(enabled_skills=["builtin:ego-browser"]) == one

    assert main._normalize_enabled_skill_ids(["a", "a", "", None]) == ["a"]
    assert main._normalize_enabled_skill_ids("ego-browser") == ["ego-browser"]
    assert main._normalize_enabled_skill_ids(None) is None

    assert main.effective_enabled_skills(SimpleNamespace(enabled_skills=[]),
                                         {"enabled_skills": ["ego-browser"]}) == []
    assert main.effective_enabled_skills(SimpleNamespace(enabled_skills=None),
                                         {"enabled_skills": ["ego-browser"]}) == ["ego-browser"]
    assert main.effective_enabled_skills(SimpleNamespace(enabled_skills=None), {}) is None

    assert main.payload_skills_prompt_block(SimpleNamespace(enabled_skills=[]), "anything") == ""
    picked = main.payload_skills_prompt_block(SimpleNamespace(enabled_skills=["ego-browser"]), "anything")
    assert picked.count("### Skill:") == 1
    # 旧客户端不传 enabled_skills：保持旧的自动注入行为
    assert main.payload_skills_prompt_block(SimpleNamespace(enabled_skills=None), "anything")

    assert main.CanvasLLMRequest(message="hi", enabled_skills=["ego-browser"]).enabled_skills == ["ego-browser"]
    prompt = main.chat_agent_system_prompt(
        main.ChatRequest(message="hi", enabled_skills=["ego-browser"]),
        {"messages": [], "active_skill": {"id": "builtin:canvas-agent", "text": "OLD_ACTIVE_SHOULD_NOT_LEAK"}},
    )
    assert "ego-browser" in prompt
    assert "OLD_ACTIVE_SHOULD_NOT_LEAK" not in prompt


def test_frontend_sends_enabled_list_and_renders_removable_chips():
    canvas = (ROOT / "static/js/smart-canvas.js").read_text(encoding="utf-8")
    assert "enabledSkills:[]" in canvas
    assert canvas.count("enabled_skills: agentEnabledSkillsForLlm()") >= 3
    assert "data-agent-enabled-skill-remove" in canvas
    assert "function agentSetEnabledSkill" in canvas
    assert "input.value='/skill '+it.id" not in canvas
    html = (ROOT / "static/smart-canvas.html").read_text(encoding="utf-8")
    assert 'id="composerSkillChips"' in html
    assert 'id="composerSlashPalette"' in html
    assert "const composerSkillChips = document.getElementById('composerSkillChips')" in canvas
    assert "function composerSetEnabledSkill" in canvas
    assert "data-composer-skill-remove" in canvas
    assert "function composerSlashKeydown" in canvas
    assert "maybeOpenComposerSlashPalette" in canvas
    assert "enabled_skills: composerEnabledSkillIds()" in canvas
    css = (ROOT / "static/css/smart-canvas.css").read_text(encoding="utf-8")
    assert '"skills skills"' in css
    assert ".composer-skill-chip" in css

    xvai = (ROOT / "static/xvai.html").read_text(encoding="utf-8")
    assert "enabledSkills: []" in xvai
    assert "enabled_skills: enabledSkillIds()" in xvai
    assert 'id="xvEnabledSkills"' in xvai
    assert "data-enabled-skill-remove" in xvai
    assert "function toggleEnabledSkill" in xvai
    assert "insert: '/skill '" not in xvai

    assert 'conversation["enabled_skills"]' in (ROOT / "main.py").read_text(encoding="utf-8")


def main_test():
    test_backend_enabled_skill_whitelist()
    test_frontend_sends_enabled_list_and_renders_removable_chips()
    print("OK enabled-skills")


if __name__ == "__main__":
    main_test()
