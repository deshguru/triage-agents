"""The demo web app: an Acme docs site with a feedback widget, and an API that runs the agent.

One process, one user at a time: agent runs are serialized with a lock, and the mock data is
rebuilt on every start.
"""

from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator, Callable
from contextlib import aclosing, asynccontextmanager
from pathlib import Path
from typing import Any, Literal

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

HERE = Path(__file__).parent
SCENARIOS_DIR = REPO_ROOT / "scenarios"

# html=False shows any HTML in the source as text. Reader comments go through here too.
markdown = MarkdownIt("commonmark", {"html": False}).enable("table")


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
    for file in sorted(SCENARIOS_DIR.glob("*.json")):
        scenario = json.loads(file.read_text(encoding="utf-8"))
        if scenario["page_url"] == page_url:
            case, label = file.stem.split("-", 1)
            presets.append({**scenario, "label": f"{case}: {label.replace('-', ' ')}"})
    return presets


def create_app(settings: Settings, agent_factory: Callable[[], Any] | None = None) -> FastAPI:
    """The app for ``settings``. ``agent_factory`` defaults to the real agent on those settings."""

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
    agent = LazyAgent(agent_factory or (lambda: build_agent(settings)))
    limiter = RunLimiter(settings.max_runs_per_hour)
    run_lock = asyncio.Lock()

    def find_item(item_id: str) -> dict | None:
        try:
            return tracker.get_feedback_item(item_id)
        except ValueError:
            return None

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
            raise HTTPException(404, "page not found")
        context = {
            "title": page.splitlines()[0].removeprefix("# "),
            "content": markdown.render(page),
            "page_url": page_url,
            "presets": _presets(page_url),
        }
        return templates.TemplateResponse(request, "doc_page.html", context)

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
    async def run_agent(item_id: str, mode: Literal["triage", "analysis"] = "triage"):
        item = find_item(item_id)
        if item is None:
            raise HTTPException(404, f"no such item: {item_id}")
        if run_lock.locked():
            raise HTTPException(409, "another run is in progress")
        if not limiter.try_acquire():
            raise HTTPException(429, f"run limit reached ({limiter.max_per_hour} per hour)")
        await run_lock.acquire()  # free, so this doesn't wait

        async def events() -> AsyncIterator[str]:
            async with aclosing(stream_run(agent, item["id"], mode, settings)) as run:
                async for event in run:
                    yield f"event: {event.kind}\ndata: {json.dumps(event.data)}\n\n"

        return LockedStream(events(), run_lock)

    @app.get("/healthz")
    def health() -> dict:
        return {"status": "ok"}

    return app
