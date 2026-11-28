"""Assessment creation, workflow start/submit/grading, and submission inspection routes."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Optional

from fastapi import APIRouter, Depends, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.authz import can_edit_course, can_view_course, can_view_submission, get_current_user, get_db_session, require_role
from app.errors import ApiError
from app.models import Assessment, Course, Submission, Topic, User
from app.services.workflow import start_submission, submit_and_grade

router = APIRouter(prefix="/api", tags=["assessments"])


class QuestionItem(BaseModel):
    id: str
    prompt: str
    type: str = "mcq"
    options: Optional[list[str]] = None
    answer: Any
    tolerance: Optional[float] = 0.01


class AssessmentCreateBody(BaseModel):
    title: str = Field(min_length=2, max_length=200)
    questions: list[QuestionItem] = Field(min_length=1)
    max_attempts: int = Field(default=3, ge=1, le=20)
    due_at: Optional[datetime] = None
    pass_threshold: float = Field(default=0.7, gt=0.0, le=1.0)
    late_penalty_per_day: float = Field(default=0.1, ge=0.0, le=0.5)


class StartBody(BaseModel):
    override: bool = False


class SubmitBody(BaseModel):
    answers: dict[str, Any]
    idempotency_key: str = Field(min_length=4, max_length=128)
    override: bool = False


def _sanitize_questions(questions: list[dict[str, Any]], include_answers: bool) -> list[dict[str, Any]]:
    if include_answers:
        return questions
    return [
        {k: v for k, v in q.items() if k != "answer"}
        for q in questions
    ]


def _submission_dict(s: Submission, breakdown: Optional[list[dict[str, Any]]] = None) -> dict[str, Any]:
    return {
        "id": s.id,
        "assessment_id": s.assessment_id,
        "student_id": s.student_id,
        "attempt_no": s.attempt_no,
        "score": s.score,
        "raw_score": s.raw_score,
        "state": s.state,
        "started_at": s.started_at.isoformat() if s.started_at else None,
        "submitted_at": s.submitted_at.isoformat() if s.submitted_at else None,
        "recommended_video_id": s.recommended_video_id,
        "override_by": s.override_by,
        "breakdown": breakdown,
    }


@router.get("/courses/{course_id}/assessments")
def list_course_assessments(
    course_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db_session),
):
    course = can_view_course(db, user, db.get(Course, course_id))
    topics = db.scalars(select(Topic).where(Topic.course_id == course.id).order_by(Topic.order, Topic.id)).all()
    topic_by_id = {t.id: t for t in topics}
    if not topics:
        return {"items": []}

    assessments = db.scalars(select(Assessment).where(Assessment.topic_id.in_(topic_by_id.keys()))).all()
    assess_ids = [a.id for a in assessments]
    subs = (
        db.scalars(
            select(Submission)
            .where(Submission.assessment_id.in_(assess_ids), Submission.student_id == user.id)
            .order_by(Submission.attempt_no.desc())
        ).all()
        if assess_ids
        else []
    )
    latest_by_assess: dict[int, Submission] = {}
    attempts_by_assess: dict[int, int] = {}
    for s in subs:
        attempts_by_assess[s.assessment_id] = attempts_by_assess.get(s.assessment_id, 0) + 1
        latest_by_assess.setdefault(s.assessment_id, s)

    include_ans = user.role in ("admin", "instructor")
    return {
        "items": [
            {
                "id": a.id,
                "topic_id": a.topic_id,
                "topic_title": topic_by_id[a.topic_id].title,
                "title": a.title,
                "max_attempts": a.max_attempts,
                "due_at": a.due_at.isoformat() if a.due_at else None,
                "pass_threshold": a.pass_threshold,
                "late_penalty_per_day": a.late_penalty_per_day,
                "question_count": len(a.questions_json or []),
                "questions": _sanitize_questions(a.questions_json or [], include_ans),
                "attempts_used": attempts_by_assess.get(a.id, 0),
                "latest_submission": _submission_dict(latest_by_assess[a.id]) if a.id in latest_by_assess else None,
            }
            for a in assessments
        ]
    }


@router.post("/topics/{topic_id}/assessments", status_code=status.HTTP_201_CREATED)
def create_assessment(
    topic_id: int,
    body: AssessmentCreateBody,
    user: User = Depends(require_role("instructor", "admin")),
    db: Session = Depends(get_db_session),
):
    topic = db.get(Topic, topic_id)
    if not topic:
        raise ApiError(404, "not_found", "Topic not found.")
    can_edit_course(user, db.get(Course, topic.course_id))
    a = Assessment(
        topic_id=topic.id,
        title=body.title.strip(),
        questions_json=[q.model_dump() for q in body.questions],
        max_attempts=body.max_attempts,
        due_at=body.due_at,
        pass_threshold=body.pass_threshold,
        late_penalty_per_day=body.late_penalty_per_day,
    )
    db.add(a)
    db.commit()
    return {"id": a.id, "topic_id": a.topic_id, "title": a.title}


@router.get("/assessments/{assessment_id}")
def get_assessment(
    assessment_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db_session),
):
    a = db.get(Assessment, assessment_id)
    if not a:
        raise ApiError(404, "not_found", "Assessment not found.")
    topic = db.get(Topic, a.topic_id)
    course = can_view_course(db, user, db.get(Course, topic.course_id))

    subs = db.scalars(
        select(Submission)
        .where(Submission.assessment_id == a.id, Submission.student_id == user.id)
        .order_by(Submission.attempt_no.desc())
    ).all()
    include_ans = user.role == "admin" or course.owner_id == user.id
    return {
        "id": a.id,
        "course_id": course.id,
        "topic_id": topic.id,
        "topic_title": topic.title,
        "title": a.title,
        "max_attempts": a.max_attempts,
        "due_at": a.due_at.isoformat() if a.due_at else None,
        "pass_threshold": a.pass_threshold,
        "late_penalty_per_day": a.late_penalty_per_day,
        "questions": _sanitize_questions(a.questions_json or [], include_ans),
        "submissions": [_submission_dict(s) for s in subs],
    }


@router.post("/assessments/{assessment_id}/start")
def start_assessment(
    assessment_id: int,
    body: StartBody,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db_session),
):
    a = db.get(Assessment, assessment_id)
    if not a:
        raise ApiError(404, "not_found", "Assessment not found.")
    topic = db.get(Topic, a.topic_id)
    can_view_course(db, user, db.get(Course, topic.course_id))
    sub = start_submission(db, assessment=a, topic=topic, student=user, actor=user, override=body.override)
    db.commit()
    return _submission_dict(sub)


@router.post("/assessments/{assessment_id}/submit")
def submit_assessment(
    assessment_id: int,
    body: SubmitBody,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db_session),
):
    a = db.get(Assessment, assessment_id)
    if not a:
        raise ApiError(404, "not_found", "Assessment not found.")
    topic = db.get(Topic, a.topic_id)
    can_view_course(db, user, db.get(Course, topic.course_id))
    sub, deduplicated, breakdown = submit_and_grade(
        db,
        assessment=a,
        topic=topic,
        student=user,
        answers=body.answers,
        idempotency_key=body.idempotency_key,
        override=body.override,
        actor=user,
    )
    db.commit()
    return {"submission": _submission_dict(sub, breakdown), "deduplicated": deduplicated}


@router.get("/submissions/{submission_id}")
def get_submission(
    submission_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db_session),
):
    sub = db.get(Submission, submission_id)
    if not sub:
        raise ApiError(404, "not_found", "Submission not found.")
    a = db.get(Assessment, sub.assessment_id)
    topic = db.get(Topic, a.topic_id)
    course = db.get(Course, topic.course_id)
    can_view_submission(db, user, sub, course.owner_id)
    return _submission_dict(sub)
