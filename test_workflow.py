"""Tests for assessment workflow transitions, idempotency, guards, late penalties, and mastery."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient

from app.models import Assessment
from app.services.workflow import compute_scores
from tests.conftest import login


def test_workflow_submit_idempotency_remediation_and_max_attempts(make_app):
    app = make_app("wf")
    with TestClient(app) as alice_c, TestClient(app) as bob_c:
        login(alice_c, "alice@nila.edu")
        courses = alice_c.get("/api/courses").json()["items"]
        calc_id = next(c["id"] for c in courses if c["code"] == "MATH-101")

        # Generate initial plan so we can verify failing marks it stale
        plan_res = alice_c.post(f"/api/planner/{calc_id}/generate", json={})
        assert plan_res.status_code == 200

        assessments = alice_c.get(f"/api/courses/{calc_id}/assessments").json()["items"]
        func_a = next(a for a in assessments if a["topic_title"] == "Functions")
        lim_a = next(a for a in assessments if a["topic_title"] == "Limits")

        # 1. Correct submission -> mastered & deduplicated on repeat key
        correct_ans = {
            "q1": "Functions builds directly on its prerequisites",
            "q2": 7,
            "q3": 16,
            "q4": 3,
        }
        r1 = alice_c.post(
            f"/api/assessments/{func_a['id']}/submit",
            json={"answers": correct_ans, "idempotency_key": "idem-func-1"},
        )
        assert r1.status_code == 200
        d1 = r1.json()
        assert d1["deduplicated"] is False
        assert d1["submission"]["state"] in ("passed", "mastered")
        assert d1["submission"]["score"] == 1.0

        r1_dup = alice_c.post(
            f"/api/assessments/{func_a['id']}/submit",
            json={"answers": correct_ans, "idempotency_key": "idem-func-1"},
        )
        assert r1_dup.status_code == 200
        assert r1_dup.json()["deduplicated"] is True
        assert r1_dup.json()["submission"]["id"] == d1["submission"]["id"]

        # 2. Wrong answers -> remediation_required and plan marked stale
        wrong_ans = {"q1": "Neither applies", "q2": 0, "q3": 0, "q4": 0}
        r2 = alice_c.post(
            f"/api/assessments/{lim_a['id']}/submit",
            json={"answers": wrong_ans, "idempotency_key": "idem-lim-1"},
        )
        assert r2.status_code == 200
        assert r2.json()["submission"]["state"] == "remediation_required"

        plan_after = alice_c.get(f"/api/planner/{calc_id}/plan").json()["plan"]
        assert plan_after["stale"] is True

        # 3. Exhaust max_attempts (3) -> 4th attempt rejected with 422
        assert (
            alice_c.post(
                f"/api/assessments/{lim_a['id']}/submit",
                json={"answers": wrong_ans, "idempotency_key": "idem-lim-2"},
            ).status_code
            == 200
        )
        assert (
            alice_c.post(
                f"/api/assessments/{lim_a['id']}/submit",
                json={"answers": wrong_ans, "idempotency_key": "idem-lim-3"},
            ).status_code
            == 200
        )
        r_over = alice_c.post(
            f"/api/assessments/{lim_a['id']}/submit",
            json={"answers": wrong_ans, "idempotency_key": "idem-lim-4"},
        )
        assert r_over.status_code == 422

        # 4. Bob lacks prerequisite mastery for Limits -> 422 guard
        login(bob_c, "bob@nila.edu")
        bob_try = bob_c.post(
            f"/api/assessments/{lim_a['id']}/submit",
            json={"answers": wrong_ans, "idempotency_key": "bob-lim-1"},
        )
        assert bob_try.status_code == 422


def test_late_penalty_calculation():
    due = datetime(2026, 12, 1, 12, 0, tzinfo=timezone.utc)
    a = Assessment(
        topic_id=1,
        title="Test",
        questions_json=[{"id": "q1", "type": "numeric", "answer": 5, "tolerance": 0.01}],
        due_at=due,
        late_penalty_per_day=0.1,
    )
    raw, final, _ = compute_scores(a, {"q1": 5}, due + timedelta(days=2))
    assert raw == 1.0
    assert final == 0.8

    # Capped at 50% minimum factor
    _, floored, _ = compute_scores(a, {"q1": 5}, due + timedelta(days=10))
    assert floored == 0.5
