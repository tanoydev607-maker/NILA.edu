"""Authenticated media streaming routes for rendered videos and WebVTT captions."""

from __future__ import annotations

from pathlib import Path

from fastapi import APIRouter, Depends, Request
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from app.authz import can_view_course, get_current_user, get_db_session
from app.errors import ApiError
from app.models import Course, Lesson, LessonVersion, Topic, User, Video

router = APIRouter(prefix="/api/media", tags=["media"])


def _resolve_authorized_video(db: Session, user: User, video_id: int, data_dir: Path) -> Video:
    video = db.get(Video, video_id)
    if not video:
        raise ApiError(404, "not_found", "Video not found.")
    lv = db.get(LessonVersion, video.lesson_version_id)
    lesson = db.get(Lesson, lv.lesson_id)
    topic = db.get(Topic, lesson.topic_id)
    course = db.get(Course, topic.course_id)
    can_view_course(db, user, course)
    return video


def _safe_media_path(data_dir: Path, rel_path: str) -> Path:
    root = data_dir.resolve()
    target = (root / rel_path).resolve()
    if not target.is_relative_to(root) or not target.exists():
        raise ApiError(404, "not_found", "Media file missing on disk.")
    return target


@router.get("/videos/{video_id}")
def stream_video(
    video_id: int,
    request: Request,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db_session),
):
    data_dir = Path(request.app.state.settings.data_dir)
    video = _resolve_authorized_video(db, user, video_id, data_dir)
    mp4_path = _safe_media_path(data_dir, video.path)
    return FileResponse(path=str(mp4_path), media_type="video/mp4", filename=mp4_path.name)


@router.get("/videos/{video_id}/captions")
def get_captions(
    video_id: int,
    request: Request,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db_session),
):
    data_dir = Path(request.app.state.settings.data_dir)
    video = _resolve_authorized_video(db, user, video_id, data_dir)
    vtt_path = _safe_media_path(data_dir, video.captions_path)
    return FileResponse(path=str(vtt_path), media_type="text/vtt", filename=vtt_path.name)
