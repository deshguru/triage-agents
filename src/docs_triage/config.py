"""Runtime settings, read from environment variables with laptop-friendly defaults."""

from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]

DEFAULT_MODEL = "anthropic:claude-sonnet-5-5"


@dataclass(frozen=True)
class Settings:
    model: str = DEFAULT_MODEL
    # The service user the agent acts as in the tracker. The triager is NOT configured here:
    # the agent reads the current triager from the team wiki at run time.
    agent_user_id: str = "USR-1000"
    data_dir: Path = REPO_ROOT / "data"
    db_dir: Path = REPO_ROOT / "var"
    max_runs_per_hour: int = 30
    app_env: str = "local"  # local | prod; tags every trace
    git_commit: str = "unknown"

    @property
    def tracker_db(self) -> Path:
        return self.db_dir / "tracker.db"

    @property
    def git_db(self) -> Path:
        return self.db_dir / "git_host.db"


def load_settings(env: Mapping[str, str] | None = None) -> Settings:
    """Settings from ``env`` (default: the process environment). Empty values mean "unset"."""
    env = os.environ if env is None else env
    defaults = Settings()
    return Settings(
        model=env.get("MODEL") or defaults.model,
        agent_user_id=env.get("AGENT_USER_ID") or defaults.agent_user_id,
        data_dir=Path(env.get("TRIAGE_DATA_DIR") or defaults.data_dir),
        db_dir=Path(env.get("TRIAGE_DB_DIR") or defaults.db_dir),
        max_runs_per_hour=int(env.get("MAX_RUNS_PER_HOUR") or defaults.max_runs_per_hour),
        app_env=env.get("APP_ENV") or defaults.app_env,
        git_commit=env.get("GIT_COMMIT") or defaults.git_commit,
    )
