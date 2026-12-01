import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone, timedelta
from fastapi import HTTPException

from backend.app.core.database import SessionLocal
from backend.app.core.security import hash_device_token
from backend.app.api.candidate import submit_exam, auto_submit_if_expired
from backend.app.schemas.auth import SessionUser
from backend.app.schemas.candidate import SubmitRequest
from backend.app.models.models import Assessment, Roster, Attempt, Question, Option, PendingSheetWrite
from backend.app.services import sheets_service


def _seed_claim_candidates_for_concurrency(count: int = 25):
    db = SessionLocal()
    try:
        asm = db.query(Assessment).filter(Assessment.title.ilike("%CLAIM%")).first()
        if not asm:
            asm = db.query(Assessment).filter_by(status="OPEN").first()
        assert asm is not None

        qs = db.query(Question).filter_by(assessment_id=asm.id).all()
        if not qs:
            qs = db.query(Question).limit(5).all()
        assert len(qs) > 0

        first_q = qs[0]
        first_opt = db.query(Option).filter_by(question_id=first_q.id).first()

        users = []
        now = datetime.now(timezone.utc)
        for idx in range(count):
            code = f"CONC_{idx:03d}"
            name = f"Concurrent User {idx}"
            if not db.query(Roster).filter_by(employee_code=code).first():
                db.add(Roster(
                    employee_code=code,
                    full_name=name,
                    department="CLAIM",
                    role="CANDIDATE",
                    is_active=True
                ))

            att = db.query(Attempt).filter_by(assessment_id=asm.id, employee_code=code).first()
            if not att:
                dev_hash = hash_device_token(f"dev_{code}")
                att = Attempt(
                    assessment_id=asm.id,
                    employee_code=code,
                    entered_name=name,
                    device_token_hash=dev_hash,
                    status="IN_PROGRESS",
                    started_at=now,
                    deadline_at=now + timedelta(minutes=90),
                    question_order=[q.id for q in qs],
                    option_order={},
                    warning_count=0,
                    violation_count=0,
                    restart_count=0,
                    tab_switch_total=0,
                    face_violation_total=0,
                )
                db.add(att)
                db.commit()
                db.refresh(att)
            else:
                att.status = "IN_PROGRESS"
                att.deadline_at = now + timedelta(minutes=90)
                db.commit()

            session_user = SessionUser(
                employee_code=code,
                full_name=name,
                role="CANDIDATE",
                attempt_id=att.id,
                device_token_hash=att.device_token_hash
            )
            users.append((code, att.id, session_user, first_q.id, first_opt.id if first_opt else None))

        return users
    finally:
        db.close()


def test_concurrent_multi_user_submissions_and_sheet_rate_limit_isolation(monkeypatch):
    """Verify 25 concurrent submissions complete fast with zero errors even when Google Sheets throws 429 Quota exceeded."""
    class FailingSheetsService:
        pass

    monkeypatch.setattr(sheets_service, "get_sheets_service", lambda: FailingSheetsService())

    def raise_quota(*args, **kwargs):
        raise RuntimeError("HttpError 429: Quota exceeded for quota metric 'Write requests'")

    monkeypatch.setattr(sheets_service, "append_rows_idempotent", raise_quota)

    users = _seed_claim_candidates_for_concurrency(25)

    def submit_one(entry):
        code, att_id, session_user, q_id, opt_id = entry
        db = SessionLocal()
        try:
            req = SubmitRequest(
                answers={str(q_id): opt_id} if opt_id else {},
                text_answers={str(q_id): f"Descriptive answer for {code}"} if not opt_id else {}
            )
            return submit_exam(req=req, current_user=session_user, db=db)
        finally:
            db.close()

    t0 = time.time()
    responses = []
    with ThreadPoolExecutor(max_workers=12) as pool:
        futures = [pool.submit(submit_one, item) for item in users]
        for fut in as_completed(futures):
            responses.append(fut.result())
    elapsed = time.time() - t0

    # All 25 users must succeed cleanly without sleeping/failing on Google Sheets 429
    assert len(responses) == 25
    for res in responses:
        assert res.status == "SUBMITTED"
        assert res.show_score is True
        assert res.score is not None

    # Single-writer SQLite serializes 25 commits sequentially (~0.4s/commit on Windows NTFS);
    # Zero 429 rate-limit sleep guarantees < 15s (vs >300s if external Sheets calls blocked!)
    assert elapsed < 15.0

    # Verify background drainer handles 429 quota gracefully by pausing and keeping PENDING items
    db = SessionLocal()
    try:
        processed = sheets_service.process_pending_sheet_writes(db, limit=5)
        assert processed == 0
        pending_cnt = db.query(PendingSheetWrite).filter_by(status="PENDING").count()
        assert pending_cnt > 0
    finally:
        db.close()


def test_same_user_double_concurrent_submit_and_auto_submit_race():
    """Verify concurrent submit + auto_submit_if_expired on same attempt never raises IntegrityError/500."""
    users = _seed_claim_candidates_for_concurrency(1)
    code, att_id, session_user, q_id, opt_id = users[0]

    # Set deadline to now so auto_submit_if_expired also triggers concurrently
    db = SessionLocal()
    try:
        att = db.query(Attempt).filter_by(id=att_id).first()
        att.deadline_at = datetime.now(timezone.utc) - timedelta(seconds=1)
        db.commit()
    finally:
        db.close()

    def try_submit(idx: int):
        s = SessionLocal()
        try:
            if idx % 2 == 0:
                return ("submit", submit_exam(
                    req=SubmitRequest(answers={str(q_id): opt_id} if opt_id else {}),
                    current_user=session_user,
                    db=s
                ))
            else:
                a = s.query(Attempt).filter_by(id=att_id).first()
                return ("auto", auto_submit_if_expired(a, s))
        except HTTPException as exc:
            # 400 "Assessment is already ..." is expected for losers of the race
            return ("already", exc.status_code)
        finally:
            s.close()

    with ThreadPoolExecutor(max_workers=4) as pool:
        outcomes = [f.result() for f in [pool.submit(try_submit, i) for i in range(4)]]

    # At least one finalized cleanly, none crashed with 500 or IntegrityError
    for kind, val in outcomes:
        if kind == "already":
            assert val == 400
        elif kind == "auto":
            assert val is True
        else:
            assert val.show_score is True
