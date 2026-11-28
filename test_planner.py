"""Tests for the A02 deterministic study planner."""

from __future__ import annotations

from datetime import date, timedelta

import pytest

from app.services.planner import ConstraintsInput, CycleError, TopicInput, solve_plan, validate_dag


def _daily(hours: float) -> dict[str, float]:
    return {d: hours for d in ("mon", "tue", "wed", "thu", "fri", "sat", "sun")}


def test_feasible_plan_respects_prereqs_edf_and_reviews():
    start = date(2026, 12, 1)
    topics = [
        TopicInput(id=1, title="Functions", base_hours=2.0, weight=3, optional=False, order=1, mastery=0.0, due_date=start + timedelta(days=5)),
        TopicInput(id=2, title="Limits", base_hours=2.0, weight=4, optional=False, order=2, mastery=0.0, due_date=start + timedelta(days=3)),
        TopicInput(id=3, title="Elective", base_hours=1.0, weight=1, optional=True, order=3, mastery=0.0, due_date=start + timedelta(days=10)),
    ]
    # Limits depends on Functions -> Functions gets adjusted deadline day+3 too, and must finish before Limits
    edges = [(2, 1)]
    constraints = ConstraintsInput(
        start_date=start,
        daily_hours=_daily(2.0),
        blackout_dates=set(),
        target_mastery=0.8,
        max_block_hours=2.0,
    )

    res = solve_plan(topics, edges, constraints)
    assert res.status == "feasible"
    assert res.adjusted_deadlines[1] == start + timedelta(days=3)

    study_blocks = [b for b in res.blocks if b.kind == "study"]
    last_func = max(b.date for b in study_blocks if b.topic_id == 1)
    first_lim = min(b.date for b in study_blocks if b.topic_id == 2)
    assert last_func <= first_lim

    # Ensure total study hours per topic match required hours
    for tid, req_h in res.topic_hours.items():
        scheduled = round(sum(b.hours for b in study_blocks if b.topic_id == tid), 2)
        assert scheduled == req_h

    # Ensure spaced reviews exist and never overflow daily capacity
    reviews = [b for b in res.blocks if b.kind == "review"]
    assert len(reviews) > 0
    by_day: dict[date, float] = {}
    for b in res.blocks:
        by_day[b.date] = round(by_day.get(b.date, 0.0) + b.hours, 2)
    assert all(h <= 2.0 + 1e-6 for h in by_day.values())


def test_infeasible_plan_returns_verified_relaxations():
    start = date(2026, 12, 1)
    topics = [
        TopicInput(id=1, title="Algebra", base_hours=4.0, weight=5, optional=False, order=1, mastery=0.0, due_date=start + timedelta(days=1)),
        TopicInput(id=2, title="Calculus", base_hours=4.0, weight=4, optional=False, order=2, mastery=0.0, due_date=start + timedelta(days=2)),
        TopicInput(id=3, title="Bonus Topic", base_hours=2.0, weight=1, optional=True, order=3, mastery=0.0, due_date=start + timedelta(days=2)),
    ]
    edges = [(2, 1)]
    # Only 2 hours/day across 3 days = 6h available, 10h needed
    constraints = ConstraintsInput(
        start_date=start,
        daily_hours=_daily(2.0),
        blackout_dates=set(),
        target_mastery=0.8,
        max_block_hours=2.0,
    )

    res = solve_plan(topics, edges, constraints)
    assert res.status == "infeasible"
    assert len(res.violated_constraints) >= 1
    assert len(res.relaxations) >= 2

    # Re-verify every returned relaxation actually produces a feasible plan
    for rel in res.relaxations:
        payload = rel["apply_payload"]
        kind = payload["kind"]
        t_mod = topics
        c_mod = constraints
        if kind == "extra_daily_hours":
            delta = payload["delta_hours"]
            c_mod = ConstraintsInput(
                start_date=start,
                daily_hours={k: v + delta for k, v in constraints.daily_hours.items()},
                blackout_dates=set(),
                target_mastery=constraints.target_mastery,
                max_block_hours=constraints.max_block_hours,
            )
        elif kind == "extend_deadlines":
            extra = payload["extra_days"]
            t_mod = [
                TopicInput(
                    id=t.id,
                    title=t.title,
                    base_hours=t.base_hours,
                    weight=t.weight,
                    optional=t.optional,
                    order=t.order,
                    mastery=t.mastery,
                    due_date=(t.due_date + timedelta(days=extra)) if t.due_date else None,
                )
                for t in topics
            ]
        elif kind == "lower_target_mastery":
            c_mod = ConstraintsInput(
                start_date=start,
                daily_hours=constraints.daily_hours,
                blackout_dates=set(),
                target_mastery=constraints.target_mastery,
                max_block_hours=constraints.max_block_hours,
                topic_target_overrides={int(k): v for k, v in payload["topic_target_overrides"].items()},
            )
        elif kind == "drop_optional_topics":
            c_mod = ConstraintsInput(
                start_date=start,
                daily_hours=constraints.daily_hours,
                blackout_dates=set(),
                target_mastery=constraints.target_mastery,
                max_block_hours=constraints.max_block_hours,
                dropped_topic_ids=set(payload["dropped_topic_ids"]),
            )
        verified = solve_plan(t_mod, edges, c_mod, include_relaxations=False)
        assert verified.status == "feasible", f"Relaxation {kind} failed re-verification"


def test_cycle_detection():
    with pytest.raises(CycleError) as exc_info:
        validate_dag([1, 2, 3], [(2, 1), (3, 2), (1, 3)])
    assert len(exc_info.value.cycle_path) >= 3

    res = solve_plan(
        [
            TopicInput(id=1, title="A", base_hours=1.0, weight=3, optional=False, order=1, mastery=0.0),
            TopicInput(id=2, title="B", base_hours=1.0, weight=3, optional=False, order=2, mastery=0.0),
        ],
        [(2, 1), (1, 2)],
        ConstraintsInput(start_date=date(2026, 12, 1), daily_hours=_daily(2.0)),
    )
    assert res.status == "infeasible"
    assert res.violated_constraints[0].code == "prerequisite_cycle"


def test_edge_cases_empty_zero_mastered_past_deadline():
    start = date(2026, 12, 1)

    # Empty course
    empty_res = solve_plan([], [], ConstraintsInput(start_date=start, daily_hours=_daily(2.0)))
    assert empty_res.status == "feasible"
    assert empty_res.blocks == []

    # All mastered
    mastered_res = solve_plan(
        [TopicInput(id=1, title="Done", base_hours=3.0, weight=3, optional=False, order=1, mastery=0.9)],
        [],
        ConstraintsInput(start_date=start, daily_hours=_daily(2.0), target_mastery=0.8),
    )
    assert mastered_res.status == "feasible"
    assert mastered_res.topic_hours[1] == 0.0

    # Zero capacity
    zero_res = solve_plan(
        [TopicInput(id=1, title="Todo", base_hours=3.0, weight=3, optional=False, order=1, mastery=0.0)],
        [],
        ConstraintsInput(start_date=start, daily_hours=_daily(0.0)),
    )
    assert zero_res.status == "infeasible"
    assert zero_res.violated_constraints[0].code == "zero_capacity"

    # Past deadline
    past_res = solve_plan(
        [TopicInput(id=1, title="Late", base_hours=2.0, weight=3, optional=False, order=1, mastery=0.0, due_date=start - timedelta(days=1))],
        [],
        ConstraintsInput(start_date=start, daily_hours=_daily(2.0)),
    )
    assert past_res.status == "infeasible"
    assert any(v.code == "past_deadline" for v in past_res.violated_constraints)
