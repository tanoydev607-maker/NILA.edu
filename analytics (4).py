"""Dynamic aggregations and cohort analytics (M05)."""

from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timedelta, timezone
from typing import Any, Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Assessment, Course, Enrollment, Mastery, Submission, Topic, User


def compute_course_analytics(db: Session, course: Course) -> dict[str, Any]:
    topics = db.scalars(select(Topic).where(Topic.course_id == course.id).order_by(Topic.order, Topic.id)).all()
    topic_ids = [t.id for t in topics]

    enrolled_users = db.scalars(
        select(User)
        .join(Enrollment, Enrollment.user_id == User.id)
        .where(Enrollment.course_id == course.id)
        .order_by(User.name)
    ).all()

    assessments = (
        db.scalars(select(Assessment).where(Assessment.topic_id.in_(topic_ids))).all() if topic_ids else []
    )
    assessment_ids = [a.id for a in assessments]
    assessment_by_id = {a.id: a for a in assessments}

    submissions = (
        db.scalars(
            select(Submission)
            .where(Submission.assessment_id.in_(assessment_ids), Submission.submitted_at.is_not(None))
            .order_by(Submission.submitted_at)
        ).all()
        if assessment_ids
        else []
    )

    masteries = (
        db.scalars(select(Mastery).where(Mastery.topic_id.in_(topic_ids))).all() if topic_ids else []
    )

    mastery_by_topic: dict[int, list[float]] = defaultdict(list)
    mastery_by_student: dict[int, list[float]] = defaultdict(list)
    for m in masteries:
        mastery_by_topic[m.topic_id].append(m.value)
        mastery_by_student[m.student_id].append(m.value)

    subs_by_topic: dict[int, list[Submission]] = defaultdict(list)
    subs_by_student: dict[int, list[Submission]] = defaultdict(list)
    for s in submissions:
        a = assessment_by_id.get(s.assessment_id)
        if a:
            subs_by_topic[a.topic_id].append(s)
        subs_by_student[s.student_id].append(s)

    topic_difficulty = []
    for t in topics:
        t_subs = subs_by_topic.get(t.id, [])
        scores = [s.score for s in t_subs if s.score is not None]
        fails = [s for s in t_subs if s.state == "remediation_required"]
        m_vals = mastery_by_topic.get(t.id, [])
        topic_difficulty.append(
            {
                "topic_id": t.id,
                "title": t.title,
                "attempts": len(t_subs),
                "mean_score": round(sum(scores) / len(scores), 4) if scores else None,
                "fail_rate": round(len(fails) / len(t_subs), 4) if t_subs else 0.0,
                "avg_mastery": round(sum(m_vals) / len(m_vals), 4) if m_vals else 0.0,
            }
        )

    student_progress = []
    passed_topic_counts: list[float] = []
    for u in enrolled_users:
        u_subs = subs_by_student.get(u.id, [])
        passed_topics = {
            assessment_by_id[s.assessment_id].topic_id
            for s in u_subs
            if s.state in ("passed", "mastered") and s.assessment_id in assessment_by_id
        }
        u_mastery = mastery_by_student.get(u.id, [])
        avg_m = round(sum(u_mastery) / len(topics), 4) if topics else 0.0
        comp_rate = round(len(passed_topics) / len(topics), 4) if topics else 0.0
        passed_topic_counts.append(comp_rate)
        student_progress.append(
            {
                "student_id": u.id,
                "name": u.name,
                "email": u.email,
                "avg_mastery": avg_m,
                "completed_topics": len(passed_topics),
                "total_topics": len(topics),
                "completion_rate": comp_rate,
                "submissions_count": len(u_subs),
            }
        )

    all_mastery_avg = (
        round(sum(s["avg_mastery"] for s in student_progress) / len(student_progress), 4)
        if student_progress
        else 0.0
    )
    overall_completion = (
        round(sum(passed_topic_counts) / len(passed_topic_counts), 4) if passed_topic_counts else 0.0
    )

    # Weekly activity over last 8 weeks
    now = datetime.now(timezone.utc)
    week_buckets: dict[str, dict[str, Any]] = {}
    for w in range(7, -1, -1):
        wk_start = (now - timedelta(days=now.weekday()) - timedelta(weeks=w)).date()
        key = wk_start.isoformat()
        week_buckets[key] = {"week_start": key, "submissions": 0, "passed": 0}

    for s in submissions:
        ts = s.submitted_at
        if ts is None:
            continue
        if ts.tzinfo is None:
            ts = ts.replace(tzinfo=timezone.utc)
        wk_start = (ts - timedelta(days=ts.weekday())).date().isoformat()
        if wk_start in week_buckets:
            week_buckets[wk_start]["submissions"] += 1
            if s.state in ("passed", "mastered"):
                week_buckets[wk_start]["passed"] += 1

    return {
        "course_id": course.id,
        "course_title": course.title,
        "enrolled_count": len(enrolled_users),
        "topic_count": len(topics),
        "avg_mastery": all_mastery_avg,
        "completion_rate": overall_completion,
        "topic_difficulty": topic_difficulty,
        "student_progress": student_progress,
        "weekly_activity": list(week_buckets.values()),
    }
