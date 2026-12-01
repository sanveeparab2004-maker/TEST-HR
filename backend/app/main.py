import os
from contextlib import asynccontextmanager
from fastapi import FastAPI, Depends, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from backend.app.core.config import settings
from backend.app.core.database import check_database_connection, run_advisory_lock_migration
from backend.app.api.auth import router as auth_router
from backend.app.api.candidate import router as candidate_router
from backend.app.api.admin_device import router as admin_router
from backend.app.api.proctor import router as proctor_router, proctor_router_v2
from backend.app.api.monitor import router as monitor_router
from backend.app.api.admin import router as admin_api_router


@asynccontextmanager
async def lifespan(app: FastAPI):
    import asyncio
    # Startup: Check database connection and run safe advisory lock migration
    db_ok = check_database_connection(retries=3, backoff=1.5)
    if db_ok:
        run_advisory_lock_migration()
        # Ensure Ashtapradhan questions and roster are seeded
        try:
            from scripts.import_ashtapradhan_questions import load_ashtapradhan_questions, seed_ashtapradhan_into_db
            csv_path = os.path.join("data", "ashtapradhan_questions.csv")
            if os.path.exists(csv_path):
                ash_qs = load_ashtapradhan_questions(csv_path)
                seed_ashtapradhan_into_db(ash_qs)
        except Exception as e:
            print("[Lifespan] Ashtapradhan questions notice:", e)
        # Clear any pre-seeded Not Started candidate roster entries so only open-enrollment test takers appear
        try:
            from backend.app.core.database import SessionLocal
            from backend.app.models.models import Roster, Attempt
            _db = SessionLocal()
            try:
                attempted_codes = {r[0] for r in _db.query(Attempt.employee_code).all()}
                q = _db.query(Roster).filter(Roster.role == "CANDIDATE")
                if attempted_codes:
                    q = q.filter(~Roster.employee_code.in_(attempted_codes))
                q.delete(synchronize_session=False)
                _db.commit()
            finally:
                _db.close()
        except Exception as e:
            print("[Lifespan] Roster cleanup notice:", e)
        # Ensure HR Competency assessment (50 MCQs + 14 Descriptive) is seeded safely
        try:
            from scripts.import_hr_competency_70 import import_hr_competency_assessment
            import_hr_competency_assessment()
        except Exception as e:
            print("[Lifespan] HR assessment notice:", e)
        # Ensure Claim assessment (50 MCQs + 14 Descriptive) is seeded safely
        try:
            from scripts.import_claim_50_questions import import_claim_assessment
            import_claim_assessment()
        except Exception as e:
            print("[Lifespan] Claim assessment notice:", e)
        # Initialize Google Sheet structure in background so startup never blocks on Sheets quota
        async def init_sheets_bg():
            try:
                from backend.app.services.sheets_service import ensure_sheet_tabs_and_headers
                await asyncio.to_thread(ensure_sheet_tabs_and_headers)
            except Exception:
                pass
        asyncio.create_task(init_sheets_bg())

    # Background task to drain pending sheet writes safely in a worker thread
    def _drain_pending_sync():
        from backend.app.core.database import SessionLocal
        from backend.app.services.sheets_service import process_pending_sheet_writes
        with SessionLocal() as session:
            process_pending_sheet_writes(session, limit=20)

    async def sheet_drain_loop():
        while True:
            try:
                await asyncio.to_thread(_drain_pending_sync)
            except Exception:
                pass
            await asyncio.sleep(10)

    drain_task = asyncio.create_task(sheet_drain_loop())
    yield
    drain_task.cancel()


app = FastAPI(
    title=settings.PROJECT_NAME,
    description="Secure Online Proctored Assessment Portal",
    version="1.0.0",
    lifespan=lifespan
)

# CORS Middleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# API Routers
app.include_router(auth_router, prefix="/api")
app.include_router(candidate_router, prefix="/api")
app.include_router(admin_router, prefix="/api")
app.include_router(proctor_router, prefix="/api")
app.include_router(proctor_router_v2, prefix="/api")
app.include_router(admin_api_router, prefix="/api")
app.include_router(monitor_router)


@app.get("/api/health", tags=["System"])
def lightweight_health():
    """Zero-DB health check for mid-exam keepalive pings (prevents Render free-tier cold start)."""
    return {"status": "ok"}


@app.get("/healthz", tags=["System"])
def health_check():
    """Cheap, unauthenticated health check that verifies DB connectivity and wakes free-tier instances."""
    db_healthy = check_database_connection(retries=1)
    status_code = status.HTTP_200_OK if db_healthy else status.HTTP_503_SERVICE_UNAVAILABLE
    return JSONResponse(
        status_code=status_code,
        content={
            "status": "ok" if db_healthy else "degraded",
            "database": "connected" if db_healthy else "disconnected",
            "environment": settings.ENVIRONMENT,
            "version": "1.0.0"
        }
    )


# Static files mount (Serves built React frontend)
frontend_dist = os.path.join(os.path.dirname(__file__), "..", "..", "frontend", "dist")
static_dir = os.path.join(os.path.dirname(__file__), "static")
if os.path.exists(frontend_dist):
    app.mount("/", StaticFiles(directory=frontend_dist, html=True), name="frontend")
elif os.path.exists(static_dir):
    app.mount("/", StaticFiles(directory=static_dir, html=True), name="frontend")
