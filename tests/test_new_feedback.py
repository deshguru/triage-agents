"""The command-line trigger, against a stand-in for the web API."""

import json

import httpx
import pytest

from docs_triage.config import REPO_ROOT
from docs_triage.trigger import load_scenario
from scripts.new_feedback import main, make_client

STREAM = (
    'event: tool\ndata: {"name": "get_feedback_item"}\n\n'
    'event: tool\ndata: {"name": "reassign_item"}\n\n'
    'event: reply\ndata: {"text": "Assigned to Priya."}\n\n'
    'event: trace\ndata: {"url": "https://smith.example/1"}\n\n'
)


def client(run_response, seen=None):
    def handle(request: httpx.Request) -> httpx.Response:
        if seen is not None:
            seen.append((request.method, request.url.path, request.content))
        if request.url.path == "/api/feedback":
            return httpx.Response(201, json={"item_id": "FB-24817"})
        return run_response

    return httpx.Client(transport=httpx.MockTransport(handle), base_url="http://test")


def test_posts_the_scenario_and_prints_the_run(capsys):
    seen = []
    main(["1"], client=client(httpx.Response(200, text=STREAM), seen))
    out = capsys.readouterr().out
    assert "FB-24817" in out and "→ get_feedback_item" in out and "→ reassign_item" in out
    assert "Assigned to Priya." in out and "https://smith.example/1" in out
    assert [(m, path) for m, path, _ in seen] == [
        ("POST", "/api/feedback"),
        ("POST", "/api/items/FB-24817/run"),
    ]
    assert json.loads(seen[0][2]) == load_scenario("1", REPO_ROOT / "scenarios")


def test_existing_item_is_not_created_again(capsys):
    seen = []
    main(["--existing", "24809"], client=client(httpx.Response(200, text=STREAM), seen))
    assert [path for _, path, _ in seen] == ["/api/items/FB-24809/run"]


@pytest.mark.parametrize(
    ("status", "detail"),
    [(409, "another run is in progress"), (429, "run limit reached (30 per hour)")],
)
def test_refused_run_exits_with_the_servers_message(status, detail):
    with pytest.raises(SystemExit) as e:
        main(["1"], client=client(httpx.Response(status, json={"detail": detail})))
    assert detail in str(e.value)  # a string exit code prints it and exits with 1


def test_failed_run_exits_with_its_message():
    stream = 'event: error\ndata: {"message": "invalid x-api-key"}\n\n'
    with pytest.raises(SystemExit) as e:
        main(["1"], client=client(httpx.Response(200, text=stream)))
    assert "invalid x-api-key" in str(e.value)


def test_stream_that_stops_early_is_a_failure():
    stream = 'event: tool\ndata: {"name": "find_user"}\n\n'
    with pytest.raises(SystemExit) as e:
        main(["1"], client=client(httpx.Response(200, text=stream)))
    assert "before the agent replied" in str(e.value)


def test_unreachable_server():
    def refuse(request):
        raise httpx.ConnectError("refused")

    broken = httpx.Client(transport=httpx.MockTransport(refuse), base_url="http://test")
    with pytest.raises(SystemExit) as e:
        main(["1"], client=broken)
    assert "Can't reach http://test" in str(e.value) and "uvicorn" in str(e.value)


@pytest.mark.parametrize("argv", [[], ["1", "--existing", "FB-1"], ["--existing", "banana"]])
def test_bad_arguments(argv):
    with pytest.raises(SystemExit) as e:
        main(argv)
    assert e.value.code == 2


def test_no_trace_link_is_fine(capsys):
    stream = 'event: reply\ndata: {"text": "Done."}\n\n'
    main(["1"], client=client(httpx.Response(200, text=stream)))
    out = capsys.readouterr().out
    assert "Done." in out and "Trace" not in out


@pytest.mark.parametrize("status", [302, 401, 403])
def test_sign_in_needed(status):
    """What Identity-Aware Proxy answers without a valid token."""

    def handle(request):
        return httpx.Response(status, text="Invalid IAP credentials")

    gated = httpx.Client(transport=httpx.MockTransport(handle), base_url="https://app.example")
    with pytest.raises(SystemExit) as e:
        main(["1"], client=gated)
    assert "IAP_TOKEN" in str(e.value)


def test_token_is_sent_only_when_set():
    assert "authorization" not in make_client("http://127.0.0.1:8080", None).headers
    assert make_client("https://app.example", "T").headers["authorization"] == "Bearer T"


def test_token_never_goes_over_plain_http(monkeypatch):
    monkeypatch.setenv("IAP_TOKEN", "T")
    with pytest.raises(SystemExit) as e:
        main(["1", "--url", "http://app.example"])
    assert "https" in str(e.value)
