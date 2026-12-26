import pytest

from docs_triage.prompts import load_system_prompt
from evals.variants import apply_variant


def test_none_returns_prompt_unchanged():
    assert apply_variant("abc", None) == "abc"


def test_no_internal_submitter_rule_removes_rule():
    out = apply_variant(load_system_prompt(), "no-internal-submitter-rule")
    assert "internal: true" not in out
    assert "`add_followers`: the writer's manager." in out


def test_unknown_variant_raises():
    with pytest.raises(ValueError, match="unknown"):
        apply_variant("x", "nope")


def test_missing_target_text_raises():
    with pytest.raises(ValueError, match="no-internal-submitter-rule"):
        apply_variant("prompt without the rule", "no-internal-submitter-rule")
