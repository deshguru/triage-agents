"""The destroy script against a stand-in for gcloud. Nothing here reaches Google Cloud."""

import os
import subprocess

import pytest

from docs_triage.config import REPO_ROOT


@pytest.fixture
def destroy(tmp_path):
    def run(list_command: str) -> tuple[int, str, str]:
        log = tmp_path / "calls"
        log.write_text("")
        gcloud = tmp_path / "gcloud"
        gcloud.write_text(
            f'#!/bin/sh\necho "$*" >> {log}\n'
            f'case "$*" in *"services list"*|*"services describe"*) {list_command} ;; esac\n'
        )
        gcloud.chmod(0o755)
        env = {"PATH": f"{tmp_path}:{os.environ['PATH']}", "PROJECT_ID": "p", "REGION": "r"}
        done = subprocess.run(
            [REPO_ROOT / "deploy" / "destroy.sh"],
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )
        return done.returncode, done.stdout + done.stderr, log.read_text()

    return run


def test_deletes_a_deployed_service(destroy):
    code, _, calls = destroy("echo docs-triage")
    assert code == 0 and "run services delete docs-triage" in calls


def test_nothing_deployed_is_fine(destroy):
    code, output, calls = destroy("true")
    assert code == 0 and "isn't deployed" in output and "delete" not in calls


def test_a_failed_check_is_not_reported_as_destroyed(destroy):
    code, output, _ = destroy("echo 'login expired' >&2; exit 1")
    assert code != 0 and "login expired" in output and "isn't deployed" not in output
