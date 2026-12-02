"""AI Human Model Studio — API application entrypoint."""
import logging
import time
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, PlainTextResponse
from sqlalchemy import text

from app.api import admin, assets, auth, billing, content, dashboard, models, orgs, studio, workers
from app.core.config import get_settings
from app.core.db import SessionLocal, engine

log = logging.getLogger("ims.api")
settings = get_settings()

try:
    from prometheus_client import CONTENT_TYPE_LATEST, Counter, Histogram, generate_latest

    REQS = Counter("ims_http_requests_total", "HTTP requests", ["method", "route", "status"])
    LAT = Histogram("ims_http_request_seconds", "HTTP latency", ["method", "route"])
except ImportError:  # pragma: no cover
    REQS = LAT = None


@asynccontextmanager
async def lifespan(_: FastAPI):
    if settings.environment != "test":
        try:
            from app.services.seed import seed

            with SessionLocal() as db:
                seed(db)  # idempotent; schema itself is managed exclusively by Alembic
        except Exception as e:  # noqa: BLE001
            log.warning("Seeding skipped (run `alembic upgrade head` first?): %s", e)
    yield


app = FastAPI(
    title="AI Human Model Studio API",
    version="1.0.0",
    description="Self-hosted AI human model creation platform. All endpoints are versioned under /api/v1.",
    lifespan=lifespan,
    docs_url=f"{settings.api_prefix}/docs",
    openapi_url=f"{settings.api_prefix}/openapi.json",
    redoc_url=f"{settings.api_prefix}/redoc",
)
app.add_middleware(CORSMiddleware, allow_origins=settings.cors_origins, allow_credentials=True,
                   allow_methods=["*"], allow_headers=["*"])


@app.middleware("http")
async def security_and_metrics(request: Request, call_next):
    start = time.perf_counter()
    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    response.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
    if REQS is not None:
        route = request.scope.get("route")
        path = getattr(route, "path", "unmatched")
        REQS.labels(request.method, path, response.status_code).inc()
        LAT.labels(request.method, path).observe(time.perf_counter() - start)
    return response


@app.exception_handler(Exception)
async def unhandled(request: Request, exc: Exception):
    from app.api.workers import log_api_error

    log.exception("Unhandled error on %s", request.url.path)
    with SessionLocal() as db:
        log_api_error(db, exc, {"path": request.url.path, "method": request.method})
    return JSONResponse({"detail": "Internal server error"}, status_code=500)


for r in (auth.router, orgs.router, dashboard.router, models.router, studio.router, assets.router, content.router,
          billing.router, workers.router, admin.router):
    app.include_router(r, prefix=settings.api_prefix)


@app.get("/health", tags=["system"])
@app.get(f"{settings.api_prefix}/health", tags=["system"], include_in_schema=False)
def health():
    return {"status": "ok"}


@app.get("/ready", tags=["system"])
def ready():
    with engine.connect() as c:
        c.execute(text("SELECT 1"))
    return {"status": "ready"}


@app.get("/metrics", include_in_schema=False)
@app.get(f"{settings.api_prefix}/metrics", include_in_schema=False)
def metrics():
    if REQS is None:
        return PlainTextResponse("prometheus_client not installed", status_code=501)
    from sqlalchemy import func, select

    from app.models import GenerationJob, JobStatus

    from datetime import UTC, datetime, timedelta

    from app.models import WorkerNode

    with SessionLocal() as db:
        rows = db.execute(select(GenerationJob.pool, GenerationJob.status, func.count())
                          .group_by(GenerationJob.pool, GenerationJob.status)).all()
        cutoff = datetime.now(UTC) - timedelta(seconds=90)
        workers = db.scalars(select(WorkerNode).where(WorkerNode.last_seen_at >= cutoff,
                                                      WorkerNode.status == "online")).all()
        durations = db.execute(select(GenerationJob.pool, GenerationJob.started_at, GenerationJob.finished_at)
                               .where(GenerationJob.status == JobStatus.succeeded,
                                      GenerationJob.finished_at >= datetime.now(UTC) - timedelta(hours=1))).all()
    lines = ["# TYPE ims_queue_depth gauge", "# TYPE ims_jobs_total gauge", "# TYPE ims_workers_online gauge",
             "# TYPE ims_job_duration_seconds_avg gauge"]
    for p, s_, c in rows:
        lines.append(f'ims_jobs_total{{pool="{p}",status="{s_.value}"}} {c}')
        if s_ == JobStatus.queued:
            lines.append(f'ims_queue_depth{{pool="{p}"}} {c}')
    online: dict[str, int] = {}
    for w in workers:
        for p in w.pools or []:
            online[p] = online.get(p, 0) + 1
    for p in ("image", "edit", "training", "cpu"):
        lines.append(f'ims_workers_online{{pool="{p}"}} {online.get(p, 0)}')
    agg: dict[str, list[float]] = {}
    for p, st, fin in durations:
        if st and fin:
            agg.setdefault(p, []).append((fin - st).total_seconds())
    for p, v in agg.items():
        lines.append(f'ims_job_duration_seconds_avg{{pool="{p}"}} {sum(v) / len(v):.3f}')
    extra = "\n".join(lines) + "\n"
    return PlainTextResponse(generate_latest().decode() + extra, media_type=CONTENT_TYPE_LATEST)
