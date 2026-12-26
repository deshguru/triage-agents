"""Upsert the scenario cases (evals/cases.py) to the LangSmith dataset, in place.

    uv run python -m evals.sync_dataset

Examples are keyed by a stable ID derived from the case ID, so a changed case updates its example
and an unchanged one isn't sent. The dataset is never deleted: that would delete its experiments.
"""

from __future__ import annotations

import uuid

from dotenv import load_dotenv

from docs_triage.config import REPO_ROOT
from evals.cases import CASES, DATASET_NAME, Case, example_id


def upsert(client, dataset_name: str, description: str, records: list[dict]) -> dict[str, int]:
    """Create or update examples. Each record: {"id", "inputs", "outputs", "metadata"}."""
    if client.has_dataset(dataset_name=dataset_name):
        dataset = client.read_dataset(dataset_name=dataset_name)
    else:
        dataset = client.create_dataset(dataset_name, description=description)

    existing = {uuid.UUID(str(e.id)): e for e in client.list_examples(dataset_id=dataset.id)}
    to_create, to_update, unchanged = [], [], 0
    for r in records:
        current = existing.get(uuid.UUID(str(r["id"])))
        if current is None:
            to_create.append(r)
        elif (current.inputs, current.outputs) == (r["inputs"], r["outputs"]) and all(
            (current.metadata or {}).get(k) == v for k, v in r["metadata"].items()
        ):
            unchanged += 1
        else:
            to_update.append(r)

    if to_create:
        client.create_examples(dataset_id=dataset.id, examples=to_create)
    if to_update:
        client.update_examples(dataset_id=dataset.id, updates=to_update)
    return {"created": len(to_create), "updated": len(to_update), "unchanged": unchanged}


def case_record(case: Case) -> dict:
    return {
        "id": str(example_id(case.id)),
        "inputs": case.inputs,
        "outputs": {"assertions": case.assertions},
        "metadata": {"case_id": case.id},
    }


def sync(client, cases: list[Case], dataset_name: str) -> dict[str, int]:
    description = (
        "Docs triage scenarios: a setup per case, hand-written assertions as reference outputs."
    )
    return upsert(client, dataset_name, description, [case_record(c) for c in cases])


def main() -> None:
    load_dotenv(REPO_ROOT / ".env")
    from langsmith import Client

    counts = sync(Client(), CASES, DATASET_NAME)
    print(
        f"{DATASET_NAME}: created {counts['created']}, updated {counts['updated']}, unchanged {counts['unchanged']}"
    )


if __name__ == "__main__":
    main()
