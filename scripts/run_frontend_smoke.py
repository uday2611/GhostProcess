"""Run Playwright against a disposable simulation and the production build."""

import argparse
from pathlib import Path
from shutil import which
import socket
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Thread
from time import monotonic, sleep
from urllib.error import URLError
from urllib.request import urlopen

import httpx
from fastapi import HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from openai import RateLimitError
import uvicorn

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.config import Settings
from app.main import create_app
from app.simulation.rules import default_invariants
from benchmark_reasoners import OfflineReasoner


class BrowserSmokeReasoner(OfflineReasoner):
    def structured(self, schema, context, timeout):
        sleep(0.12)
        if context["incident"]["environment"] == "recruitment":
            response = httpx.Response(429, request=httpx.Request("POST", "https://provider.example/v1"))
            raise RateLimitError("simulated provider rate limit", response=response, body=None)
        return super().structured(schema, context, timeout)


def wait_ready(url: str, alive) -> None:
    deadline = monotonic() + 30
    while alive() and monotonic() < deadline:
        try:
            with urlopen(url, timeout=0.7) as response:
                if response.status == 200:
                    return
        except (URLError, TimeoutError):
            sleep(0.15)
    raise RuntimeError(f"Smoke test server did not become ready at {url}.")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--serve-only", action="store_true", help="Start the disposable application for a separate browser runner.")
    parser.add_argument("--public-demo", action="store_true", help="Test the hosted public-demo authentication and isolation flow.")
    parser.add_argument("--port", type=int, default=8001, help="Local port for --serve-only (default 8001).")
    args = parser.parse_args()
    if not 1 <= args.port <= 65535 or (args.port != 8001 and not args.serve_only):
        parser.error("Use a valid port with --serve-only. Browser tests run on port 8001.")
    # Closed tabs retain their isolated sessions until expiry. Allow repeated
    # rehearsals without changing the hosted or automated-test quotas.
    local_limits = {"demo_max_sessions": 50} if args.serve_only and args.public_demo else {}
    frontend = ROOT / "frontend"
    modules = frontend / "node_modules"
    dist = frontend / "dist"
    node = which("node")
    if not (dist / "index.html").is_file() or (not args.serve_only and not node):
        raise RuntimeError("Install Node dependencies and build the frontend before running smoke tests.")
    with socket.socket() as probe:
        try:
            probe.bind(("127.0.0.1", args.port))
        except OSError as error:
            raise RuntimeError(f"Cannot reserve smoke test port {args.port}.") from error
    scratch = ROOT / ".pytest_cache"
    scratch.mkdir(exist_ok=True)
    with TemporaryDirectory(prefix="browser-smoke-", dir=scratch) as directory:
        database = (Path(directory) / "smoke.sqlite").as_posix()
        settings = Settings(
            _env_file=None, database_url=f"sqlite:///{database}",
            simulation_token="frontend-smoke-operator", llm_provider="disabled",
            simulation_invariants=default_invariants(), recovery_auto_max_affected_records=1,
            public_demo=args.public_demo, require_llm=args.public_demo, demo_storage_dir=Path(directory),
            **local_limits,
        )
        # Only the automated operator suite expects the synthetic Recruitment 429.
        reasoner = OfflineReasoner() if args.serve_only or args.public_demo else BrowserSmokeReasoner()
        app = create_app(settings, reasoner=reasoner)
        app.mount("/assets", StaticFiles(directory=dist / "assets"), name="smoke-assets")

        @app.get("/{spa_path:path}", include_in_schema=False)
        async def index(spa_path: str) -> FileResponse:
            if spa_path == "api" or spa_path.startswith("api/"):
                raise HTTPException(status_code=404)
            return FileResponse(dist / "index.html")

        server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=args.port, access_log=False))
        if args.serve_only:
            server.run()
            return 0
        thread = Thread(target=server.run, daemon=True)
        thread.start()
        try:
            wait_ready("http://127.0.0.1:8001/api/v1/health", thread.is_alive)
            return subprocess.run(
                [node, str(modules / "@playwright/test/cli.js"), "test",
                 "demo.spec.ts" if args.public_demo else "console.spec.ts"],
                cwd=frontend, check=False,
            ).returncode
        finally:
            server.should_exit = True
            thread.join(timeout=10)


if __name__ == "__main__":
    sys.exit(main())
