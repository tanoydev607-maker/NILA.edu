"""Centralized authentication and resource-level authorization checks."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Callable, Optional

from fastapi import Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.errors import ApiError
from app.models import ApiToken, Course, Enrollment, StudyPlan, Submission, User, UserSession
from app.security import CSRF_HEADER_NAME, SESSION_COOKIE_NAME, ensure_utc, extract_bearer_token, hash_token


@dataclass
class AuthContext:
    user: User
    session: Optional[UserSession]
    via_api_token: bool


def get_db_session(request: Request):
    factory = request.app.state.session_factory
    db = factory()
    try:
        yield db
    finally:
        db.close()


def get_current_auth(request: Request, db: Session = Depends(get_db_session)) -> AuthContext:
    now = datetime.now(timezone.utc)

    bearer = extract_bearer_token(request)
    if bearer:
        tok_hash = hash_token(bearer)
        api_tok = db.scalar(
            select(ApiToken).where(ApiToken.token_hash == tok_hash, ApiToken.revoked_at.is_(None))
        )
        if not api_tok:
            raise ApiError(status.HTTP_401_UNAUTHORIZED, "unauthorized", "Invalid or revoked API token.")
        user = db.get(User, api_tok.user_id)
        if not user:
            raise ApiError(status.HTTP_401_UNAUTHORIZED, "unauthorized", "User no longer exists.")
        return AuthContext(user=user, session=None, via_api_token=True)

    raw_cookie = request.cookies.get(SESSION_COOKIE_NAME)
    if not raw_cookie:
        raise ApiError(status.HTTP_401_UNAUTHORIZED, "unauthorized", "Authentication required.")

    sess = db.get(UserSession, hash_token(raw_cookie))
    if not sess or ensure_utc(sess.expires_at) <= now:
        if sess:
            db.delete(sess)
            db.commit()
        raise ApiError(status.HTTP_401_UNAUTHORIZED, "unauthorized", "Session expired or invalid.")

    if request.method not in ("GET", "HEAD", "OPTIONS"):
        csrf_hdr = request.headers.get(CSRF_HEADER_NAME, "")
        if not csrf_hdr or csrf_hdr != sess.csrf_token:
            raise ApiError(status.HTTP_403_FORBIDDEN, "csrf_failed", "Missing or invalid CSRF token.")

    user = db.get(User, sess.user_id)
    if not user:
        raise ApiError(status.HTTP_401_UNAUTHORIZED, "unauthorized", "User no longer exists.")
    return AuthContext(user=user, session=sess, via_api_token=False)


def get_current_user(auth: AuthContext = Depends(get_current_auth)) -> User:
    return auth.user


def require_role(*roles: str) -> Callable[[User], User]:
    allowed = set(roles)

    def _dep(user: User = Depends(get_current_user)) -> User:
        if user.role not in allowed:
            raise ApiError(status.HTTP_403_FORBIDDEN, "forbidden", "Insufficient permissions for this action.")
        return user

    return _dep


def is_enrolled(db: Session, user_id: int, course_id: int) -> bool:
    return (
        db.scalar(
            select(Enrollment.id).where(Enrollment.user_id == user_id, Enrollment.course_id == course_id)
        )
        is not None
    )


def can_view_course(db: Session, user: User, course: Optional[Course]) -> Course:
    if not course:
        raise ApiError(status.HTTP_404_NOT_FOUND, "not_found", "Course not found.")
    if user.role == "admin" or course.owner_id == user.id:
        return course
    if user.role == "student" and is_enrolled(db, user.id, course.id):
        return course
    # Instructors can browse catalog or view only owned; students must be enrolled for private details.
    raise ApiError(status.HTTP_404_NOT_FOUND, "not_found", "Course not found.")


def can_edit_course(user: User, course: Optional[Course]) -> Course:
    if not course:
        raise ApiError(status.HTTP_404_NOT_FOUND, "not_found", "Course not found.")
    if user.role == "admin" or course.owner_id == user.id:
        return course
    raise ApiError(status.HTTP_404_NOT_FOUND, "not_found", "Course not found.")


def can_view_submission(db: Session, user: User, submission: Optional[Submission], course_owner_id: int) -> Submission:
    if not submission:
        raise ApiError(status.HTTP_404_NOT_FOUND, "not_found", "Submission not found.")
    if user.role == "admin" or submission.student_id == user.id or course_owner_id == user.id:
        return submission
    raise ApiError(status.HTTP_404_NOT_FOUND, "not_found", "Submission not found.")


def can_view_plan(user: User, plan: Optional[StudyPlan], course_owner_id: Optional[int] = None) -> StudyPlan:
    if not plan:
        raise ApiError(status.HTTP_404_NOT_FOUND, "not_found", "Study plan not found.")
    if user.role == "admin" or plan.student_id == user.id or (course_owner_id is not None and course_owner_id == user.id):
        return plan
    raise ApiError(status.HTTP_404_NOT_FOUND, "not_found", "Study plan not found.")
