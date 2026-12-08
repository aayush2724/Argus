from pathlib import Path
from typing import Literal

from fastapi import FastAPI, Request
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel


class Health(BaseModel):
    status: Literal["ok"] = "ok"


def create_app() -> FastAPI:
    root = Path(__file__).resolve().parent
    templates = Jinja2Templates(directory=root / "templates")
    app = FastAPI(title="Argus", docs_url=None, redoc_url=None)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost"])
    app.mount("/static", StaticFiles(directory=root / "static"), name="static")

    @app.get("/api/health")
    def health() -> Health:
        return Health()

    @app.get("/", response_class=HTMLResponse)
    def index(request: Request) -> HTMLResponse:
        return templates.TemplateResponse(
            request,
            "index.html",
            headers={
                "Content-Security-Policy": (
                    "default-src 'none'; style-src 'self'; base-uri 'none'; "
                    "frame-ancestors 'none'; form-action 'self'"
                )
            },
        )

    return app
