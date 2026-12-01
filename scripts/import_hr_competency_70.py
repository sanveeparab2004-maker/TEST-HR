"""
Import script for CS Creative Solutions — HR Competency Assessment (70 Marks).
- Section 1: 50 MCQs (50 marks, 1 mark each) with exact answer key
- Section 2 (Sections A-D): 14 Descriptive Questions (20 marks total, 5 marks per section)
- Total: 64 questions, 70 marks, 75 minutes, passing score 49/70 (70%).

Usage:
    python scripts/import_hr_competency_70.py
"""
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from backend.app.core.database import SessionLocal, run_advisory_lock_migration
from backend.app.models.models import Assessment, Section, Question, Option


HR_MCQS = [
    (1, "During campus hiring at CS Creative Solutions, which metric BEST evaluates whether an HR recruiter is sourcing candidates who actually succeed on the job?",
     {"A": "Number of resumes downloaded per day", "B": "Total interview invites sent", "C": "90-day retention and hiring manager quality-of-hire rating", "D": "Social media likes on job posts"}, "C"),
    (2, "A candidate asks for a 35% hike over your approved salary band, but the hiring manager wants them urgently. What is the BEST HR action?",
     {"A": "Promise the hike verbally and adjust later", "B": "Share band limits transparently, check total compensation flexibility, and seek formal approval before committing", "C": "Reject the candidate immediately without informing the manager", "D": "Alter the offer letter without finance approval"}, "B"),
    (3, "Which document legally defines an employee's role, compensation, notice period, and confidentiality obligations upon joining?",
     {"A": "Attendance sheet", "B": "Appointment / Employment Agreement", "C": "Leave application", "D": "Gate pass"}, "B"),
    (4, "In Indian payroll compliance, which statutory deduction is mandatory for eligible employees earning basic wages up to the statutory threshold?",
     {"A": "Property Tax", "B": "Customs Duty", "C": "Employees' Provident Fund (EPF)", "D": "Capital Gains Tax"}, "C"),
    (5, "An employee submits a resignation with 30 days' notice, but leaves after 5 days without handover. What should HR do FIRST?",
     {"A": "Delete their attendance records", "B": "Document the absconding/short-notice status, send formal written communication, and follow F&F recovery policy", "C": "Post their name on social media", "D": "Ignore it and release full salary"}, "B"),
    (6, "Which interview technique is MOST reliable for assessing how a candidate handled real workplace challenges in the past?",
     {"A": "Hypothetical riddles", "B": "Behavioral interviewing using the STAR method (Situation, Task, Action, Result)", "C": "Asking about family background", "D": "Checking handwriting"}, "B"),
    (7, "Under POSH (Prevention of Sexual Harassment) guidelines, what is HR's primary responsibility when a formal complaint is received?",
     {"A": "Discuss it casually in team meetings", "B": "Force the complainant to withdraw", "C": "Maintain strict confidentiality and immediately escalate to the Internal Committee (IC) within prescribed timelines", "D": "Ignore unless witnesses post online"}, "C"),
    (8, "A high-performing employee is consistently 45 minutes late twice a week. What is the MOST balanced HR approach?",
     {"A": "Terminate immediately", "B": "Hold a private 1-on-1 to understand root cause, document expectations, and set a measurable improvement timeline", "C": "Ignore it because they perform well", "D": "Announce their lateness in the company group"}, "B"),
    (9, "What is the primary purpose of a 30-60-90 day onboarding plan?",
     {"A": "To delay salary payment", "B": "To test if employees can work without guidance", "C": "To structure role clarity, training milestones, and early performance expectations", "D": "To replace the offer letter"}, "C"),
    (10, "When calculating Full & Final (F&F) settlement, which component is typically adjusted or verified?",
     {"A": "Only canteen coupons", "B": "Only office Wi-Fi password", "C": "Earned salary, unavailed encashable leave, notice period shortfall/excess, statutory deductions, and asset clearance", "D": "Personal bank loan EMI"}, "C"),
    (11, "Which HR metric measures the average cost incurred to fill a vacant position?",
     {"A": "Attrition Rate", "B": "Cost per Hire", "C": "Absenteeism Rate", "D": "Span of Control"}, "B"),
    (12, "Two team members have an ongoing interpersonal conflict affecting project delivery. What should HR do?",
     {"A": "Take sides with the senior employee", "B": "Transfer both without discussion", "C": "Facilitate a structured, neutral mediation focused on work behaviors and agreed ground rules", "D": "Wait until one resigns"}, "C"),
    (13, "In performance appraisal, 'recency bias' occurs when a manager:",
     {"A": "Evaluates only based on written KPIs", "B": "Compares employees against industry standards", "C": "Gives disproportionate weight to the employee's most recent few weeks rather than the full review period", "D": "Uses 360-degree feedback"}, "C"),
    (14, "Which of the following is a leading indicator of potential voluntary attrition?",
     {"A": "High training completion", "B": "Sudden drop in engagement, increased unplanned leave, and withdrawal from team discussions", "C": "Timely timesheet submission", "D": "Positive peer recognition"}, "B"),
    (15, "If an employee requests medical leave for 10 days with valid hospital documentation, HR should:",
     {"A": "Deny leave without checking policy", "B": "Share their medical diagnosis with all staff", "C": "Verify policy eligibility, maintain medical privacy, and coordinate workload coverage with the manager", "D": "Mark them as absconding"}, "C"),
    (16, "What does 'Time to Fill' measure in recruitment?",
     {"A": "Time taken to print an ID card", "B": "Calendar days from job requisition approval to candidate offer acceptance", "C": "Length of the interview call", "D": "Hours spent on induction"}, "B"),
    (17, "A manager asks HR to issue a warning letter without any prior verbal feedback or documented evidence. What is the BEST response?",
     {"A": "Issue the termination letter directly", "B": "Refuse to speak to the manager", "C": "Advise the manager on progressive discipline and request specific documented incidents/dates before issuing formal action", "D": "Backdate a warning letter"}, "C"),
    (18, "Which of these is MOST effective in reducing offer dropouts between offer acceptance and joining date?",
     {"A": "Stop all communication until joining day", "B": "Structured pre-boarding engagement, regular check-ins, and timely document/joining clarity", "C": "Threaten legal action daily", "D": "Delay sending the offer letter"}, "B"),
    (19, "In HR analytics, 'First-Year Attrition Rate' specifically highlights issues in:",
     {"A": "Retirement planning", "B": "Hiring fit, onboarding quality, and early manager support", "C": "Office parking", "D": "Annual bonus tax"}, "B"),
    (20, "When drafting a Job Description (JD), why should 'must-have' skills be separated from 'nice-to-have' skills?",
     {"A": "To make the JD longer", "B": "To confuse applicants", "C": "To prevent filtering out strong candidates and align interviewer evaluation criteria", "D": "To avoid salary discussions"}, "C"),
    (21, "An employee's salary was underpaid by Rs. 2,500 due to a payroll attendance sync error. What should HR do?",
     {"A": "Tell the employee to wait until next year", "B": "Acknowledge the error promptly, verify the attendance log, and process a correction/off-cycle payout as per payroll SLA", "C": "Blame the employee", "D": "Delete the attendance record"}, "B"),
    (22, "Which approach BEST ensures fairness during panel interviews?",
     {"A": "Letting each interviewer ask random questions without notes", "B": "Hiring based on gut feeling", "C": "Using a standardized competency scorecard with defined rating anchors", "D": "Selecting the candidate who speaks loudest"}, "C"),
    (23, "What is the primary purpose of an Exit Interview?",
     {"A": "To argue with the departing employee", "B": "To withhold their experience letter", "C": "To gather candid feedback on culture, leadership, and role factors to improve retention", "D": "To assign blame to the employee"}, "C"),
    (24, "If confidential employee salary data is accidentally emailed to the wrong internal group, what is HR's immediate priority?",
     {"A": "Pretend nothing happened", "B": "Blame IT without taking action", "C": "Attempt immediate recall/containment, notify IT/management per data breach protocol, and address affected employees transparently", "D": "Forward it to more people"}, "C"),
    (25, "Which type of training is MOST suitable for teaching a new HRMS software workflow?",
     {"A": "Theoretical lecture only", "B": "Hands-on sandbox simulation with step-by-step SOPs", "C": "Reading the company brochure", "D": "Unstructured group chat"}, "B"),
    (26, "In a Performance Improvement Plan (PIP), what makes the plan legally and ethically defensible?",
     {"A": "Vague goals like 'improve attitude'", "B": "Specific, measurable targets, defined support/check-ins, realistic timeline, and documented review", "C": "Zero feedback until the final day", "D": "Impossible targets set to force resignation"}, "B"),
    (27, "When two candidates have equal technical scores, what should break the tie?",
     {"A": "Personal acquaintance", "B": "Role-relevant behavioral competencies, culture add, and growth potential", "C": "Age or marital status", "D": "Random coin toss"}, "B"),
    (28, "Which of the following is an example of indirect compensation?",
     {"A": "Basic monthly salary", "B": "Overtime pay", "C": "Sales commission", "D": "Health insurance and paid time off"}, "D"),
    (29, "An employee complains that their manager takes credit for their work. What should HR do FIRST?",
     {"A": "Publish the complaint on the notice board", "B": "Listen objectively, gather specific examples/evidence, and plan a structured review with leadership", "C": "Tell the employee to stay silent", "D": "Demote the manager immediately"}, "B"),
    (30, "Why is maintaining an accurate HRIS / Employee Master Database critical?",
     {"A": "Only for birthday wishes", "B": "Only for seating charts", "C": "It drives accurate payroll, statutory compliance, reporting, and audit readiness", "D": "It has no operational impact"}, "C"),
    (31, "What does 'Internal Mobility' mean in talent management?",
     {"A": "Changing office chairs", "B": "Hiring only from competitors", "C": "Moving existing employees into new roles, promotions, or cross-functional opportunities within the company", "D": "Outsourcing HR"}, "C"),
    (32, "Which factor MOST strongly drives employee engagement over the long term?",
     {"A": "Free snacks alone", "B": "Meaningful work, supportive leadership, growth opportunities, and fair recognition", "C": "Strict micromanagement", "D": "Frequent policy changes without communication"}, "B"),
    (33, "During background verification (BGV), a discrepancy is found in a newly joined employee's previous employment dates (off by 6 months). What is the BEST next step?",
     {"A": "Ignore BGV reports completely", "B": "Fire the employee in front of the team", "C": "Seek clarification and supporting documents from the employee, assess severity/intent, and escalate per BGV policy", "D": "Edit the BGV report manually"}, "C"),
    (34, "Which KPI best measures the effectiveness of an employee referral program?",
     {"A": "Total emails sent", "B": "Percentage of hires from referrals and their retention/performance vs other channels", "C": "Number of posters printed", "D": "Average interview duration"}, "B"),
    (35, "If an employee requests flexible working hours due to a temporary family caregiving need, HR should:",
     {"A": "Reject immediately without reviewing role feasibility", "B": "Evaluate role requirements, team coverage, and policy options with the manager for a time-bound arrangement", "C": "Allow it secretly without informing the manager", "D": "Cut their pay by 50% automatically"}, "B"),
    (36, "What is 'Halo Effect' in candidate evaluation?",
     {"A": "Evaluating all competencies independently", "B": "Rejecting everyone", "C": "Allowing one strong positive trait (e.g., prestigious college) to bias all other ratings upward", "D": "Using structured rubrics"}, "C"),
    (37, "Which document should be issued to an employee upon successful completion of their probation period?",
     {"A": "Show-cause notice", "B": "Relieving letter", "C": "Confirmation Letter", "D": "Absconding notice"}, "C"),
    (38, "When rolling out a new HR policy (e.g., updated leave policy), what ensures smooth adoption?",
     {"A": "Silently upload it to a hidden folder", "B": "Clear written communication, FAQ/townhall briefing, effective date clarity, and manager alignment", "C": "Enforce penalties on day one without notice", "D": "Send only to one department"}, "B"),
    (39, "In workforce planning, 'Skill Gap Analysis' helps the organization:",
     {"A": "Reduce office electricity", "B": "Identify differences between current team capabilities and future business needs to plan hiring or upskilling", "C": "Calculate cafeteria inventory", "D": "Eliminate all training"}, "B"),
    (40, "A candidate withdraws after accepting an offer because they received a counter-offer from their current employer. What is the BEST HR takeaway?",
     {"A": "Blacklist the candidate permanently", "B": "Stop hiring experienced candidates", "C": "Review offer competitiveness, candidate motivation discovery during interviews, and pre-boarding engagement", "D": "Blame the candidate publicly"}, "C"),
    (41, "Which of the following is MOST important when documenting an employee disciplinary meeting?",
     {"A": "Personal opinions about the employee's personality", "B": "Emotional language", "C": "Objective facts, dates, specific behaviors, employee's response, and agreed next steps", "D": "Rumors from coworkers"}, "C"),
    (42, "What is the primary goal of Employer Branding?",
     {"A": "Increasing product price", "B": "Reducing employee salaries", "C": "Positioning the company as an employer of choice to attract and retain right-fit talent", "D": "Avoiding interviews"}, "C"),
    (43, "When an employee is promoted to a first-time manager role, what support is MOST critical from HR?",
     {"A": "No support; let them figure it out", "B": "Only a new visiting card", "C": "Removing all their team members", "D": "Leadership transition training, coaching on feedback/delegation, and regular 1-on-1 check-ins"}, "D"),
    (44, "Which statement about diversity and inclusion (D&I) in hiring is TRUE?",
     {"A": "It means lowering quality standards", "B": "It only applies to senior leadership", "C": "It broadens the talent pool and reduces bias in screening and selection", "D": "It is only a marketing slogan"}, "C"),
    (45, "If an employee's PF/UAN KYC is incomplete, what is the practical impact?",
     {"A": "No impact at all", "B": "Faster internet speed", "C": "Delays in PF transfer, withdrawal, or claim processing for the employee", "D": "Automatic promotion"}, "C"),
    (46, "What is the BEST way to handle an urgent hiring request with an unrealistic 3-day closure expectation for a niche role?",
     {"A": "Promise 3 days knowing it is impossible", "B": "Set realistic SLA expectations with market data, agree on priority sourcing channels, and share interim pipeline milestones", "C": "Ignore the hiring manager", "D": "Hire the first unqualified applicant"}, "B"),
    (47, "Which action demonstrates strong HR ethical standards?",
     {"A": "Sharing confidential appraisal ratings with friends", "B": "Applying policies consistently regardless of employee seniority or personal relationships", "C": "Altering attendance logs on request", "D": "Skipping background checks for referrals"}, "B"),
    (48, "In employee engagement surveys, what is the MOST critical step after collecting survey results?",
     {"A": "File the report and never mention it", "B": "Identify who gave low scores and punish them", "C": "Share key themes transparently and implement measurable action plans with owners and timelines", "D": "Delete negative comments"}, "C"),
    (49, "An employee asks for an Experience & Relieving Letter 2 months after completing proper resignation and clearance. HR should:",
     {"A": "Verify clearance records and issue the letter promptly per standard SLA", "B": "Refuse because 2 months have passed", "C": "Charge a personal fee", "D": "Ask them to rejoin first"}, "A"),
    (50, "Which combination BEST represents the strategic role of modern HR at CS Creative Solutions?",
     {"A": "Only filing paper forms and organizing picnics", "B": "Strictly policing dress code", "C": "Aligning talent acquisition, capability building, compliance, and culture with business growth", "D": "Replacing all department managers"}, "C"),
]


DESCRIPTIVE_SECTIONS = [
    (
        "Section A — Company Understanding & Work Responsibilities (5 Marks)",
        [
            ("What are the main services of CS Creative Solutions, and how does your role contribute to the organization?", 1.67),
            ("Explain your key responsibilities and the expected standards of your work.", 1.67),
            ("Describe one task that required coordination with another team or department. How did you ensure proper follow-up?", 1.66),
        ],
    ),
    (
        "Section B — Work Knowledge & Process Accuracy (5 Marks)",
        [
            ("Explain the key steps involved in your assigned work process.", 1.67),
            ("What important checks do you perform to ensure accuracy before submitting or forwarding your work?", 1.67),
            ("How do you maintain records, track pending work and ensure proper updates in your assigned systems?", 1.66),
        ],
    ),
    (
        "Section C — Practical Situations & Decision-Making (5 Marks)",
        [
            ("How would you handle an urgent task if essential information or documents were missing?", 1.25),
            ("What would you do if you discovered an error after submitting a file or report?", 1.25),
            ("How would you prioritize multiple urgent tasks with overlapping deadlines?", 1.25),
            ("How would you handle conflicting instructions received from two seniors?", 1.25),
        ],
    ),
    (
        "Section D — Performance, Accountability & Improvement (5 Marks)",
        [
            ("What was your most significant contribution during your first 90 days? Explain the outcome.", 1.25),
            ("What feedback or correction have you received, and what changes have you made based on it?", 1.25),
            ("Identify one recurring problem in your department and suggest a practical improvement.", 1.25),
            ("What is your improvement target for the next 30 days?", 1.25),
        ],
    ),
]


def import_hr_competency_assessment(db=None):
    own_session = db is None
    if own_session:
        run_advisory_lock_migration()
        db = SessionLocal()

    try:
        # Find or create HR Assessment specifically (not just .first(), which might be CLAIM or another track!)
        assessment = db.query(Assessment).filter(Assessment.title.ilike("%HR%")).first()
        if not assessment:
            assessment = Assessment(
                title="CS CREATIVE SOLUTIONS – HR ASSESSMENT",
                duration_minutes=75,
                total_marks=70,
                marks_per_question=1,
                status="OPEN",
                settings={"department": "HR"},
            )
            db.add(assessment)
            db.flush()
        else:
            assessment.title = "CS CREATIVE SOLUTIONS – HR ASSESSMENT"
            assessment.duration_minutes = 75
            assessment.total_marks = 70
            assessment.marks_per_question = 1
            assessment.status = "OPEN"
            settings_dict = dict(assessment.settings or {})
            settings_dict["department"] = "HR"
            assessment.settings = settings_dict

        existing_hr_count = db.query(Question).filter(
            Question.assessment_id == assessment.id,
            Question.department == "HR",
        ).count()
        if existing_hr_count == 64:
            db.commit()
            return

        # Archive existing HR questions so historical attempts remain intact
        db.query(Question).filter(
            Question.department == "HR",
        ).update({"department": "HR_ARCHIVED"}, synchronize_session=False)

        # Create Section 1: 50 MCQs
        sec1 = db.query(Section).filter(
            Section.assessment_id == assessment.id,
            Section.name == "Section 1 — HR Competency MCQs (50 Marks)",
        ).first()
        if not sec1:
            sec1 = Section(
                assessment_id=assessment.id,
                name="Section 1 — HR Competency MCQs (50 Marks)",
                sort_order=1,
            )
            db.add(sec1)
            db.flush()

        for idx, (q_num, prompt, opts, correct_key) in enumerate(HR_MCQS, start=1):
            q = Question(
                assessment_id=assessment.id,
                section_id=sec1.id,
                department="HR",
                source_number=idx,
                stem=f"Q{q_num}. {prompt}",
                marks=1,
            )
            db.add(q)
            db.flush()
            for key in ["A", "B", "C", "D"]:
                db.add(
                    Option(
                        question_id=q.id,
                        label=key,
                        text=opts[key],
                        is_correct=(key == correct_key),
                    )
                )

        # Create Section 2 (Sections A-D): 14 Descriptive Questions
        q_order = 51
        for sec_idx, (sec_name, questions) in enumerate(DESCRIPTIVE_SECTIONS, start=2):
            sec = db.query(Section).filter(
                Section.assessment_id == assessment.id,
                Section.name == sec_name,
            ).first()
            if not sec:
                sec = Section(
                    assessment_id=assessment.id,
                    name=sec_name,
                    sort_order=sec_idx,
                )
                db.add(sec)
                db.flush()

            for prompt_text, max_m in questions:
                q = Question(
                    assessment_id=assessment.id,
                    section_id=sec.id,
                    department="HR",
                    source_number=q_order,
                    stem=prompt_text,
                    marks=int(round(max_m)),
                )
                db.add(q)
                q_order += 1

        db.commit()
        print(f"Successfully imported HR Competency Assessment (ID={assessment.id}): 50 MCQs + 14 Descriptive = 70 Marks, 75 Mins.")
    except Exception as e:
        db.rollback()
        print(f"Error importing HR Competency Assessment: {e}")
        raise
    finally:
        if own_session:
            db.close()


if __name__ == "__main__":
    import_hr_competency_assessment()
