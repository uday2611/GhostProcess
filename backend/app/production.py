from asyncio import timeout
from collections import OrderedDict
from threading import Lock
from time import monotonic

from starlette.datastructures import Headers, MutableHeaders
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from .config import Settings
from .demo import LimitReached, Window


class RequestLimits:
    def __init__(self, settings: Settings):
        self.settings = settings
        self._total = Window(60, settings.api_requests_per_minute)
        self._peers: OrderedDict[str, Window] = OrderedDict()
        self._lock = Lock()

    def check(self, peer: str) -> int | None:
        with self._lock:
            now = monotonic()
            retry = self._total.take(now)
            if retry is not None:
                return retry
            window = self._peers.pop(peer, None)
            if window is None:
                if len(self._peers) >= 2048:
                    self._peers.popitem(last=False)
                window = Window(60, self.settings.api_peer_requests_per_minute)
            self._peers[peer] = window
            return window.take(now)


def under(path: str, prefix: str) -> bool:
    return path == prefix or path.startswith(prefix + "/")


class ProductionGuard:
    def __init__(self, app: ASGIApp, settings: Settings):
        self.app = app
        self.settings = settings
        self.limits = RequestLimits(settings)

    async def __call__(self, scope: Scope, receive: Receive, send: Send):
        path = scope.get("path", "").rstrip("/")
        if scope["type"] != "http" or not under(path, "/api"):
            await self.app(scope, receive, send)
            return

        async def api_send(message: Message):
            if message["type"] == "http.response.start":
                headers = MutableHeaders(scope=message)
                headers["Cache-Control"] = "no-store"
                headers["X-Content-Type-Options"] = "nosniff"
            await send(message)

        async def reject(status: int, message: str, **kwargs):
            await JSONResponse({"detail": message, **kwargs.pop("data", {})}, status, **kwargs)(
                scope, receive, api_send,
            )

        method = scope["method"]
        if path in ("/api/v1/health", "/api/v1/ready") or method == "OPTIONS":
            await self.app(scope, receive, api_send)
            return

        peer = scope["client"][0] if scope.get("client") else "unknown"
        retry = self.limits.check(peer)
        if retry is not None:
            await reject(429, "The API request rate limit was reached.", headers={"Retry-After": str(retry)})
            return

        headers = Headers(scope=scope)
        manager = scope["app"].state.demo_manager if self.settings.public_demo else None
        demo = None
        stream = method == "GET" and path.startswith("/api/v1/recovery/runs/") and path.endswith("/activity")
        if self.settings.public_demo and (
            under(path, "/api/v1/environments") or under(path, "/api/v1/recovery")
            or path == "/api/v1/demo/sessions/current"
        ):
            if manager is None:
                await reject(503, "The demo session service is starting.")
                return
            scheme, _, token = headers.get("authorization", "").partition(" ")
            try:
                if scheme.lower() == "bearer" and 1 <= len(token) <= 128:
                    demo = manager.acquire(
                        token,
                        mutation=method == "POST" and under(path, "/api/v1/environments"),
                        start=method == "POST" and path == "/api/v1/recovery/runs", stream=stream,
                    )
            except LimitReached as error:
                retry_header = {"Retry-After": str(error.retry_after)} if error.retry_after else None
                await reject(429, error.detail, headers=retry_header)
                return
            if demo is None:
                await reject(
                    401, "Start an isolated demo session or renew an expired session.",
                    headers={"WWW-Authenticate": "Bearer"}, data={"code": "demo_session_required"},
                )
                return
            Request(scope).state.demo = demo

        try:
            if method in ("POST", "PUT", "PATCH", "DELETE"):
                limit = self.settings.api_max_body_bytes
                try:
                    declared = int(headers.get("content-length", "0"))
                except ValueError:
                    await reject(400, "Invalid content length.")
                    return
                if declared < 0 or declared > limit:
                    await reject(413, "The request body exceeds the API limit.")
                    return
                body = bytearray()
                try:
                    async with timeout(10):
                        while True:
                            message = await receive()
                            if message["type"] == "http.disconnect":
                                return
                            chunk = message.get("body", b"")
                            if len(body) + len(chunk) > limit:
                                await reject(413, "The request body exceeds the API limit.")
                                return
                            body.extend(chunk)
                            if not message.get("more_body", False):
                                break
                except TimeoutError:
                    await reject(408, "The request body did not arrive in time.")
                    return

                pending = True

                async def buffered_receive() -> Message:
                    nonlocal pending
                    if pending:
                        pending = False
                        return {"type": "http.request", "body": bytes(body), "more_body": False}
                    return await receive()

                await self.app(scope, buffered_receive, api_send)
            else:
                await self.app(scope, receive, api_send)
        finally:
            if manager is not None and demo is not None:
                manager.release(demo, stream=stream)
