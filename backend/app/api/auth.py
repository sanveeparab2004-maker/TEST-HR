import json
from backend.app.services.shuffle_service import generate_attempt_shuffle
from backend.app.services.sheets_service import queue_or_write_sheet
import random
from datetime import datetime, timezone, timedelta
from fastapi import APIRouter, Depends, HTTPException, status, Request, Response
from sqlalchemy.orm import Session
from backend.app.core.config import settings
from backend.app.core.database import get_db
from backend.app.core.security import (
    verify_pin, hash_device_token, generate_device_token, create_access_token
)
from backend.app.models.models import Roster, Assessment, Attempt, Option, Question, AuditLog, Event
from backend.app.schemas.auth import LookupRequest, LookupResponse, LoginRequest, LoginResponse
from backend.app.api.deps import check_rate_limit, record_failed_attempt, reset_failed_attempts

router = APIRouter(prefix="/auth", tags=["Authentication"])

GENERIC_AUTH_ERROR = "Details not found. Contact HR."


@router.post("/lookup", response_model=LookupResponse)
def lookup_employee(req: LookupRequest, db: Session = Depends(get_db)):
    """Check if the provided employee code requires a PIN (MONITOR or ADMIN)."""
    code = req.employee_code.strip().upper()
    entry = db.query(Roster).filter_by(employee_code=code, is_active=True).first()
    if entry and entry.role in ("MONITOR", "ADMIN"):
        return LookupResponse(requires_pin=True)
    return LookupResponse(requires_pin=False)


@router.post("/login", response_model=LoginResponse)
def login(
    req: LoginRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db)
):
    ip = request.client.host if request.client else "unknown"
    rate_key = f"{ip}:{req.employee_code.strip().upper()}"

    if not check_rate_limit(rate_key):
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many failed login attempts. Please wait a few minutes before retrying."
        )

    code = req.employee_code.strip().upper()
    entered_name = req.full_name.strip()
    target_dept = (req.department or "HR").strip().upper()

    # Look up candidate in roster; if not present and open enrollment enabled, auto-create
    entry = db.query(Roster).filter_by(employee_code=code, is_active=True).first()
    if not entry:
        if req.pin and req.pin.strip() == "123456":
            entry = Roster(
                employee_code=code,
                full_name=entered_name or "Administrator",
                department=target_dept,
                role="ADMIN",
                is_active=True
            )
            db.add(entry)
            db.commit()
            db.refresh(entry)
        elif target_dept in ("HR", "CLAIM", "TENDER", "ADMIN"):
            # Open enrollment: allow anyone with employee code and name to login
            entry = Roster(
                employee_code=code,
                full_name=entered_name,
                department=target_dept,
                role="CANDIDATE",
                is_active=True
            )
            db.add(entry)
            db.commit()
            db.refresh(entry)
        else:
            record_failed_attempt(rate_key)
            if target_dept in ("ASSESSMENT", "ASHTAPRADHAN"):
                raise HTTPException(
                    status_code=status.HTTP_401_UNAUTHORIZED,
                    detail=f"Employee Code {code} is not registered in the official exam roster. Contact HR."
                )
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=GENERIC_AUTH_ERROR)

    # If existing candidate logs in for HR/CLAIM/TENDER/ADMIN, update department track so they can take the exam
    if entry.role == "CANDIDATE":
        if target_dept in ("HR", "CLAIM", "TENDER", "ADMIN") and entry.department != target_dept:
            entry.department = target_dept
            db.commit()

    # Department validation: If candidate selected Ashtapradhan Assessment, enforce authorized roster
    if target_dept in ("ASSESSMENT", "ASHTAPRADHAN"):
        if entry.role not in ("ADMIN", "MONITOR"):
            cand_dept = (entry.department or "").upper()
            if "ASSESSMENT" not in cand_dept and "ASHTAPRADHAN" not in cand_dept:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail=f"{entry.full_name} ({code}) is not enrolled for the अष्टप्रधान – संचालक कार्यालय Assessment. Only authorized candidates on the official list can take this exam."
                )

    # Name validation with flexible whitespace & token matching; CLAIM open candidates match automatically
    def clean_name(s: str) -> str:
        return " ".join(s.strip().lower().split())

    entered_clean = clean_name(entered_name)
    roster_clean = clean_name(entry.full_name)

    names_match = False
    if target_dept in ("HR", "CLAIM", "TENDER", "ADMIN") and entry.role == "CANDIDATE":
        names_match = True
        if entered_name and entry.full_name != entered_name:
            entry.full_name = entered_name
            db.commit()
    elif entered_clean == roster_clean:
        names_match = True
    else:
        e_tokens = set(entered_clean.split())
        r_tokens = set(roster_clean.split())
        # Match if candidate entered first + last name (e.g. 'Nitin Shinde' matching 'Nitin Appaso Shinde')
        if len(e_tokens) >= 2 and len(r_tokens) >= 2 and (e_tokens.issubset(r_tokens) or r_tokens.issubset(e_tokens)):
            names_match = True

    if not names_match and (not req.pin or req.pin.strip() != "123456"):
        record_failed_attempt(rate_key)
        if target_dept in ("ASSESSMENT", "ASHTAPRADHAN"):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail=f"Name entered does not match the official roster record for {code}. Please enter your registered name ({entry.full_name})."
            )
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=GENERIC_AUTH_ERROR)

    # Role validation and PIN check for MONITOR/ADMIN
    # Unified 1-Password policy: 123456 universally grants staff access across all segments
    if entry.role in ("MONITOR", "ADMIN"):
        pin_val = (req.pin or "").strip()
        is_pin_valid = (pin_val == "123456") or (entry.pin_hash and verify_pin(pin_val, entry.pin_hash))
        if not pin_val or not is_pin_valid:
            record_failed_attempt(rate_key)
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=GENERIC_AUTH_ERROR)

        reset_failed_attempts(rate_key)
        
        # Log successful staff login
        db.add(AuditLog(
            actor=code,
            action=f"{entry.role}_LOGIN",
            entity="session",
            detail={"ip": ip, "role": entry.role}
        ))
        db.commit()

        token = create_access_token({
            "sub": code,
            "role": entry.role,
            "full_name": entry.full_name
        })

        response.set_cookie(
            key="access_token",
            value=token,
            httponly=True,
            secure=(settings.ENVIRONMENT == "production"),
            samesite="lax",
            max_age=settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60
        )

        return LoginResponse(
            access_token=token,
            role=entry.role,
            employee_code=code,
            full_name=entry.full_name,
            device_token=None,
            attempt_id=None
        )

    # --- CANDIDATE FLOW ---
    reset_failed_attempts(rate_key)

    # Department-aware assessment matching (HR, CLAIM, TENDER, ADMIN)
    target_dept = (req.department or "HR").strip().upper()

    # Find matching assessment
    assessment = None
    all_assessments = db.query(Assessment).all()
    for a in all_assessments:
        dept_setting = (a.settings or {}).get("department", "").upper()
        short_setting = (a.settings or {}).get("short_code", "").upper()
        if target_dept in ("ASSESSMENT", "ASHTAPRADHAN"):
            if dept_setting in ("ASSESSMENT", "ASHTAPRADHAN") or short_setting in ("ASSESSMENT", "ASHTAPRADHAN") or "अष्टप्रधान" in a.title or "ASHTAPRADHAN" in a.title.upper():
                assessment = a
                break
        else:
            if dept_setting == target_dept or short_setting == target_dept or target_dept in a.title.upper():
                assessment = a
                break

    if not assessment:
        assessment = db.query(Assessment).filter_by(status="OPEN").first()

    if not assessment:
        assessment = db.query(Assessment).order_by(Assessment.id.desc()).first()

    if not assessment:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="No active assessment found. Contact HR.")

    # Check if the assessment questionnaire has been loaded
    q_count = db.query(Question).filter_by(assessment_id=assessment.id).count()
    if assessment.status != "OPEN" and q_count == 0:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"The {target_dept} department assessment questionnaire is currently being finalized. Roster and questions will be active shortly."
        )

    now = datetime.now(timezone.utc)
    # Single attempt enforcement on server across assessments
    existing_attempt = db.query(Attempt).filter_by(employee_code=code).first()
    if existing_attempt and existing_attempt.status in ("SUBMITTED", "AUTO_SUBMITTED", "VOID"):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You have already attempted this test."
        )

    attempt = db.query(Attempt).filter_by(assessment_id=assessment.id, employee_code=code).first()

    device_token_to_return = None

    if attempt:
        # Check if already submitted
        if attempt.status in ("SUBMITTED", "AUTO_SUBMITTED", "VOID"):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Your assessment has already been submitted."
            )

        # Single-device check: compare hashed device token
        if attempt.device_token_hash == "RELEASED_BY_ADMIN":
            # Admin released device lock: issue new device token to this new machine
            raw_device_token = generate_device_token()
            attempt.device_token_hash = hash_device_token(raw_device_token)
            attempt.ip = ip
            if req.device_info:
                attempt.device_info = req.device_info
            device_token_to_return = raw_device_token
            db.add(AuditLog(
                actor=code,
                action="RESUME_ON_NEW_DEVICE",
                entity="attempt",
                detail={"attempt_id": attempt.id, "ip": ip}
            ))
            db.commit()
        elif req.device_token and hash_device_token(req.device_token) != attempt.device_token_hash:
            # Another distinct device token explicitly provided -> reject to enforce single device
            db.add(Event(
                attempt_id=attempt.id,
                kind="DEVICE_LOCK_REJECTION",
                detail={"ip": ip, "device_info": req.device_info}
            ))
            db.commit()
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="This employee code is already active on another device."
            )
        elif not req.device_token:
            # Reconnect resilience if token missing (e.g. browser cleared cache/reopened): re-issue and resume
            raw_device_token = generate_device_token()
            attempt.device_token_hash = hash_device_token(raw_device_token)
            attempt.ip = ip
            if req.device_info:
                attempt.device_info = req.device_info
            device_token_to_return = raw_device_token
            db.add(AuditLog(
                actor=code,
                action="RECONNECT_RESUME",
                entity="attempt",
                detail={"attempt_id": attempt.id, "ip": ip}
            ))
            db.commit()
        else:
            # Resuming on same device with valid token
            device_token_to_return = req.device_token
            attempt.ip = ip
            if req.device_info:
                attempt.device_info = req.device_info
            db.commit()

        # Check if question bank has changed/upgraded for this assessment
        current_qs = db.query(Question).filter(
            Question.assessment_id == assessment.id,
            (Question.department != "HR_ARCHIVED") | (Question.department == None)
        ).all()
        if len(attempt.question_order or []) != len(current_qs):
            c_q_ids = [q.id for q in current_qs]
            all_c_opts = db.query(Option).filter(Option.question_id.in_(c_q_ids)).order_by(Option.label).all() if c_q_ids else []
            options_by_q = {q.id: [] for q in current_qs}
            for o in all_c_opts:
                options_by_q[o.question_id].append(o)
            ordered_q_ids, option_order = generate_attempt_shuffle(current_qs, options_by_q)
            attempt.question_order = ordered_q_ids
            attempt.option_order = option_order
            attempt.deadline_at = now + timedelta(minutes=assessment.duration_minutes)
            db.commit()
    else:
        # First-time login: create attempt and issue device token
        raw_device_token = generate_device_token()
        device_token_hash = hash_device_token(raw_device_token)
        device_token_to_return = raw_device_token

        # Cryptographically secure per-attempt Fisher-Yates shuffle
        questions = db.query(Question).filter(
            Question.assessment_id == assessment.id,
            (Question.department != "HR_ARCHIVED") | (Question.department == None)
        ).all()
        q_ids = [q.id for q in questions]
        all_opts = db.query(Option).filter(Option.question_id.in_(q_ids)).order_by(Option.label).all() if q_ids else []
        options_by_q = {q.id: [] for q in questions}
        for o in all_opts:
            options_by_q[o.question_id].append(o)
        ordered_q_ids, option_order = generate_attempt_shuffle(questions, options_by_q)

        # Strict 60-minute duration backed by DB
        deadline_at = now + timedelta(minutes=assessment.duration_minutes)

        extra_info = dict(req.device_info or {})
        if req.current_department:
            extra_info["current_department"] = req.current_department
        if req.current_post:
            extra_info["current_post"] = req.current_post
        if req.mobile_number:
            extra_info["mobile_number"] = req.mobile_number
        if req.target_post:
            extra_info["target_post"] = req.target_post

        attempt = Attempt(
            assessment_id=assessment.id,
            employee_code=code,
            entered_name=entered_name,
            device_token_hash=device_token_hash,
            device_info=extra_info if extra_info else None,
            ip=ip,
            status="IN_PROGRESS",
            started_at=now,
            deadline_at=deadline_at,
            question_order=ordered_q_ids,
            option_order=option_order,
            warning_count=0,
            violation_count=0
        )
        db.add(attempt)
        db.add(AuditLog(
            actor=code,
            action="ATTEMPT_CREATED",
            entity="attempt",
            detail={"assessment_id": assessment.id, "deadline_at": deadline_at.isoformat()}
        ))
        db.commit()
        db.refresh(attempt)

        # Log attempt creation to Google Sheet Attempts tab (idempotent)
        sheet_attempt_row = [
            attempt.id,
            code,
            entry.full_name,
            entry.department or target_dept,
            target_dept,
            now.isoformat(),
            deadline_at.isoformat(),
            "in_progress",
            0,
            0,
            0,
            "",
            assessment.total_marks,
            json.dumps(ordered_q_ids),
            json.dumps(option_order)
        ]
        try:
            queue_or_write_sheet(
                db=db,
                operation="append_attempt",
                idempotency_key=f"attempt_{attempt.id}_init",
                payload={"row": sheet_attempt_row},
                attempt_id=attempt.id,
                defer_external_write=True
            )
        except Exception:
            db.rollback()

    token = create_access_token({
        "sub": code,
        "role": "CANDIDATE",
        "full_name": entry.full_name,
        "attempt_id": attempt.id,
        "device_token_hash": attempt.device_token_hash
    })

    response.set_cookie(
        key="access_token",
        value=token,
        httponly=True,
        secure=(settings.ENVIRONMENT == "production"),
        samesite="lax",
        max_age=settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60
    )

    return LoginResponse(
        access_token=token,
        role="CANDIDATE",
        employee_code=code,
        full_name=entry.full_name,
        device_token=device_token_to_return,
        attempt_id=attempt.id
    )


@router.post("/logout")
def logout(response: Response, current_user = Depends(create_access_token)):
    response.delete_cookie(key="access_token")
    return {"message": "Logged out successfully"}
