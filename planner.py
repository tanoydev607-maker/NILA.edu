"""A02 study planner routes: constraints, generation, and relaxation application."""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from typing import Any, Optional

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.audit import record_audit
from app.authz import can_view_course, can_view_plan, get_current_user, get_db_session
from app.errors import ApiError
from app.models import (
    Assessment,
    Course,
    Mastery,
    Prerequisite,
    StudyConstraint,
    StudyPlan,
    Topic,
    User,
)
from app.services.planner import ConstraintsInput, PlanResult, TopicInput, solve_plan

router = APIRouter(prefix="/api/planner", tags=["planner"])

DEFAULT_DAILY_HOURS = {"mon": 2.0, "tue": 2.0, "wed": 2.0, "thu": 2.0, "fri": 2.0, "sat": 2.0, "sun": 1.0}


class ConstraintsUpdateBody(BaseModel):
    daily_hours: dict[str, float]
    blackout_dates: list[str] = Field(default_factory=list)
    target_mastery: float = Field(default=0.8, ge=0.3, le=1.0)
    max_block_hours: float = Field(default=2.0, ge=0.25, le=8.0)


class GenerateBody(BaseModel):
    start_date: Optional[str] = None


class ApplyRelaxationBody(BaseModel):
    kind: str
    delta_hours: Optional[float] = None
    extra_days: Optional[int] = None
    topic_target_overrides: Optional[dict[str, float]] = None
    dropped_topic_ids: Optional[list[int]] = None
    start_date: Optional[str] = None


def _get_or_init_constraint(db: Session, student_id: int, course_id: int) -> StudyConstraint:
    row = db.scalar(
        select(StudyConstraint).where(
            StudyConstraint.student_id == student_id,
            StudyConstraint.course_id == course_id,
        )
    )
    if row:
        return row
    row = StudyConstraint(
        student_id=student_id,
        course_id=course_id,
        daily_hours_json=dict(DEFAULT_DAILY_HOURS),
        blackout_dates_json=[],
        target_mastery=0.8,
        max_block_hours=2.0,
    )
    db.add(row)
    db.flush()
    return row


def _build_planner_inputs(
    db: Session,
    *,
    student: User,
    course: Course,
    constraint: StudyConstraint,
    start_date: Optional[date] = None,
    topic_target_overrides: Optional[dict[int, float]] = None,
    dropped_topic_ids: Optional[set[int]] = None,
    deadline_shift_days: int = 0,
) -> tuple[list[TopicInput], list[tuple[int, int]], ConstraintsInput]:
    topics = db.scalars(select(Topic).where(Topic.course_id == course.id).order_by(Topic.order, Topic.id)).all()
    topic_ids = [t.id for t in topics]
    prereqs = (
        db.scalars(select(Prerequisite).where(Prerequisite.topic_id.in_(topic_ids))).all() if topic_ids else []
    )
    masteries = (
        db.scalars(select(Mastery).where(Mastery.student_id == student.id, Mastery.topic_id.in_(topic_ids))).all()
        if topic_ids
        else []
    )
    mastery_map = {m.topic_id: m.value for m in masteries}

    assessments = (
        db.scalars(select(Assessment).where(Assessment.topic_id.in_(topic_ids))).all() if topic_ids else []
    )
    due_by_topic: dict[int, date] = {}
    for a in assessments:
        if a.due_at is not None:
            d = a.due_at.date() + timedelta(days=deadline_shift_days)
            if a.topic_id not in due_by_topic or d < due_by_topic[a.topic_id]:
                due_by_topic[a.topic_id] = d

    topic_inputs = [
        TopicInput(
            id=t.id,
            title=t.title,
            base_hours=t.base_hours,
            weight=t.weight,
            optional=t.optional,
            order=t.order,
            mastery=mastery_map.get(t.id, 0.0),
            due_date=due_by_topic.get(t.id),
        )
        for t in topics
    ]
    edges = [(p.topic_id, p.requires_topic_id) for p in prereqs]

    blackouts: set[date] = set()
    for s in constraint.blackout_dates_json or []:
        try:
            blackouts.add(date.fromisoformat(s))
        except ValueError:
            raise ApiError(422, "invalid_date", f"Invalid blackout date: {s}")

    c_input = ConstraintsInput(
        start_date=start_date or datetime.now(timezone.utc).date(),
        daily_hours=constraint.daily_hours_json or dict(DEFAULT_DAILY_HOURS),
        blackout_dates=blackouts,
        target_mastery=constraint.target_mastery,
        max_block_hours=constraint.max_block_hours,
        topic_target_overrides=topic_target_overrides or {},
        dropped_topic_ids=dropped_topic_ids or set(),
    )
    return topic_inputs, edges, c_input


def _serialize_plan_result(res: PlanResult) -> tuple[dict[str, Any], dict[str, Any]]:
    plan_json = {
        "blocks": [
            {
                "date": b.date.isoformat(),
                "topic_id": b.topic_id,
                "topic_title": b.topic_title,
                "hours": b.hours,
                "kind": b.kind,
                "reason": b.reason,
            }
            for b in res.blocks
        ],
        "violated_constraints": [
            {
                "code": v.code,
                "deadline": v.deadline.isoformat() if v.deadline else None,
                "required_hours": v.required_hours,
                "available_hours": v.available_hours,
                "shortfall_hours": v.shortfall_hours,
                "topic_ids": v.topic_ids,
                "topic_titles": v.topic_titles,
                "message": v.message,
            }
            for v in res.violated_constraints
        ],
        "relaxations": res.relaxations,
        "summary": res.summary,
        "topic_hours": {str(k): v for k, v in res.topic_hours.items()},
        "adjusted_deadlines": {
            str(k): (v.isoformat() if v else None) for k, v in res.adjusted_deadlines.items()
        },
    }
    explanation_json = {"reasons": res.explanation}
    return plan_json, explanation_json


def _plan_response(plan: StudyPlan) -> dict[str, Any]:
    return {
        "id": plan.id,
        "course_id": plan.course_id,
        "student_id": plan.student_id,
        "generated_at": plan.generated_at.isoformat(),
        "status": plan.status,
        "stale": plan.stale,
        **plan.plan_json,
        "explanation": plan.explanation_json.get("reasons", []),
    }


@router.get("/{course_id}/constraints")
def get_constraints(
    course_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db_session),
):
    course = can_view_course(db, user, db.get(Course, course_id))
    row = _get_or_init_constraint(db, user.id, course.id)
    db.commit()
    return {
        "course_id": course.id,
        "daily_hours": row.daily_hours_json,
        "blackout_dates": row.blackout_dates_json,
        "target_mastery": row.target_mastery,
        "max_block_hours": row.max_block_hours,
    }


@router.put("/{course_id}/constraints")
def update_constraints(
    course_id: int,
    body: ConstraintsUpdateBody,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db_session),
):
    course = can_view_course(db, user, db.get(Course, course_id))
    for d in body.blackout_dates:
        try:
            date.fromisoformat(d)
        except ValueError:
            raise ApiError(422, "invalid_date", f"Invalid blackout date: {d}")

    row = _get_or_init_constraint(db, user.id, course.id)
    row.daily_hours_json = {k.lower(): max(0.0, float(v)) for k, v in body.daily_hours.items()}
    row.blackout_dates_json = sorted(set(body.blackout_dates))
    row.target_mastery = body.target_mastery
    row.max_block_hours = body.max_block_hours
    db.commit()
    return {
        "course_id": course.id,
        "daily_hours": row.daily_hours_json,
        "blackout_dates": row.blackout_dates_json,
        "target_mastery": row.target_mastery,
        "max_block_hours": row.max_block_hours,
    }


@router.post("/{course_id}/generate")
def generate_plan(
    course_id: int,
    body: GenerateBody = GenerateBody(),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db_session),
):
    course = can_view_course(db, user, db.get(Course, course_id))
    constraint = _get_or_init_constraint(db, user.id, course.id)
    start_d = date.fromisoformat(body.start_date) if body.start_date else None

    t_inputs, edges, c_input = _build_planner_inputs(
        db, student=user, course=course, constraint=constraint, start_date=start_d
    )
    res = solve_plan(t_inputs, edges, c_input, include_relaxations=True)
    plan_json, explanation_json = _serialize_plan_result(res)

    plan = StudyPlan(
        student_id=user.id,
        course_id=course.id,
        status=res.status,
        stale=False,
        plan_json=plan_json,
        explanation_json=explanation_json,
    )
    db.add(plan)
    db.commit()
    return _plan_response(plan)


@router.post("/{course_id}/apply-relaxation")
def apply_relaxation(
    course_id: int,
    body: ApplyRelaxationBody,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db_session),
):
    course = can_view_course(db, user, db.get(Course, course_id))
    constraint = _get_or_init_constraint(db, user.id, course.id)
    start_d = date.fromisoformat(body.start_date) if body.start_date else None

    overrides: dict[int, float] = {}
    dropped: set[int] = set()
    shift_days = 0

    if body.kind == "extra_daily_hours":
        if body.delta_hours is None or body.delta_hours <= 0:
            raise ApiError(422, "invalid_relaxation", "delta_hours must be positive.")
        updated = dict(constraint.daily_hours_json or DEFAULT_DAILY_HOURS)
        for k in list(updated.keys()):
            updated[k] = round(float(updated[k]) + body.delta_hours, 2)
        constraint.daily_hours_json = updated
    elif body.kind == "extend_deadlines":
        if body.extra_days is None or body.extra_days <= 0:
            raise ApiError(422, "invalid_relaxation", "extra_days must be positive.")
        shift_days = body.extra_days
    elif body.kind == "lower_target_mastery":
        if not body.topic_target_overrides:
            raise ApiError(422, "invalid_relaxation", "topic_target_overrides required.")
        overrides = {int(k): float(v) for k, v in body.topic_target_overrides.items()}
    elif body.kind == "drop_optional_topics":
        if not body.dropped_topic_ids:
            raise ApiError(422, "invalid_relaxation", "dropped_topic_ids required.")
        dropped = set(body.dropped_topic_ids)
    else:
        raise ApiError(422, "invalid_relaxation", f"Unsupported relaxation kind: {body.kind}")

    t_inputs, edges, c_input = _build_planner_inputs(
        db,
        student=user,
        course=course,
        constraint=constraint,
        start_date=start_d,
        topic_target_overrides=overrides,
        dropped_topic_ids=dropped,
        deadline_shift_days=shift_days,
    )
    res = solve_plan(t_inputs, edges, c_input, include_relaxations=True)
    plan_json, explanation_json = _serialize_plan_result(res)
    if shift_days > 0:
        plan_json["applied_relaxation"] = {"kind": body.kind, "extra_days": shift_days}
    elif overrides:
        plan_json["applied_relaxation"] = {"kind": body.kind, "topic_target_overrides": overrides}
    elif dropped:
        plan_json["applied_relaxation"] = {"kind": body.kind, "dropped_topic_ids": sorted(dropped)}
    else:
        plan_json["applied_relaxation"] = {"kind": body.kind, "delta_hours": body.delta_hours}

    plan = StudyPlan(
        student_id=user.id,
        course_id=course.id,
        status=res.status,
        stale=False,
        plan_json=plan_json,
        explanation_json=explanation_json,
    )
    db.add(plan)
    record_audit(
        db,
        actor=user,
        action="study_plan_relaxation_applied",
        entity="course",
        entity_id=course.id,
        detail={"kind": body.kind, "status": res.status},
    )
    db.commit()
    return _plan_response(plan)


@router.get("/{course_id}/plan")
def get_latest_plan(
    course_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db_session),
):
    course = can_view_course(db, user, db.get(Course, course_id))
    plan = db.scalar(
        select(StudyPlan)
        .where(StudyPlan.student_id == user.id, StudyPlan.course_id == course.id)
        .order_by(StudyPlan.generated_at.desc(), StudyPlan.id.desc())
    )
    if not plan:
        return {"plan": None}
    can_view_plan(user, plan, course.owner_id)
    return {"plan": _plan_response(plan)}
