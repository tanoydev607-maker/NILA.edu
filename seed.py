"""Idempotent demo seed data for NILA.edu."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path
import shutil
from typing import Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import (
    Assessment,
    Course,
    Enrollment,
    Lesson,
    LessonVersion,
    Mastery,
    Prerequisite,
    StudyConstraint,
    Topic,
    User,
    Video,
)
from app.security import hash_password

DEMO_PASSWORD = "NilaDemo!2026"


def _calc_specs() -> dict[str, dict]:
    return {
        "Functions": {
            "title": "Functions & Domain Mapping",
            "theme": "#6366F1",
            "blocks": [
                {
                    "type": "title",
                    "title": "Functions & Mapping",
                    "subtitle": "How inputs transform cleanly into unique outputs",
                    "narration": "Welcome to NILA edu. In this lesson, we explore functions, the foundation of calculus.",
                },
                {
                    "type": "equation",
                    "lines": ["f(x) = x² + 1", "Domain: x ∈ ℝ", "Range: y ≥ 1"],
                    "highlight": 0,
                    "narration": "A function assigns each input x to exactly one output f of x, such as x squared plus one.",
                },
                {
                    "type": "graph",
                    "expression": "x**2 + 1",
                    "x_range": [-3.0, 3.0],
                    "y_range": [0.0, 10.0],
                    "label": "f(x) = x² + 1",
                    "narration": "On the coordinate plane, this parabola stays at or above one for every real input.",
                },
                {
                    "type": "summary",
                    "text": "Every valid input maps to one deterministic output; domain and range bound the behavior.",
                    "narration": "Remember: check the domain first, then track how the output behaves across it.",
                },
            ],
        },
        "Limits": {
            "title": "Understanding Limits Visually",
            "theme": "#14B8A6",
            "blocks": [
                {
                    "type": "title",
                    "title": "Limits & Approach",
                    "subtitle": "What happens as x gets arbitrarily close to a point",
                    "narration": "Limits describe where a function is heading, even before it arrives at a point.",
                },
                {
                    "type": "graph",
                    "expression": "sin(x) / x",
                    "x_range": [-8.0, 8.0],
                    "y_range": [-0.5, 1.3],
                    "label": "sin(x) / x → 1 as x → 0",
                    "narration": "Consider sine of x divided by x. Near zero, the curve rises smoothly toward one.",
                },
                {
                    "type": "summary",
                    "text": "Left-hand and right-hand limits must agree for the limit to exist.",
                    "narration": "When both sides approach the same height, the limit exists and equals that target value.",
                },
            ],
        },
        "Continuity": {
            "title": "Continuity Without Jumps",
            "theme": "#6366F1",
            "blocks": [
                {
                    "type": "title",
                    "title": "Continuity",
                    "subtitle": "Three conditions for an unbroken curve",
                    "narration": "A function is continuous at a point when you can draw through it without lifting your pen.",
                },
                {
                    "type": "bullets",
                    "heading": "3-Part Continuity Test at x = a",
                    "items": [
                        "1. f(a) is defined",
                        "2. lim x→a f(x) exists",
                        "3. lim x→a f(x) = f(a)",
                    ],
                    "narration": "First, the value exists. Second, the limit exists. Third, both match.",
                },
            ],
        },
        "Derivatives": {
            "title": "Derivatives as Instantaneous Rate",
            "theme": "#6366F1",
            "blocks": [
                {
                    "type": "title",
                    "title": "The Derivative",
                    "subtitle": "From secant slopes to the tangent line",
                    "narration": "The derivative measures instantaneous rate of change at any point on a curve.",
                },
                {
                    "type": "equation",
                    "lines": ["f'(x) = lim h→0 [f(x+h) - f(x)] / h", "For f(x) = x² → f'(x) = 2x"],
                    "highlight": 0,
                    "narration": "As step size h shrinks toward zero, the average slope becomes the exact tangent slope.",
                },
                {
                    "type": "graph",
                    "expression": "2*x",
                    "x_range": [-3.0, 3.0],
                    "y_range": [-6.0, 6.0],
                    "label": "Slope f'(x) = 2x",
                    "narration": "For x squared, the slope grows linearly as two x, negative on the left and positive on the right.",
                },
            ],
        },
    }


def _default_spec(title: str, summary: str) -> dict:
    return {
        "title": title,
        "theme": "#6366F1",
        "blocks": [
            {
                "type": "title",
                "title": title,
                "subtitle": "NILA.edu Guided Lesson",
                "narration": f"Welcome to {title}. {summary or 'Let us break down the core concepts step by step.'}",
            },
            {
                "type": "summary",
                "text": summary or f"Master {title} before moving to dependent topics.",
                "narration": "Review the key takeaways and test your understanding with the topic assessment.",
            },
        ],
    }


def seed_demo_data(db: Session, data_dir: Optional[Path] = None) -> dict[str, int]:
    """Create demo users, courses, prerequisite DAGs, assessments, and lesson specs if missing."""
    existing_admin = db.scalar(select(User).where(User.email == "admin@nila.edu"))
    if existing_admin:
        return {"seeded": 0}

    pw = hash_password(DEMO_PASSWORD)
    admin = User(email="admin@nila.edu", name="NILA Admin", role="admin", password_hash=pw)
    teacher = User(email="teacher@nila.edu", name="Dr. Elena Vance", role="instructor", password_hash=pw)
    alice = User(email="alice@nila.edu", name="Alice Chen", role="student", password_hash=pw)
    bob = User(email="bob@nila.edu", name="Bob Patel", role="student", password_hash=pw)
    db.add_all([admin, teacher, alice, bob])
    db.flush()

    now = datetime.now(timezone.utc)

    # Course 1: Calculus Foundations (8 topics)
    calc = Course(
        owner_id=teacher.id,
        title="Calculus Foundations",
        code="MATH-101",
        join_code="CALC2026",
        description="Limits, derivatives, and optimization with prerequisite-guided adaptive mastery.",
    )
    db.add(calc)
    db.flush()

    db.add_all([Enrollment(user_id=alice.id, course_id=calc.id), Enrollment(user_id=bob.id, course_id=calc.id)])

    calc_defs = [
        ("Functions", "Domain, range, and function composition.", 1.5, 4, False, 1, 2),
        ("Limits", "Approaching values and limit laws.", 2.0, 5, False, 2, 4),
        ("Continuity", "Intermediate value theorem and removable discontinuities.", 1.5, 3, False, 3, 6),
        ("Derivatives", "Difference quotients and tangent slopes.", 2.5, 5, False, 4, 8),
        ("Rules of Differentiation", "Power, product, quotient, and chain rules.", 3.0, 5, False, 5, 10),
        ("Applications of Derivatives", "Related rates and linear approximation.", 2.5, 4, False, 6, 12),
        ("Curve Sketching & Graphs", "Concavity, inflection points, and extrema.", 2.0, 2, True, 7, 14),
        ("Optimization", "Constrained maxima and minima word problems.", 3.0, 5, False, 8, 16),
    ]

    calc_topics: dict[str, Topic] = {}
    specs = _calc_specs()
    for title, summary, hours, weight, opt, order, due_days in calc_defs:
        t = Topic(
            course_id=calc.id,
            title=title,
            summary=summary,
            base_hours=hours,
            weight=weight,
            optional=opt,
            order=order,
        )
        db.add(t)
        db.flush()
        calc_topics[title] = t

        lesson = Lesson(topic_id=t.id, title=f"{title} Explainer")
        db.add(lesson)
        db.flush()
        ver = LessonVersion(
            lesson_id=lesson.id,
            version=1,
            spec_json=specs.get(title, _default_spec(title, summary)),
            created_by=teacher.id,
        )
        db.add(ver)

        assessment = Assessment(
            topic_id=t.id,
            title=f"{title} Checkpoint",
            max_attempts=3,
            due_at=now + timedelta(days=due_days),
            pass_threshold=0.7,
            late_penalty_per_day=0.1,
            questions_json=[
                {
                    "id": "q1",
                    "prompt": f"Core concept check for {title}: which statement is accurate?",
                    "type": "mcq",
                    "options": [
                        f"{title} builds directly on its prerequisites",
                        f"{title} ignores domain restrictions",
                        "Neither applies",
                    ],
                    "answer": f"{title} builds directly on its prerequisites",
                },
                {
                    "id": "q2",
                    "prompt": "Compute 2 * 3 + 1",
                    "type": "numeric",
                    "tolerance": 0.01,
                    "answer": 7,
                },
                {
                    "id": "q3",
                    "prompt": "If f(x) = x^2, what is f(4)?",
                    "type": "numeric",
                    "tolerance": 0.01,
                    "answer": 16,
                },
                {
                    "id": "q4",
                    "prompt": "What is the slope of y = 3x + 2?",
                    "type": "numeric",
                    "tolerance": 0.01,
                    "answer": 3,
                },
            ],
        )
        db.add(assessment)

    # Prerequisite DAG for Calculus
    prereq_pairs = [
        ("Limits", "Functions"),
        ("Continuity", "Limits"),
        ("Derivatives", "Continuity"),
        ("Rules of Differentiation", "Derivatives"),
        ("Applications of Derivatives", "Rules of Differentiation"),
        ("Curve Sketching & Graphs", "Rules of Differentiation"),
        ("Optimization", "Applications of Derivatives"),
    ]
    for child, req in prereq_pairs:
        db.add(Prerequisite(topic_id=calc_topics[child].id, requires_topic_id=calc_topics[req].id))

    # Give Alice partial mastery in Functions & Limits so prerequisites work out-of-the-box
    db.add_all(
        [
            Mastery(student_id=alice.id, topic_id=calc_topics["Functions"].id, value=0.88),
            Mastery(student_id=alice.id, topic_id=calc_topics["Limits"].id, value=0.72),
            StudyConstraint(
                student_id=alice.id,
                course_id=calc.id,
                daily_hours_json={"mon": 2.0, "tue": 2.0, "wed": 2.0, "thu": 2.0, "fri": 2.0, "sat": 3.0, "sun": 1.0},
                blackout_dates_json=[],
                target_mastery=0.8,
                max_block_hours=2.0,
            ),
            StudyConstraint(
                student_id=bob.id,
                course_id=calc.id,
                daily_hours_json={"mon": 1.5, "tue": 1.5, "wed": 1.5, "thu": 1.5, "fri": 1.5, "sat": 2.0, "sun": 0.0},
                blackout_dates_json=[],
                target_mastery=0.8,
                max_block_hours=1.5,
            ),
        ]
    )

    # Course 2: Python Programming Basics (5 topics)
    py_course = Course(
        owner_id=teacher.id,
        title="Python Programming Basics",
        code="CS-101",
        join_code="PY2026",
        description="Variables, control flow, functions, data structures, and algorithmic thinking.",
    )
    db.add(py_course)
    db.flush()
    db.add(Enrollment(user_id=alice.id, course_id=py_course.id))

    py_defs = [
        ("Variables & Types", "Integers, floats, strings, and dynamic binding.", 1.5, 4, False, 1, 3),
        ("Control Flow", "Conditionals, loops, and iteration patterns.", 2.0, 5, False, 2, 6),
        ("Functions & Scope", "Parameters, return values, and closures.", 2.5, 5, False, 3, 9),
        ("Lists & Dictionaries", "Sequences, hashing, and complexity tradeoffs.", 2.5, 4, False, 4, 12),
        ("Recursion & Testing", "Base cases, call stacks, and unit assertions.", 2.0, 3, True, 5, 15),
    ]
    py_topics: dict[str, Topic] = {}
    for title, summary, hours, weight, opt, order, due_days in py_defs:
        t = Topic(
            course_id=py_course.id,
            title=title,
            summary=summary,
            base_hours=hours,
            weight=weight,
            optional=opt,
            order=order,
        )
        db.add(t)
        db.flush()
        py_topics[title] = t
        lesson = Lesson(topic_id=t.id, title=f"{title} Guide")
        db.add(lesson)
        db.flush()
        db.add(LessonVersion(lesson_id=lesson.id, version=1, spec_json=_default_spec(title, summary), created_by=teacher.id))
        db.add(
            Assessment(
                topic_id=t.id,
                title=f"{title} Quiz",
                max_attempts=3,
                due_at=now + timedelta(days=due_days),
                pass_threshold=0.7,
                late_penalty_per_day=0.1,
                questions_json=[
                    {
                        "id": "q1",
                        "prompt": "In Python, what is len([10, 20, 30])?",
                        "type": "numeric",
                        "tolerance": 0.01,
                        "answer": 3,
                    },
                    {
                        "id": "q2",
                        "prompt": "Which keyword defines a function in Python?",
                        "type": "mcq",
                        "options": ["def", "func", "lambda_fn"],
                        "answer": "def",
                    },
                ],
            )
        )

    for child, req in [
        ("Control Flow", "Variables & Types"),
        ("Functions & Scope", "Control Flow"),
        ("Lists & Dictionaries", "Functions & Scope"),
        ("Recursion & Testing", "Functions & Scope"),
    ]:
        db.add(Prerequisite(topic_id=py_topics[child].id, requires_topic_id=py_topics[req].id))

    db.add(
        StudyConstraint(
            student_id=alice.id,
            course_id=py_course.id,
            daily_hours_json={"mon": 1.5, "tue": 1.5, "wed": 1.5, "thu": 1.5, "fri": 1.5, "sat": 2.0, "sun": 1.0},
            blackout_dates_json=[],
            target_mastery=0.8,
            max_block_hours=2.0,
        )
    )

    # Attach bundled ManimGL + Kokoro explainer video to Functions Explainer if available
    sample_dir = Path(__file__).resolve().parent / "assets" / "sample_video"
    if data_dir is not None and (sample_dir / "lesson.mp4").exists():
        func_lesson = db.scalar(select(Lesson).where(Lesson.title == "Functions Explainer"))
        if func_lesson and func_lesson.published_video_id is None:
            lv = db.scalar(
                select(LessonVersion)
                .where(LessonVersion.lesson_id == func_lesson.id)
                .order_by(LessonVersion.version.desc())
            )
            if lv:
                dest_dir = Path(data_dir) / "media" / "lessons" / str(func_lesson.id) / "seed"
                dest_dir.mkdir(parents=True, exist_ok=True)
                for fname in ("lesson.mp4", "captions.vtt", "chapters.json"):
                    src = sample_dir / fname
                    if src.exists():
                        shutil.copy2(src, dest_dir / fname)
                vid = Video(
                    lesson_version_id=lv.id,
                    path=str((dest_dir / "lesson.mp4").relative_to(data_dir)),
                    captions_path=str((dest_dir / "captions.vtt").relative_to(data_dir)),
                    duration_s=26.025,
                    tts_engine_used="kokoro",
                    degraded=False,
                )
                db.add(vid)
                db.flush()
                func_lesson.published_video_id = vid.id

    db.commit()
    return {"seeded": 1}
