import pytest
from backend.app.core.database import SessionLocal
from backend.app.models.models import Attempt, Roster, Answer, Question
from backend.app.schemas.auth import SessionUser
from backend.app.schemas.proctor import ViolationReportRequest
from backend.app.api.proctor import report_violation
from backend.app.api.candidate import get_exam, save_answer, AnswerSaveRequest

def test_after_5_warnings_restart_with_shuffled_questions():
    """Verify that after 5 warnings, the 6th violation triggers RESTART with newly shuffled questions."""
    db = SessionLocal()
    try:
        att = db.query(Attempt).filter(Attempt.status == "IN_PROGRESS").first()
        if not att:
            att = db.query(Attempt).first()
            att.status = "IN_PROGRESS"
            db.commit()

        att.warning_count = 0
        att.restart_count = 0
        att.status = "IN_PROGRESS"
        from datetime import datetime, timezone, timedelta
        att.deadline_at = datetime.now(timezone.utc) + timedelta(minutes=60)
        original_q_order = list(att.question_order or [])
        db.commit()

        user = SessionUser(
            employee_code=att.employee_code,
            full_name=att.entered_name,
            role="CANDIDATE",
            attempt_id=att.id
        )

        # Save an answer to the first question in original order
        first_q_id = original_q_order[0]
        q_obj = db.query(Question).filter_by(id=first_q_id).first()
        first_opt = q_obj.options[0]
        save_answer(
            AnswerSaveRequest(question_id=first_q_id, option_id=first_opt.id),
            current_user=user,
            db=db
        )

        # Violations 1 to 5: Warnings
        for w in range(1, 6):
            res = report_violation(
                ViolationReportRequest(kind="TAB_SWITCH"),
                current_user=user,
                db=db
            )
            assert res.action == "WARNING"
            assert res.warning_count == w

        # 6th Violation (After 5 warnings): Ejection & RESTART
        res6 = report_violation(
            ViolationReportRequest(kind="TAB_SWITCH"),
            current_user=user,
            db=db
        )
        assert res6.action == "RESTART"
        assert res6.warning_tier == "RESTART"
        assert "shuffled" in res6.message.lower()

        db.refresh(att)
        assert att.restart_count >= 1
        assert att.warning_count == 0  # Reset for fresh attempt
        new_q_order = list(att.question_order or [])

        # Shuffled question order must be non-empty and randomized
        assert len(new_q_order) == len(original_q_order)
        if len(original_q_order) > 5:
            assert new_q_order != original_q_order, "Question order must be reshuffled on restart"

        # Verify get_exam returns questions in the new shuffled order
        exam_res = get_exam(current_user=user, db=db)
        exam_q_ids = [q.id for q in exam_res.questions]
        assert exam_q_ids == new_q_order

        # Verify saved answer is safely preserved
        assert exam_res.answers.get(first_q_id) == first_opt.id
    finally:
        db.close()
