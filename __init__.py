"""NILA plugin connecting NILA to NILA.edu REST APIs."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

import httpx


def _get_config(ctx: Any) -> tuple[str, str]:
    cfg = {}
    if hasattr(ctx, "get_config") and callable(ctx.get_config):
        try:
            cfg = ctx.get_config() or {}
        except Exception:
            cfg = {}
    base_url = str(cfg.get("base_url") or "http://127.0.0.1:8000").rstrip("/")
    token = str(os.environ.get("NILA_EDU_TOKEN") or cfg.get("token") or "").strip()
    return base_url, token


def _api_call(ctx: Any, method: str, path: str, json_body: dict[str, Any] | None = None) -> dict[str, Any]:
    base_url, token = _get_config(ctx)
    if not token:
        return {"error": "NILA_EDU_TOKEN is not configured in NILA .env."}
    headers = {"Authorization": f"Bearer {token}"}
    with httpx.Client(base_url=base_url, headers=headers, timeout=20.0) as client:
        resp = client.request(method, path, json=json_body)
        try:
            data = resp.json()
        except Exception:
            data = {"text": resp.text}
        if resp.status_code >= 400:
            return {"error": f"HTTP {resp.status_code}", "detail": data}
        return data


def register(ctx: Any) -> None:
    def check_reachable() -> bool:
        base_url, token = _get_config(ctx)
        if not token:
            return False
        try:
            r = httpx.get(f"{base_url}/api/health", timeout=2.0)
            return r.status_code == 200
        except Exception:
            return False

    def handle_study_plan(args: dict[str, Any], **_kwargs) -> str:
        course_id = int(args["course_id"])
        regenerate = bool(args.get("regenerate", False))
        if regenerate:
            res = _api_call(ctx, "POST", f"/api/planner/{course_id}/generate", {})
        else:
            res = _api_call(ctx, "GET", f"/api/planner/{course_id}/plan")
        return json.dumps(res, indent=2)

    def handle_explain_topic(args: dict[str, Any], **_kwargs) -> str:
        lesson_id = int(args["lesson_id"])
        res = _api_call(ctx, "POST", f"/api/lessons/{lesson_id}/render", {})
        return json.dumps(res, indent=2)

    def handle_progress(args: dict[str, Any], **_kwargs) -> str:
        course_id = int(args["course_id"])
        detail = _api_call(ctx, "GET", f"/api/courses/{course_id}")
        assessments = _api_call(ctx, "GET", f"/api/courses/{course_id}/assessments")
        return json.dumps({"course": detail, "assessments": assessments}, indent=2)

    ctx.register_tool(
        name="nila_edu_study_plan",
        toolset="nila_edu",
        description="Fetch or regenerate a student's A02 constraint-based study plan and explanations for a NILA.edu course.",
        schema={
            "type": "object",
            "properties": {
                "course_id": {"type": "integer", "description": "NILA.edu course ID"},
                "regenerate": {"type": "boolean", "description": "Re-solve constraints into a fresh plan", "default": False},
            },
            "required": ["course_id"],
        },
        handler=handle_study_plan,
        check_fn=check_reachable,
    )

    ctx.register_tool(
        name="nila_edu_explain_topic",
        toolset="nila_edu",
        description="Queue a ManimGL + Kokoro-82M explainer video render on NILA.edu for a lesson ID.",
        schema={
            "type": "object",
            "properties": {
                "lesson_id": {"type": "integer", "description": "NILA.edu lesson ID to render"},
            },
            "required": ["lesson_id"],
        },
        handler=handle_explain_topic,
        check_fn=check_reachable,
    )

    ctx.register_tool(
        name="nila_edu_progress",
        toolset="nila_edu",
        description="Retrieve student mastery scores, prerequisite graph, and due assessments for a NILA.edu course.",
        schema={
            "type": "object",
            "properties": {
                "course_id": {"type": "integer", "description": "NILA.edu course ID"},
            },
            "required": ["course_id"],
        },
        handler=handle_progress,
        check_fn=check_reachable,
    )

    skill_path = Path(__file__).resolve().parent / "skills" / "tutor" / "SKILL.md"
    ctx.register_skill(
        "tutor",
        skill_path,
        description="Socratic tutoring workflow using NILA.edu mastery, study plans, and ManimGL lessons.",
    )
