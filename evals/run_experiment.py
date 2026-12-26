"""Run an experiment: the agent over a dataset, scored by the assertions evaluator.

    uv run python -m evals.run_experiment                                   # baseline, default model
    uv run python -m evals.run_experiment --model openai:<model>            # another model
    uv run python -m evals.run_experiment --variant no-internal-submitter-rule --cases s5 e2
    uv run python -m evals.run_experiment --dataset replay                  # tools replay recorded traces

Costs LLM calls: each example runs the agent (`--reps` times) plus one judge call per judged assertion.
"""

from __future__ import annotations

import argparse
import hashlib
import os
import subprocess
from collections import defaultdict

from dotenv import load_dotenv

from docs_triage.config import REPO_ROOT
from docs_triage.prompts import load_system_prompt
from evals.cases import DATASET_NAME, REPLAY_DATASET_NAME
from evals.variants import VARIANTS, apply_variant

DATASETS = {"scenarios": DATASET_NAME, "replay": REPLAY_DATASET_NAME}
AGENT_NAME = "docs-triage"
SUMMARY_KEYS = ("all_passed", "pass_rate")


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument("--dataset", choices=sorted(DATASETS), default="scenarios")
    ap.add_argument("--model", help="provider:model (default: MODEL from .env)")
    ap.add_argument("--reps", type=int, default=3, help="repetitions per example (default 3)")
    ap.add_argument("--cases", nargs="+", help="only these case IDs, e.g. s5 e2")
    ap.add_argument("--variant", choices=sorted(VARIANTS), help="apply a named prompt variant")
    ap.add_argument(
        "--concurrency", type=int, default=2, help="examples run in parallel (default 2)"
    )
    return ap.parse_args(argv)


def _git_commit() -> str:
    try:
        out = subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"],
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
            check=True,
        )
        dirty = subprocess.run(
            ["git", "status", "--porcelain", "--untracked-files=no"],
            check=False,
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
        ).stdout.strip()
        return out.stdout.strip() + ("-dirty" if dirty else "")
    except (OSError, subprocess.CalledProcessError):
        return "unknown"


def experiment_metadata(model: str, variant: str | None, dataset: str) -> dict:
    prompt = apply_variant(load_system_prompt(), variant)
    return {
        "models": [model],
        "prompts": [hashlib.sha256(prompt.encode()).hexdigest()[:12]],
        "agent": AGENT_NAME,
        "variant": variant,
        "dataset": dataset,
        "git_commit": _git_commit(),
    }


def experiment_prefix(dataset: str, model: str, variant: str | None) -> str:
    return "-".join(part for part in (dataset, model.split(":", 1)[-1], variant) if part)


def _results(row) -> list:
    ev = row["evaluation_results"]
    return ev["results"] if isinstance(ev, dict) else ev.results


def summarize(rows) -> dict[str, tuple[int, int]]:
    """Assertion key -> (passed, scored). Unscored (judge error) results are skipped."""
    counts: dict[str, list[int]] = defaultdict(lambda: [0, 0])
    for row in rows:
        for r in _results(row):
            if r.key == "pass_rate" or r.score is None:
                continue
            counts[r.key][1] += 1
            counts[r.key][0] += int(r.score == 1)
    return {k: (v[0], v[1]) for k, v in counts.items()}


def errored_runs(rows) -> int:
    return sum(1 for row in rows if getattr(row["run"], "error", None))


def failures(rows) -> list[tuple[str, str, str]]:
    """(case_id, key, comment) for every failed assertion, for diagnosis."""
    out = []
    for row in rows:
        case_id = (getattr(row.get("example"), "metadata", None) or {}).get("case_id", "?")
        for r in _results(row):
            if r.key not in SUMMARY_KEYS and r.score == 0:
                out.append((case_id, r.key, getattr(r, "comment", "") or ""))
    return out


def main(argv: list[str] | None = None) -> None:
    args = parse_args(argv)
    load_dotenv(REPO_ROOT / ".env")
    from langsmith import Client

    from docs_triage.config import load_settings
    from evals.evaluators import make_assertions_evaluator
    from evals.judges import DEFAULT_JUDGE_MODEL, make_judge

    client = Client()
    dataset_name = DATASETS[args.dataset]
    examples = list(client.list_examples(dataset_name=dataset_name))
    if args.cases:
        known = {(e.metadata or {}).get("case_id") for e in examples}
        unknown = sorted(set(args.cases) - known)
        if unknown:
            raise SystemExit(f"Unknown case IDs for {dataset_name}: {', '.join(unknown)}")
        examples = [e for e in examples if (e.metadata or {}).get("case_id") in args.cases]

    model = args.model or load_settings().model
    if args.dataset == "replay":
        from evals.replay import make_replay_target

        target = make_replay_target(model, args.variant)
    else:
        from evals.target import make_target

        target = make_target(model, args.variant)
    judge_model = os.environ.get("JUDGE_MODEL") or DEFAULT_JUDGE_MODEL

    results = client.evaluate(
        target,
        data=examples,
        evaluators=[make_assertions_evaluator(make_judge(judge_model))],
        experiment_prefix=experiment_prefix(args.dataset, model, args.variant),
        description=f"{AGENT_NAME} on {model}"
        + (f", prompt variant {args.variant}" if args.variant else ""),
        metadata={
            **experiment_metadata(model, args.variant, args.dataset),
            "judge_model": judge_model,
        },
        num_repetitions=args.reps,
        max_concurrency=args.concurrency,
    )
    rows = list(results)

    print(f"\nExperiment: {results.experiment_name}\n{results.url or ''}")
    print(f"Runs: {len(rows)}, errored: {errored_runs(rows)}\n")
    for key, (passed, scored) in sorted(
        summarize(rows).items(), key=lambda kv: (kv[0] != "all_passed", kv[0])
    ):
        print(f"  {key:36} {passed}/{scored}")
    fails = failures(rows)
    if fails:
        print("\nFailed assertions:")
        for case_id, key, comment in sorted(fails):
            print(f"  {case_id:4} {key:34} {comment[:160]}")


if __name__ == "__main__":
    main()
