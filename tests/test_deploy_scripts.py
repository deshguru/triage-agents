"""The deploy scripts against a stand-in for gcloud. Nothing here reaches Google Cloud.

They run on a copy, so that a real deploy/.env.deploy is never read.
"""

import os
import shutil
import subprocess

import pytest

from docs_triage.config import REPO_ROOT

SETTINGS = {
    "PROJECT_ID": "p",
    "REGION": "r",
    "BILLING_ACCOUNT": "B-1",
    "GITHUB_REPO": "me/repo",
    "GITHUB_USER": "me",
}


@pytest.fixture
def run(tmp_path):
    """Run a script. ``answers`` maps part of a gcloud command to the shell code that answers it."""
    shutil.copytree(
        REPO_ROOT / "deploy", tmp_path / "deploy", ignore=shutil.ignore_patterns(".env.deploy")
    )
    log = tmp_path / "calls"

    def run(script: str, answers: dict[str, str], env=SETTINGS) -> tuple[int, str, str]:
        log.write_text("")
        cases = "".join(f'*"{part}"*) {code} ;; ' for part, code in answers.items())
        gcloud = tmp_path / "gcloud"
        gcloud.write_text(f'#!/bin/sh\necho "$*" >> {log}\ncase "$*" in {cases} esac\n')
        gcloud.chmod(0o755)
        done = subprocess.run(
            ["bash", "-c", script],
            cwd=tmp_path,
            env={"PATH": f"{tmp_path}:{os.environ['PATH']}", **env},
            capture_output=True,
            text=True,
            check=False,
        )
        return done.returncode, done.stdout + done.stderr, log.read_text()

    return run


# --- destroy.sh --------------------------------------------------------------------------------


def test_deletes_a_deployed_service(run):
    code, _, calls = run("./deploy/destroy.sh", {"services list": "echo docs-triage"})
    assert code == 0 and "run services delete docs-triage" in calls


def test_nothing_deployed_is_fine(run):
    code, output, calls = run("./deploy/destroy.sh", {})
    assert code == 0 and "isn't deployed" in output and "delete" not in calls


def test_a_failed_check_is_not_reported_as_destroyed(run):
    answers = {"services list": "echo 'login expired' >&2; exit 1"}
    code, output, _ = run("./deploy/destroy.sh", answers)
    assert code != 0 and "login expired" in output and "isn't deployed" not in output


# --- setup.sh ----------------------------------------------------------------------------------

OTHER_BUDGET = r"billingAccounts/B-1/budgets/other\tMy budget\n"
OUR_BUDGET = r"billingAccounts/B-1/budgets/ours\ttriage-agents (p)\n"


def test_first_setup_creates_the_github_trust_and_the_budget(run):
    answers = {
        "providers describe": "exit 1",
        "budgets list": f"printf '{OTHER_BUDGET}'",
    }
    code, output, calls = run("./deploy/setup.sh", answers)
    assert code == 0, output
    assert "providers create-oidc" in calls and "budgets create" in calls
    assert "update-oidc" not in calls and "budgets update" not in calls


def test_second_setup_applies_changed_settings(run):
    answers = {"budgets list": f"printf '{OTHER_BUDGET}{OUR_BUDGET}'"}
    env = {**SETTINGS, "GITHUB_REPO": "me/renamed", "BUDGET_AMOUNT": "25"}
    code, output, calls = run("./deploy/setup.sh", answers, env)
    assert code == 0, output
    (trust,) = [c for c in calls.splitlines() if "update-oidc" in c]
    assert "assertion.repository == 'me/renamed'" in trust and "refs/heads/main" in trust
    (budget,) = [c for c in calls.splitlines() if "budgets update" in c]
    assert "budgets/ours" in budget and "--budget-amount 25" in budget
    assert "create-oidc" not in calls and "budgets create" not in calls


# --- .env.deploy -------------------------------------------------------------------------------


def test_settings_file_formats(run, tmp_path):
    (tmp_path / "deploy" / ".env.deploy").write_text(
        "# a comment\n\nPROJECT_ID=from-file\nREGION=r\n"
        "DOUBLE=\"in quotes\"\nSINGLE='in quotes'\nPADDED=c2VjcmV0==\r\nEMPTY=\nLAST=no newline"
    )
    show = "source deploy/common.sh; for n in PROJECT_ID DOUBLE SINGLE PADDED EMPTY LAST; do"
    code, output, _ = run(show + ' echo "$n=[${!n-}]"; done', {}, {"PROJECT_ID": "from-env"})
    assert code == 0, output
    assert output.splitlines() == [
        "PROJECT_ID=[from-env]",  # the environment wins
        "DOUBLE=[in quotes]",
        "SINGLE=[in quotes]",
        "PADDED=[c2VjcmV0==]",
        "EMPTY=[]",
        "LAST=[no newline]",
    ]
