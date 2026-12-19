from __future__ import annotations

from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Depends, FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app import auth, db, jobs, scheduler, store
from app.config import settings
from app.monitoring import collector as monitor_collector
from app.monitoring import oracle as monitor_oracle
from app.routers import auth as auth_router
from app.routers import jobs as jobs_router
from app.routers import monitoring as monitoring_router
from app.routers import schema as schema_router
from app.routers import settings as settings_router
from app.routers import status as status_router


@asynccontextmanager
async def lifespan(_: FastAPI):
    store.init_db()
    store.purge_expired_auth_sessions()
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

# Every data-bearing API route requires a valid session. Only the health probe
# and the auth endpoints themselves are public; the SPA shell stays public so
# the login screen can load.
protected = [Depends(auth.require_user)]
app.include_router(auth_router.router, prefix="/api", tags=["auth"])
app.include_router(status_router.router, prefix="/api", tags=["status"], dependencies=protected)
app.include_router(schema_router.router, prefix="/api", tags=["data"], dependencies=protected)
app.include_router(jobs_router.router, prefix="/api", tags=["operations"], dependencies=protected)
app.include_router(
    settings_router.router, prefix="/api", tags=["settings"], dependencies=protected
)
app.include_router(
    monitoring_router.router, prefix="/api", tags=["monitoring"], dependencies=protected
)


@app.middleware("http")
async def security_headers(request, call_next):
    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "same-origin")
    if request.url.path.startswith("/api/"):
        response.headers.setdefault("Cache-Control", "no-store")
    return response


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
