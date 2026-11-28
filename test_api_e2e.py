"""End-to-end API flow test: login -> join course -> feasible plan -> overload -> relax -> feasible."""

from __future__ import annotations

from fastapi.testclient import TestClient

from tests.conftest import login


def test_end_to_end_join_plan_overload_and_relax(make_app):
    app = make_app("e2e")
    with TestClient(app) as c:
        login(c, "bob@nila.edu")

        # Join Python Programming Basics by join code
        joined = c.post("/api/courses/join", json={"join_code": "PY2026"})
        assert joined.status_code == 200
        py_id = joined.json()["id"]

        # 1. Feasible plan under generous hours
        c.put(
            f"/api/planner/{py_id}/constraints",
            json={
                "daily_hours": {"mon": 3, "tue": 3, "wed": 3, "thu": 3, "fri": 3, "sat": 3, "sun": 2},
                "blackout_dates": [],
                "target_mastery": 0.8,
                "max_block_hours": 2.0,
            },
        )
        feasible_res = c.post(f"/api/planner/{py_id}/generate", json={})
        assert feasible_res.status_code == 200
        assert feasible_res.json()["status"] == "feasible"
        assert len(feasible_res.json()["blocks"]) > 0

        # 2. Overload constraints -> infeasible with relaxations
        c.put(
            f"/api/planner/{py_id}/constraints",
            json={
                "daily_hours": {"mon": 0.25, "tue": 0.25, "wed": 0.25, "thu": 0.25, "fri": 0.25, "sat": 0.25, "sun": 0},
                "blackout_dates": [],
                "target_mastery": 0.8,
                "max_block_hours": 1.0,
            },
        )
        infeasible_res = c.post(f"/api/planner/{py_id}/generate", json={})
        assert infeasible_res.status_code == 200
        infeasible_data = infeasible_res.json()
        assert infeasible_data["status"] == "infeasible"
        assert len(infeasible_data["relaxations"]) >= 1

        # 3. Apply first relaxation -> becomes feasible
        payload = infeasible_data["relaxations"][0]["apply_payload"]
        relaxed_res = c.post(f"/api/planner/{py_id}/apply-relaxation", json=payload)
        assert relaxed_res.status_code == 200
        assert relaxed_res.json()["status"] == "feasible"
