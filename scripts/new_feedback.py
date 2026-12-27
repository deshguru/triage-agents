"""Send a scenario's feedback to the web app, and print what the agent does with it.

  uv run python scripts/new_feedback.py 1                     # scenario s1
  uv run python scripts/new_feedback.py e2
  uv run python scripts/new_feedback.py --existing FB-24809   # run the agent on an existing item

Needs the web app: uv run uvicorn webapp.main:app --port 8080
For the deployed app, pass --url and set IAP_TOKEN (see docs/deploy-guide.md).
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from collections.abc import Iterator

import httpx

from docs_triage.clients.tracker import normalize_item_id
from docs_triage.config import REPO_ROOT
from docs_triage.trigger import load_scenario

DEFAULT_URL = "http://127.0.0.1:8080"


def _check(response: httpx.Response) -> None:
    """Exit with the server's own message if it refused the request."""
    if response.is_success:
        return
    response.read()
    if response.status_code in (302, 401, 403):  # the web app itself never answers with these
        sys.exit("This app needs a sign-in. Set IAP_TOKEN: see docs/deploy-guide.md.")
    try:
        detail = response.json()["detail"]
    except (ValueError, KeyError, TypeError):
        detail = response.reason_phrase
    sys.exit(f"The server refused ({response.status_code}): {detail}")


def _events(response: httpx.Response) -> Iterator[tuple[str, dict]]:
    kind = ""
    for line in response.iter_lines():
        if line.startswith("event: "):
            kind = line.removeprefix("event: ")
        elif line.startswith("data: "):
            yield kind, json.loads(line.removeprefix("data: "))


def run(client: httpx.Client, item_id: str) -> None:
    with client.stream("POST", f"/api/items/{item_id}/run") as response:
        _check(response)
        replied = False
        for kind, data in _events(response):
            if kind == "tool":
                print(f"  → {data['name']}", flush=True)
            elif kind == "error":
                sys.exit(f"The run failed: {data['message']}")
            elif kind == "reply":
                print(f"\n{data['text']}", flush=True)
                replied = True
            elif kind == "trace":
                print(f"\nTrace: {data['url']}")
    if not replied:
        sys.exit("The connection ended before the agent replied.")


def make_client(url: str, token: str | None) -> httpx.Client:
    if token and not url.startswith("https://"):
        sys.exit("IAP_TOKEN is set, but it can only be sent to an https:// address.")
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    # A run can take a minute or more between events.
    return httpx.Client(base_url=url, headers=headers, timeout=httpx.Timeout(10, read=300))


def main(argv: list[str] | None = None, client: httpx.Client | None = None) -> None:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("scenario", nargs="?", help="number, case or name: 1, s1, e2")
    parser.add_argument("--existing", metavar="FB-ID", help="run the agent on an existing item")
    parser.add_argument("--url", default=DEFAULT_URL, help=f"the web app (default {DEFAULT_URL})")
    args = parser.parse_args(argv)
    if bool(args.scenario) == bool(args.existing):
        parser.error("give either a scenario or --existing FB-ID")

    client = client or make_client(args.url, os.environ.get("IAP_TOKEN"))
    try:
        if args.existing:
            try:
                item_id = normalize_item_id(args.existing)
            except ValueError as e:
                parser.error(str(e))
        else:
            scenario = load_scenario(args.scenario, REPO_ROOT / "scenarios")
            response = client.post("/api/feedback", json=scenario)
            _check(response)
            item_id = response.json()["item_id"]
        print(f"{item_id}: the agent is working")
        run(client, item_id)
    except httpx.ConnectError:
        sys.exit(
            f"Can't reach {str(client.base_url).rstrip('/')}. Start the web app first:"
            " uv run uvicorn webapp.main:app --port 8080"
        )


if __name__ == "__main__":
    main()
