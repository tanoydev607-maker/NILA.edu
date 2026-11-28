"""Assessment submission workflow state machine, grading, and mastery EMA updates."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Callable, Optional

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.audit import record_audit
from app.errors import ApiError
from app.models import (
    Assessment,
    Lesson,
    Mastery,
    Prerequisite,
    StudyPlan,
    Submission,
    Topic,
    User,
)

PREREQ_MASTERY_THRESHOLD = 0.6
MASTERED_THRESHOLD = 0.85


@dataclass(frozen=True)
class TransitionContext:
    db: Session
    assessment: Assessment
    topic: Topic
    student: User
    actor: User
    prereq_masteries: dict[int, float]
    attempt_count: int
    override: bool = False
    raw_score: Optional[float] = None
    score: Optional[float] = None


def _guard_start(ctx: TransitionContext) -> Optional[str]:
    if ctx.attempt_count >= ctx.assessment.max_attempts:
        return f"Maximum attempts ({ctx.assessment.max_attempts}) reached."
    missing = [tid for tid, val in ctx.prereq_masteries.items() if val < PREREQ_MASTERY_THRESHOLD]
    if missing and not ctx.override:
        return (
            f"Prerequisite mastery below {PREREQ_MASTERY_THRESHOLD:.0%} for topic IDs {missing}. "
            "Complete prerequisites or request instructor override."
        )
    if missing and ctx.override and ctx.actor.role not in ("instructor", "admin"):
        return "Only an instructor or admin can grant a prerequisite override."
    return None


def _guard_submit(ctx: TransitionContext) -> Optional[str]:
    return None


def _guard_grade(ctx: TransitionContext) -> Optional[str]:
    if ctx.raw_score is None or ctx.score is None:
        return "Score computation failed."
    return None


def _guard_pass(ctx: TransitionContext) -> Optional[str]:
    if ctx.score is None or ctx.score < ctx.assessment.pass_threshold:
        return "Score is below pass threshold."
    return None


def _guard_fail(ctx: TransitionContext) -> Optional[str]:
    if ctx.score is None or ctx.score >= ctx.assessment.pass_threshold:
        return "Score meets pass threshold."
    return None


def _guard_always(_ctx: TransitionContext) -> Optional[str]:
    return None


TRANSITION_TABLE: dict[tuple[str, str], tuple[Callable[[TransitionContext], Optional[str]], str]] = {
    ("assigned", "start"): (_guard_start, "in_progress"),
    ("remediation_required", "start"): (_guard_start, "in_progress"),
    ("in_progress", "submit"): (_guard_submit, "submitted"),
    ("submitted", "grade"): (_guard_grade, "graded"),
    ("graded", "pass"): (_guard_pass, "passed"),
    ("graded", "fail"): (_guard_fail, "remediation_required"),
    ("passed", "master"): (_guard_always, "mastered"),
}


def apply_transition(state: str, event: str, ctx: TransitionContext) -> str:
    key = (state, event)
    if key not in TRANSITION_TABLE:
        raise ApiError(409, "invalid_transition", f"Cannot apply event '{event}' from state '{state}'.")
    guard, next_state = TRANSITION_TABLE[key]
    reason = guard(ctx)
    if reason:
        raise ApiError(422, "workflow_guard_failed", reason)
    return next_state


def _ensure_utc(dt: Optional[datetime]) -> Optional[datetime]:
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt


def compute_scores(
    assessment: Assessment,
    answers: dict[str, Any],
    submitted_at: datetime,
) -> tuple[float, float, list[dict[str, Any]]]:
    questions = assessment.questions_json or []
    if not questions:
        return 1.0, 1.0, []

    correct_count = 0
    breakdown: list[dict[str, Any]] = []
    for idx, q in enumerate(questions):
        qid = str(q.get("id", idx))
        expected = q.get("answer")
        given = answers.get(qid)
        qtype = q.get("type", "mcq")
        is_correct = False
        if given is not None and expected is not None:
            if qtype == "numeric":
                try:
                    tol = float(q.get("tolerance", 1e-3))
                    is_correct = abs(float(given) - float(expected)) <= tol
                except (TypeError, ValueError):
                    is_correct = False
            else:
                is_correct = str(given).strip().lower() == str(expected).strip().lower()
        if is_correct:
            correct_count += 1
        breakdown.append({"question_id": qid, "correct": is_correct, "expected": expected, "given": given})

    raw_score = round(correct_count / len(questions), 4)

    due = _ensure_utc(assessment.due_at)
    sub_ts = _ensure_utc(submitted_at) or datetime.now(timezone.utc)
    penalty_factor = 1.0
    if due is not None and sub_ts > due:
        days_late = max(0.0, (sub_ts - due).total_seconds() / 86400.0)
        penalty_factor = max(0.5, 1.0 - assessment.late_penalty_per_day * days_late)

    final_score = round(raw_score * penalty_factor, 4)
    return raw_score, final_score, breakdown


def _get_prereq_masteries(db: Session, student_id: int, topic_id: int) -> dict[int, float]:
    prereq_ids = list(
        db.scalars(select(Prerequisite.requires_topic_id).where(Prerequisite.topic_id == topic_id))
    )
    if not prereq_ids:
        return {}
    rows = db.scalars(
        select(Mastery).where(Mastery.student_id == student_id, Mastery.topic_id.in_(prereq_ids))
    ).all()
    by_topic = {r.topic_id: r.value for r in rows}
    return {pid: by_topic.get(pid, 0.0) for pid in prereq_ids}


def start_submission(
    db: Session,
    *,
    assessment: Assessment,
    topic: Topic,
    student: User,
    actor: User,
    override: bool = False,
) -> Submission:
    existing_in_progress = db.scalar(
        select(Submission).where(
            Submission.assessment_id == assessment.id,
            Submission.student_id == student.id,
            Submission.state == "in_progress",
        )
    )
    if existing_in_progress:
        return existing_in_progress

    latest_state = (
        db.scalar(
            select(Submission.state)
            .where(Submission.assessment_id == assessment.id, Submission.student_id == student.id)
            .order_by(Submission.attempt_no.desc())
        )
        or "assigned"
    )
    start_state = "remediation_required" if latest_state == "remediation_required" else "assigned"

    attempt_count = int(
        db.scalar(
            select(func.count(Submission.id)).where(
                Submission.assessment_id == assessment.id,
                Submission.student_id == student.id,
            )
        )
        or 0
    )
    prereq_masteries = _get_prereq_masteries(db, student.id, topic.id)
    ctx = TransitionContext(
        db=db,
        assessment=assessment,
        topic=topic,
        student=student,
        actor=actor,
        prereq_masteries=prereq_masteries,
        attempt_count=attempt_count,
        override=override,
    )
    next_state = apply_transition(start_state, "start", ctx)

    had_low_prereq = any(v < PREREQ_MASTERY_THRESHOLD for v in prereq_masteries.values())
    sub = Submission(
        assessment_id=assessment.id,
        student_id=student.id,
        attempt_no=attempt_count + 1,
        state=next_state,
        override_by=actor.id if (override and had_low_prereq) else None,
    )
    db.add(sub)
    db.flush()

    if override and had_low_prereq:
        record_audit(
            db,
            actor=actor,
            action="prerequisite_override",
            entity="submission",
            entity_id=sub.id,
            detail={"student_id": student.id, "assessment_id": assessment.id, "topic_id": topic.id},
        )
    return sub


def submit_and_grade(
    db: Session,
    *,
    assessment: Assessment,
    topic: Topic,
    student: User,
    answers: dict[str, Any],
    idempotency_key: str,
    submitted_at: Optional[datetime] = None,
    override: bool = False,
    actor: Optional[User] = None,
) -> tuple[Submission, bool, list[dict[str, Any]]]:
    if not idempotency_key or not idempotency_key.strip():
        raise ApiError(422, "missing_idempotency_key", "An idempotency_key is required when submitting.")

    existing = db.scalar(select(Submission).where(Submission.idempotency_key == idempotency_key))
    if existing:
        if existing.student_id != student.id or existing.assessment_id != assessment.id:
            raise ApiError(409, "idempotency_conflict", "Idempotency key already used for another submission.")
        _, _, breakdown = compute_scores(assessment, existing.answers_json or {}, existing.submitted_at or datetime.now(timezone.utc))
        return existing, True, breakdown

    actor_user = actor or student
    sub = db.scalar(
        select(Submission).where(
            Submission.assessment_id == assessment.id,
            Submission.student_id == student.id,
            Submission.state == "in_progress",
        )
    )
    if not sub:
        sub = start_submission(db, assessment=assessment, topic=topic, student=student, actor=actor_user, override=override)

    ts = submitted_at or datetime.now(timezone.utc)
    raw_score, final_score, breakdown = compute_scores(assessment, answers, ts)

    ctx = TransitionContext(
        db=db,
        assessment=assessment,
        topic=topic,
        student=student,
        actor=actor_user,
        prereq_masteries={},
        attempt_count=sub.attempt_no,
        raw_score=raw_score,
        score=final_score,
    )

    state = apply_transition(sub.state, "submit", ctx)
    state = apply_transition(state, "grade", ctx)

    passed = final_score >= assessment.pass_threshold
    state = apply_transition(state, "pass" if passed else "fail", ctx)

    # Update mastery EMA
    mastery = db.scalar(
        select(Mastery).where(Mastery.student_id == student.id, Mastery.topic_id == topic.id)
    )
    if mastery is None:
        new_mastery = final_score
        mastery = Mastery(student_id=student.id, topic_id=topic.id, value=round(new_mastery, 4), updated_at=ts)
        db.add(mastery)
    else:
        new_mastery = 0.6 * mastery.value + 0.4 * final_score
        mastery.value = round(new_mastery, 4)
        mastery.updated_at = ts

    if state == "passed" and new_mastery >= MASTERED_THRESHOLD:
        state = apply_transition(state, "master", ctx)

    recommended_video_id: Optional[int] = None
    if state == "remediation_required":
        lesson = db.scalar(select(Lesson).where(Lesson.topic_id == topic.id))
        if lesson and lesson.published_video_id:
            recommended_video_id = lesson.published_video_id
        # Mark student's study plans for this course stale
        plans = db.scalars(
            select(StudyPlan).where(StudyPlan.student_id == student.id, StudyPlan.course_id == topic.course_id)
        ).all()
        for p in plans:
            p.stale = True

    sub.answers_json = answers
    sub.raw_score = raw_score
    sub.score = final_score
    sub.state = state
    sub.submitted_at = ts
    sub.idempotency_key = idempotency_key
    sub.recommended_video_id = recommended_video_id

    db.flush()
    return sub, False, breakdown
