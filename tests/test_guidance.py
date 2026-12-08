"""The agent guidance ships, stays within host prompt budgets, and every recipe in it renders
cleanly (no validation errors, no renderer warnings, within Slack limits)."""
import json
import re

import pytest


def _recipes(text):
    return [json.loads(block) for block in re.findall(r"```json\n(.*?)\n```", text, flags=re.S)]


def test_guidance_full_and_compact(pkg):
    from a2ui_blockkit import tools
    full, compact = tools.agent_guidance(), tools.agent_guidance(compact=True)
    assert "When to send a card" in full and "plain text" in full and len(_recipes(full)) == 4
    assert 500 < len(compact) <= tools.GUIDANCE_COMPACT_MAX_CHARS
    assert tools.capabilities()["agentGuidance"] == full
    assert "a2ui_render" in compact and "plain text" in compact
    # the catalog listing of deferred-tool hosts shows the first sentence (≤60 chars): keep it keyword-rich
    first = tools.TOOL_DESCRIPTION.split(". ")[0]
    assert len(first) <= 60 and "Slack" in first and "cards" in first
    assert len(tools.TOOL_DESCRIPTION) < 3800  # hosts append notes and cap descriptions near 4,000 chars


@pytest.mark.parametrize("index", range(4))
def test_guidance_recipes_render_cleanly(core, tmp_path, index):
    from a2ui_blockkit import tools
    from a2ui_blockkit.lint import lint_blocks
    from a2ui_blockkit.renderer import render_surface
    msgs = _recipes(tools.agent_guidance())[index]
    store = core.SurfaceStore(tmp_path / "s.json")
    plan = core.plan_messages(store, core.Session.slack("C1", "1.0", "U1"), core.parse_messages(msgs))
    assert plan.errors == [] and plan.notes == []
    rec = next(iter(plan.work.values()))
    out = render_surface(rec)
    assert out.warnings == [] and out.errors == []
    assert lint_blocks(out.blocks) == []
    assert {"card", "data_table", "input", "plan"} & {b["type"] for b in out.blocks}
