import os

import pytest

from docs_triage.config import load_settings

os.environ["LANGSMITH_TRACING"] = "false"  # offline tests never send traces


@pytest.fixture
def settings(tmp_path):
    return load_settings({"TRIAGE_DB_DIR": str(tmp_path)})
