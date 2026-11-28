"""Minimal verified constraint relaxations for infeasible study plans."""

from __future__ import annotations

from dataclasses import replace
from datetime import timedelta
from typing import Any

from app.services.planner.solver import (
    WEEKDAY_NAMES,
    ConstraintsInput,
    TopicInput,
    ViolatedConstraint,
    evaluate_feasibility,
)


def _is_feasible(
    topics: list[TopicInput],
    edges: list[tuple[int, int]],
    constraints: ConstraintsInput,
    topo_ids: list[int],
) -> bool:
    ok, _, _, _ = evaluate_feasibility(topics, edges, constraints, topo_ids)
    return ok


def _relax_extra_daily_hours(
    topics: list[TopicInput],
    edges: list[tuple[int, int]],
    constraints: ConstraintsInput,
    topo_ids: list[int],
) -> dict[str, Any] | None:
    # Cannot fix a past deadline solely by adding daily hours
    base_keys = list(constraints.daily_hours.keys()) or list(WEEKDAY_NAMES)

    def with_delta(delta: float) -> ConstraintsInput:
        updated = dict(constraints.daily_hours)
        if not updated:
            updated = {d: delta for d in WEEKDAY_NAMES}
        else:
            for k in base_keys:
                updated[k] = round(float(updated.get(k, 0.0)) + delta, 2)
        return replace(constraints, daily_hours=updated)

    lo, hi = 1, 96  # units of 0.25h -> up to +24h/day
    if not _is_feasible(topics, edges, with_delta(hi * 0.25), topo_ids):
        return None
    while lo < hi:
        mid = (lo + hi) // 2
        if _is_feasible(topics, edges, with_delta(mid * 0.25), topo_ids):
            hi = mid
        else:
            lo = mid + 1
    delta = round(lo * 0.25, 2)
    cand = with_delta(delta)
    if not _is_feasible(topics, edges, cand, topo_ids):
        return None
    return {
        "kind": "extra_daily_hours",
        "title": f"Add +{delta:.2f} h/day of study time",
        "description": f"Increases your daily study availability by {delta:.2f} hours on every non-blackout day.",
        "delta": delta,
        "apply_payload": {"kind": "extra_daily_hours", "delta_hours": delta},
    }


def _relax_extend_deadlines(
    topics: list[TopicInput],
    edges: list[tuple[int, int]],
    constraints: ConstraintsInput,
    topo_ids: list[int],
) -> dict[str, Any] | None:
    if not any(t.due_date is not None for t in topics):
        return None

    def with_days(extra_days: int) -> list[TopicInput]:
        out: list[TopicInput] = []
        for t in topics:
            if t.due_date is None:
                out.append(t)
            else:
                shifted = max(t.due_date, constraints.start_date) + timedelta(days=extra_days)
                if t.due_date >= constraints.start_date:
                    shifted = t.due_date + timedelta(days=extra_days)
                out.append(replace(t, due_date=shifted))
        return out

    lo, hi = 1, 180
    if not _is_feasible(with_days(hi), edges, constraints, topo_ids):
        return None
    while lo < hi:
        mid = (lo + hi) // 2
        if _is_feasible(with_days(mid), edges, constraints, topo_ids):
            hi = mid
        else:
            lo = mid + 1
    if not _is_feasible(with_days(lo), edges, constraints, topo_ids):
        return None
    return {
        "kind": "extend_deadlines",
        "title": f"Extend deadlines by +{lo} day{'s' if lo != 1 else ''}",
        "description": f"Shifts assessment deadlines forward by {lo} day{'s' if lo != 1 else ''} to fit current capacity.",
        "delta": lo,
        "apply_payload": {"kind": "extend_deadlines", "extra_days": lo},
    }


def _relax_lower_target_mastery(
    topics: list[TopicInput],
    edges: list[tuple[int, int]],
    constraints: ConstraintsInput,
    topo_ids: list[int],
) -> dict[str, Any] | None:
    # Greedily lower target mastery on lowest weight-per-hour topics first
    candidates = sorted(
        [t for t in topics if t.base_hours > 0],
        key=lambda t: (t.weight / max(0.25, t.base_hours), t.weight, -t.base_hours, t.id),
    )
    overrides = dict(constraints.topic_target_overrides)
    floor = 0.35
    step = 0.05
    changed_titles: list[str] = []

    for t in candidates:
        cur_target = overrides.get(t.id, constraints.target_mastery)
        while cur_target - step >= floor - 1e-9:
            cur_target = round(cur_target - step, 2)
            overrides[t.id] = cur_target
            if t.title not in changed_titles:
                changed_titles.append(t.title)
            cand = replace(constraints, topic_target_overrides=dict(overrides))
            if _is_feasible(topics, edges, cand, topo_ids):
                return {
                    "kind": "lower_target_mastery",
                    "title": f"Lower target mastery on {len(overrides)} low-weight topic(s)",
                    "description": (
                        f"Reduces mastery target (down to {min(overrides.values()):.0%}) on "
                        f"{', '.join(changed_titles[:4])}{'...' if len(changed_titles) > 4 else ''}."
                    ),
                    "delta": len(overrides),
                    "apply_payload": {"kind": "lower_target_mastery", "topic_target_overrides": overrides},
                }
    return None


def _relax_drop_optional_topics(
    topics: list[TopicInput],
    edges: list[tuple[int, int]],
    constraints: ConstraintsInput,
    topo_ids: list[int],
) -> dict[str, Any] | None:
    # Cannot drop an optional topic if a non-optional active topic depends on it
    dependents_of: dict[int, set[int]] = {}
    for tid, req_id in edges:
        dependents_of.setdefault(req_id, set()).add(tid)
    by_id = {t.id: t for t in topics}

    optional_candidates = sorted(
        [
            t
            for t in topics
            if t.optional
            and t.id not in constraints.dropped_topic_ids
            and all(by_id[d].optional for d in dependents_of.get(t.id, set()) if d in by_id)
        ],
        key=lambda t: (t.weight / max(0.25, t.base_hours), t.weight, t.id),
    )
    if not optional_candidates:
        return None

    dropped = set(constraints.dropped_topic_ids)
    dropped_titles: list[str] = []
    for t in optional_candidates:
        dropped.add(t.id)
        dropped_titles.append(t.title)
        cand = replace(constraints, dropped_topic_ids=set(dropped))
        if _is_feasible(topics, edges, cand, topo_ids):
            return {
                "kind": "drop_optional_topics",
                "title": f"Defer {len(dropped)} optional topic(s)",
                "description": f"Temporarily defers optional topic(s): {', '.join(dropped_titles)}.",
                "delta": len(dropped),
                "apply_payload": {"kind": "drop_optional_topics", "dropped_topic_ids": sorted(dropped)},
            }
    return None


def compute_relaxations(
    topics: list[TopicInput],
    edges: list[tuple[int, int]],
    constraints: ConstraintsInput,
    topo_ids: list[int],
    _violations: list[ViolatedConstraint],
) -> list[dict[str, Any]]:
    """Compute and verify minimal relaxations, ranked by minimal disruption."""
    results: list[dict[str, Any]] = []
    for builder in (
        _relax_drop_optional_topics,
        _relax_extra_daily_hours,
        _relax_extend_deadlines,
        _relax_lower_target_mastery,
    ):
        item = builder(topics, edges, constraints, topo_ids)
        if item is not None:
            results.append(item)
    return results
