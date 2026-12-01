import time
import logging
from typing import Generator
from sqlalchemy import create_engine, text, event
from sqlalchemy.orm import sessionmaker, declarative_base, Session
from backend.app.core.config import settings

logger = logging.getLogger("assess.database")

# Fix Render/Heroku postgres:// URI schema if present
db_url = settings.DATABASE_URL
if db_url.startswith("postgres://"):
    db_url = db_url.replace("postgres://", "postgresql://", 1)

is_sqlite = db_url.startswith("sqlite")

engine_kwargs = {
    "pool_pre_ping": True,
}

if is_sqlite:
    engine_kwargs["connect_args"] = {"check_same_thread": False}
else:
    engine_kwargs["pool_size"] = settings.DB_POOL_SIZE
    engine_kwargs["max_overflow"] = settings.DB_MAX_OVERFLOW
    engine_kwargs["pool_timeout"] = settings.DB_POOL_TIMEOUT
    engine_kwargs["pool_recycle"] = settings.DB_POOL_RECYCLE

engine = create_engine(db_url, **engine_kwargs)

# On SQLite, enable foreign keys and concurrent WAL mode for zero lockups
if is_sqlite:
    @event.listens_for(engine, "connect")
    def set_sqlite_pragma(dbapi_connection, connection_record):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        try:
            cursor.execute("PRAGMA journal_mode=WAL")
            cursor.execute("PRAGMA synchronous=NORMAL")
            cursor.execute("PRAGMA busy_timeout=15000")
        except Exception:
            pass
        cursor.close()

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()


def get_db() -> Generator[Session, None, None]:
    """Dependency for DB session with auto-close."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def check_database_connection(retries: int = 3, backoff: float = 1.0) -> bool:
    """Neon cold-start resilient connection check."""
    for attempt in range(1, retries + 1):
        try:
            with engine.connect() as conn:
                conn.execute(text("SELECT 1"))
            logger.info("Database connection verified successfully.")
            return True
        except Exception as e:
            logger.warning(f"Database connection attempt {attempt}/{retries} failed: {e}")
            if attempt < retries:
                time.sleep(backoff * attempt)
    return False


def run_advisory_lock_migration():
    """Run migrations with advisory lock on PostgreSQL to avoid race conditions, or ensure SQLite schema."""
    import backend.app.models.models  # Ensure all model tables are registered in Base.metadata
    Base.metadata.create_all(bind=engine)
    if is_sqlite:
        with engine.begin() as conn:
            # Check attempts table
            try:
                cursor = conn.execute(text("PRAGMA table_info(attempts)"))
                existing_cols = {row[1] for row in cursor.fetchall()}
                missing_patches = {
                    "device_info": "TEXT",
                    "consent_at": "DATETIME",
                    "submitted_at": "DATETIME",
                    "restart_count": "SMALLINT DEFAULT 0",
                    "tab_switch_total": "SMALLINT DEFAULT 0",
                    "face_violation_total": "SMALLINT DEFAULT 0",
                    "sheet_synced": "BOOLEAN DEFAULT 0",
                    "sheet_synced_at": "DATETIME",
                    "score": "SMALLINT",
                    "mcq_score": "NUMERIC(6, 2)",
                    "descriptive_score": "NUMERIC(6, 2)",
                    "evaluation_status": "VARCHAR(20) DEFAULT 'PENDING'",
                    "evaluated_by": "VARCHAR(64)",
                    "evaluated_at": "DATETIME",
                    "name_mismatch_flag": "BOOLEAN DEFAULT 0",
                    "percentage": "NUMERIC(5, 2)",
                    "band": "TEXT",
                    "section_scores": "TEXT",
                }
                for col, col_def in missing_patches.items():
                    if col not in existing_cols:
                        try:
                            conn.execute(text(f"ALTER TABLE attempts ADD COLUMN {col} {col_def}"))
                        except Exception:
                            pass
            except Exception:
                pass

            # Check questions table
            try:
                cursor = conn.execute(text("PRAGMA table_info(questions)"))
                existing_q_cols = {row[1] for row in cursor.fetchall()}
                if "department" not in existing_q_cols:
                    try:
                        conn.execute(text("ALTER TABLE questions ADD COLUMN department VARCHAR(64) DEFAULT 'HR'"))
                    except Exception:
                        pass
            except Exception:
                pass

            # Check answers table
            try:
                cursor = conn.execute(text("PRAGMA table_info(answers)"))
                existing_a_cols = {row[1] for row in cursor.fetchall()}
                a_patches = {
                    "text_answer": "TEXT",
                    "awarded_marks": "NUMERIC(5, 2)",
                    "evaluator_comment": "TEXT",
                    "evaluated_by": "VARCHAR(64)",
                    "evaluated_at": "DATETIME",
                }
                for col, col_def in a_patches.items():
                    if col not in existing_a_cols:
                        try:
                            conn.execute(text(f"ALTER TABLE answers ADD COLUMN {col} {col_def}"))
                        except Exception:
                            pass
            except Exception:
                pass

            # Check violations table
            try:
                cursor = conn.execute(text("PRAGMA table_info(violations)"))
                existing_v_cols = {row[1] for row in cursor.fetchall()}
                v_patches = {
                    "warning_number": "SMALLINT",
                    "action": "VARCHAR(20) DEFAULT 'WARNING'",
                    "review_status": "VARCHAR(20) DEFAULT 'PENDING'",
                    "reviewed_by": "TEXT",
                    "reviewed_at": "DATETIME",
                }
                for col, col_def in v_patches.items():
                    if col not in existing_v_cols:
                        try:
                            conn.execute(text(f"ALTER TABLE violations ADD COLUMN {col} {col_def}"))
                        except Exception:
                            pass
            except Exception:
                pass
        return
    ADVISORY_LOCK_ID = 892374823
    try:
        with engine.connect().execution_options(isolation_level="AUTOCOMMIT") as conn:
            acquired = False
            for _ in range(10):
                res = conn.execute(text(f"SELECT pg_try_advisory_lock({ADVISORY_LOCK_ID})")).scalar()
                if res:
                    acquired = True
                    break
                time.sleep(0.5)
            if not acquired:
                logger.warning("Could not acquire Postgres advisory lock within 5s; skipping duplicate migration.")
                return
            logger.info("Acquired Postgres advisory lock for migrations.")
            try:
                from alembic import command
                from alembic.config import Config
                alembic_cfg = Config("alembic.ini")
                command.upgrade(alembic_cfg, "head")
                logger.info("Alembic migrations completed successfully.")
                pg_patches = [
                    "ALTER TABLE questions ADD COLUMN IF NOT EXISTS department VARCHAR(64) DEFAULT 'HR'",
                    "ALTER TABLE answers ADD COLUMN IF NOT EXISTS text_answer TEXT",
                    "ALTER TABLE answers ADD COLUMN IF NOT EXISTS awarded_marks NUMERIC(5, 2)",
                    "ALTER TABLE answers ADD COLUMN IF NOT EXISTS evaluator_comment TEXT",
                    "ALTER TABLE answers ADD COLUMN IF NOT EXISTS evaluated_by VARCHAR(64)",
                    "ALTER TABLE answers ADD COLUMN IF NOT EXISTS evaluated_at TIMESTAMPTZ",
                    "ALTER TABLE attempts ADD COLUMN IF NOT EXISTS mcq_score NUMERIC(6, 2)",
                    "ALTER TABLE attempts ADD COLUMN IF NOT EXISTS descriptive_score NUMERIC(6, 2)",
                    "ALTER TABLE attempts ADD COLUMN IF NOT EXISTS evaluation_status VARCHAR(20) NOT NULL DEFAULT 'PENDING'",
                    "ALTER TABLE attempts ADD COLUMN IF NOT EXISTS evaluated_by VARCHAR(64)",
                    "ALTER TABLE attempts ADD COLUMN IF NOT EXISTS evaluated_at TIMESTAMPTZ",
                    "ALTER TABLE attempts ADD COLUMN IF NOT EXISTS name_mismatch_flag BOOLEAN NOT NULL DEFAULT FALSE",
                ]
                for stmt in pg_patches:
                    try:
                        conn.execute(text(stmt))
                    except Exception:
                        pass
            finally:
                try:
                    conn.execute(text(f"SELECT pg_advisory_unlock({ADVISORY_LOCK_ID})"))
                    logger.info("Released Postgres advisory lock.")
                except Exception:
                    pass
    except Exception as e:
        logger.error(f"Migration error: {e}")
