"""The one evaluator passed to `evaluate()`: one score per assertion, plus two summaries.

Each assertion in the example's reference outputs is graded by a code check when its key has one
(evals/checks.py), otherwise by the LLM judge (evals/judges.py). Feedback keys are the assertion
keys, so LangSmith shows one column per rule, e.g. `triager_tagged`, with a pass rate across cases.
"""

from __future__ import annotations

from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor

from evals.checks import CODE_CHECKS
from evals.judges import JUDGE_QUESTIONS, Judge

NO_OUTPUTS = "no outputs (did the run error?)"


def _is_snapshot(outputs) -> bool:
    return bool(outputs) and "item" in outputs and "tool_calls" in outputs


def make_assertions_evaluator(judge: Judge, max_workers: int = 4) -> Callable[..., dict]:
    def assertions(inputs: dict, outputs: dict, reference_outputs: dict) -> dict:
        items = reference_outputs.get("assertions", [])
        results: list[dict | None] = [None] * len(items)
        judged: list[tuple[int, dict]] = []

        for i, a in enumerate(items):
            key = a["key"]
            if not _is_snapshot(outputs):
                results[i] = {"key": key, "score": 0, "comment": NO_OUTPUTS}
            elif key in CODE_CHECKS:
                passed, comment = CODE_CHECKS[key](outputs, a)
                results[i] = {"key": key, "score": int(passed), "comment": comment}
            elif key in JUDGE_QUESTIONS:
                judged.append((i, a))
            else:
                results[i] = {"key": key, "score": 0, "comment": f"unknown assertion key: {key}"}

        def run_judge(a: dict) -> dict:
            try:
                passed, reasoning = judge(a["key"], inputs, outputs, a)
            except Exception as e:  # noqa: BLE001 - a judge failure is not an agent failure: keep it apart
                return {
                    "key": a["key"],
                    "score": None,
                    "comment": f"judge error: {type(e).__name__}: {e}",
                }
            return {"key": a["key"], "score": int(passed), "comment": reasoning}

        if judged:
            with ThreadPoolExecutor(max_workers=max_workers) as pool:
                for (i, _), result in zip(judged, pool.map(run_judge, [a for _, a in judged])):
                    results[i] = result

        scored = [r for r in results if r["score"] is not None]
        failed = [r["key"] for r in scored if r["score"] == 0]
        errored = [r["key"] for r in results if r["score"] is None]
        passed_n = len(scored) - len(failed)
        summary = (
            "; ".join(
                part
                for part in (
                    f"failed: {', '.join(failed)}" if failed else "",
                    f"judge errors: {', '.join(errored)}" if errored else "",
                )
                if part
            )
            or "all assertions passed"
        )
        return {
            "results": [
                *results,
                {"key": "all_passed", "score": int(not failed and not errored), "comment": summary},
                {
                    "key": "pass_rate",
                    "score": passed_n / len(scored) if scored else 0,
                    "comment": f"{passed_n}/{len(scored)} scored assertions passed",
                },
            ]
        }

    return assertions
