"""Single-origin production entry point for the API and built Vite application."""

from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from .config import PROJECT_ROOT
from .main import create_app as create_api


def mount_frontend(app: FastAPI, dist: Path) -> None:
    index = dist / "index.html"
    if not index.is_file():
        raise RuntimeError("Build the frontend before starting the combined service.")
    app.mount("/assets", StaticFiles(directory=dist / "assets"), name="assets")

    @app.api_route("/{spa_path:path}", methods=["GET", "HEAD"], include_in_schema=False)
    async def frontend(spa_path: str) -> FileResponse:
        if spa_path.split("/", 1)[0] in {"api", "assets"}:
            raise HTTPException(status_code=404)
        return FileResponse(index, headers={
            "Cache-Control": "no-cache",
            "X-Content-Type-Options": "nosniff",
            "Referrer-Policy": "no-referrer",
            "Content-Security-Policy": "frame-ancestors 'none'; object-src 'none'; base-uri 'self'",
        })


def create_app() -> FastAPI:
    app = create_api()
    mount_frontend(app, PROJECT_ROOT / "frontend" / "dist")
    return app
