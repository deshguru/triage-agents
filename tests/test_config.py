import pytest

from docs_triage.config import DEFAULT_MODEL, REPO_ROOT, load_settings


def test_defaults():
    s = load_settings({})
    assert s.model == DEFAULT_MODEL == "anthropic:claude-sonnet-5-5"
    assert s.agent_user_id == "USR-1000"
    assert s.data_dir == REPO_ROOT / "data" and s.db_dir == REPO_ROOT / "var"
    assert s.max_runs_per_hour == 30
    assert s.app_env == "local" and s.git_commit == "unknown"


def test_database_paths():
    s = load_settings({"TRIAGE_DB_DIR": "/some/dir"})
    assert str(s.tracker_db) == "/some/dir/tracker.db"
    assert str(s.git_db) == "/some/dir/git_host.db"


@pytest.mark.parametrize(
    ("name", "value", "field", "expected"),
    [
        ("MODEL", "openai:some-model", "model", "openai:some-model"),
        ("AGENT_USER_ID", "USR-9", "agent_user_id", "USR-9"),
        ("MAX_RUNS_PER_HOUR", "5", "max_runs_per_hour", 5),
        ("APP_ENV", "prod", "app_env", "prod"),
        ("GIT_COMMIT", "abc1234", "git_commit", "abc1234"),
    ],
)
def test_env_overrides(name, value, field, expected):
    assert getattr(load_settings({name: value}), field) == expected


def test_directory_overrides(tmp_path):
    s = load_settings({"TRIAGE_DATA_DIR": str(tmp_path / "d"), "TRIAGE_DB_DIR": str(tmp_path)})
    assert s.data_dir == tmp_path / "d" and s.db_dir == tmp_path


def test_empty_strings_fall_back_to_defaults():
    names = [
        "MODEL",
        "AGENT_USER_ID",
        "TRIAGE_DATA_DIR",
        "TRIAGE_DB_DIR",
        "MAX_RUNS_PER_HOUR",
        "APP_ENV",
        "GIT_COMMIT",
    ]
    assert load_settings(dict.fromkeys(names, "")) == load_settings({})
