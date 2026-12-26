from __future__ import annotations

import asyncio
import hmac
import os
import time
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, Literal

from fastapi import APIRouter, BackgroundTasks, Depends, FastAPI, HTTPException, Query, Request
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field, model_validator

from .config import (
    MASKED_PROXY,
    SettingsStore,
    get_data_dir,
    serialize_settings,
    validate_source_url,
)
from .database import Database
from .scanner import Scanner


class SourceCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=200)
    platform: Literal["tiktok", "instagram", "x"]
    url: str

    @model_validator(mode="after")
    def valid_url(self) -> "SourceCreate":
        self.url = validate_source_url(self.platform, self.url)
        return self


class SettingsUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    downloads_enabled: bool | None = None
    scan_interval_hours: int | None = Field(default=None, ge=1, le=8760)
    proxy_url: str | None = None
    request_timeout_seconds: int | None = Field(default=None, ge=5, le=300)
    delay_between_requests_seconds: float | None = Field(default=None, ge=0, le=60)
    max_file_size_mb: int | None = Field(default=None, ge=1, le=5000)


def create_app(data_dir: Path | None = None) -> FastAPI:
    resolved_data_dir = data_dir or get_data_dir()
    resolved_data_dir.mkdir(parents=True, exist_ok=True)
    database = Database(resolved_data_dir / "influencer_hub.db")
    settings_store = SettingsStore(resolved_data_dir)
    settings_store.load()
    scanner = Scanner(resolved_data_dir, database, settings_store)
    static_dir = Path(__file__).parent / "static"
    scan_lock = asyncio.Lock()

    async def run_scan_async() -> dict[str, Any]:
        async with scan_lock:
            return await asyncio.to_thread(scanner.run)

    async def scheduler() -> None:
        last_run = time.monotonic()
        while True:
            await asyncio.sleep(60)
            try:
                settings = settings_store.load()
                if time.monotonic() - last_run >= settings.scan_interval_hours * 3600:
                    try:
                        await run_scan_async()
                    except Exception as exc:
                        message = scanner.sanitize_error(exc, settings)
                        database.log_activity("error", f"Scheduled scan failed: {message}")
                    last_run = time.monotonic()
            except Exception as exc:
                database.log_activity("error", f"Scheduler error: {type(exc).__name__}")

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        scheduler_enabled = os.environ.get("INFLUENCE_HUB_SCHEDULER_ENABLED", "true").lower() not in {
            "0",
            "false",
            "no",
        }
        task = asyncio.create_task(scheduler()) if scheduler_enabled else None
        try:
            yield
        finally:
            if task:
                task.cancel()
                try:
                    await task
                except asyncio.CancelledError:
                    pass

    app = FastAPI(title="Influencer Hub Server", version="0.1.0", lifespan=lifespan)

    async def authenticate(request: Request) -> None:
        token = os.environ.get("INFLUENCE_HUB_API_TOKEN", "")
        if not token:
            return
        scheme, _, credentials = request.headers.get("Authorization", "").partition(" ")
        if scheme.lower() != "bearer" or not hmac.compare_digest(credentials, token):
            raise HTTPException(status_code=401, detail="Invalid or missing API token")

    router = APIRouter(prefix="/api", dependencies=[Depends(authenticate)])

    @app.get("/", include_in_schema=False)
    def index() -> FileResponse:
        return FileResponse(static_dir / "index.html")

    app.mount("/static", StaticFiles(directory=static_dir), name="static")

    @app.get("/api/health", include_in_schema=False)
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @router.get("/settings")
    def get_settings() -> dict[str, Any]:
        try:
            return serialize_settings(settings_store.load())
        except ValueError as exc:
            raise HTTPException(status_code=500, detail=str(exc)) from exc

    @router.patch("/settings")
    def patch_settings(update: SettingsUpdate) -> dict[str, Any]:
        changes = update.model_dump(exclude_unset=True)
        if changes.get("proxy_url") == MASKED_PROXY:
            changes.pop("proxy_url")
        if not changes:
            try:
                return serialize_settings(settings_store.load())
            except ValueError as exc:
                raise HTTPException(status_code=500, detail=str(exc)) from exc
        try:
            return serialize_settings(settings_store.update(changes))
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @router.get("/sources")
    def list_sources() -> list[dict[str, Any]]:
        return database.list_sources()

    @router.post("/sources", status_code=202)
    def create_source(payload: SourceCreate, background_tasks: BackgroundTasks) -> dict[str, Any]:
        try:
            source = database.add_source(payload.name, payload.platform, payload.url)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        database.log_activity("info", f"Added source {source['name']}")
        background_tasks.add_task(run_scan_async)
        return source

    @router.get("/media")
    def list_media() -> list[dict[str, Any]]:
        return database.list_media()

    @router.get("/activity")
    def list_activity(limit: int = Query(default=100, ge=1, le=500)) -> list[dict[str, Any]]:
        return database.list_activity(limit)

    @router.post("/scan", status_code=202)
    def scan_now(background_tasks: BackgroundTasks) -> dict[str, str]:
        background_tasks.add_task(run_scan_async)
        return {"status": "queued"}

    app.include_router(router)
    return app
