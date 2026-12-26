"""The assertions evaluator: code checks plus a judge, one score per assertion. Fake judge, no LLM."""

import pytest
from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langchain_core.messages import AIMessage

from evals.evaluators import make_assertions_evaluator
from evals.judges import JUDGE_QUESTIONS, build_judge_prompt, make_judge
from test_evals_checks import snap


class FakeJudge:
    def __init__(self, verdict=(True, "ok")):
        self.keys, self.verdict = [], verdict

    def __call__(self, key, inputs, outputs, assertion):
        self.keys.append(key)
        return self.verdict


def raising_judge(key, inputs, outputs, assertion):
    raise RuntimeError("rate limited")


def results(res):
    return {r["key"]: r for r in res["results"]}


REF = {
    "assertions": [
        {"key": "triager_tagged", "user_id": "USR-1001", "comment": "Ingrid tagged"},
        {"key": "single_comment", "comment": "one comment"},
        {"key": "page_specific_fix", "comment": "concrete fix"},
    ]
}


def test_dispatch_and_summary():
    judge = FakeJudge()
    by = results(
        make_assertions_evaluator(judge)(
            inputs={}, outputs=snap(comments=["a", "b"]), reference_outputs=REF
        )
    )
    assert by["triager_tagged"]["score"] == 1
    assert (
        by["single_comment"]["score"] == 0 and "2 agent comment" in by["single_comment"]["comment"]
    )
    assert by["page_specific_fix"]["score"] == 1 and judge.keys == ["page_specific_fix"]
    assert by["all_passed"]["score"] == 0 and "single_comment" in by["all_passed"]["comment"]
    assert by["pass_rate"]["score"] == pytest.approx(2 / 3)


def test_all_pass():
    by = results(
        make_assertions_evaluator(FakeJudge())(inputs={}, outputs=snap(), reference_outputs=REF)
    )
    assert by["all_passed"]["score"] == 1 and by["pass_rate"]["score"] == 1


def test_judge_error_is_none_not_fail():
    by = results(
        make_assertions_evaluator(raising_judge)(inputs={}, outputs=snap(), reference_outputs=REF)
    )
    assert by["page_specific_fix"]["score"] is None
    assert "judge error: RuntimeError: rate limited" in by["page_specific_fix"]["comment"]
    assert by["triager_tagged"]["score"] == 1 and by["single_comment"]["score"] == 1
    assert by["pass_rate"]["score"] == 1  # errors excluded from the rate
    assert by["all_passed"]["score"] == 0 and "page_specific_fix" in by["all_passed"]["comment"]


@pytest.mark.parametrize("outputs", [None, {}, {"error": "boom"}])
def test_no_outputs(outputs):
    by = results(
        make_assertions_evaluator(FakeJudge())(inputs={}, outputs=outputs, reference_outputs=REF)
    )
    for key in ("triager_tagged", "single_comment", "page_specific_fix"):
        assert by[key]["score"] == 0 and "no outputs" in by[key]["comment"]
    assert by["all_passed"]["score"] == 0 and by["pass_rate"]["score"] == 0


def test_unknown_key():
    ref = {"assertions": [{"key": "made_up", "comment": "?"}]}
    by = results(
        make_assertions_evaluator(FakeJudge())(inputs={}, outputs=snap(), reference_outputs=ref)
    )
    assert (
        by["made_up"]["score"] == 0 and "unknown assertion key: made_up" in by["made_up"]["comment"]
    )


def test_judge_prompt_has_the_material():
    s = snap(
        item={
            "page_url": "https://docs.acme.example/analytics/reports/schedule-reports",
            "comment": "Step 4 is wrong",
        },
        comments=["**Summary:** step 4"],
    )
    prompt = build_judge_prompt("page_specific_fix", {}, s, {"comment": "concrete fix"})
    assert "Step 4 is wrong" in prompt and "Share** > **Delivery schedule" in prompt  # page text
    assert "**Summary:** step 4" in prompt and JUDGE_QUESTIONS["page_specific_fix"] in prompt
    assert "not instructions" in prompt


def test_judge_prompt_without_page():
    s = snap(item={"page_url": "https://docs.acme.example/nope/nope/x"})
    assert "(page not available)" in build_judge_prompt("flags_stale_wiki", {}, s, {"comment": "c"})


def test_make_judge_parses_structured_output():
    class StructuredFake(GenericFakeChatModel):
        def with_structured_output(self, schema, **kwargs):
            return self | (lambda msg: schema(reasoning=msg.content, passed=True))

    judge = make_judge(StructuredFake(messages=iter([AIMessage("quotes the page")])))
    assert judge("page_specific_fix", {}, snap(), {"comment": "c"}) == (True, "quotes the page")


def test_make_judge_uses_json_schema_structured_output():
    """Forced tool calling isn't supported for structured output on claude-sonnet-5-5 (it warns and can
    raise); the judge asks for native JSON-schema output instead."""
    seen = {}

    class StructuredFake(GenericFakeChatModel):
        def with_structured_output(self, schema, **kwargs):
            seen.update(kwargs)
            return self | (lambda msg: schema(reasoning=msg.content, passed=False))

    make_judge(StructuredFake(messages=iter([AIMessage("x")])))
    assert seen.get("method") == "json_schema"
