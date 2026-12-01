from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.staticfiles import StaticFiles

from app.api.api import api_router
from app.core.config import BACKEND, Settings, read_settings
from app.db.database import initialize


def create_app(config: Settings | None = None) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        settings = config or read_settings()
        settings.validate()
        initialize(settings)
        app.state.settings = settings
        yield

    app = FastAPI(title="Отметка · Группа 4415", lifespan=lifespan)
    app.include_router(api_router)

    @app.middleware("http")
    async def protect_private_responses(request: Request, call_next):
        response = await call_next(request)
        if request.url.path.startswith("/api/") or request.url.path == "/":
            response.headers["Cache-Control"] = "no-store"
        response.headers["Referrer-Policy"] = "no-referrer"
        return response

    dist = BACKEND.parent / "frontend" / "dist"
    if (dist / "index.html").is_file():
        app.mount("/", StaticFiles(directory=dist, html=True), name="frontend")
    else:
        @app.get("/", include_in_schema=False)
        def root():
            return {"app": "Отметка · 4415", "docs": "/docs", "health": "/api/health"}

    return app


app = create_app()
