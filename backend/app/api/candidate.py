import json
from backend.app.core.config import settings
from backend.app.services.sheets_service import queue_or_write_sheet
from backend.app.services.shuffle_service import generate_attempt_shuffle
from backend.app.models.models import Roster
from datetime import datetime, timezone, timedelta
from typing import Dict, List, Optional, Any
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session
from backend.app.core.database import get_db
from backend.app.api.deps import require_role
from backend.app.schemas.auth import SessionUser
from backend.app.schemas.candidate import (
    CandidateStatusResponse, ConsentRequest, CandidateExamResponse,
    CandidateQuestionSchema, CandidateOptionSchema, SectionInfo,
    AnswerSaveRequest, AnswerSaveResponse, SubmitRequest, SubmitResponse
)
from backend.app.models.models import Attempt, Assessment, Section, Question, Option, Answer, AuditLog
from backend.app.services.grading import grade_attempt

router = APIRouter(prefix="/candidate", tags=["Candidate Exam Flow"])

# Out-of-order request guard: {(attempt_id, question_id): latest_client_seq}
_latest_answer_seq: Dict[tuple, int] = {}


def resolve_candidate_attempt(current_user: SessionUser, db: Session, auto_create: bool = True) -> Attempt:
    """Resiliently resolve candidate attempt by ID, by employee_code, or auto-recover if wiped during redeploy."""
    attempt = None
    if current_user.attempt_id:
        attempt = db.query(Attempt).filter_by(id=current_user.attempt_id).first()

    if not attempt and current_user.employee_code:
        attempt = db.query(Attempt).filter_by(employee_code=current_user.employee_code).order_by(Attempt.id.desc()).first()

    if not attempt and auto_create and current_user.employee_code:
        try:
            roster_entry = db.query(Roster).filter_by(employee_code=current_user.employee_code).first()
            raw_dept = (roster_entry.department if roster_entry and roster_entry.department else "").upper()

            all_assessments = db.query(Assessment).all()
            assessment = None
            for a in all_assessments:
                dept_setting = (a.settings or {}).get("department", "").upper()
                short_setting = (a.settings or {}).get("short_code", "").upper()
                title_upper = a.title.upper()
                if "CLAIM" in raw_dept:
                    if dept_setting == "CLAIM" or short_setting == "CLAIM" or "CLAIM" in title_upper:
                        assessment = a
                        break
                elif "ASSESSMENT" in raw_dept or "ASHTAPRADHAN" in raw_dept:
                    if dept_setting in ("ASSESSMENT", "ASHTAPRADHAN") or short_setting in ("ASSESSMENT", "ASHTAPRADHAN") or "अष्टप्रधान" in a.title or "ASHTAPRADHAN" in title_upper:
                        assessment = a
                        break
                elif raw_dept and (dept_setting == raw_dept or short_setting == raw_dept or raw_dept in title_upper):
                    assessment = a
                    break

            if not assessment:
                assessment = db.query(Assessment).filter_by(status="OPEN").first() or db.query(Assessment).first()

            if assessment:
                now = datetime.now(timezone.utc)
                questions = db.query(Question).filter_by(assessment_id=assessment.id).all()
                options_by_q = {q.id: db.query(Option).filter_by(question_id=q.id).order_by(Option.label).all() for q in questions}
                ordered_q_ids, option_order = generate_attempt_shuffle(questions, options_by_q)
                deadline_at = now + timedelta(minutes=assessment.duration_minutes)

                attempt = Attempt(
                    assessment_id=assessment.id,
                    employee_code=current_user.employee_code,
                    entered_name=current_user.full_name or (roster_entry.full_name if roster_entry else current_user.employee_code),
                    device_token_hash="RECOVERED_SESSION",
                    status="IN_PROGRESS",
                    started_at=now,
                    deadline_at=deadline_at,
                    question_order=ordered_q_ids,
                    option_order=option_order,
                    warning_count=0,
                    violation_count=0,
                    restart_count=0,
                    tab_switch_total=0,
                    face_violation_total=0,
                )
                db.add(attempt)
                db.commit()
                db.refresh(attempt)
        except Exception:
            db.rollback()
            attempt = db.query(Attempt).filter_by(employee_code=current_user.employee_code).order_by(Attempt.id.desc()).first()

    # Fallback search if attempt still wasn't located
    if not attempt and current_user.employee_code:
        attempt = db.query(Attempt).filter_by(employee_code=current_user.employee_code).order_by(Attempt.id.desc()).first()

    if not attempt:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Attempt record not found")

    return attempt



def _as_utc(dt: Optional[datetime]) -> Optional[datetime]:
    if dt is None:
        return None
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt


def _compute_question_counts(questions, all_opts, answers_list):
    """Compute MCQ correct/wrong and total unanswered (accounting for descriptive text answers)."""
    correct_opts = {o.question_id: o.id for o in all_opts if o.is_correct}
    mcq_qids = {o.question_id for o in all_opts}
    ans_by_q = {a.question_id: a for a in answers_list}

    corr_cnt = 0
    wrg_cnt = 0
    unans_cnt = 0
    for q in questions:
        ans = ans_by_q.get(q.id)
        if q.id in mcq_qids:
            opt_id = ans.option_id if ans else None
            if not opt_id:
                unans_cnt += 1
            elif opt_id == correct_opts.get(q.id):
                corr_cnt += 1
            else:
                wrg_cnt += 1
        else:
            # Descriptive question
            txt = (ans.text_answer or "").strip() if ans else ""
            if not txt:
                unans_cnt += 1
    return corr_cnt, wrg_cnt, unans_cnt


def _format_duration(started_at: Optional[datetime], submitted_at: Optional[datetime]) -> Optional[str]:
    s_at = _as_utc(started_at)
    sub_at = _as_utc(submitted_at)
    if not s_at or not sub_at:
        return None
    total_sec = max(0, int((sub_at - s_at).total_seconds()))
    return f"{total_sec // 60:02d}:{total_sec % 60:02d}"


def sync_submission_to_google_sheet(
    attempt: Attempt,
    db: Session,
    defer_external_write: bool = True,
    auto_commit: bool = True
):
    """Queue (or sync) completed exam results to Google Sheet without blocking candidate HTTP requests."""
    now = datetime.now(timezone.utc)
    assessment = attempt.assessment
    roster_entry = db.query(Roster).filter_by(employee_code=attempt.employee_code).first()
    dept_name = (roster_entry.department if roster_entry else None) or (assessment.settings or {}).get("department", "HR")

    pass_status = "PASS" if (attempt.score or 0) >= settings.PASS_MARKS else "FAIL"

    time_taken_min = 0.0
    s_at = _as_utc(attempt.started_at)
    sub_at = _as_utc(attempt.submitted_at)
    if s_at and sub_at:
        time_taken_min = round(max(0.0, (sub_at - s_at).total_seconds() / 60.0), 1)

    # Lightweight rank calculation (only scalar columns, no JSON blobs loaded)
    def row_sort_key(r):
        rs = _as_utc(r[2])
        re_ = _as_utc(r[3])
        t = (re_ - rs).total_seconds() if (re_ and rs) else 99999
        return (-(r[1] or 0), t)

    dept_rows = db.query(Attempt.id, Attempt.score, Attempt.started_at, Attempt.submitted_at).filter(
        Attempt.assessment_id == attempt.assessment_id,
        Attempt.status.in_(["SUBMITTED", "AUTO_SUBMITTED"])
    ).all()
    sorted_dept = sorted(dept_rows, key=row_sort_key)
    rank_dept = next((idx for idx, r in enumerate(sorted_dept, 1) if r[0] == attempt.id), 1)

    all_rows = db.query(Attempt.id, Attempt.score, Attempt.started_at, Attempt.submitted_at).filter(
        Attempt.status.in_(["SUBMITTED", "AUTO_SUBMITTED"])
    ).all()
    sorted_all = sorted(all_rows, key=row_sort_key)
    rank_overall = next((idx for idx, r in enumerate(sorted_all, 1) if r[0] == attempt.id), 1)

    # 1. Queue Attempts tab write
    attempt_row = [
        attempt.id,
        attempt.employee_code,
        attempt.entered_name,
        attempt.employee_code,
        dept_name,
        attempt.started_at.isoformat() if attempt.started_at else "",
        attempt.submitted_at.isoformat() if attempt.submitted_at else "",
        attempt.status.lower(),
        attempt.restart_count,
        attempt.tab_switch_total,
        attempt.face_violation_total,
        attempt.score,
        assessment.total_marks if assessment else settings.TOTAL_MARKS,
        json.dumps(attempt.question_order or []),
        json.dumps(attempt.option_order or {})
    ]
    queue_or_write_sheet(
        db=db,
        operation="append_attempt",
        idempotency_key=f"attempt_{attempt.id}_final",
        payload={"row": attempt_row},
        attempt_id=attempt.id,
        defer_external_write=defer_external_write,
        auto_commit=False
    )

    # 2. Queue Answers rows
    answers = db.query(Answer).filter_by(attempt_id=attempt.id).all()
    q_map = {q.id: q for q in db.query(Question).filter_by(assessment_id=attempt.assessment_id).all()}
    q_id_list = list(q_map.keys())
    opt_map = {o.id: o for o in db.query(Option).filter(Option.question_id.in_(q_id_list)).all()} if q_id_list else {}

    answer_rows = []
    for ans in answers:
        q = q_map.get(ans.question_id)
        selected_opt = opt_map.get(ans.option_id) if ans.option_id else None
        correct_opt = next((o for o in opt_map.values() if o.question_id == ans.question_id and o.is_correct), None)

        if selected_opt:
            selected_display = f"{selected_opt.label}: {selected_opt.text}"
        elif ans.text_answer:
            selected_display = ans.text_answer
        else:
            selected_display = "UNANSWERED"

        is_corr = bool(selected_opt and correct_opt and selected_opt.id == correct_opt.id)
        marks_awd = (q.marks if q else 2) if is_corr else 0
        status_label = "DESCRIPTIVE" if (ans.text_answer and not correct_opt) else ("CORRECT" if is_corr else "INCORRECT")

        answer_rows.append([
            attempt.id,
            attempt.employee_code,
            ans.question_id,
            selected_display,
            f"{correct_opt.label}: {correct_opt.text}" if correct_opt else "",
            status_label,
            marks_awd,
            ans.answered_at.isoformat() if ans.answered_at else ""
        ])

    if answer_rows:
        queue_or_write_sheet(
            db=db,
            operation="append_answers",
            idempotency_key=f"answers_{attempt.id}",
            payload={"rows": answer_rows},
            attempt_id=attempt.id,
            defer_external_write=defer_external_write,
            auto_commit=False
        )

    # 3. Queue All Results and Dept tab row
    all_results_row = [
        attempt.id,
        attempt.employee_code,
        attempt.entered_name,
        dept_name,
        attempt.score,
        assessment.total_marks if assessment else settings.TOTAL_MARKS,
        f"{float(attempt.percentage or 0.0):.2f}%",
        pass_status,
        rank_dept,
        rank_overall,
        time_taken_min,
        attempt.violation_count,
        attempt.restart_count,
        attempt.submitted_at.isoformat() if attempt.submitted_at else ""
    ]
    queue_or_write_sheet(
        db=db,
        operation="sync_all_results",
        idempotency_key=f"results_{attempt.id}",
        payload={"row": all_results_row, "department": dept_name},
        attempt_id=attempt.id,
        defer_external_write=defer_external_write,
        auto_commit=False
    )

    attempt.sheet_synced = not defer_external_write
    if not defer_external_write:
        attempt.sheet_synced_at = now
    if auto_commit:
        db.commit()


def _grade_and_finalize_attempt(attempt: Attempt, db: Session, new_status: str, actor: str, action: str):
    """Grade attempt using batch queries (no N+1) and queue sheet sync atomically in 1 commit."""
    now = datetime.now(timezone.utc)
    attempt.status = new_status
    attempt.submitted_at = now

    assessment = attempt.assessment
    q_order_ids = set(attempt.question_order or [])
    questions = db.query(Question).filter(
        Question.assessment_id == assessment.id,
        Question.id.in_(q_order_ids) if q_order_ids else True,
    ).all()
    sections = db.query(Section).filter_by(assessment_id=assessment.id).all()
    answers = db.query(Answer).filter_by(attempt_id=attempt.id).all()

    q_ids = [q.id for q in questions]
    all_opts = db.query(Option).filter(Option.question_id.in_(q_ids)).all() if q_ids else []
    opts_by_q: Dict[int, List[Option]] = {}
    for o in all_opts:
        opts_by_q.setdefault(o.question_id, []).append(o)

    mcq_key_map = {}
    has_descriptive = False
    for q in questions:
        opts = opts_by_q.get(q.id, [])
        if not opts:
            has_descriptive = True
            continue
        correct_opt = next((o for o in opts if o.is_correct), None)
        mcq_key_map[q.id] = {
            "correct_option_id": correct_opt.id if correct_opt else None,
            "marks": q.marks,
            "section_id": q.section_id,
            "source_number": q.source_number,
            "stem": q.stem,
            "options": {o.id: {"label": o.label, "text": o.text} for o in opts}
        }

    sec_map = {s.id: s.name for s in sections}
    ans_map = {a.question_id: a.option_id for a in answers}

    grade_res = grade_attempt(ans_map, mcq_key_map, sec_map, negative_marking=assessment.negative_marking)

    attempt.mcq_score = grade_res["score"]
    attempt.score = grade_res["score"]
    attempt.section_scores = grade_res["section_scores"]
    if has_descriptive:
        attempt.evaluation_status = "PENDING"
        attempt.descriptive_score = None
        attempt.percentage = None
        attempt.band = "Pending Evaluation"
    else:
        attempt.evaluation_status = "EVALUATED"
        attempt.descriptive_score = 0
        attempt.percentage = grade_res["percentage"]
        attempt.band = grade_res["band"]

    db.add(AuditLog(
        actor=actor,
        action=action,
        entity="attempt",
        detail={"attempt_id": attempt.id, "score": attempt.score, "band": attempt.band}
    ))

    # Queue Google Sheet rows inside a nested savepoint so 1 single atomic commit finalizes everything
    try:
        with db.begin_nested():
            sync_submission_to_google_sheet(attempt, db, defer_external_write=True, auto_commit=False)
    except Exception:
        pass

    db.commit()

    return questions, all_opts, answers


def auto_submit_if_expired(attempt: Attempt, db: Session) -> bool:
    """Helper to automatically submit expired attempts safely with row locking."""
    now = datetime.now(timezone.utc)
    deadline = _as_utc(attempt.deadline_at)

    if deadline and now >= deadline and attempt.status == "IN_PROGRESS":
        locked_attempt = db.query(Attempt).filter_by(id=attempt.id).with_for_update().first()
        if not locked_attempt or locked_attempt.status != "IN_PROGRESS":
            return True
        _grade_and_finalize_attempt(
            locked_attempt, db, new_status="AUTO_SUBMITTED", actor="SYSTEM_AUTO_SUBMIT", action="AUTO_SUBMIT"
        )
        db.refresh(attempt)
        return True
    return False


@router.get("/status", response_model=CandidateStatusResponse)
def get_status(
    current_user: SessionUser = Depends(require_role("CANDIDATE")),
    db: Session = Depends(get_db)
):
    attempt = resolve_candidate_attempt(current_user, db, auto_create=True)

    auto_submit_if_expired(attempt, db)

    now = datetime.now(timezone.utc)
    deadline = _as_utc(attempt.deadline_at)

    remaining = max(0, int((deadline - now).total_seconds())) if attempt.status == "IN_PROGRESS" else 0

    is_submitted = attempt.status in ("SUBMITTED", "AUTO_SUBMITTED")
    show_score = is_submitted

    result_str = None
    corr_cnt = None
    wrg_cnt = None
    unans_cnt = None
    time_fmt = None
    total_marks = attempt.assessment.total_marks if attempt.assessment else settings.TOTAL_MARKS

    if is_submitted and attempt.assessment_id:
        result_str = "PASS" if (attempt.score or 0) >= settings.PASS_MARKS else "FAIL"
        time_fmt = _format_duration(attempt.started_at, attempt.submitted_at)

        all_q = db.query(Question).filter_by(assessment_id=attempt.assessment_id).all()
        all_ans = db.query(Answer).filter_by(attempt_id=attempt.id).all()
        q_ids = [q.id for q in all_q]
        all_opts = db.query(Option).filter(Option.question_id.in_(q_ids)).all() if q_ids else []
        corr_cnt, wrg_cnt, unans_cnt = _compute_question_counts(all_q, all_opts, all_ans)

    return CandidateStatusResponse(
        employee_code=attempt.employee_code,
        full_name=attempt.entered_name,
        consent_at=attempt.consent_at,
        status=attempt.status,
        started_at=attempt.started_at,
        deadline_at=attempt.deadline_at,
        remaining_seconds=remaining,
        warning_count=attempt.warning_count,
        show_score=show_score,
        score=attempt.score if show_score else None,
        total_marks=total_marks if show_score else None,
        percentage=float(attempt.percentage) if (show_score and attempt.percentage is not None) else None,
        band=attempt.band if show_score else None,
        result=result_str,
        correct_count=corr_cnt,
        wrong_count=wrg_cnt,
        unanswered_count=unans_cnt,
        time_taken_formatted=time_fmt
    )


@router.post("/consent")
def give_consent(
    req: ConsentRequest,
    current_user: SessionUser = Depends(require_role("CANDIDATE")),
    db: Session = Depends(get_db)
):
    if not req.consent:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Consent is mandatory to proceed.")

    attempt = resolve_candidate_attempt(current_user, db, auto_create=True)

    attempt.consent_at = datetime.now(timezone.utc)
    db.commit()
    return {"message": "Consent recorded successfully", "consent_at": attempt.consent_at}


@router.get("/exam", response_model=CandidateExamResponse)
def get_exam(
    current_user: SessionUser = Depends(require_role("CANDIDATE")),
    db: Session = Depends(get_db)
):
    attempt = resolve_candidate_attempt(current_user, db, auto_create=True)

    if auto_submit_if_expired(attempt, db) or attempt.status != "IN_PROGRESS":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"Assessment is already {attempt.status}."
        )

    assessment = attempt.assessment
    sections = db.query(Section).filter_by(assessment_id=assessment.id).order_by(Section.sort_order).all()
    sec_map = {s.id: s.name for s in sections}

    raw_questions = db.query(Question).filter(
        Question.assessment_id == assessment.id,
        (Question.department != "HR_ARCHIVED") | (Question.department == None)
    ).all()
    q_dict = {q.id: q for q in raw_questions}

    raw_options = db.query(Option).filter(Option.question_id.in_([q.id for q in raw_questions])).all()
    opts_dict = {o.id: o for o in raw_options}

    # Use candidate's unique cryptographically shuffled order
    ordered_q_ids = attempt.question_order or []
    option_order_map = attempt.option_order or {}

    # Auto-heal: If attempt's question order does not match current assessment questions, regenerate cleanly
    valid_q_ids = set(q_dict.keys())
    if not ordered_q_ids or set(ordered_q_ids) != valid_q_ids:
        options_by_q = {q.id: [o for o in raw_options if o.question_id == q.id] for q in raw_questions}
        ordered_q_ids, option_order_map = generate_attempt_shuffle(raw_questions, options_by_q)
        attempt.question_order = ordered_q_ids
        attempt.option_order = option_order_map
        attempt.deadline_at = datetime.now(timezone.utc) + timedelta(minutes=assessment.duration_minutes)
        db.commit()

    sec_counts: Dict[int, int] = {s.id: 0 for s in sections}
    for q in raw_questions:
        sec_counts[q.section_id] = sec_counts.get(q.section_id, 0) + 1

    shuffled_questions = []
    labels = ["A", "B", "C", "D", "E", "F"]

    display_q_ids = ordered_q_ids if ordered_q_ids else [q.id for q in sorted(raw_questions, key=lambda x: x.source_number)]

    for disp_idx, q_id in enumerate(display_q_ids, start=1):
        q = q_dict.get(q_id)
        if not q:
            continue

        shuffled_opt_ids = option_order_map.get(str(q_id), [])
        cand_options = []

        if shuffled_opt_ids:
            for l_idx, opt_id in enumerate(shuffled_opt_ids):
                opt_obj = opts_dict.get(opt_id)
                if opt_obj:
                    cand_options.append(CandidateOptionSchema(
                        id=opt_obj.id,
                        label=labels[l_idx] if l_idx < len(labels) else str(l_idx + 1),
                        text=opt_obj.text
                    ))
        else:
            opts_for_q = sorted([o for o in raw_options if o.question_id == q_id], key=lambda x: x.label)
            for opt_obj in opts_for_q:
                cand_options.append(CandidateOptionSchema(
                    id=opt_obj.id,
                    label=opt_obj.label,
                    text=opt_obj.text
                ))

        shuffled_questions.append(CandidateQuestionSchema(
            id=q.id,
            display_number=disp_idx,
            source_number=q.source_number,
            stem=q.stem,
            marks=q.marks,
            section_id=q.section_id,
            section_name=sec_map.get(q.section_id, "General"),
            options=cand_options
        ))

    # Saved answers and flags
    saved_answers_records = db.query(Answer).filter_by(attempt_id=attempt.id).all()
    answers_map = {a.question_id: a.option_id for a in saved_answers_records}
    text_answers_map = {a.question_id: a.text_answer for a in saved_answers_records if a.text_answer}
    flagged_map = {a.question_id: a.flagged for a in saved_answers_records}

    now = datetime.now(timezone.utc)
    deadline = attempt.deadline_at
    if deadline.tzinfo is None:
        deadline = deadline.replace(tzinfo=timezone.utc)
    remaining = max(0, int((deadline - now).total_seconds()))

    sections_info = [
        SectionInfo(
            id=s.id,
            name=s.name,
            sort_order=s.sort_order,
            question_count=sec_counts.get(s.id, 0)
        )
        for s in sections
    ]

    return CandidateExamResponse(
        assessment_title=assessment.title,
        duration_minutes=assessment.duration_minutes,
        remaining_seconds=remaining,
        started_at=attempt.started_at,
        deadline_at=attempt.deadline_at,
        sections=sections_info,
        questions=shuffled_questions,
        answers=answers_map,
        text_answers=text_answers_map,
        flagged=flagged_map,
        warning_count=attempt.warning_count,
        status=attempt.status
    )


@router.post("/answer", response_model=AnswerSaveResponse)
def save_answer(
    req: AnswerSaveRequest,
    current_user: SessionUser = Depends(require_role("CANDIDATE")),
    db: Session = Depends(get_db)
):
    attempt = resolve_candidate_attempt(current_user, db, auto_create=True)

    if auto_submit_if_expired(attempt, db) or attempt.status != "IN_PROGRESS":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Cannot save answers: assessment is closed.")

    # Validate option belongs to question if option_id provided
    if req.option_id is not None:
        opt = db.query(Option).filter_by(id=req.option_id, question_id=req.question_id).first()
        if not opt:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid option for question")

    ans = db.query(Answer).filter_by(attempt_id=attempt.id, question_id=req.question_id).first()
    now = datetime.now(timezone.utc)

    # Guard against older delayed requests overwriting a newer answer
    seq_key = (attempt.id, req.question_id)
    if req.client_seq is not None:
        prev_seq = _latest_answer_seq.get(seq_key, 0)
        if req.client_seq < prev_seq and ans is not None:
            deadline = _as_utc(attempt.deadline_at)
            remaining = max(0, int((deadline - now).total_seconds())) if deadline else 0
            return AnswerSaveResponse(
                status="saved",
                question_id=req.question_id,
                option_id=ans.option_id,
                text_answer=ans.text_answer,
                flagged=ans.flagged,
                saved_at=ans.answered_at,
                remaining_seconds=remaining
            )
        _latest_answer_seq[seq_key] = req.client_seq

    if not ans:
        ans = Answer(
            attempt_id=attempt.id,
            question_id=req.question_id,
            option_id=req.option_id,
            text_answer=req.text_answer,
            flagged=req.flagged if req.flagged is not None else False,
            answered_at=now
        )
        db.add(ans)
    else:
        if req.option_id is not None or "option_id" in req.model_dump(exclude_unset=True):
            ans.option_id = req.option_id
        if req.text_answer is not None or "text_answer" in req.model_dump(exclude_unset=True):
            ans.text_answer = req.text_answer
        if req.flagged is not None:
            ans.flagged = req.flagged
        ans.answered_at = now

    db.commit()

    deadline = attempt.deadline_at
    if deadline.tzinfo is None:
        deadline = deadline.replace(tzinfo=timezone.utc)
    remaining = max(0, int((deadline - now).total_seconds()))

    return AnswerSaveResponse(
        status="saved",
        question_id=req.question_id,
        option_id=ans.option_id,
        text_answer=ans.text_answer,
        flagged=ans.flagged,
        saved_at=ans.answered_at,
        remaining_seconds=remaining
    )


@router.post("/submit", response_model=SubmitResponse)
def submit_exam(
    req: Optional[SubmitRequest] = None,
    current_user: SessionUser = Depends(require_role("CANDIDATE")),
    db: Session = Depends(get_db)
):
    attempt = resolve_candidate_attempt(current_user, db, auto_create=True)
    # Lock only this single candidate's Attempt row so concurrent/double submits serialize cleanly
    # while different users submit in full parallel with zero lock contention.
    attempt = db.query(Attempt).filter_by(id=attempt.id).with_for_update().first()

    now = datetime.now(timezone.utc)
    total_marks = attempt.assessment.total_marks if attempt.assessment else settings.TOTAL_MARKS

    if attempt.status != "IN_PROGRESS":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Assessment is already {attempt.status}."
        )

    # Flush any final answers sent in submit body using 1 batched query instead of N queries
    if req and (req.answers or req.text_answers):
        valid_qids = {
            q_id for (q_id,) in db.query(Question.id).filter_by(assessment_id=attempt.assessment_id).all()
        }
        existing_by_qid = {
            a.question_id: a for a in db.query(Answer).filter_by(attempt_id=attempt.id).all()
        }

        if req.answers:
            for q_id_str, opt_id in req.answers.items():
                try:
                    q_id = int(q_id_str)
                    if q_id not in valid_qids or opt_id is None:
                        continue
                    existing_ans = existing_by_qid.get(q_id)
                    if existing_ans:
                        existing_ans.option_id = opt_id
                        existing_ans.answered_at = now
                    else:
                        new_ans = Answer(
                            attempt_id=attempt.id,
                            question_id=q_id,
                            option_id=opt_id,
                            flagged=False,
                            answered_at=now
                        )
                        db.add(new_ans)
                        existing_by_qid[q_id] = new_ans
                except (ValueError, TypeError):
                    continue

        if req.text_answers:
            for q_id_str, txt in req.text_answers.items():
                try:
                    q_id = int(q_id_str)
                    if q_id not in valid_qids or txt is None:
                        continue
                    existing_ans = existing_by_qid.get(q_id)
                    if existing_ans:
                        existing_ans.text_answer = txt
                        existing_ans.answered_at = now
                    else:
                        new_ans = Answer(
                            attempt_id=attempt.id,
                            question_id=q_id,
                            text_answer=txt,
                            flagged=False,
                            answered_at=now
                        )
                        db.add(new_ans)
                        existing_by_qid[q_id] = new_ans
                except (ValueError, TypeError):
                    continue

        db.flush()

    questions, all_opts, answers = _grade_and_finalize_attempt(
        attempt, db, new_status="SUBMITTED", actor=attempt.employee_code, action="CANDIDATE_SUBMIT"
    )

    result_str = "PASS" if (attempt.score or 0) >= settings.PASS_MARKS else "FAIL"
    corr_cnt, wrg_cnt, unans_cnt = _compute_question_counts(questions, all_opts, answers)
    time_fmt = _format_duration(attempt.started_at, attempt.submitted_at)

    return SubmitResponse(
        status="SUBMITTED",
        submitted_at=attempt.submitted_at,
        message="Your assessment has been submitted successfully.",
        show_score=True,
        score=attempt.score,
        total_marks=total_marks,
        percentage=float(attempt.percentage) if attempt.percentage is not None else None,
        band=attempt.band,
        result=result_str,
        correct_count=corr_cnt,
        wrong_count=wrg_cnt,
        unanswered_count=unans_cnt,
        time_taken_formatted=time_fmt
    )
