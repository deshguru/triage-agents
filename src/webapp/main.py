"""Entry point: ``uvicorn webapp.main:app``."""

import logging
import sys

from dotenv import load_dotenv

from docs_triage.config import REPO_ROOT, load_settings
from webapp.app import create_app

load_dotenv(REPO_ROOT / ".env")

# The agent's log lines are already JSON. Print them bare, so that Cloud Logging can parse them.
_handler = logging.StreamHandler(sys.stdout)
_handler.setFormatter(logging.Formatter("%(message)s"))
_agent_log = logging.getLogger("docs_triage")
_agent_log.addHandler(_handler)
_agent_log.setLevel(logging.INFO)
_agent_log.propagate = False

app = create_app(load_settings())
