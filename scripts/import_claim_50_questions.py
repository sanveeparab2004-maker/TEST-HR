"""Import the 50 Claim MCQs and 14 Descriptive Questions, and configure 90-min Claim Assessment."""
import os
import sys
import json

# Ensure project root is in sys.path
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from backend.app.core.database import SessionLocal, Base, engine, run_advisory_lock_migration
from backend.app.models.models import Assessment, Section, Question, Option, Roster, Attempt, Answer, Violation, Snapshot, Event, Restart

CLAIM_CANDIDATES = [
    {"code": "E-1304001", "name": "Umesh Pradeep Devare", "dept": "CLAIM"},
    {"code": "E-1507005", "name": "Prasad Morje", "dept": "CLAIM"},
    {"code": "E-2312031", "name": "Shifa Qureshi", "dept": "CLAIM"},
]

ANSWER_KEYS = {
    1: 'A', 2: 'D', 3: 'C', 4: 'D', 5: 'D',
    6: 'A', 7: 'A', 8: 'C', 9: 'D', 10: 'C',
    11: 'C', 12: 'C', 13: 'D', 14: 'B', 15: 'B',
    16: 'A', 17: 'A', 18: 'A', 19: 'C', 20: 'A',
    21: 'C', 22: 'B', 23: 'B', 24: 'A', 25: 'C',
    26: 'A', 27: 'B', 28: 'B', 29: 'C', 30: 'D',
    31: 'B', 32: 'B', 33: 'A', 34: 'A', 35: 'B',
    36: 'D', 37: 'C', 38: 'B', 39: 'A', 40: 'D',
    41: 'D', 42: 'B', 43: 'B', 44: 'C', 45: 'C',
    46: 'B', 47: 'A', 48: 'B', 49: 'A', 50: 'C'
}

DESCRIPTIVE_SECTIONS = [
    {
        "name": "Descriptive Part 1: Company Understanding & Work Responsibilities (5 Marks)",
        "sort_order": 5,
        "questions": [
            {
                "num": 51,
                "stem": "What are the main services of CS Creative Solutions, and how does your role contribute to the organization?",
                "marks": 2
            },
            {
                "num": 52,
                "stem": "Explain your key responsibilities and the expected standards of your work.",
                "marks": 2
            },
            {
                "num": 53,
                "stem": "Describe one task that required coordination with another team or department. How did you ensure proper follow-up?",
                "marks": 1
            }
        ]
    },
    {
        "name": "Descriptive Part 2: Work Knowledge & Process Accuracy (5 Marks)",
        "sort_order": 6,
        "questions": [
            {
                "num": 54,
                "stem": "Explain the key steps involved in your assigned work process.",
                "marks": 2
            },
            {
                "num": 55,
                "stem": "What important checks do you perform to ensure accuracy before submitting or forwarding your work?",
                "marks": 2
            },
            {
                "num": 56,
                "stem": "How do you maintain records, track pending work and ensure proper updates in your assigned systems?",
                "marks": 1
            }
        ]
    },
    {
        "name": "Descriptive Part 3: Practical Situations & Decision-Making (5 Marks)",
        "sort_order": 7,
        "questions": [
            {
                "num": 57,
                "stem": "How would you handle an urgent task if essential information or documents were missing?",
                "marks": 1
            },
            {
                "num": 58,
                "stem": "What would you do if you discovered an error after submitting a file or report?",
                "marks": 1
            },
            {
                "num": 59,
                "stem": "How would you prioritize multiple urgent tasks with overlapping deadlines?",
                "marks": 1
            },
            {
                "num": 60,
                "stem": "How would you handle conflicting instructions received from two seniors?",
                "marks": 2
            }
        ]
    },
    {
        "name": "Descriptive Part 4: Performance, Accountability & Improvement (5 Marks)",
        "sort_order": 8,
        "questions": [
            {
                "num": 61,
                "stem": "What was your most significant contribution during your first 90 days? Explain the outcome.",
                "marks": 2
            },
            {
                "num": 62,
                "stem": "What feedback or correction have you received, and what changes have you made based on it?",
                "marks": 1
            },
            {
                "num": 63,
                "stem": "Identify one recurring problem in your department and suggest a practical improvement.",
                "marks": 1
            },
            {
                "num": 64,
                "stem": "What is your improvement target for the next 30 days?",
                "marks": 1
            }
        ]
    }
]


def load_extracted_questions():
    json_path = os.path.join(os.path.dirname(__file__), "..", "data", "claim_50_mcqs_extracted.json")
    if not os.path.exists(json_path):
        raise FileNotFoundError(f"Missing {json_path}")
    with open(json_path, "r", encoding="utf-8") as f:
        return json.load(f)


def import_claim_assessment():
    run_advisory_lock_migration()
    db = SessionLocal()
    try:
        print("[*] Setting up Claim Assessment (50 MCQs + 14 Descriptive, 90 mins duration)...")

        # 1. Provision Claim candidates in Roster
        for cand in CLAIM_CANDIDATES:
            existing = db.query(Roster).filter_by(employee_code=cand["code"]).first()
            if not existing:
                db.add(Roster(
                    employee_code=cand["code"],
                    full_name=cand["name"],
                    department="CLAIM",
                    role="CANDIDATE",
                    is_active=True
                ))
                print(f"  + Added candidate: {cand['name']} ({cand['code']})")
            else:
                existing.full_name = cand["name"]
                existing.department = "CLAIM"
                existing.is_active = True
                print(f"  ✓ Updated candidate: {cand['name']} ({cand['code']})")

        # 2. Get or create Claim Assessment
        claim_asm = db.query(Assessment).filter(Assessment.title.ilike("%CLAIM%")).first()
        if not claim_asm:
            claim_asm = Assessment(
                title="CS CREATIVE SOLUTIONS – CLAIM ASSESSMENT",
                duration_minutes=90,
                total_marks=70,
                marks_per_question=1,
                status="OPEN",
                settings={
                    "department": "CLAIM",
                    "short_code": "CLAIM",
                    "description": "CSCS Post Discharge Claims Assessment (50 MCQs + 14 Descriptive Questions)",
                    "max_warnings": 5,
                    "look_away_limit_seconds": 4,
                    "no_face_limit_seconds": 3,
                    "window_blur_limit_seconds": 2,
                    "data_retention_days": 90,
                    "tab_switch_limit": 1
                }
            )
            db.add(claim_asm)
            db.commit()
            db.refresh(claim_asm)
            print(f"  + Created Assessment ID {claim_asm.id}")
        else:
            claim_asm.title = "CS CREATIVE SOLUTIONS – CLAIM ASSESSMENT"
            claim_asm.duration_minutes = 90
            claim_asm.total_marks = 70
            claim_asm.marks_per_question = 1
            claim_asm.status = "OPEN"
            st = dict(claim_asm.settings or {})
            st["department"] = "CLAIM"
            st["short_code"] = "CLAIM"
            st["description"] = "CSCS Post Discharge Claims Assessment (50 MCQs + 14 Descriptive Questions)"
            st["max_warnings"] = 5
            claim_asm.settings = st
            db.commit()
            print(f"  ✓ Updated Assessment ID {claim_asm.id} to 90 mins duration and 70 marks")

        # 3. Clean existing questions and stale attempts for this assessment
        existing_qs = db.query(Question).filter_by(assessment_id=claim_asm.id).all()
        q_ids = [q.id for q in existing_qs]
        if q_ids:
            db.query(Answer).filter(Answer.question_id.in_(q_ids)).delete(synchronize_session=False)
            db.query(Option).filter(Option.question_id.in_(q_ids)).delete(synchronize_session=False)
            db.query(Question).filter_by(assessment_id=claim_asm.id).delete(synchronize_session=False)
            db.commit()
            print(f"  - Cleared previous questions")

        # Clean old attempts for this assessment so all candidates get fresh 64 questions with 90 mins
        old_attempts = db.query(Attempt).filter_by(assessment_id=claim_asm.id).all()
        for att in old_attempts:
            db.query(Answer).filter_by(attempt_id=att.id).delete(synchronize_session=False)
            db.query(Violation).filter_by(attempt_id=att.id).delete(synchronize_session=False)
            db.query(Snapshot).filter_by(attempt_id=att.id).delete(synchronize_session=False)
            db.query(Event).filter_by(attempt_id=att.id).delete(synchronize_session=False)
            db.query(Restart).filter_by(attempt_id=att.id).delete(synchronize_session=False)
            db.delete(att)
        db.commit()

        db.query(Section).filter_by(assessment_id=claim_asm.id).delete(synchronize_session=False)
        db.commit()
        db.expire_all()

        # 4. Create MCQ Sections
        mcq_sections_def = [
            ("Section A", "Discharge documentation and case closure", 1, 15),
            ("Section B", "Claim submission and revised TAT", 16, 30),
            ("Section C", "Claim scrutiny, queries and adjudication", 31, 45),
            ("Section D", "Deductions, rejected claims and review requests", 46, 50),
        ]
        section_objs = {}
        for idx, (code, title, start_q, end_q) in enumerate(mcq_sections_def, 1):
            sec = Section(
                assessment_id=claim_asm.id,
                name=f"{code}: {title}",
                sort_order=idx
            )
            db.add(sec)
            db.commit()
            db.refresh(sec)
            section_objs[code] = sec

        # 5. Insert 50 MCQs
        raw_questions = load_extracted_questions()
        for item in raw_questions:
            q_num = item["num"]
            stem = item["stem"]
            opts = item["options"]
            corr_key = ANSWER_KEYS.get(q_num, "A")

            if q_num <= 15:
                sec_code = "Section A"
            elif q_num <= 30:
                sec_code = "Section B"
            elif q_num <= 45:
                sec_code = "Section C"
            else:
                sec_code = "Section D"
            sec = section_objs[sec_code]

            question = Question(
                assessment_id=claim_asm.id,
                section_id=sec.id,
                source_number=q_num,
                stem=f"Q{q_num:02d}. {stem}",
                marks=1,
                department="CLAIM"
            )
            db.add(question)
            db.commit()
            db.refresh(question)

            for opt_label, opt_text in opts:
                is_corr = (opt_label.strip().upper() == corr_key)
                option = Option(
                    question_id=question.id,
                    label=opt_label.strip().upper(),
                    text=opt_text.strip(),
                    is_correct=is_corr
                )
                db.add(option)

        db.commit()
        print("  ✓ Inserted 50 MCQs successfully.")

        # 6. Insert 14 Descriptive Questions
        for sec_data in DESCRIPTIVE_SECTIONS:
            sec = Section(
                assessment_id=claim_asm.id,
                name=sec_data["name"],
                sort_order=sec_data["sort_order"]
            )
            db.add(sec)
            db.commit()
            db.refresh(sec)

            for dq in sec_data["questions"]:
                q_num = dq["num"]
                question = Question(
                    assessment_id=claim_asm.id,
                    section_id=sec.id,
                    source_number=q_num,
                    stem=f"Q{q_num:02d} [Descriptive]. {dq['stem']}",
                    marks=dq["marks"],
                    department="CLAIM"
                )
                db.add(question)
                # Descriptive questions have 0 options in Option table!
            db.commit()

        print("[✓] Successfully imported all 50 MCQs + 14 Descriptive Questions (Total 64 Questions, 90 Mins, 70 Marks).")

    except Exception as e:
        db.rollback()
        print(f"[!] Error: {e}")
        raise
    finally:
        db.close()


if __name__ == "__main__":
    import_claim_assessment()
