"""Lesson library, spec versioning, and render trigger routes."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any, Literal, Optional

from fastapi import APIRouter, Depends, Query, Request, status
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from sqlalchemy import asc, desc, func, or_, select
from sqlalchemy.orm import Session

from app.audit import record_audit
from app.authz import can_edit_course, can_view_course, get_current_user, get_db_session, require_role
from app.errors import ApiError
from app.models import Course, Enrollment, Lesson, LessonVersion, Topic, User, Video
from app.render.spec import LessonSpec
from app.services.gemini import generate_lesson_spec, resolve_gemini_credentials

router = APIRouter(prefix="/api", tags=["lessons"])


class LessonCreateBody(BaseModel):
    title: str = Field(min_length=2, max_length=200)
    spec: Optional[LessonSpec] = None


class VersionCreateBody(BaseModel):
    spec: LessonSpec


class InjectFailureBody(BaseModel):
    step: str
    mode: Literal["once", "always"] = "once"


class RenderTriggerBody(BaseModel):
    version_id: Optional[int] = None
    inject_failure: Optional[InjectFailureBody] = None


class AiGenerateBody(BaseModel):
    prompt: str = Field(min_length=2, max_length=1000)
    auto_render: bool = True
    model: Optional[str] = Field(default=None, max_length=100)
    video_length: Literal["short", "standard", "long", "extended"] = "standard"


def _video_dict(v: Optional[Video], data_dir: Path) -> Optional[dict[str, Any]]:
    if not v:
        return None
    chapters_path = (data_dir / v.path).parent / "chapters.json"
    chapters: list[dict[str, Any]] = []
    if chapters_path.exists():
        try:
            chapters = json.loads(chapters_path.read_text(encoding="utf-8"))
        except Exception:
            chapters = []
    return {
        "id": v.id,
        "lesson_version_id": v.lesson_version_id,
        "duration_s": v.duration_s,
        "tts_engine_used": v.tts_engine_used,
        "degraded": v.degraded,
        "video_url": f"/api/media/videos/{v.id}",
        "captions_url": f"/api/media/videos/{v.id}/captions",
        "chapters": chapters,
        "created_at": v.created_at.isoformat(),
    }


@router.get("/lessons")
def list_lessons(
    q: Optional[str] = Query(default=None),
    course_id: Optional[int] = Query(default=None),
    topic_id: Optional[int] = Query(default=None),
    has_video: Optional[bool] = Query(default=None),
    sort: Literal["title", "id"] = Query(default="id"),
    order: Literal["asc", "desc"] = Query(default="asc"),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db_session),
):
    stmt = select(Lesson, Topic, Course).join(Topic, Lesson.topic_id == Topic.id).join(Course, Topic.course_id == Course.id)
    if user.role == "instructor":
        stmt = stmt.where(Course.owner_id == user.id)
    elif user.role == "student":
        enrolled_ids = select(Enrollment.course_id).where(Enrollment.user_id == user.id)
        stmt = stmt.where(Course.id.in_(enrolled_ids))

    if course_id is not None:
        stmt = stmt.where(Course.id == course_id)
    if topic_id is not None:
        stmt = stmt.where(Topic.id == topic_id)
    if has_video is True:
        stmt = stmt.where(Lesson.published_video_id.is_not(None))
    elif has_video is False:
        stmt = stmt.where(Lesson.published_video_id.is_(None))
    if q and q.strip():
        pat = f"%{q.strip()}%"
        stmt = stmt.where(or_(Lesson.title.ilike(pat), Topic.title.ilike(pat), Course.title.ilike(pat)))

    col = Lesson.title if sort == "title" else Lesson.id
    stmt = stmt.order_by(asc(col) if order == "asc" else desc(col))

    all_rows = db.execute(stmt).all()
    total = len(all_rows)
    page_rows = all_rows[offset : offset + limit]

    items = []
    for lesson, topic, course in page_rows:
        vid = db.get(Video, lesson.published_video_id) if lesson.published_video_id else None
        latest_ver = db.scalar(
            select(LessonVersion).where(LessonVersion.lesson_id == lesson.id).order_by(LessonVersion.version.desc())
        )
        items.append(
            {
                "id": lesson.id,
                "title": lesson.title,
                "topic_id": topic.id,
                "topic_title": topic.title,
                "course_id": course.id,
                "course_title": course.title,
                "published_video_id": lesson.published_video_id,
                "latest_version": latest_ver.version if latest_ver else 0,
                "tts_engine_used": vid.tts_engine_used if vid else None,
                "duration_s": vid.duration_s if vid else None,
            }
        )
    return {"items": items, "total": total, "limit": limit, "offset": offset}


@router.get("/lessons/{lesson_id}")
def get_lesson(
    lesson_id: int,
    request: Request,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db_session),
):
    lesson = db.get(Lesson, lesson_id)
    if not lesson:
        raise ApiError(404, "not_found", "Lesson not found.")
    topic = db.get(Topic, lesson.topic_id)
    course = can_view_course(db, user, db.get(Course, topic.course_id))
    versions = db.scalars(
        select(LessonVersion).where(LessonVersion.lesson_id == lesson.id).order_by(LessonVersion.version.desc())
    ).all()
    vid = db.get(Video, lesson.published_video_id) if lesson.published_video_id else None
    data_dir = Path(request.app.state.settings.data_dir)

    return {
        "id": lesson.id,
        "title": lesson.title,
        "topic_id": topic.id,
        "topic_title": topic.title,
        "course_id": course.id,
        "course_title": course.title,
        "published_video_id": lesson.published_video_id,
        "published_video": _video_dict(vid, data_dir),
        "versions": [
            {
                "id": lv.id,
                "version": lv.version,
                "spec": lv.spec_json,
                "created_at": lv.created_at.isoformat(),
            }
            for lv in versions
        ],
    }


@router.post("/topics/{topic_id}/lessons", status_code=status.HTTP_201_CREATED)
def create_lesson(
    topic_id: int,
    body: LessonCreateBody,
    user: User = Depends(require_role("instructor", "admin")),
    db: Session = Depends(get_db_session),
):
    topic = db.get(Topic, topic_id)
    if not topic:
        raise ApiError(404, "not_found", "Topic not found.")
    can_edit_course(user, db.get(Course, topic.course_id))

    lesson = Lesson(topic_id=topic.id, title=body.title.strip())
    db.add(lesson)
    db.flush()

    spec_dict = (
        body.spec.model_dump()
        if body.spec
        else {
            "title": body.title.strip(),
            "theme": "#6366F1",
            "blocks": [
                {
                    "type": "title",
                    "title": body.title.strip(),
                    "subtitle": topic.title,
                    "narration": f"Welcome to {body.title.strip()}. Let us examine this concept clearly.",
                }
            ],
        }
    )
    lv = LessonVersion(lesson_id=lesson.id, version=1, spec_json=spec_dict, created_by=user.id)
    db.add(lv)
    db.commit()
    return {"id": lesson.id, "title": lesson.title, "topic_id": topic.id, "version_id": lv.id}


@router.post("/lessons/{lesson_id}/versions", status_code=status.HTTP_201_CREATED)
def create_lesson_version(
    lesson_id: int,
    body: VersionCreateBody,
    user: User = Depends(require_role("instructor", "admin")),
    db: Session = Depends(get_db_session),
):
    lesson = db.get(Lesson, lesson_id)
    if not lesson:
        raise ApiError(404, "not_found", "Lesson not found.")
    topic = db.get(Topic, lesson.topic_id)
    can_edit_course(user, db.get(Course, topic.course_id))

    max_v = int(db.scalar(select(func.max(LessonVersion.version)).where(LessonVersion.lesson_id == lesson.id)) or 0)
    lv = LessonVersion(
        lesson_id=lesson.id,
        version=max_v + 1,
        spec_json=body.spec.model_dump(),
        created_by=user.id,
    )
    db.add(lv)
    record_audit(db, actor=user, action="lesson_version_created", entity="lesson", entity_id=lesson.id, detail={"version": lv.version})
    db.commit()
    return {"id": lv.id, "lesson_id": lesson.id, "version": lv.version, "spec": lv.spec_json}


@router.post("/lessons/{lesson_id}/render")
def trigger_render(
    lesson_id: int,
    request: Request,
    body: RenderTriggerBody = RenderTriggerBody(),
    user: User = Depends(require_role("instructor", "admin")),
    db: Session = Depends(get_db_session),
):
    lesson = db.get(Lesson, lesson_id)
    if not lesson:
        raise ApiError(404, "not_found", "Lesson not found.")
    topic = db.get(Topic, lesson.topic_id)
    can_edit_course(user, db.get(Course, topic.course_id))

    if body.version_id is not None:
        lv = db.get(LessonVersion, body.version_id)
        if not lv or lv.lesson_id != lesson.id:
            raise ApiError(404, "not_found", "Lesson version not found.")
    else:
        lv = db.scalar(
            select(LessonVersion).where(LessonVersion.lesson_id == lesson.id).order_by(LessonVersion.version.desc())
        )
        if not lv:
            raise ApiError(422, "no_versions", "Create a lesson spec version before rendering.")

    inj = None
    if body.inject_failure is not None:
        if user.role != "admin":
            raise ApiError(403, "forbidden", "Only admins may inject pipeline faults.")
        inj = body.inject_failure.model_dump()

    runner = request.app.state.pipeline_runner
    run, deduplicated = runner.enqueue_render(db, lesson_version=lv, actor=user, inject_failure=inj)
    if os.environ.get("VERCEL") == "1" and not deduplicated:
        runner.process_one()
        db.refresh(run)
    payload = {
        "run_id": run.id,
        "status": run.status,
        "lesson_id": lesson.id,
        "lesson_version_id": lv.id,
        "deduplicated": deduplicated,
    }
    return JSONResponse(status_code=200 if deduplicated else 202, content=payload)


def _fallback_spec(title: str, prompt: str) -> dict[str, Any]:
    return LessonSpec.model_validate(
        {
            "title": title[:120],
            "theme": "#10A37F",
            "blocks": [
                {
                    "type": "title",
                    "title": title[:100],
                    "subtitle": "NILA.edu Visual Explainer",
                    "narration": f"Welcome to this NILA visual explanation of {title}.",
                },
                {
                    "type": "flow",
                    "nodes": ["Concept", "Formula", "Example", "Mastery"],
                    "edges": [[0, 1], [1, 2], [2, 3]],
                    "narration": f"Let us break down {prompt[:160]} step by step from intuition to mastery.",
                },
                {
                    "type": "summary",
                    "text": f"Key takeaway for {title}: connect the visual intuition directly to problem solving.",
                    "narration": "Review each stage above and test yourself on the topic assessment.",
                },
            ],
        }
    ).model_dump()


@router.post("/lessons/{lesson_id}/ai-generate", status_code=status.HTTP_201_CREATED)
def ai_generate_lesson(
    lesson_id: int,
    request: Request,
    body: AiGenerateBody,
    user: User = Depends(require_role("instructor", "admin")),
    db: Session = Depends(get_db_session),
):
    lesson = db.get(Lesson, lesson_id)
    if not lesson:
        raise ApiError(404, "not_found", "Lesson not found.")
    topic = db.get(Topic, lesson.topic_id)
    course = can_edit_course(user, db.get(Course, topic.course_id))

    cfg = request.app.state.settings
    api_key, active_model, _ = resolve_gemini_credentials(request.headers, cfg, body.model)
    ai_spec = generate_lesson_spec(
        api_key=api_key,
        model=active_model,
        topic_title=topic.title,
        prompt=body.prompt,
        course_title=course.title,
        length_preset=body.video_length,
    )
    ai_generated = ai_spec is not None
    spec_dict = ai_spec or _fallback_spec(topic.title, body.prompt)

    max_v = int(db.scalar(select(func.max(LessonVersion.version)).where(LessonVersion.lesson_id == lesson.id)) or 0)
    lv = LessonVersion(
        lesson_id=lesson.id,
        version=max_v + 1,
        spec_json=spec_dict,
        created_by=user.id,
    )
    db.add(lv)
    db.flush()
    record_audit(
        db,
        actor=user,
        action="lesson_ai_generated",
        entity="lesson",
        entity_id=lesson.id,
        detail={"version": lv.version, "ai_generated": ai_generated},
    )

    run_id: Optional[int] = None
    if body.auto_render:
        runner = request.app.state.pipeline_runner
        run, deduplicated = runner.enqueue_render(db, lesson_version=lv, actor=user)
        if os.environ.get("VERCEL") == "1" and not deduplicated:
            runner.process_one()
        run_id = run.id
    else:
        db.commit()

    return {
        "lesson_id": lesson.id,
        "version_id": lv.id,
        "version": lv.version,
        "spec": spec_dict,
        "run_id": run_id,
        "ai_generated": ai_generated,
        "model": active_model,
    }
