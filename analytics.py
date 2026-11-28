"""Cohort and student analytics routes."""

from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.authz import can_view_course, get_current_user, get_db_session
from app.models import Course, User
from app.services.analytics import compute_course_analytics

router = APIRouter(prefix="/api/analytics", tags=["analytics"])


@router.get("/courses/{course_id}")
def get_course_analytics(
    course_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db_session),
):
    course = can_view_course(db, user, db.get(Course, course_id))
    data = compute_course_analytics(db, course)
    # Students only see their own row in student_progress; instructors/admins see full cohort
    if user.role == "student":
        data["student_progress"] = [s for s in data["student_progress"] if s["student_id"] == user.id]
    return data
