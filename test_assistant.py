"""Tests for the ChatGPT-style assistant chat API, bundled seed video, and Vercel ASGI entrypoint."""

from __future__ import annotations

import importlib
import sys
from pathlib import Path

from fastapi.testclient import TestClient

from tests.conftest import login


def test_assistant_chat_intents_and_seeded_video(app):
    with TestClient(app) as c:
        login(c, "alice@nila.edu")

        # 1. Default overview
        r0 = c.post("/api/assistant/chat", json={"message": "hello"})
        assert r0.status_code == 200
        assert "Calculus Foundations" in r0.json()["reply"]

        # 2. Study plan widget
        r1 = c.post("/api/assistant/chat", json={"message": "Generate my study plan"})
        assert r1.status_code == 200
        assert r1.json()["widget"] == "plan"
        assert r1.json()["data"]["status"] == "feasible"

        # 3. Overload test widget
        r2 = c.post("/api/assistant/chat", json={"message": "Test overloaded schedule"})
        assert r2.status_code == 200
        assert r2.json()["widget"] == "plan"
        assert r2.json()["data"]["status"] == "infeasible"
        assert len(r2.json()["data"]["relaxations"]) >= 1

        # 4. Bundled Functions ManimGL video widget + live stream
        r3 = c.post("/api/assistant/chat", json={"message": "Watch Functions Manim video"})
        assert r3.status_code == 200
        assert r3.json()["widget"] == "video"
        vid = r3.json()["data"]["video"]
        assert vid is not None
        assert c.get(vid["video_url"]).status_code == 200

        # 5. Quizzes & DAG widgets
        r4 = c.post("/api/assistant/chat", json={"message": "Show my quizzes"})
        assert r4.status_code == 200
        assert r4.json()["widget"] == "assessments"

        r5 = c.post("/api/assistant/chat", json={"message": "Show prerequisite graph"})
        assert r5.status_code == 200
        assert r5.json()["widget"] == "dag"


def test_vercel_entrypoint_boots_and_serves_health_and_render(tmp_path, monkeypatch):
    monkeypatch.setenv("VERCEL", "1")
    root_dir = Path(__file__).resolve().parents[2]
    if str(root_dir) not in sys.path:
        sys.path.insert(0, str(root_dir))

    idx_mod = importlib.import_module("api.index")
    with TestClient(idx_mod.app) as vc:
        h = vc.get("/api/health")
        assert h.status_code == 200
        assert h.json()["status"] == "ok"

        r = vc.post("/api/auth/login", json={"email": "alice@nila.edu", "password": "NilaDemo!2026"})
        assert r.status_code == 200


def test_assistant_gemini_integration_and_fallback(app, monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "test-free-gemini-key")
    import app.routers.assistant as assistant_mod

    monkeypatch.setattr(
        assistant_mod,
        "ask_gemini",
        lambda **_kwargs: "Think about how each input x maps to a single y.",
    )
    with TestClient(app) as c:
        login(c, "alice@nila.edu")
        res = c.post("/api/assistant/chat", json={"message": "Why does domain matter?"})
        assert res.status_code == 200
        body = res.json()
        assert body["source"] == "gemini"
        assert "single y" in body["reply"]

        # Fallback to local reply when Gemini returns None
        monkeypatch.setattr(assistant_mod, "ask_gemini", lambda **_kwargs: None)
        res_fb = c.post("/api/assistant/chat", json={"message": "Why does domain matter?"})
        assert res_fb.status_code == 200
        assert res_fb.json()["source"] == "local"
        assert "Calculus Foundations" in res_fb.json()["reply"]

        # Animation generation via chat (mocked Gemini LessonSpec)
        fake_spec = {
            "title": "Derivative Intuition",
            "theme": "#10A37F",
            "blocks": [
                {"type": "title", "title": "Derivatives", "subtitle": "Instantaneous Slope", "narration": "A derivative measures how fast a curve changes at one point."},
                {"type": "graph", "expression": "x**2", "x_range": [-3, 3], "y_range": [0, 9], "label": "y = x^2", "narration": "Notice how the parabola gets steeper as x moves away from zero."},
                {"type": "summary", "text": "Derivative equals the tangent line slope.", "narration": "Remember that the derivative gives the exact tangent slope."},
            ],
        }
        monkeypatch.setattr(assistant_mod, "generate_lesson_spec", lambda **_kwargs: fake_spec)
        anim_res = c.post("/api/assistant/chat", json={"message": "Create an animation video on Derivatives"})
        assert anim_res.status_code == 200
        anim_body = anim_res.json()
        assert anim_body["widget"] == "animation"
        assert anim_body["source"] == "gemini"
        assert anim_body["data"]["ai_generated"] is True
        assert len(anim_body["data"]["spec"]["blocks"]) == 3


def test_instructor_ai_generate_lesson_endpoint(app, monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "test-free-gemini-key")
    import app.routers.lessons as lessons_mod

    fake_spec = {
        "title": "Limits Visualized",
        "theme": "#10A37F",
        "blocks": [
            {"type": "title", "title": "Limits", "subtitle": "Approaching a target", "narration": "Limits describe where a function is heading near a point."},
            {"type": "summary", "text": "Both sides must match.", "narration": "Left and right limits must agree for the limit to exist."},
        ],
    }
    monkeypatch.setattr(lessons_mod, "generate_lesson_spec", lambda **_kwargs: fake_spec)

    with TestClient(app) as c:
        login(c, "teacher@nila.edu")
        lessons = c.get("/api/lessons").json()["items"]
        lid = lessons[0]["id"]
        res = c.post(
            f"/api/lessons/{lid}/ai-generate",
            json={"prompt": "Explain limits visually", "auto_render": True},
        )
        assert res.status_code == 201
        data = res.json()
        assert data["ai_generated"] is True
        assert data["run_id"] is not None
        assert len(data["spec"]["blocks"]) == 2


def test_models_custom_key_long_video_and_tts_verify(app, monkeypatch, tmp_path):
    from app.pipeline.tts.base import TTSEngine
    from app.render import manim_runner
    from app.render.spec import LessonSpec
    import app.routers.assistant as assistant_mod

    # 1. Long 25-block LessonSpec validates cleanly
    long_blocks = [
        {"type": "title", "title": "Long Lecture", "subtitle": "25 Scenes", "narration": "Welcome to a full length lecture on calculus foundations."}
    ] + [
        {"type": "summary", "text": f"Scene {i}", "narration": f"This is scene number {i} covering an extended derivation step."}
        for i in range(1, 25)
    ]
    spec = LessonSpec.model_validate({"title": "Extended Calculus", "theme": "#10A37F", "blocks": long_blocks})
    assert len(spec.blocks) == 25

    # 2. render_manim_video passes timeout=None when timeout_s=0 (unlimited render time)
    captured_timeout = {}

    def fake_run(cmd, cwd, env, capture_output, text, timeout):
        captured_timeout["value"] = timeout
        out_mp4 = Path(cwd) / "manim_out" / "unlimited.mp4"
        out_mp4.parent.mkdir(parents=True, exist_ok=True)
        out_mp4.write_bytes(b"mp4")

        class _Proc:
            returncode = 0
            stdout = "ok"
            stderr = ""

        return _Proc()

    monkeypatch.setattr(manim_runner.subprocess, "run", fake_run)
    mp4, _logs = manim_runner.render_manim_video(
        plan_data={"title": "T", "blocks": []},
        work_dir=tmp_path / "mwork",
        file_name="unlimited",
        timeout_s=0,
    )
    assert mp4.exists()
    assert captured_timeout["value"] is None

    # 3. GET /api/assistant/models, custom X-Gemini-API-Key/Model forwarding, and POST /api/assistant/test-tts
    seen_creds = {}

    def fake_gen(*, api_key, model, length_preset="standard", **_kwargs):
        seen_creds["api_key"] = api_key
        seen_creds["model"] = model
        seen_creds["length_preset"] = length_preset
        return {
            "title": "Custom Model Explainer",
            "theme": "#10A37F",
            "blocks": [
                {"type": "title", "title": "Custom", "subtitle": "Test", "narration": "Testing custom Gemini model and custom API key selection."},
                {"type": "summary", "text": "Done", "narration": "Custom Gemini settings applied successfully for long video generation."},
            ],
        }

    class _MockTTS(TTSEngine):
        name = "mock-tts"
        degraded = False

        def synthesize(self, text, out_wav):
            import wave

            out_wav.parent.mkdir(parents=True, exist_ok=True)
            with wave.open(str(out_wav), "wb") as wf:
                wf.setnchannels(1)
                wf.setsampwidth(2)
                wf.setframerate(24000)
                wf.writeframes(b"\x10\x05" * 12000)
            return 0.5

    monkeypatch.setattr(assistant_mod, "generate_lesson_spec", fake_gen)
    monkeypatch.setattr(assistant_mod, "build_tts_chain", lambda _engine: [_MockTTS()])

    with TestClient(app) as c:
        login(c, "alice@nila.edu")
        models_res = c.get("/api/assistant/models")
        assert models_res.status_code == 200
        models_body = models_res.json()
        assert any(m["id"] == "gemini-2.5-pro" for m in models_body["models"])
        assert "GEMINI_API_KEY" not in models_res.text

        chat_res = c.post(
            "/api/assistant/chat",
            headers={"X-Gemini-API-Key": "custom-secret-123", "X-Gemini-Model": "gemini-2.5-pro"},
            json={"message": "Create an animation video on integrals", "video_length": "extended"},
        )
        assert chat_res.status_code == 200
        assert seen_creds == {
            "api_key": "custom-secret-123",
            "model": "gemini-2.5-pro",
            "length_preset": "extended",
        }
        assert chat_res.json()["data"]["model"] == "gemini-2.5-pro"

        tts_res = c.post("/api/assistant/test-tts")
        assert tts_res.status_code == 200
        tts_body = tts_res.json()
        assert tts_body["ok"] is True
        assert tts_body["engine"] == "mock-tts"
        assert tts_body["duration_s"] > 0.0
        assert tts_body["rms"] > 0.0
