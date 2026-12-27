from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from hmac import compare_digest
from pathlib import Path
from secrets import token_urlsafe
from tempfile import TemporaryDirectory
from threading import Lock
from time import monotonic
from uuid import uuid4

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import Engine
from sqlalchemy.orm import sessionmaker

from .config import Settings
from .database import build_engine
from .recovery.provider import Reasoner
from .recovery.service import RecoveryService
from .simulation.engine import seed
from .simulation.models import Base


class LimitReached(Exception):
    def __init__(self, detail: str, retry_after: int | None = None):
        self.detail = detail
        self.retry_after = retry_after


class Window:
    """A process-local fixed window based on monotonic time."""

    def __init__(self, seconds: int, limit: int):
        self.seconds = seconds
        self.limit = limit
        self.until = 0.0
        self.count = 0

    def take(self, now: float) -> int | None:
        if now >= self.until:
            self.until = now + self.seconds
            self.count = 0
        if self.count >= self.limit:
            return max(1, int(self.until - now) + 1)
        self.count += 1
        return None


@dataclass
class DemoSession:
    expires_at: datetime
    deadline: float
    engine: Engine
    path: Path
    sessions: sessionmaker
    recovery: RecoveryService
    requests: Window
    runs: int = 0
    mutations: int = 0
    leases: int = 0
    streams: int = 0

    def close(self):
        self.engine.dispose()
        for suffix in ("", "-journal", "-wal", "-shm"):
            self.path.with_name(self.path.name + suffix).unlink(missing_ok=True)


class DemoManager:
    def __init__(self, settings: Settings, reasoner: Reasoner | None):
        self.settings = settings
        self.reasoner = reasoner
        self.pool = ThreadPoolExecutor(max_workers=2, thread_name_prefix="demo-recovery")
        self.directory = TemporaryDirectory(prefix="ghostprocess-demos-", dir=settings.demo_storage_dir)
        self._lock = Lock()
        self._sessions: dict[str, DemoSession] = {}
        self._creations = Window(60, settings.demo_session_creations_per_minute)
        self._runs = Window(3600, settings.demo_runs_per_hour)

    def create(self, code: str) -> tuple[str, DemoSession]:
        with self._lock:
            now = monotonic()
            retry = self._creations.take(now)
            if retry is not None:
                raise LimitReached("The demo session creation limit was reached.", retry)
            access_code = self.settings.demo_access_code
            if access_code and access_code.get_secret_value() and not compare_digest(
                code.encode(), access_code.get_secret_value().encode(),
            ):
                raise HTTPException(status_code=403, detail="Invalid demo access code.")
            for token, demo in list(self._sessions.items()):
                if demo.deadline <= now and not demo.leases and not demo.recovery.busy():
                    self._sessions.pop(token).close()
            if len(self._sessions) >= self.settings.demo_max_sessions:
                raise LimitReached("All demo session slots are in use. Try again after a session expires.", 60)

            path = Path(self.directory.name) / f"{uuid4()}.sqlite"
            engine = build_engine(self.settings.model_copy(update={"database_url": f"sqlite:///{path.as_posix()}"}))
            try:
                Base.metadata.create_all(engine)
                sessions = sessionmaker(engine)
                with sessions.begin() as session:
                    seed(session)
            except Exception:
                engine.dispose()
                path.unlink(missing_ok=True)
                raise
            ttl = self.settings.demo_session_ttl_seconds
            demo = DemoSession(
                expires_at=datetime.now(UTC) + timedelta(seconds=ttl), deadline=monotonic() + ttl,
                engine=engine, path=path, sessions=sessions,
                recovery=RecoveryService(sessions, self.settings, self.reasoner, pool=self.pool),
                requests=Window(60, self.settings.demo_requests_per_minute),
            )
            credential = token_urlsafe(32)
            self._sessions[credential] = demo
            return credential, demo

    def acquire(self, token: str, *, mutation: bool, start: bool, stream: bool) -> DemoSession | None:
        with self._lock:
            now = monotonic()
            demo = self._sessions.get(token)
            if demo is None or demo.deadline <= now:
                return None
            retry = demo.requests.take(now)
            if retry is not None:
                raise LimitReached("The demo session request limit was reached.", retry)
            if stream and demo.streams >= self.settings.demo_streams_per_session:
                raise LimitReached("Too many activity streams are open for this session.", 10)
            if mutation:
                if demo.mutations >= self.settings.demo_mutations_per_session:
                    raise LimitReached("This session has used its simulation mutation quota.")
                demo.mutations += 1
            if start:
                if demo.runs >= self.settings.demo_runs_per_session:
                    raise LimitReached("This session has used its recovery run quota.")
                retry = self._runs.take(now)
                if retry is not None:
                    raise LimitReached("The deployment has reached its hourly recovery run budget.", retry)
                demo.runs += 1
            demo.leases += 1
            demo.streams += int(stream)
            return demo

    def release(self, demo: DemoSession, *, stream: bool):
        with self._lock:
            demo.leases -= 1
            demo.streams -= int(stream)

    def status(self, demo: DemoSession) -> "SessionStatus":
        with self._lock:
            return SessionStatus(
                expires_at=demo.expires_at, runs_remaining=self.settings.demo_runs_per_session - demo.runs,
                mutations_remaining=self.settings.demo_mutations_per_session - demo.mutations,
            )

    def close(self):
        self.pool.shutdown(cancel_futures=True)
        for demo in self._sessions.values():
            demo.close()
        self.directory.cleanup()


class DemoInfo(BaseModel):
    public_demo: bool
    access_code_required: bool
    storage: str


class NewSession(BaseModel):
    model_config = ConfigDict(extra="forbid")

    access_code: str = Field(default="", max_length=256)


class SessionStatus(BaseModel):
    expires_at: datetime
    runs_remaining: int
    mutations_remaining: int


class SessionGrant(SessionStatus):
    token: str


router = APIRouter(prefix="/api/v1/demo", tags=["public demo"])


@router.get("")
def demo_info(request: Request) -> DemoInfo:
    settings = request.app.state.settings
    return DemoInfo(
        public_demo=settings.public_demo,
        access_code_required=settings.public_demo and bool(settings.demo_access_code),
        storage="ephemeral" if settings.public_demo else "configured",
    )


@router.post("/sessions", status_code=201)
def new_session(body: NewSession, request: Request) -> SessionGrant:
    manager = request.app.state.demo_manager
    if manager is None:
        raise HTTPException(status_code=404, detail="Public demo mode is disabled.")
    try:
        token, demo = manager.create(body.access_code)
    except LimitReached as error:
        headers = {"Retry-After": str(error.retry_after)} if error.retry_after else None
        raise HTTPException(status_code=429, detail=error.detail, headers=headers) from error
    return SessionGrant(token=token, **manager.status(demo).model_dump())


@router.get("/sessions/current")
def current_session(request: Request) -> SessionStatus:
    demo = getattr(request.state, "demo", None)
    if demo is None:
        raise HTTPException(status_code=404, detail="Public demo mode is disabled.")
    return request.app.state.demo_manager.status(demo)
