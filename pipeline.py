"""A07 pipeline run monitoring, resume, and cancel routes."""

from __future__ import annotations

import os
from typing import Optional

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel
from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from app.audit import record_audit
from app.authz import can_edit_course, can_view_course, get_current_user, get_db_session, require_role
from app.errors import ApiError
from app.models import Course, Lesson, LessonVersion, PipelineRun, PipelineStep, Topic, User

router = APIRouter(prefix="/api/pipeline", tags=["pipeline"])


class ResumeBody(BaseModel):
    clear_injection: bool = True


def _serialize_run(run: PipelineRun, steps: list[PipelineStep], lesson: Optional[Lesson] = None) -> dict:
    return {
        "id": run.id,
        "lesson_version_id": run.lesson_version_id,
        "lesson_id": lesson.id if lesson else None,
        "lesson_title": lesson.title if lesson else None,
        "published_video_id": lesson.published_video_id if lesson else None,
        "status": run.status,
        "current_step": run.current_step,
        "attempts": run.attempts,
        "error": run.error,
        "inject_failure": run.inject_failure_json,
        "logs_tail": (run.logs_text or "").splitlines()[-40:],
        "heartbeat_at": run.heartbeat_at.isoformat() if run.heartbeat_at else None,
        "created_at": run.created_at.isoformat(),
        "updated_at": run.updated_at.isoformat(),
        "steps": [
            {
                "name": s.name,
                "status": s.status,
                "attempt": s.attempt,
                "input_hash": s.input_hash,
                "started_at": s.started_at.isoformat() if s.started_at else None,
                "finished_at": s.finished_at.isoformat() if s.finished_at else None,
                "duration_ms": (
                    int((s.finished_at - s.started_at).total_seconds() * 1000)
                    if (s.started_at and s.finished_at)
                    else None
                ),
                "error": s.error,
            }
            for s in steps
        ],
    }


def _load_run_context(db: Session, run_id: int) -> tuple[PipelineRun, Lesson, Course]:
    run = db.get(PipelineRun, run_id)
    if not run:
        raise ApiError(404, "not_found", "Pipeline run not found.")
    lv = db.get(LessonVersion, run.lesson_version_id)
    lesson = db.get(Lesson, lv.lesson_id)
    topic = db.get(Topic, lesson.topic_id)
    course = db.get(Course, topic.course_id)
    return run, lesson, course


@router.get("/runs")
def list_runs(
    lesson_id: Optional[int] = Query(default=None),
    status_filter: Optional[str] = Query(default=None, alias="status"),
    limit: int = Query(default=30, ge=1, le=100),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db_session),
):
    stmt = (
        select(PipelineRun, Lesson, Course)
        .join(LessonVersion, PipelineRun.lesson_version_id == LessonVersion.id)
        .join(Lesson, LessonVersion.lesson_id == Lesson.id)
        .join(Topic, Lesson.topic_id == Topic.id)
        .join(Course, Topic.course_id == Course.id)
    )
    if user.role == "instructor":
        stmt = stmt.where(Course.owner_id == user.id)
    if lesson_id is not None:
        stmt = stmt.where(Lesson.id == lesson_id)
    if status_filter:
        stmt = stmt.where(PipelineRun.status == status_filter)
    stmt = stmt.order_by(desc(PipelineRun.created_at), desc(PipelineRun.id)).limit(limit)

    rows = db.execute(stmt).all()
    items = []
    for run, lesson, course in rows:
        if user.role == "student":
            can_view_course(db, user, course)
        steps = db.scalars(select(PipelineStep).where(PipelineStep.run_id == run.id).order_by(PipelineStep.id)).all()
        items.append(_serialize_run(run, steps, lesson))
    return {"items": items}


@router.get("/runs/{run_id}")
def get_run(
    run_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db_session),
):
    run, lesson, course = _load_run_context(db, run_id)
    can_view_course(db, user, course)
    steps = db.scalars(select(PipelineStep).where(PipelineStep.run_id == run.id).order_by(PipelineStep.id)).all()
    return _serialize_run(run, steps, lesson)


@router.post("/runs/{run_id}/resume")
def resume_run(
    run_id: int,
    request: Request,
    body: ResumeBody = ResumeBody(),
    user: User = Depends(require_role("instructor", "admin")),
    db: Session = Depends(get_db_session),
):
    run, lesson, course = _load_run_context(db, run_id)
    can_edit_course(user, course)
    runner = request.app.state.pipeline_runner
    runner.resume_run(db, run, clear_injection=body.clear_injection)
    record_audit(db, actor=user, action="pipeline_run_resumed", entity="pipeline_run", entity_id=run.id)
    db.commit()
    if os.environ.get("VERCEL") == "1":
        runner.process_one()
        db.refresh(run)
    steps = db.scalars(select(PipelineStep).where(PipelineStep.run_id == run.id).order_by(PipelineStep.id)).all()
    return _serialize_run(run, steps, lesson)


@router.post("/runs/{run_id}/cancel")
def cancel_run(
    run_id: int,
    request: Request,
    user: User = Depends(require_role("instructor", "admin")),
    db: Session = Depends(get_db_session),
):
    run, lesson, course = _load_run_context(db, run_id)
    can_edit_course(user, course)
    runner = request.app.state.pipeline_runner
    runner.cancel_run(db, run)
    record_audit(db, actor=user, action="pipeline_run_cancelled", entity="pipeline_run", entity_id=run.id)
    db.commit()
    steps = db.scalars(select(PipelineStep).where(PipelineStep.run_id == run.id).order_by(PipelineStep.id)).all()
    return _serialize_run(run, steps, lesson)
