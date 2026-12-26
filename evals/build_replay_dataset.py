"""Build the replay dataset from the traces of a passing experiment.

    uv run python -m evals.build_replay_dataset --experiment <experiment name> [--cases s1 s3 s5]

--experiment is the name of a finished experiment on the scenarios dataset, as printed on the
"Experiment:" line by `evals.run_experiment`, for example
scenarios-claude-sonnet-5-5-1a2b3c4d. It is not a case ID.

For each case, take one run of the experiment that passed every assertion, collect the tool calls
and outputs from its trace, and store them as a replay example. The reference outputs are the
case's hand-written assertions, not what the agent did on that run.

On a real system you'd pick production traces instead, and take the expected answer from what the
humans did afterwards (the triager's corrections).
"""

from __future__ import annotations

import argparse
import asyncio

from dotenv import load_dotenv

from docs_triage.config import REPO_ROOT
from evals.cases import CASES, REPLAY_DATASET_NAME, Case, example_id
from evals.replay import recording_from_tool_runs
from evals.sync_dataset import upsert

DEFAULT_CASES = ["s1", "s3", "s5"]

# runs.query() returns only the selected fields; these are the ones read below and in evals.replay.
ROOT_SELECTS = ["ID", "TRACE_ID", "OUTPUTS"]
TOOL_SELECTS = ["ID", "NAME", "START_TIME", "INPUTS", "OUTPUTS"]


def replay_record(case: Case, root_run, tool_runs) -> dict:
    return {
        "id": str(example_id(f"replay-{case.id}")),
        "inputs": {
            "case_id": case.id,
            "message": root_run.outputs["message"],
            "source_run_id": str(root_run.id),
            "recording": recording_from_tool_runs(tool_runs),
        },
        "outputs": {"assertions": case.assertions},
        "metadata": {"case_id": case.id, "source_run_id": str(root_run.id)},
    }


async def pick_passing_run(client, project, case: Case):
    """One root run of ``case`` in the experiment that scored ``all_passed`` = 1, or None."""
    # min_start_time: runs.query() searches only the last day unless told otherwise.
    runs = [
        r
        async for r in client.runs.query(
            project_ids=[str(project.id)],
            reference_examples=[str(example_id(case.id))],
            is_root=True,
            has_error=False,
            min_start_time=project.start_time,
            selects=ROOT_SELECTS,
        )
        if r.outputs
    ]
    if not runs:
        return None
    passed = {
        str(f.run_id)
        for f in client.list_feedback(run_ids=[r.id for r in runs], feedback_key=["all_passed"])
        if f.score == 1
    }
    return next((r for r in runs if str(r.id) in passed), None)


async def tool_runs_of(client, project, root_run) -> list:
    return [
        r
        async for r in client.runs.query(
            project_ids=[str(project.id)],
            trace_id=str(root_run.trace_id),
            run_type="TOOL",
            min_start_time=project.start_time,
            selects=TOOL_SELECTS,
        )
    ]


async def collect_records(client, project, cases: list[Case]) -> list[dict]:
    records = []
    for case in cases:
        run = await pick_passing_run(client, project, case)
        if run is None:
            print(f"  {case.id}: no run passed every assertion in {project.name}; skipped")
            continue
        record = replay_record(case, run, await tool_runs_of(client, project, run))
        print(
            f"  {case.id}: run {run.id}, {len(record['inputs']['recording'])} recorded tool calls"
        )
        records.append(record)
    return records


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument(
        "--experiment",
        required=True,
        metavar="NAME",
        help="name of a scenarios experiment, e.g. scenarios-claude-sonnet-5-5-1a2b3c4d "
        "(printed by evals.run_experiment)",
    )
    ap.add_argument(
        "--cases", nargs="+", default=DEFAULT_CASES, choices=[c.id for c in CASES], metavar="CASE"
    )
    args = ap.parse_args(argv)
    load_dotenv(REPO_ROOT / ".env")
    from langsmith import Client
    from langsmith.utils import LangSmithNotFoundError

    client = Client()
    try:
        project = client.read_project(project_name=args.experiment)
    except LangSmithNotFoundError:
        ap.error(
            f"no experiment named {args.experiment!r}. Pass the experiment name printed by "
            "evals.run_experiment (or shown under the dataset's Experiments tab in LangSmith), not a case ID."
        )
    by_id = {c.id: c for c in CASES}
    records = asyncio.run(collect_records(client, project, [by_id[c] for c in args.cases]))
    counts = upsert(
        client,
        REPLAY_DATASET_NAME,
        "Replay cases: recorded tool calls from passing traces, with the scenario assertions.",
        records,
    )
    print(
        f"{REPLAY_DATASET_NAME}: created {counts['created']}, updated {counts['updated']}, "
        f"unchanged {counts['unchanged']}"
    )


if __name__ == "__main__":
    main()
