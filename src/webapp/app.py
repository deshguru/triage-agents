"""The demo web app: an Acme docs site with a feedback widget, and an API that runs the agent.

One process, one user at a time: agent runs are serialized with a lock, and the mock data is
rebuilt on every start.
"""

from __future__ import annotations

import asyncio
import json
import re
from collections.abc import AsyncIterator, Callable
from contextlib import aclosing, asynccontextmanager
from functools import partial
from pathlib import Path
from typing import Any, Literal, get_args

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from markdown_it import MarkdownIt
from pydantic import BaseModel, Field

from docs_triage.agent import build_agent
from docs_triage.clients.docs_site import MockDocsSiteClient
from docs_triage.clients.tracker import MockTrackerClient
from docs_triage.config import REPO_ROOT, Settings
from docs_triage.runner import stream_run
from docs_triage.seed.build import build_all
from docs_triage.seed.people import PRODUCT_NAMES
from docs_triage.trigger import create_feedback_item
from docs_triage.urlmap import DOCS_HOST
from webapp.limits import RunLimiter

Mode = Literal["triage", "analysis"]

HERE = Path(__file__).parent
SCENARIOS_DIR = REPO_ROOT / "scenarios"

# html=False shows any HTML in the source as text.
markdown = MarkdownIt("commonmark", {"html": False}).enable("table")
# Notes are written line by line, so a single line break counts. They can quote readers, so images
# are off: loading one would tell its host who opened the page.
note_markdown = MarkdownIt("commonmark", {"html": False, "breaks": True}).disable("image")


def render_note(body: str) -> str:
    """A note as HTML. A new section ends a list, which plain Markdown needs a blank line for."""
    return note_markdown.render(re.sub(r"\n(?=\*\*|@)", "\n\n", body))


class Feedback(BaseModel):
    page_url: str = Field(max_length=500)
    rating: Literal["up", "down"]
    comment: str = Field(default="", max_length=5000)
    submitter_email: str = Field(min_length=3, max_length=254)


class LazyAgent:
    """Builds the agent on its first run, so that a missing API key fails that run, not the app."""

    def __init__(self, factory: Callable[[], Any]):
        self._factory = factory
        self._agent = None

    async def astream(self, *args, **kwargs):
        if self._agent is None:
            self._agent = self._factory()
        async with aclosing(self._agent.astream(*args, **kwargs)) as updates:
            async for update in updates:
                yield update


async def run_events(
    agent, item_id: str, mode: Mode, settings: Settings, trace_urls: dict[str, str]
) -> AsyncIterator[str]:
    """One run as server-sent events. A run that doesn't finish leaves the item as it was: a
    half-triaged item would look done, and the agent would refuse to touch it again."""
    tracker = MockTrackerClient(settings.tracker_db)
    before = tracker.checkpoint(item_id)
    finished = False
    try:
        async with aclosing(stream_run(agent, item_id, mode, settings)) as run:
            async for event in run:
                if event.kind == "error":
                    tracker.restore(before)  # before the browser hears about it
                    finished = True
                elif event.kind == "reply":
                    finished = True
                    if event.data["trace_url"]:
                        trace_urls[item_id] = event.data["trace_url"]
                yield f"event: {event.kind}\ndata: {json.dumps(event.data)}\n\n"
    finally:
        if not finished:
            tracker.restore(before)


class LockedStream(StreamingResponse):
    """An event stream that releases the run lock when it ends, however it ends.

    The release is here and not in the generator, because a generator that never starts (the
    client is already gone) never reaches its ``finally``.
    """

    def __init__(self, events: AsyncIterator[str], lock: asyncio.Lock):
        super().__init__(
            events,
            media_type="text/event-stream",
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        )
        self._events, self._lock = events, lock

    async def __call__(self, scope, receive, send) -> None:
        try:
            await super().__call__(scope, receive, send)
        finally:
            try:
                await self._events.aclose()  # stops the agent if the client left early
            finally:
                self._lock.release()


def _pages_by_product(root: Path) -> list[dict]:
    products = []
    for slug, name in PRODUCT_NAMES.items():
        pages = []
        for file in sorted((root / slug).rglob("*.md")):
            title = file.read_text(encoding="utf-8").splitlines()[0].removeprefix("# ")
            path = file.relative_to(root).with_suffix("").as_posix()
            pages.append({"title": title, "path": path})
        products.append({"name": name, "pages": pages})
    return products


def _presets(page_url: str) -> list[dict]:
    """The scenarios about this page, as one-click fillers for the feedback widget."""
    presets = []
    # Main scenarios (s1, s2, ...) before the edge cases (e1, ...).
    files = SCENARIOS_DIR.glob("*.json")
    for file in sorted(files, key=lambda f: (f.stem[0] != "s", f.stem)):
        scenario = json.loads(file.read_text(encoding="utf-8"))
        if scenario["page_url"] == page_url:
            case, label = file.stem.split("-", 1)
            presets.append({**scenario, "label": f"{case}: {label.replace('-', ' ')}"})
    return presets


def create_app(settings: Settings, agent_factory: Callable[[Mode], Any] | None = None) -> FastAPI:
    """The app for ``settings``. ``agent_factory`` builds the agent for a mode, by default the real
    one. The analysis agent gets no write tools: "changes nothing" shouldn't rest on the prompt."""
    if agent_factory is None:

        def agent_factory(mode: Mode):
            return build_agent(settings, read_only=mode == "analysis")

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        build_all(settings)
        yield

    # docs_url and friends are off: /docs is the Acme docs site here.
    app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
    app.mount("/static", StaticFiles(directory=HERE / "static"), name="static")
    templates = Jinja2Templates(directory=HERE / "templates")

    tracker = MockTrackerClient(settings.tracker_db)
    docs_site = MockDocsSiteClient(settings.data_dir / "docs_site")
    agents = {mode: LazyAgent(partial(agent_factory, mode)) for mode in get_args(Mode)}
    limiter = RunLimiter(settings.max_runs_per_hour)
    run_lock = asyncio.Lock()
    trace_urls: dict[str, str] = {}  # item id -> trace of its last run

    def find_item(item_id: str) -> dict | None:
        try:
            return tracker.get_feedback_item(item_id)
        except ValueError:
            return None

    def refuse_if_running() -> None:
        if run_lock.locked():
            raise HTTPException(409, "another run is in progress")

    def not_found(request: Request, what: str, back_url: str, back_text: str) -> HTMLResponse:
        context = {"what": what, "back_url": back_url, "back_text": back_text}
        return templates.TemplateResponse(request, "not_found.html", context, status_code=404)

    # --- docs site -------------------------------------------------------------------------

    @app.get("/", response_class=HTMLResponse)
    def home(request: Request):
        products = _pages_by_product(settings.data_dir / "docs_site")
        return templates.TemplateResponse(request, "home.html", {"products": products})

    @app.get("/docs/{product}/{path:path}", response_class=HTMLResponse)
    def doc_page(request: Request, product: str, path: str):
        page_url = f"https://{DOCS_HOST}/{product}/{path}"
        try:
            page = docs_site.fetch_page(page_url)
        except ValueError:
            page = None
        if page is None:
            return not_found(request, "page", "/", "Back to the documentation")
        context = {
            "title": page.splitlines()[0].removeprefix("# "),
            "content": markdown.render(page),
            "page_url": page_url,
            "presets": _presets(page_url),
        }
        return templates.TemplateResponse(request, "doc_page.html", context)

    # --- triage queue ----------------------------------------------------------------------

    @app.get("/queue", response_class=HTMLResponse)
    def queue(request: Request):
        return templates.TemplateResponse(request, "queue.html", {"items": tracker.list_items()})

    @app.get("/queue/{item_id}", response_class=HTMLResponse)
    def item_page(request: Request, item_id: str):
        item = find_item(item_id)
        if item is None:
            return not_found(request, "item", "/queue", "Back to the triage queue")
        context = {
            "item": item,
            "docs_path": item["page_url"].replace(f"https://{DOCS_HOST}/", "/docs/", 1),
            "notes": [{**c, "html": render_note(c["body"])} for c in item["comments"]],
            "history": tracker.get_history(item["id"]),
            "trace_url": trace_urls.get(item["id"]),
        }
        return templates.TemplateResponse(request, "item.html", context)

    # --- API -------------------------------------------------------------------------------

    @app.post("/api/feedback", status_code=201)
    def submit_feedback(feedback: Feedback) -> dict:
        try:
            page = docs_site.fetch_page(feedback.page_url)
        except ValueError as e:
            raise HTTPException(400, str(e)) from e
        if page is None:
            raise HTTPException(400, f"no such page: {feedback.page_url}")
        return {"item_id": create_feedback_item(settings, feedback.model_dump())}

    @app.get("/api/items/{item_id}/run")
    async def run_agent(item_id: str, mode: Mode = "triage"):
        item = find_item(item_id)
        if item is None:
            raise HTTPException(404, f"no such item: {item_id}")
        refuse_if_running()
        if not limiter.try_acquire():
            raise HTTPException(429, f"run limit reached ({limiter.max_per_hour} per hour)")
        await run_lock.acquire()  # free, so this doesn't wait

        events = run_events(agents[mode], item["id"], mode, settings, trace_urls)
        return LockedStream(events, run_lock)

    @app.post("/api/reset")
    async def reset() -> dict:
        """Rebuild the mock data. Refused during a run, which would lose its item."""
        refuse_if_running()
        async with run_lock:
            await asyncio.to_thread(build_all, settings)
            trace_urls.clear()
        return {"status": "reset"}

    @app.get("/healthz")
    def health() -> dict:
        return {"status": "ok"}

    return app
