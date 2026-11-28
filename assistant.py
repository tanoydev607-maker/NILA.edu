"""DB-grounded ChatGPT-style assistant router for NILA.edu."""

from __future__ import annotations

import json
import math
import os
import struct
import tempfile
import wave
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Literal, Optional

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field
from sqlalchemy import desc, func, select
from sqlalchemy.orm import Session

from app.authz import can_view_course, get_current_user, get_db_session
from app.errors import ApiError
from app.models import (
    Assessment,
    Course,
    Enrollment,
    Lesson,
    LessonVersion,
    Mastery,
    PipelineRun,
    PipelineStep,
    Prerequisite,
    StudyConstraint,
    StudyPlan,
    Submission,
    Topic,
    User,
    Video,
)
from app.pipeline.tts import build_tts_chain
from app.routers.lessons import _fallback_spec
from app.routers.planner import (
    DEFAULT_DAILY_HOURS,
    _build_planner_inputs,
    _get_or_init_constraint,
    _plan_response,
    _serialize_plan_result,
)
from app.services.gemini import (
    PRESET_MODELS,
    ask_gemini,
    generate_lesson_spec,
    resolve_gemini_credentials,
    test_gemini_connection,
)
from app.services.planner import ConstraintsInput, TopicInput, solve_plan

router = APIRouter(prefix="/api/assistant", tags=["assistant"])


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=2000)
    course_id: Optional[int] = None
    model: Optional[str] = Field(default=None, max_length=100)
    video_length: Literal["short", "standard", "long", "extended"] = "standard"


class TestAiRequest(BaseModel):
    model: Optional[str] = Field(default=None, max_length=100)


@router.get("/models")
def list_ai_models(
    request: Request,
    _user: User = Depends(get_current_user),
):
    cfg = request.app.state.settings
    return {
        "default_model": cfg.gemini_model,
        "server_key_configured": bool(cfg.resolved_gemini_api_key),
        "tts_engine": cfg.tts_engine,
        "models": PRESET_MODELS,
    }


@router.post("/test-ai")
def verify_ai_connection(
    request: Request,
    body: TestAiRequest = TestAiRequest(),
    _user: User = Depends(get_current_user),
):
    api_key, active_model, using_custom = resolve_gemini_credentials(
        request.headers,
        request.app.state.settings,
        body.model,
    )
    res = test_gemini_connection(api_key=api_key, model=active_model)
    return {**res, "using_custom_key": using_custom}


@router.post("/test-tts")
def verify_tts_model(
    request: Request,
    _user: User = Depends(get_current_user),
):
    cfg = request.app.state.settings
    chain = build_tts_chain(cfg.tts_engine)
    last_err: Optional[Exception] = None
    with tempfile.TemporaryDirectory() as td:
        out_wav = Path(td) / "tts_verify.wav"
        for eng in chain:
            try:
                eng.synthesize("NILA edu text to speech check passed.", out_wav)
                with wave.open(str(out_wav), "rb") as wf:
                    nch = wf.getnchannels()
                    fr = wf.getframerate()
                    nf = wf.getnframes()
                    raw = wf.readframes(nf)
                samples = struct.unpack(f"<{nf * nch}h", raw) if nf > 0 else ()
                rms = round(math.sqrt(sum(s * s for s in samples) / max(1, len(samples))), 1)
                peak = max((abs(s) for s in samples), default=0)
                dur = round(nf / float(max(1, fr)), 2)
                return {
                    "ok": True,
                    "engine": eng.name,
                    "degraded": eng.degraded,
                    "duration_s": dur,
                    "sample_rate": fr,
                    "rms": rms,
                    "peak": peak,
                    "error": None,
                }
            except Exception as exc:
                last_err = exc
                continue
    return {
        "ok": False,
        "engine": cfg.tts_engine,
        "degraded": True,
        "duration_s": 0.0,
        "sample_rate": 0,
        "rms": 0.0,
        "peak": 0,
        "error": str(last_err) if last_err else "TTS verification failed.",
    }


def _pick_course(db: Session, user: User, course_id: Optional[int]) -> Optional[Course]:
    if course_id is not None:
        return can_view_course(db, user, db.get(Course, course_id))
    if user.role == "student":
        cid = db.scalar(select(Enrollment.course_id).where(Enrollment.user_id == user.id).order_by(Enrollment.id))
        if cid:
            return db.get(Course, cid)
    if user.role == "instructor":
        c = db.scalar(select(Course).where(Course.owner_id == user.id).order_by(Course.id))
        if c:
            return c
    return db.scalar(select(Course).order_by(Course.id))


def _video_payload(v: Optional[Video], data_dir: Path) -> Optional[dict[str, Any]]:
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
        "duration_s": v.duration_s,
        "tts_engine_used": v.tts_engine_used,
        "degraded": v.degraded,
        "video_url": f"/api/media/videos/{v.id}",
        "captions_url": f"/api/media/videos/{v.id}/captions",
        "chapters": chapters,
    }


@router.post("/chat")
def assistant_chat(
    body: ChatRequest,
    request: Request,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db_session),
):
    msg = body.message.strip()
    low = msg.lower()
    course = _pick_course(db, user, body.course_id)
    if not course:
        return {
            "reply": "You are not enrolled in any course yet. Use a join code such as CALC2026 or PY2026 to get started.",
            "widget": None,
            "data": None,
            "suggestions": ["Join CALC2026", "Browse Lesson Library"],
        }

    data_dir = Path(request.app.state.settings.data_dir)
    api_key, active_model, _using_custom_key = resolve_gemini_credentials(
        request.headers,
        request.app.state.settings,
        body.model,
    )
    topics = db.scalars(select(Topic).where(Topic.course_id == course.id).order_by(Topic.order, Topic.id)).all()
    topic_ids = [t.id for t in topics]

    # 1. Overload / Infeasible test (A02)
    if any(k in low for k in ("overload", "infeasible", "tight", "conflict")):
        constraint = _get_or_init_constraint(db, user.id, course.id)
        t_inputs, edges, base_c = _build_planner_inputs(db, student=user, course=course, constraint=constraint)
        tight_c = ConstraintsInput(
            start_date=base_c.start_date,
            daily_hours={d: (0.0 if d == "sun" else 0.25) for d in DEFAULT_DAILY_HOURS},
            blackout_dates=base_c.blackout_dates,
            target_mastery=base_c.target_mastery,
            max_block_hours=base_c.max_block_hours,
        )
        res = solve_plan(t_inputs, edges, tight_c, include_relaxations=True)
        plan_json, explanation_json = _serialize_plan_result(res)
        plan_payload = {
            "course_id": course.id,
            "status": res.status,
            "stale": False,
            **plan_json,
            "explanation": explanation_json.get("reasons", []),
        }
        return {
            "reply": (
                f"Tested tight 0.25 h/day capacity on **{course.title}**: status is **{res.status}**. "
                f"Found {len(res.violated_constraints)} violated constraint(s) and {len(res.relaxations)} verified minimal relaxation(s) below."
            ),
            "widget": "plan",
            "data": plan_payload,
            "suggestions": ["Generate normal study plan", "Show prerequisite graph", "Watch Functions Manim video"],
        }

    # 2. Study plan / schedule (A02)
    if any(k in low for k in ("plan", "schedule", "study")):
        constraint = _get_or_init_constraint(db, user.id, course.id)
        t_inputs, edges, c_input = _build_planner_inputs(db, student=user, course=course, constraint=constraint)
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
        payload = _plan_response(plan)
        return {
            "reply": (
                f"Generated your A02 study plan for **{course.title}** ({res.status}): "
                f"{res.summary.get('total_study_hours', 0)}h study + {res.summary.get('total_review_hours', 0)}h spaced review across {res.summary.get('days_spanned', 0)} days."
            ),
            "widget": "plan",
            "data": payload,
            "suggestions": ["Test overloaded schedule (A02)", "Show my quizzes", "Watch Functions Manim video"],
        }

    # 3a. Create / Animate educational video using Gemini free models
    if any(
        k in low
        for k in (
            "animate",
            "animation",
            "create video",
            "generate video",
            "make video",
            "make a video",
            "create a video",
            "visual explanation",
        )
    ):
        matched_topic = next(
            (t for t in topics if any(w in t.title.lower() for w in low.split() if len(w) > 3)),
            topics[0] if topics else None,
        )
        topic_title = matched_topic.title if matched_topic else course.title
        cfg = request.app.state.settings
        effective_length = body.video_length
        if effective_length == "standard":
            if any(h in low for h in ("full lecture", "20 min", "30 min", "comprehensive")):
                effective_length = "extended"
            elif any(h in low for h in ("long video", "in-depth", "detailed video", "deep dive", "10 min", "15 min")):
                effective_length = "long"

        ai_spec = generate_lesson_spec(
            api_key=api_key,
            model=active_model,
            topic_title=topic_title,
            prompt=msg,
            course_title=course.title,
            length_preset=effective_length,
        )
        ai_generated = ai_spec is not None
        spec = ai_spec or _fallback_spec(topic_title, msg)

        lesson = (
            db.scalar(select(Lesson).where(Lesson.topic_id == matched_topic.id).order_by(Lesson.id))
            if matched_topic
            else None
        )
        run_id: Optional[int] = None
        if lesson and (user.role == "admin" or (user.role == "instructor" and course.owner_id == user.id)):
            max_v = int(
                db.scalar(select(func.max(LessonVersion.version)).where(LessonVersion.lesson_id == lesson.id)) or 0
            )
            lv = LessonVersion(
                lesson_id=lesson.id,
                version=max_v + 1,
                spec_json=spec,
                created_by=user.id,
            )
            db.add(lv)
            db.flush()
            runner = request.app.state.pipeline_runner
            run, deduplicated = runner.enqueue_render(db, lesson_version=lv, actor=user)
            if os.environ.get("VERCEL") == "1" and not deduplicated:
                runner.process_one()
            run_id = run.id

        return {
            "reply": (
                f"Gemini created a {len(spec['blocks'])}-scene animated explainer for **{spec['title']}**"
                + (f" and queued ManimGL render run **#{run_id}**." if run_id else ". Click **Play with Voice** below.")
            ),
            "widget": "animation",
            "source": "gemini" if ai_generated else "local",
            "data": {
                "title": spec["title"],
                "spec": spec,
                "lesson_id": lesson.id if lesson else None,
                "run_id": run_id,
                "ai_generated": ai_generated,
                "model": active_model,
            },
            "suggestions": ["Generate my study plan", "Show prerequisite graph & progress", "Show my quizzes"],
        }

    # 3b. Video / Manim explainer lookup
    if any(k in low for k in ("video", "watch", "explain", "manim", "lesson")):
        lessons = (
            db.scalars(select(Lesson).where(Lesson.topic_id.in_(topic_ids)).order_by(Lesson.id)).all()
            if topic_ids
            else []
        )
        matched = None
        for l in lessons:
            if any(w in l.title.lower() for w in low.split() if len(w) > 3):
                matched = l
                break
        if matched is None:
            matched = next((l for l in lessons if l.published_video_id is not None), lessons[0] if lessons else None)
        if not matched:
            return {
                "reply": f"No lessons found yet in {course.title}.",
                "widget": None,
                "data": None,
                "suggestions": ["Generate my study plan", "Show prerequisite graph"],
            }
        vid = db.get(Video, matched.published_video_id) if matched.published_video_id else None
        latest_lv = db.scalar(
            select(LessonVersion).where(LessonVersion.lesson_id == matched.id).order_by(LessonVersion.version.desc())
        )
        return {
            "reply": (
                f"Here is **{matched.title}** rendered with ManimGL + Kokoro-82M:"
                if vid
                else f"**{matched.title}** interactive animated lesson:"
            ),
            "widget": "video",
            "source": "local",
            "data": {
                "lesson_id": matched.id,
                "title": matched.title,
                "video": _video_payload(vid, data_dir),
                "spec": latest_lv.spec_json if latest_lv else None,
            },
            "suggestions": ["Create an animation video on Derivatives", "Generate my study plan", "Show my quizzes"],
        }

    # 4. Quizzes / Assessments (never leak answers)
    if any(k in low for k in ("quiz", "assessment", "exam", "due", "test")):
        assessments = (
            db.scalars(select(Assessment).where(Assessment.topic_id.in_(topic_ids))).all() if topic_ids else []
        )
        topic_by_id = {t.id: t for t in topics}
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
        latest_by_a: dict[int, Submission] = {}
        for s in subs:
            latest_by_a.setdefault(s.assessment_id, s)
        items = [
            {
                "id": a.id,
                "title": a.title,
                "topic_title": topic_by_id[a.topic_id].title,
                "due_at": a.due_at.isoformat() if a.due_at else None,
                "state": latest_by_a[a.id].state if a.id in latest_by_a else "assigned",
                "score": latest_by_a[a.id].score if a.id in latest_by_a else None,
            }
            for a in assessments
        ]
        return {
            "reply": f"Here are the {len(items)} assessments in **{course.title}**. Remember: prerequisites require ≥ 60% mastery before unlocking.",
            "widget": "assessments",
            "data": {"course_id": course.id, "items": items},
            "suggestions": ["Generate my study plan", "Show prerequisite graph", "Watch Functions Manim video"],
        }

    # 5. Pipeline status (A07)
    if any(k in low for k in ("pipeline", "render", "fault", "run")):
        latest_run = db.scalar(select(PipelineRun).order_by(desc(PipelineRun.id)).limit(1))
        if not latest_run:
            return {
                "reply": "No video pipeline runs have been queued yet. Visit Video Pipeline to render or test A07 fault injection.",
                "widget": None,
                "data": None,
                "suggestions": ["Watch Functions Manim video", "Generate my study plan"],
            }
        steps = db.scalars(
            select(PipelineStep).where(PipelineStep.run_id == latest_run.id).order_by(PipelineStep.id)
        ).all()
        return {
            "reply": f"Latest A07 pipeline run **#{latest_run.id}** is currently **{latest_run.status}** (step: `{latest_run.current_step}`).",
            "widget": "pipeline",
            "data": {
                "id": latest_run.id,
                "status": latest_run.status,
                "steps": [
                    {
                        "name": s.name,
                        "status": s.status,
                        "attempt": s.attempt,
                        "duration_ms": (
                            int((s.finished_at - s.started_at).total_seconds() * 1000)
                            if (s.started_at and s.finished_at)
                            else None
                        ),
                        "error": s.error,
                    }
                    for s in steps
                ],
            },
            "suggestions": ["Generate my study plan", "Watch Functions Manim video"],
        }

    # 6. DAG / Progress / Default overview
    prereqs = db.scalars(select(Prerequisite).where(Prerequisite.topic_id.in_(topic_ids))).all() if topic_ids else []
    masteries = (
        db.scalars(select(Mastery).where(Mastery.student_id == user.id, Mastery.topic_id.in_(topic_ids))).all()
        if topic_ids
        else []
    )
    m_map = {m.topic_id: m.value for m in masteries}
    prereq_map: dict[int, list[int]] = {}
    for p in prereqs:
        prereq_map.setdefault(p.topic_id, []).append(p.requires_topic_id)

    avg_m = (sum(m_map.get(t.id, 0.0) for t in topics) / len(topics)) if topics else 0.0
    show_dag = any(k in low for k in ("dag", "graph", "prereq", "progress", "mastery"))

    if not show_dag and api_key:
        topic_summary = ", ".join(f"{t.title} ({round(m_map.get(t.id, 0.0) * 100)}%)" for t in topics[:12])
        sys_prompt = (
            "You are NILA, a concise Socratic educational tutor in NILA.edu. "
            f"Active course: {course.title} ({course.code}). "
            f"Student average mastery: {round(avg_m * 100)}%. Topics: {topic_summary}. "
            "Guide the student clearly step by step. Never reveal direct answers to graded quizzes or assessments."
        )
        ai_reply = ask_gemini(
            api_key=api_key,
            model=active_model,
            system_prompt=sys_prompt,
            user_message=msg,
        )
        if ai_reply:
            return {
                "reply": ai_reply,
                "widget": None,
                "data": None,
                "source": "gemini",
                "suggestions": [
                    "Generate my study plan",
                    "Test overloaded schedule (A02)",
                    "Watch Functions Manim video",
                    "Show prerequisite graph & progress",
                ],
            }

    return {
        "reply": (
            f"In **{course.title}** ({course.code}), your average mastery is **{round(avg_m * 100)}%** across {len(topics)} prerequisite-linked topics. "
            + (
                "Here is your live prerequisite knowledge graph:"
                if show_dag
                else "Ask me to generate your study plan, test an overloaded schedule, open a ManimGL video, or inspect quizzes."
            )
        ),
        "widget": "dag" if show_dag else None,
        "source": "local",
        "data": (
            {
                "course_title": course.title,
                "avg_mastery": avg_m,
                "topics": [
                    {
                        "id": t.id,
                        "title": t.title,
                        "mastery": m_map.get(t.id, 0.0),
                        "optional": t.optional,
                        "prerequisite_ids": prereq_map.get(t.id, []),
                    }
                    for t in topics
                ],
            }
            if show_dag
            else None
        ),
        "suggestions": [
            "Generate my study plan",
            "Test overloaded schedule (A02)",
            "Watch Functions Manim video",
            "Show my quizzes",
        ],
    }
