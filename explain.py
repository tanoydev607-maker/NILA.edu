"""Human-readable explanations for A02 study plans and infeasibility reports."""

from __future__ import annotations

from datetime import date
from typing import TYPE_CHECKING, Any, Optional

if TYPE_CHECKING:
    from app.services.planner.solver import ScheduledBlock, TopicInput, ViolatedConstraint


def explain_plan(
    topics: list[TopicInput],
    edges: list[tuple[int, int]],
    req_hours: dict[int, float],
    adj_deadlines: dict[int, Optional[date]],
    blocks: list[ScheduledBlock],
) -> list[str]:
    by_id = {t.id: t for t in topics}
    reasons: list[str] = []

    # Prerequisite ordering explanations
    for tid, req_id in edges:
        if req_hours.get(tid, 0.0) > 0 and req_hours.get(req_id, 0.0) > 0:
            if tid in by_id and req_id in by_id:
                reasons.append(f"{by_id[req_id].title} scheduled before {by_id[tid].title} (prerequisite).")

    # Deadline & workload explanations
    seen_topics: set[int] = set()
    for b in blocks:
        if b.kind != "study" or b.topic_id in seen_topics:
            continue
        seen_topics.add(b.topic_id)
        t = by_id.get(b.topic_id)
        if not t:
            continue
        hrs = req_hours.get(t.id, 0.0)
        d_eff = adj_deadlines.get(t.id)
        if d_eff is not None:
            reasons.append(
                f"{t.title} prioritized: deadline {d_eff.isoformat()}, {hrs:.2f} h needed (weight {t.weight})."
            )
        else:
            reasons.append(f"{t.title}: {hrs:.2f} h allocated based on current mastery ({t.mastery:.0%}).")

    review_count = sum(1 for b in blocks if b.kind == "review")
    if review_count:
        reasons.append(f"Added {review_count} spaced-repetition review block(s) using spare capacity (+1/+3/+7d).")
    return reasons[:14]


def explain_infeasible(
    violations: list[ViolatedConstraint],
    relaxations: list[dict[str, Any]],
) -> list[str]:
    lines = [v.message for v in violations]
    if relaxations:
        lines.append(
            f"Found {len(relaxations)} verified minimal relaxation(s) to make this schedule feasible."
        )
    else:
        lines.append("No automatic single-dimension relaxation resolved all constraints; adjust multiple settings.")
    return lines
