from __future__ import annotations

from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles

from mf_faq import __version__
from mf_faq.api.routes import health, meta, threads
from mf_faq.config import get_settings

# apps/api/mf_faq/api/app.py → apps/web/dist
_WEB_DIST = Path(__file__).resolve().parents[3] / "web" / "dist"


@asynccontextmanager
async def lifespan(_app: FastAPI):
    settings = get_settings()
    from mf_faq.observability import configure_logging, log_event
    from mf_faq.thread_store import get_thread_store

    configure_logging()
    get_thread_store(settings)
    log_event("api_start", version=__version__)
    yield


def _mount_web_ui(app: FastAPI) -> None:
    """Serve the Vite build at `/` so http://127.0.0.1:8000 is the chat UI."""
    dist = _WEB_DIST
    index = dist / "index.html"
    if not index.is_file():
        @app.get("/", include_in_schema=False)
        def root_docs_fallback() -> RedirectResponse:
            return RedirectResponse(url="/docs")

        return

    assets = dist / "assets"
    if assets.is_dir():
        app.mount("/assets", StaticFiles(directory=str(assets)), name="web_assets")

    vite_svg = dist / "vite.svg"
    if vite_svg.is_file():

        @app.get("/vite.svg", include_in_schema=False)
        def vite_icon() -> FileResponse:
            return FileResponse(vite_svg)

    @app.get("/", include_in_schema=False)
    def spa_index() -> FileResponse:
        return FileResponse(index)


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title="Mutual Fund FAQ Assistant",
        description=(
            "Facts-only RAG FAQ for five HDFC Direct Growth schemes. "
            "No investment advice. Base path: `/api/v1`."
        ),
        version=__version__,
        docs_url="/docs",
        redoc_url="/redoc",
        lifespan=lifespan,
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    prefix = "/api/v1"
    app.include_router(health.router, prefix=prefix)
    app.include_router(meta.router, prefix=prefix)
    app.include_router(threads.router, prefix=prefix)

    _mount_web_ui(app)
    return app


app = create_app()
