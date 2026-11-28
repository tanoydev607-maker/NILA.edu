"""Course CRUD and enrollment routes."""

from __future__ import annotations

import secrets
from typing import Literal, Optional

from fastapi import APIRouter, Depends, Query, status
from pydantic import BaseModel, Field
from sqlalchemy import asc, desc, func, or_, select
from sqlalchemy.orm import Session

from app.audit import record_audit
from app.authz import (
    can_edit_course,
    can_view_course,
    get_current_user,
    get_db_session,
    is_enrolled,
    require_role,
)
from app.errors import ApiError
from app.models import Assessment, Course, Enrollment, Lesson, Mastery, Prerequisite, Topic, User

router = APIRouter(prefix="/api/courses", tags=["courses"])


class CourseCreateBody(BaseModel):
    title: str = Field(min_length=2, max_length=200)
    code: str = Field(min_length=2, max_length=32)
    description: str = Field(default="", max_length=2000)
    join_code: Optional[str] = Field(default=None, min_length=4, max_length=32)


class CourseUpdateBody(BaseModel):
    title: Optional[str] = Field(default=None, min_length=2, max_length=200)
    code: Optional[str] = Field(default=None, min_length=2, max_length=32)
    description: Optional[str] = Field(default=None, max_length=2000)


class JoinBody(BaseModel):
    join_code: str = Field(min_length=2, max_length=32)


def _course_summary(db: Session, course: Course, user: User) -> dict:
    topic_count = int(db.scalar(select(func.count(Topic.id)).where(Topic.course_id == course.id)) or 0)
    enrolled = is_enrolled(db, user.id, course.id)
    owner = db.get(User, course.owner_id)
    return {
        "id": course.id,
        "title": course.title,
        "code": course.code,
        "join_code": course.join_code if (user.role == "admin" or course.owner_id == user.id) else None,
        "description": course.description,
        "owner_id": course.owner_id,
        "owner_name": owner.name if owner else "Instructor",
        "topic_count": topic_count,
        "enrolled": enrolled,
        "created_at": course.created_at.isoformat(),
    }


@router.get("")
def list_courses(
    q: Optional[str] = Query(default=None),
    enrolled_only: bool = Query(default=False),
    sort: Literal["title", "code", "created_at"] = Query(default="created_at"),
    order: Literal["asc", "desc"] = Query(default="desc"),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db_session),
):
    stmt = select(Course)
    if user.role == "instructor":
        stmt = stmt.where(Course.owner_id == user.id)
    elif user.role == "student" and enrolled_only:
        stmt = stmt.join(Enrollment, Enrollment.course_id == Course.id).where(Enrollment.user_id == user.id)

    if q and q.strip():
        pat = f"%{q.strip()}%"
        stmt = stmt.where(or_(Course.title.ilike(pat), Course.code.ilike(pat), Course.description.ilike(pat)))

    sort_col = {"title": Course.title, "code": Course.code, "created_at": Course.created_at}[sort]
    stmt = stmt.order_by(asc(sort_col) if order == "asc" else desc(sort_col))

    total = len(db.scalars(stmt).all())
    rows = db.scalars(stmt.offset(offset).limit(limit)).all()
    return {"items": [_course_summary(db, c, user) for c in rows], "total": total, "limit": limit, "offset": offset}


@router.post("", status_code=status.HTTP_201_CREATED)
def create_course(
    body: CourseCreateBody,
    user: User = Depends(require_role("instructor", "admin")),
    db: Session = Depends(get_db_session),
):
    join_code = (body.join_code or secrets.token_hex(4)).strip().upper()
    if db.scalar(select(Course.id).where(Course.join_code == join_code)):
        raise ApiError(409, "join_code_exists", "Join code already in use.")
    course = Course(
        owner_id=user.id,
        title=body.title.strip(),
        code=body.code.strip().upper(),
        join_code=join_code,
        description=body.description.strip(),
    )
    db.add(course)
    db.flush()
    record_audit(db, actor=user, action="course_created", entity="course", entity_id=course.id)
    db.commit()
    return _course_summary(db, course, user)


@router.post("/join")
def join_course(body: JoinBody, user: User = Depends(get_current_user), db: Session = Depends(get_db_session)):
    code = body.join_code.strip().upper()
    course = db.scalar(select(Course).where(Course.join_code == code))
    if not course:
        raise ApiError(404, "invalid_join_code", "No course matched that join code.")
    if not is_enrolled(db, user.id, course.id):
        db.add(Enrollment(user_id=user.id, course_id=course.id))
        record_audit(db, actor=user, action="course_joined", entity="course", entity_id=course.id)
        db.commit()
    return _course_summary(db, course, user)


@router.get("/{course_id}")
def get_course(course_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db_session)):
    course = can_view_course(db, user, db.get(Course, course_id))
    topics = db.scalars(select(Topic).where(Topic.course_id == course.id).order_by(Topic.order, Topic.id)).all()
    topic_ids = [t.id for t in topics]

    prereqs = (
        db.scalars(select(Prerequisite).where(Prerequisite.topic_id.in_(topic_ids))).all() if topic_ids else []
    )
    masteries = (
        db.scalars(select(Mastery).where(Mastery.student_id == user.id, Mastery.topic_id.in_(topic_ids))).all()
        if topic_ids
        else []
    )
    mastery_map = {m.topic_id: m.value for m in masteries}

    lessons = db.scalars(select(Lesson).where(Lesson.topic_id.in_(topic_ids))).all() if topic_ids else []
    lesson_by_topic = {l.topic_id: l for l in lessons}
    assessments = db.scalars(select(Assessment).where(Assessment.topic_id.in_(topic_ids))).all() if topic_ids else []
    assess_by_topic = {a.topic_id: a for a in assessments}

    prereqs_by_topic: dict[int, list[int]] = {}
    for p in prereqs:
        prereqs_by_topic.setdefault(p.topic_id, []).append(p.requires_topic_id)

    return {
        "course": _course_summary(db, course, user),
        "topics": [
            {
                "id": t.id,
                "course_id": t.course_id,
                "title": t.title,
                "summary": t.summary,
                "base_hours": t.base_hours,
                "weight": t.weight,
                "optional": t.optional,
                "order": t.order,
                "mastery": mastery_map.get(t.id, 0.0),
                "prerequisite_ids": prereqs_by_topic.get(t.id, []),
                "lesson_id": lesson_by_topic[t.id].id if t.id in lesson_by_topic else None,
                "published_video_id": lesson_by_topic[t.id].published_video_id if t.id in lesson_by_topic else None,
                "assessment_id": assess_by_topic[t.id].id if t.id in assess_by_topic else None,
                "due_at": assess_by_topic[t.id].due_at.isoformat()
                if (t.id in assess_by_topic and assess_by_topic[t.id].due_at)
                else None,
            }
            for t in topics
        ],
        "prerequisites": [{"topic_id": p.topic_id, "requires_topic_id": p.requires_topic_id} for p in prereqs],
    }


@router.put("/{course_id}")
def update_course(
    course_id: int,
    body: CourseUpdateBody,
    user: User = Depends(require_role("instructor", "admin")),
    db: Session = Depends(get_db_session),
):
    course = can_edit_course(user, db.get(Course, course_id))
    if body.title is not None:
        course.title = body.title.strip()
    if body.code is not None:
        course.code = body.code.strip().upper()
    if body.description is not None:
        course.description = body.description.strip()
    record_audit(db, actor=user, action="course_updated", entity="course", entity_id=course.id)
    db.commit()
    return _course_summary(db, course, user)


@router.delete("/{course_id}")
def delete_course(
    course_id: int,
    user: User = Depends(require_role("instructor", "admin")),
    db: Session = Depends(get_db_session),
):
    course = can_edit_course(user, db.get(Course, course_id))
    db.delete(course)
    record_audit(db, actor=user, action="course_deleted", entity="course", entity_id=course_id)
    db.commit()
    return {"ok": True}
