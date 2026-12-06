from __future__ import annotations

from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app import db, jobs, scheduler, store
from app.config import settings
from app.monitoring import collector as monitor_collector
from app.monitoring import oracle as monitor_oracle
from app.routers import jobs as jobs_router
from app.routers import monitoring as monitoring_router
from app.routers import schema as schema_router
from app.routers import settings as settings_router
from app.routers import status as status_router


@asynccontextmanager
async def lifespan(_: FastAPI):
    store.init_db()
    store.add_audit("server.start", "succeeded", f"console v{settings.version}")
    jobs.manager.start()
    scheduler.manager.start()
    monitor_collector.manager.start()
    try:
        yield
    finally:
        monitor_collector.manager.stop()
        monitor_oracle.close_pool()
        scheduler.manager.stop()
        jobs.manager.stop()
        db.close_pool()


app = FastAPI(title=settings.app_name, version=settings.version, lifespan=lifespan)

app.include_router(status_router.router, prefix="/api", tags=["status"])
app.include_router(schema_router.router, prefix="/api", tags=["data"])
app.include_router(jobs_router.router, prefix="/api", tags=["operations"])
app.include_router(settings_router.router, prefix="/api", tags=["settings"])
app.include_router(monitoring_router.router, prefix="/api", tags=["monitoring"])


@app.get("/api/healthz")
def healthz() -> dict:
    return {"ok": True, "app": settings.app_name, "version": settings.version}


DIST: Path = settings.frontend_dist
ASSETS = DIST / "assets"
if ASSETS.is_dir():
    app.mount("/assets", StaticFiles(directory=str(ASSETS)), name="assets")


@app.get("/{full_path:path}")
def spa(full_path: str):
    if full_path.startswith("api/"):
        raise HTTPException(status_code=404, detail="Not found")
    if full_path:
        candidate = (DIST / full_path).resolve()
        try:
            candidate.relative_to(DIST.resolve())
        except ValueError:
            raise HTTPException(status_code=404, detail="Not found")
        if candidate.is_file():
            return FileResponse(candidate)
    index = DIST / "index.html"
    if index.is_file():
        return FileResponse(index)
    raise HTTPException(
        status_code=503,
        detail="Frontend build missing. Run: cd apps/studio/frontend; npm install; npm run build",
    )
