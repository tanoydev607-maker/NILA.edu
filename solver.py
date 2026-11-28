"""Deterministic precedence-adjusted EDF study planner."""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Literal, Optional

from app.services.planner.explain import explain_infeasible, explain_plan
from app.services.planner.graph import CycleError, topological_order, validate_dag

WEEKDAY_NAMES = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")


@dataclass(frozen=True)
class TopicInput:
    id: int
    title: str
    base_hours: float
    weight: int
    optional: bool
    order: int
    mastery: float
    due_date: Optional[date] = None


@dataclass(frozen=True)
class ConstraintsInput:
    start_date: date
    daily_hours: dict[str, float]
    blackout_dates: set[date] = field(default_factory=set)
    target_mastery: float = 0.8
    max_block_hours: float = 2.0
    topic_target_overrides: dict[int, float] = field(default_factory=dict)
    dropped_topic_ids: set[int] = field(default_factory=set)


@dataclass(frozen=True)
class ViolatedConstraint:
    code: str
    deadline: Optional[date]
    required_hours: float
    available_hours: float
    shortfall_hours: float
    topic_ids: list[int]
    topic_titles: list[str]
    message: str


@dataclass(frozen=True)
class ScheduledBlock:
    date: date
    topic_id: int
    topic_title: str
    hours: float
    kind: Literal["study", "review"]
    reason: str


@dataclass
class PlanResult:
    status: Literal["feasible", "infeasible"]
    blocks: list[ScheduledBlock]
    violated_constraints: list[ViolatedConstraint]
    relaxations: list[dict]
    summary: dict
    explanation: list[str]
    topic_hours: dict[int, float]
    adjusted_deadlines: dict[int, Optional[date]]


def round_quarter_up(hours: float) -> float:
    if hours <= 1e-9:
        return 0.0
    return math.ceil(hours * 4.0 - 1e-9) / 4.0


def normalize_daily_hours(raw: dict[str, float]) -> dict[int, float]:
    out = {i: 0.0 for i in range(7)}
    for k, v in raw.items():
        val = max(0.0, float(v))
        kl = str(k).strip().lower()
        if kl in WEEKDAY_NAMES:
            out[WEEKDAY_NAMES.index(kl)] = val
        elif kl.isdigit() and 0 <= int(kl) <= 6:
            out[int(kl)] = val
    return out


def day_capacity(day: date, weekday_cap: dict[int, float], blackouts: set[date]) -> float:
    if day in blackouts:
        return 0.0
    return weekday_cap.get(day.weekday(), 0.0)


def cumulative_capacity(
    start_date: date,
    end_date: date,
    weekday_cap: dict[int, float],
    blackouts: set[date],
) -> float:
    if end_date < start_date:
        return 0.0
    total = 0.0
    cur = start_date
    while cur <= end_date:
        total += day_capacity(cur, weekday_cap, blackouts)
        cur += timedelta(days=1)
    return round(total, 4)


def compute_topic_hours(topics: list[TopicInput], constraints: ConstraintsInput) -> dict[int, float]:
    hours: dict[int, float] = {}
    for t in topics:
        if t.id in constraints.dropped_topic_ids:
            hours[t.id] = 0.0
            continue
        target = constraints.topic_target_overrides.get(t.id, constraints.target_mastery)
        if target <= 0.0 or t.mastery >= target or t.base_hours <= 0.0:
            hours[t.id] = 0.0
        else:
            raw = t.base_hours * max(0.0, target - t.mastery) / target
            hours[t.id] = round_quarter_up(raw)
    return hours


def compute_adjusted_deadlines(
    topics: list[TopicInput],
    edges: list[tuple[int, int]],
    topo_ids: list[int],
) -> dict[int, Optional[date]]:
    by_id = {t.id: t for t in topics}
    succs: dict[int, list[int]] = {t.id: [] for t in topics}
    for tid, req_id in edges:
        if tid in succs and req_id in succs:
            succs[req_id].append(tid)

    adj_d: dict[int, Optional[date]] = {t.id: t.due_date for t in topics}
    for tid in reversed(topo_ids):
        candidates = [adj_d[tid]] if adj_d[tid] is not None else []
        for s in succs.get(tid, []):
            if adj_d.get(s) is not None:
                candidates.append(adj_d[s])
        adj_d[tid] = min(candidates) if candidates else None
    return adj_d


def evaluate_feasibility(
    topics: list[TopicInput],
    edges: list[tuple[int, int]],
    constraints: ConstraintsInput,
    topo_ids: list[int],
) -> tuple[bool, list[ViolatedConstraint], dict[int, float], dict[int, Optional[date]]]:
    topic_by_id = {t.id: t for t in topics}
    req_hours = compute_topic_hours(topics, constraints)
    adj_deadlines = compute_adjusted_deadlines(topics, edges, topo_ids)
    weekday_cap = normalize_daily_hours(constraints.daily_hours)

    active_ids = [tid for tid in topo_ids if req_hours.get(tid, 0.0) > 0.0]
    total_needed = round(sum(req_hours[tid] for tid in active_ids), 4)
    if total_needed <= 0.0:
        return True, [], req_hours, adj_deadlines

    weekly_cap = sum(weekday_cap.values())
    violations: list[ViolatedConstraint] = []

    if weekly_cap <= 1e-9:
        violations.append(
            ViolatedConstraint(
                code="zero_capacity",
                deadline=None,
                required_hours=total_needed,
                available_hours=0.0,
                shortfall_hours=total_needed,
                topic_ids=active_ids,
                topic_titles=[topic_by_id[i].title for i in active_ids],
                message=f"Weekly study capacity is 0 hours, but {total_needed:.2f} hours are required.",
            )
        )
        return False, violations, req_hours, adj_deadlines

    # Check deadlines already in the past
    past_ids = [
        tid
        for tid in active_ids
        if adj_deadlines[tid] is not None and adj_deadlines[tid] < constraints.start_date
    ]
    if past_ids:
        earliest_past = min(adj_deadlines[tid] for tid in past_ids if adj_deadlines[tid] is not None)
        past_needed = round(sum(req_hours[tid] for tid in past_ids), 4)
        violations.append(
            ViolatedConstraint(
                code="past_deadline",
                deadline=earliest_past,
                required_hours=past_needed,
                available_hours=0.0,
                shortfall_hours=past_needed,
                topic_ids=past_ids,
                topic_titles=[topic_by_id[i].title for i in past_ids],
                message=(
                    f"Deadline {earliest_past.isoformat()} has already passed for "
                    f"{', '.join(topic_by_id[i].title for i in past_ids)} ({past_needed:.2f} h needed)."
                ),
            )
        )

    # Check every distinct adjusted deadline >= start_date
    distinct_deadlines = sorted(
        {
            adj_deadlines[tid]
            for tid in active_ids
            if adj_deadlines[tid] is not None and adj_deadlines[tid] >= constraints.start_date
        }
    )
    for d in distinct_deadlines:
        subset = [tid for tid in active_ids if adj_deadlines[tid] is not None and adj_deadlines[tid] <= d]
        needed = round(sum(req_hours[tid] for tid in subset), 4)
        avail = cumulative_capacity(constraints.start_date, d, weekday_cap, constraints.blackout_dates)
        if needed > avail + 1e-6:
            shortfall = round(needed - avail, 4)
            pulled = [
                topic_by_id[tid].title
                for tid in subset
                if topic_by_id[tid].due_date is None or adj_deadlines[tid] < topic_by_id[tid].due_date
            ]
            pulled_note = (
                f" (includes prerequisites pulled earlier by dependents: {', '.join(pulled)})" if pulled else ""
            )
            violations.append(
                ViolatedConstraint(
                    code="deadline_overload",
                    deadline=d,
                    required_hours=needed,
                    available_hours=avail,
                    shortfall_hours=shortfall,
                    topic_ids=subset,
                    topic_titles=[topic_by_id[i].title for i in subset],
                    message=(
                        f"By {d.isoformat()}, {needed:.2f} h are required but only {avail:.2f} h are available "
                        f"(short by {shortfall:.2f} h){pulled_note}."
                    ),
                )
            )

    return len(violations) == 0, violations, req_hours, adj_deadlines


def solve_plan(
    topics: list[TopicInput],
    edges: list[tuple[int, int]],
    constraints: ConstraintsInput,
    include_relaxations: bool = True,
) -> PlanResult:
    """Solve or diagnose infeasibility for a student's course study plan."""
    if not topics:
        return PlanResult(
            status="feasible",
            blocks=[],
            violated_constraints=[],
            relaxations=[],
            summary={"total_study_hours": 0.0, "total_review_hours": 0.0, "topic_count": 0},
            explanation=["This course has no topics yet."],
            topic_hours={},
            adjusted_deadlines={},
        )

    topic_by_id = {t.id: t for t in topics}
    order_hint = {t.id: t.order for t in topics}

    try:
        validate_dag([t.id for t in topics], edges)
        topo_ids = topological_order([t.id for t in topics], edges, order_hint=order_hint)
    except CycleError as exc:
        cycle_titles = [topic_by_id[tid].title for tid in exc.cycle_path if tid in topic_by_id]
        vc = ViolatedConstraint(
            code="prerequisite_cycle",
            deadline=None,
            required_hours=0.0,
            available_hours=0.0,
            shortfall_hours=0.0,
            topic_ids=exc.cycle_path,
            topic_titles=cycle_titles,
            message=f"Prerequisite cycle detected: {' -> '.join(cycle_titles or map(str, exc.cycle_path))}.",
        )
        return PlanResult(
            status="infeasible",
            blocks=[],
            violated_constraints=[vc],
            relaxations=[],
            summary={"total_study_hours": 0.0, "total_review_hours": 0.0, "topic_count": len(topics)},
            explanation=[vc.message],
            topic_hours={},
            adjusted_deadlines={},
        )

    feasible, violations, req_hours, adj_deadlines = evaluate_feasibility(
        topics, edges, constraints, topo_ids
    )

    if not feasible:
        relaxations: list[dict] = []
        if include_relaxations:
            from app.services.planner.relax import compute_relaxations

            relaxations = compute_relaxations(topics, edges, constraints, topo_ids, violations)
        return PlanResult(
            status="infeasible",
            blocks=[],
            violated_constraints=violations,
            relaxations=relaxations,
            summary={
                "total_study_hours": round(sum(req_hours.values()), 2),
                "total_review_hours": 0.0,
                "topic_count": len(topics),
                "violation_count": len(violations),
            },
            explanation=explain_infeasible(violations, relaxations),
            topic_hours=req_hours,
            adjusted_deadlines=adj_deadlines,
        )

    active_ids = [tid for tid in topo_ids if req_hours.get(tid, 0.0) > 0.0]
    if not active_ids:
        return PlanResult(
            status="feasible",
            blocks=[],
            violated_constraints=[],
            relaxations=[],
            summary={"total_study_hours": 0.0, "total_review_hours": 0.0, "topic_count": len(topics)},
            explanation=["All topics already meet or exceed your target mastery."],
            topic_hours=req_hours,
            adjusted_deadlines=adj_deadlines,
        )

    # Precedence-adjusted EDF list scheduling
    reqs_by_topic: dict[int, set[int]] = {t.id: set() for t in topics}
    for tid, req_id in edges:
        if tid in reqs_by_topic and req_id in reqs_by_topic and req_id not in constraints.dropped_topic_ids:
            reqs_by_topic[tid].add(req_id)

    remaining = {tid: req_hours[tid] for tid in active_ids}
    weekday_cap = normalize_daily_hours(constraints.daily_hours)
    max_block = max(0.25, float(constraints.max_block_hours))

    blocks: list[ScheduledBlock] = []
    daily_remaining_cap: dict[date, float] = {}
    last_study_day: dict[int, date] = {}
    cur_day = constraints.start_date
    horizon_days = 365

    for _ in range(horizon_days):
        if all(v <= 1e-6 for v in remaining.values()):
            break
        cap = day_capacity(cur_day, weekday_cap, constraints.blackout_dates)
        daily_remaining_cap[cur_day] = cap
        last_picked_today: Optional[int] = None

        while cap > 1e-6:
            ready = [
                tid
                for tid in active_ids
                if remaining[tid] > 1e-6
                and all(remaining.get(p, 0.0) <= 1e-6 for p in reqs_by_topic.get(tid, set()))
            ]
            if not ready:
                break

            # Prefer variety on the same day if multiple topics are ready, while keeping EDF priority
            def sort_key(tid: int):
                d_eff = adj_deadlines[tid] or date.max
                t_obj = topic_by_id[tid]
                same_penalty = 1 if (tid == last_picked_today and len(ready) > 1) else 0
                return (d_eff, same_penalty, -t_obj.weight, t_obj.order, tid)

            ready.sort(key=sort_key)
            chosen = ready[0]
            alloc = min(cap, remaining[chosen], max_block)
            alloc = round(alloc * 4.0) / 4.0
            if alloc <= 1e-6:
                break

            t_obj = topic_by_id[chosen]
            d_eff = adj_deadlines[chosen]
            prereq_titles = [topic_by_id[p].title for p in reqs_by_topic.get(chosen, set()) if p in req_hours]
            if d_eff is not None:
                reason = f"EDF priority: deadline {d_eff.isoformat()}, weight {t_obj.weight}"
            elif prereq_titles:
                reason = f"Unlocked after prerequisites ({', '.join(prereq_titles)})"
            else:
                reason = f"Weight {t_obj.weight}, {remaining[chosen]:.2f} h remaining"

            blocks.append(
                ScheduledBlock(
                    date=cur_day,
                    topic_id=chosen,
                    topic_title=t_obj.title,
                    hours=alloc,
                    kind="study",
                    reason=reason,
                )
            )
            remaining[chosen] = round(remaining[chosen] - alloc, 4)
            cap = round(cap - alloc, 4)
            daily_remaining_cap[cur_day] = cap
            last_study_day[chosen] = cur_day
            last_picked_today = chosen

        cur_day += timedelta(days=1)

    # Spaced review sessions (+1, +3, +7 days) using spare capacity only
    last_planned_day = cur_day
    for tid in active_ids:
        end_d = last_study_day.get(tid)
        if end_d is None:
            continue
        t_obj = topic_by_id[tid]
        for offset in (1, 3, 7):
            rev_day = end_d + timedelta(days=offset)
            if rev_day < constraints.start_date:
                continue
            if rev_day not in daily_remaining_cap:
                daily_remaining_cap[rev_day] = day_capacity(rev_day, weekday_cap, constraints.blackout_dates)
            spare = daily_remaining_cap[rev_day]
            if spare >= 0.25 - 1e-6:
                blocks.append(
                    ScheduledBlock(
                        date=rev_day,
                        topic_id=tid,
                        topic_title=t_obj.title,
                        hours=0.25,
                        kind="review",
                        reason=f"Spaced repetition +{offset}d review after finishing {t_obj.title}",
                    )
                )
                daily_remaining_cap[rev_day] = round(spare - 0.25, 4)
                if rev_day > last_planned_day:
                    last_planned_day = rev_day

    blocks.sort(key=lambda b: (b.date, 0 if b.kind == "study" else 1, b.topic_id))
    total_study = round(sum(b.hours for b in blocks if b.kind == "study"), 2)
    total_review = round(sum(b.hours for b in blocks if b.kind == "review"), 2)

    explanation = explain_plan(topics, edges, req_hours, adj_deadlines, blocks)
    return PlanResult(
        status="feasible",
        blocks=blocks,
        violated_constraints=[],
        relaxations=[],
        summary={
            "total_study_hours": total_study,
            "total_review_hours": total_review,
            "topic_count": len(topics),
            "scheduled_topics": len(active_ids),
            "days_spanned": len({b.date for b in blocks}),
        },
        explanation=explanation,
        topic_hours=req_hours,
        adjusted_deadlines=adj_deadlines,
    )
