"""Tests for authentication, lockout, CSRF, resource isolation, RBAC, and Bearer tokens."""

from __future__ import annotations

from fastapi.testclient import TestClient

from tests.conftest import login


def test_login_and_lockout(make_app):
    app = make_app("lockout")
    with TestClient(app) as c:
        assert c.post("/api/auth/login", json={"email": "alice@nila.edu", "password": "NilaDemo!2026"}).status_code == 200
        for _ in range(5):
            r = c.post("/api/auth/login", json={"email": "bob@nila.edu", "password": "wrong"})
            assert r.status_code == 401
        r6 = c.post("/api/auth/login", json={"email": "bob@nila.edu", "password": "NilaDemo!2026"})
        assert r6.status_code == 423


def test_csrf_required_on_mutations(app):
    with TestClient(app) as c:
        r = c.post("/api/auth/login", json={"email": "alice@nila.edu", "password": "NilaDemo!2026"})
        assert r.status_code == 200
        # Missing X-CSRF-Token
        bad = c.post("/api/courses/join", json={"join_code": "PY2026"})
        assert bad.status_code == 403


def test_resource_isolation_and_rbac(make_app):
    app = make_app("authz")
    with TestClient(app) as alice_c, TestClient(app) as bob_c, TestClient(app) as inst_c:
        login(alice_c, "alice@nila.edu")
        courses = alice_c.get("/api/courses").json()["items"]
        calc_id = next(c["id"] for c in courses if c["code"] == "MATH-101")
        assess_list = alice_c.get(f"/api/courses/{calc_id}/assessments").json()["items"]
        func_assess = next(a for a in assess_list if a["topic_title"] == "Functions")

        # Alice submits
        sub_res = alice_c.post(
            f"/api/assessments/{func_assess['id']}/submit",
            json={
                "answers": {
                    "q1": "Functions builds directly on its prerequisites",
                    "q2": 7,
                    "q3": 16,
                    "q4": 3,
                },
                "idempotency_key": "alice-sub-1",
            },
        )
        assert sub_res.status_code == 200
        sub_id = sub_res.json()["submission"]["id"]

        # Bob cannot view Alice's submission -> 404
        login(bob_c, "bob@nila.edu")
        assert bob_c.get(f"/api/submissions/{sub_id}").status_code == 404

        # Student cannot render -> 403
        lessons = bob_c.get("/api/lessons").json()["items"]
        assert bob_c.post(f"/api/lessons/{lessons[0]['id']}/render", json={}).status_code == 403

        # Instructor cannot inject fault -> 403
        login(inst_c, "teacher@nila.edu")
        r_inj = inst_c.post(
            f"/api/lessons/{lessons[0]['id']}/render",
            json={"inject_failure": {"step": "render_video", "mode": "once"}},
        )
        assert r_inj.status_code == 403


def test_bearer_api_token_auth(app):
    with TestClient(app) as c:
        login(c, "alice@nila.edu")
        tok_res = c.post("/api/auth/tokens", json={"label": "nila-plugin"})
        assert tok_res.status_code == 201
        raw_token = tok_res.json()["token"]

    with TestClient(app) as api_c:
        me = api_c.get("/api/auth/me", headers={"Authorization": f"Bearer {raw_token}"})
        assert me.status_code == 200
        assert me.json()["user"]["email"] == "alice@nila.edu"
