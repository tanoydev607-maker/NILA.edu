"""Topic CRUD and prerequisite DAG editing routes."""

from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Depends, status
from pydantic import BaseModel, Field
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.audit import record_audit
from app.authz import can_edit_course, get_db_session, require_role
from app.errors import ApiError
from app.models import Course, Lesson, LessonVersion, Prerequisite, Topic, User
from app.services.planner.graph import CycleError, validate_dag

router = APIRouter(prefix="/api", tags=["topics"])


class TopicCreateBody(BaseModel):
    title: str = Field(min_length=2, max_length=200)
    summary: str = Field(default="", max_length=2000)
    base_hours: float = Field(default=2.0, gt=0.0, le=50.0)
    weight: int = Field(default=3, ge=1, le=5)
    optional: bool = False
    order: int = 0


class TopicUpdateBody(BaseModel):
    title: Optional[str] = Field(default=None, min_length=2, max_length=200)
    summary: Optional[str] = Field(default=None, max_length=2000)
    base_hours: Optional[float] = Field(default=None, gt=0.0, le=50.0)
    weight: Optional[int] = Field(default=None, ge=1, le=5)
    optional: Optional[bool] = None
    order: Optional[int] = None


class EdgeItem(BaseModel):
    topic_id: int
    requires_topic_id: int


class PrereqReplaceBody(BaseModel):
    edges: list[EdgeItem]


@router.post("/courses/{course_id}/topics", status_code=status.HTTP_201_CREATED)
def create_topic(
    course_id: int,
    body: TopicCreateBody,
    user: User = Depends(require_role("instructor", "admin")),
    db: Session = Depends(get_db_session),
):
    course = can_edit_course(user, db.get(Course, course_id))
    topic = Topic(
        course_id=course.id,
        title=body.title.strip(),
        summary=body.summary.strip(),
        base_hours=body.base_hours,
        weight=body.weight,
        optional=body.optional,
        order=body.order,
    )
    db.add(topic)
    db.flush()

    # Create a starter lesson + version 1 so instructors can edit & render immediately
    lesson = Lesson(topic_id=topic.id, title=f"{topic.title} Explainer")
    db.add(lesson)
    db.flush()
    db.add(
        LessonVersion(
            lesson_id=lesson.id,
            version=1,
            created_by=user.id,
            spec_json={
                "title": topic.title,
                "theme": "#6366F1",
                "blocks": [
                    {
                        "type": "title",
                        "title": topic.title,
                        "subtitle": course.title,
                        "narration": f"Welcome to {topic.title}. {topic.summary or 'Let us explore the key concepts.'}",
                    },
                    {
                        "type": "summary",
                        "text": topic.summary or f"Core ideas of {topic.title}.",
                        "narration": "Review these ideas carefully and complete the checkpoint quiz.",
                    },
                ],
            },
        )
    )
    record_audit(db, actor=user, action="topic_created", entity="topic", entity_id=topic.id)
    db.commit()
    return {
        "id": topic.id,
        "course_id": topic.course_id,
        "title": topic.title,
        "summary": topic.summary,
        "base_hours": topic.base_hours,
        "weight": topic.weight,
        "optional": topic.optional,
        "order": topic.order,
        "lesson_id": lesson.id,
    }


@router.put("/topics/{topic_id}")
def update_topic(
    topic_id: int,
    body: TopicUpdateBody,
    user: User = Depends(require_role("instructor", "admin")),
    db: Session = Depends(get_db_session),
):
    topic = db.get(Topic, topic_id)
    if not topic:
        raise ApiError(404, "not_found", "Topic not found.")
    can_edit_course(user, db.get(Course, topic.course_id))
    if body.title is not None:
        topic.title = body.title.strip()
    if body.summary is not None:
        topic.summary = body.summary.strip()
    if body.base_hours is not None:
        topic.base_hours = body.base_hours
    if body.weight is not None:
        topic.weight = body.weight
    if body.optional is not None:
        topic.optional = body.optional
    if body.order is not None:
        topic.order = body.order
    db.commit()
    return {
        "id": topic.id,
        "course_id": topic.course_id,
        "title": topic.title,
        "summary": topic.summary,
        "base_hours": topic.base_hours,
        "weight": topic.weight,
        "optional": topic.optional,
        "order": topic.order,
    }


@router.delete("/topics/{topic_id}")
def delete_topic(
    topic_id: int,
    user: User = Depends(require_role("instructor", "admin")),
    db: Session = Depends(get_db_session),
):
    topic = db.get(Topic, topic_id)
    if not topic:
        raise ApiError(404, "not_found", "Topic not found.")
    can_edit_course(user, db.get(Course, topic.course_id))
    db.delete(topic)
    db.commit()
    return {"ok": True}


@router.put("/courses/{course_id}/prerequisites")
def replace_prerequisites(
    course_id: int,
    body: PrereqReplaceBody,
    user: User = Depends(require_role("instructor", "admin")),
    db: Session = Depends(get_db_session),
):
    course = can_edit_course(user, db.get(Course, course_id))
    topics = db.scalars(select(Topic).where(Topic.course_id == course.id)).all()
    topic_ids = {t.id for t in topics}
    by_id = {t.id: t.title for t in topics}

    pairs: list[tuple[int, int]] = []
    seen: set[tuple[int, int]] = set()
    for e in body.edges:
        if e.topic_id not in topic_ids or e.requires_topic_id not in topic_ids:
            raise ApiError(422, "invalid_topic", "Prerequisite edge references a topic outside this course.")
        pair = (e.topic_id, e.requires_topic_id)
        if pair not in seen:
            seen.add(pair)
            pairs.append(pair)

    try:
        validate_dag(topic_ids, pairs)
    except CycleError as exc:
        raise ApiError(
            422,
            "prerequisite_cycle",
            "Prerequisite edit would introduce a cycle.",
            {"cycle_path": exc.cycle_path, "cycle_titles": [by_id.get(i, str(i)) for i in exc.cycle_path]},
        )

    if topic_ids:
        db.execute(delete(Prerequisite).where(Prerequisite.topic_id.in_(topic_ids)))
    for tid, req_id in pairs:
        db.add(Prerequisite(topic_id=tid, requires_topic_id=req_id))
    record_audit(
        db,
        actor=user,
        action="prerequisites_updated",
        entity="course",
        entity_id=course.id,
        detail={"edge_count": len(pairs)},
    )
    db.commit()
    return {"edges": [{"topic_id": a, "requires_topic_id": b} for a, b in pairs]}
