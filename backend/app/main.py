from contextlib import asynccontextmanager
from typing import Literal

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import sessionmaker

from .config import Settings
from .database import build_engine
from .demo import DemoManager, router as demo_router
from .llm import build_llm_provider
from .production import ProductionGuard
from .recovery.api import router as recovery_router
from .recovery.provider import OpenAIReasoner, Reasoner
from .recovery.service import RecoveryService
from .simulation.api import router
from .simulation.engine import seed
from .simulation.models import Base


class HealthResponse(BaseModel):
    status: Literal["ok"]


class ReadyResponse(BaseModel):
    status: Literal["ready"]


def create_app(settings: Settings | None = None, *, reasoner: Reasoner | None = None) -> FastAPI:
    settings = settings if settings is not None else Settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        database = build_engine(settings)
        provider = None
        recovery = None
        demo_manager = None
        try:
            app.state.simulation_sessions = sessionmaker(database)
            provider = build_llm_provider(settings) if reasoner is None else None
            active_reasoner = OpenAIReasoner(provider) if provider else reasoner
            app.state.reasoner_ready = active_reasoner is not None
            app.state.database = database
            if settings.public_demo:
                demo_manager = DemoManager(settings, active_reasoner)
            else:
                Base.metadata.create_all(database)
                with app.state.simulation_sessions.begin() as session:
                    seed(session)
                recovery = RecoveryService(app.state.simulation_sessions, settings, active_reasoner)
                recovery.recover_interrupted()
            app.state.recovery = recovery
            app.state.demo_manager = demo_manager
            yield
        finally:
            if demo_manager is not None:
                demo_manager.close()
            if recovery is not None:
                recovery.close()
            if provider is not None:
                provider.client.close()
            database.dispose()

    app = FastAPI(title="GhostProcess AI", version="0.7.0", lifespan=lifespan)
    app.state.settings = settings
    app.state.demo_manager = None
    app.add_middleware(ProductionGuard, settings=settings)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_methods=["GET", "POST"],
        allow_headers=["Authorization", "Content-Type", "Last-Event-ID"],
        expose_headers=["Retry-After"],
    )

    @app.get("/api/v1/health", response_model=HealthResponse, tags=["health"])
    def health() -> HealthResponse:
        return HealthResponse(status="ok")

    @app.get("/api/v1/ready", response_model=ReadyResponse, tags=["health"])
    def ready(request: Request) -> ReadyResponse:
        if settings.require_llm and not request.app.state.reasoner_ready:
            raise HTTPException(status_code=503, detail="The required LLM provider is not configured.")
        try:
            with request.app.state.database.connect() as connection:
                connection.execute(text("SELECT 1"))
        except SQLAlchemyError as error:
            raise HTTPException(status_code=503, detail="The database is not ready.") from error
        return ReadyResponse(status="ready")

    app.include_router(demo_router)
    app.include_router(router)
    app.include_router(recovery_router)
    return app
