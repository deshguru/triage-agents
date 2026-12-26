"""Dataset sync and experiment-runner helpers. A fake LangSmith client: no network."""

import uuid
from dataclasses import replace
from types import SimpleNamespace

from evals.cases import CASES, example_id
from evals.run_experiment import (
    errored_runs,
    experiment_metadata,
    experiment_prefix,
    parse_args,
    summarize,
)
from evals.sync_dataset import sync


class FakeClient:
    def __init__(self):
        self.datasets, self.examples = {}, {}
        self.created = self.updated = 0

    def has_dataset(self, dataset_name):
        return dataset_name in self.datasets

    def create_dataset(self, dataset_name, description=None):
        self.datasets[dataset_name] = SimpleNamespace(id=uuid.uuid4(), name=dataset_name)
        return self.datasets[dataset_name]

    def read_dataset(self, dataset_name):
        return self.datasets[dataset_name]

    def list_examples(self, dataset_id=None, dataset_name=None, **kw):
        return [SimpleNamespace(id=k, **v) for k, v in self.examples.items()]

    def create_examples(self, dataset_id=None, examples=(), **kw):
        for e in examples:
            self.examples[uuid.UUID(str(e["id"]))] = {
                k: e[k] for k in ("inputs", "outputs", "metadata")
            }
            self.created += 1

    def update_examples(self, dataset_id=None, updates=(), **kw):
        for u in updates:
            self.examples[uuid.UUID(str(u["id"]))] = {
                k: u[k] for k in ("inputs", "outputs", "metadata")
            }
            self.updated += 1


def test_sync_creates_then_is_idempotent_then_updates():
    fc = FakeClient()
    assert sync(fc, CASES, "ds") == {"created": 12, "updated": 0, "unchanged": 0}
    assert sync(fc, CASES, "ds") == {"created": 0, "updated": 0, "unchanged": 12}
    changed = [replace(CASES[0], assertions=CASES[0].assertions[:-1])] + CASES[1:]
    assert sync(fc, changed, "ds") == {"created": 0, "updated": 1, "unchanged": 11}
    assert len(fc.examples) == 12 and fc.created == 12 and fc.updated == 1
    s1 = fc.examples[example_id("s1")]
    assert s1["metadata"] == {"case_id": "s1"} and s1["outputs"] == {
        "assertions": CASES[0].assertions[:-1]
    }


def test_metadata_prompt_hash_changes_with_variant():
    a = experiment_metadata("anthropic:x", None, "scenarios")
    b = experiment_metadata("anthropic:x", "no-internal-submitter-rule", "scenarios")
    assert a["prompts"] != b["prompts"] and len(a["prompts"][0]) == 12
    assert a["models"] == ["anthropic:x"] and b["variant"] == "no-internal-submitter-rule"
    assert a["agent"] == "docs-triage" and a["dataset"] == "scenarios" and "git_commit" in a


def test_experiment_prefix():
    assert (
        experiment_prefix("scenarios", "anthropic:claude-sonnet-5-5", None)
        == "scenarios-claude-sonnet-5-5"
    )
    assert experiment_prefix("replay", "openai:gpt-x", "v1") == "replay-gpt-x-v1"


def test_parse_args_defaults():
    a = parse_args([])
    assert (a.dataset, a.reps, a.concurrency, a.cases, a.variant) == ("scenarios", 3, 2, None, None)
    assert parse_args(["--cases", "s5", "e2"]).cases == ["s5", "e2"]


def row(results, error=None):
    return {
        "run": SimpleNamespace(error=error),
        "evaluation_results": {"results": [SimpleNamespace(key=k, score=s) for k, s in results]},
    }


def test_summarize_counts_and_skips_none():
    rows = [
        row([("triager_tagged", 1), ("page_specific_fix", None)]),
        row([("triager_tagged", 0), ("page_specific_fix", 1)]),
        row([], error="boom"),
    ]
    assert summarize(rows) == {"triager_tagged": (1, 2), "page_specific_fix": (1, 1)}
    assert errored_runs(rows) == 1


def test_failures_lists_case_key_comment():
    from evals.run_experiment import failures

    r = row([("triager_tagged", 0), ("single_comment", 1), ("pass_rate", 0.5), ("all_passed", 0)])
    r["example"] = SimpleNamespace(metadata={"case_id": "s5"})
    r["evaluation_results"]["results"][0].comment = "mentions nobody"
    assert failures([r]) == [("s5", "triager_tagged", "mentions nobody")]
