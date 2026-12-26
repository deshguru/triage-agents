"""Fixtures for the end-to-end tests. See harness.py for the World helper."""

import os

import pytest

from docs_triage.config import load_settings
from docs_triage.seed.build import build_all
from e2e.harness import KEY_FOR_PROVIDER, World


@pytest.fixture
def world(tmp_path):
    settings = load_settings({**os.environ, "TRIAGE_DB_DIR": str(tmp_path / "var")})
    key = KEY_FOR_PROVIDER.get(settings.model.split(":", 1)[0])
    if key and not os.environ.get(key):
        pytest.skip(f"{key} not set (MODEL={settings.model})")
    build_all(settings)
    return World(settings)
