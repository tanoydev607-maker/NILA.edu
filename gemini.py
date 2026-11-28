"""Lightweight stdlib client for Google Gemini free-tier REST API (zero extra deps)."""

from __future__ import annotations

import json
import logging
import re
import urllib.error
import urllib.request
from typing import Any, Optional

from app.render.spec import LessonSpec

log = logging.getLogger("nilaedu.gemini")

_GEMINI_BASE = "https://generativelanguage.googleapis.com/v1beta/models"
FREE_MODEL_CHAIN: tuple[str, ...] = (
    "gemini-3.1-flash-lite",
    "gemini-flash-lite-latest",
    "gemini-3-flash-preview",
)
PRESET_MODELS: list[dict[str, str]] = [
    {"id": "gemini-3.1-flash-lite", "label": "Gemini 3.1 Flash Lite", "tier": "free"},
    {"id": "gemini-flash-lite-latest", "label": "Gemini Flash Lite Latest", "tier": "free"},
    {"id": "gemini-3-flash-preview", "label": "Gemini 3 Flash Preview", "tier": "free"},
    {"id": "gemini-2.5-flash", "label": "Gemini 2.5 Flash", "tier": "standard"},
    {"id": "gemini-2.5-pro", "label": "Gemini 2.5 Pro", "tier": "pro"},
]
VIDEO_LENGTH_CONFIG: dict[str, dict[str, Any]] = {
    "short": {"scene_range": "3 to 5", "max_tokens": 1600, "timeout_s": 30.0},
    "standard": {"scene_range": "5 to 8", "max_tokens": 3200, "timeout_s": 45.0},
    "long": {"scene_range": "10 to 16", "max_tokens": 6144, "timeout_s": 90.0},
    "extended": {"scene_range": "18 to 30", "max_tokens": 8192, "timeout_s": 120.0},
}
_CODE_FENCE_RE = re.compile(r"^```(?:json)?\s*|\s*```$", re.MULTILINE)


def resolve_gemini_credentials(
    headers: Any,
    settings: Any,
    body_model: Optional[str] = None,
) -> tuple[str, str, bool]:
    """Resolve effective (api_key, model, using_custom_key) from request headers/body or settings."""
    custom_key = ""
    hdr_model = ""
    if headers is not None:
        custom_key = str(headers.get("x-gemini-api-key") or "").strip()
        hdr_model = str(headers.get("x-gemini-model") or "").strip()
    resolved_model = (body_model or "").strip() or hdr_model or str(getattr(settings, "gemini_model", "gemini-3.1-flash-lite"))
    if custom_key:
        return custom_key, resolved_model, True
    server_key = str(getattr(settings, "resolved_gemini_api_key", "") or "").strip()
    return server_key, resolved_model, False


def _model_candidates(preferred: str) -> list[str]:
    out: list[str] = []
    for m in (preferred.strip(), *FREE_MODEL_CHAIN):
        if m and m not in out:
            out.append(m)
    return out


def _call_gemini_raw(
    *,
    api_key: str,
    model: str,
    system_prompt: str,
    user_message: str,
    generation_config: dict[str, Any],
    timeout_s: float = 14.0,
) -> Optional[str]:
    key = api_key.strip()
    if not key:
        return None

    for candidate in _model_candidates(model):
        url = f"{_GEMINI_BASE}/{candidate}:generateContent?key={key}"
        payload = {
            "system_instruction": {"parts": [{"text": system_prompt}]},
            "contents": [{"role": "user", "parts": [{"text": user_message}]}],
            "generationConfig": generation_config,
        }
        req = urllib.request.Request(
            url,
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=timeout_s) as resp:
                body = json.loads(resp.read().decode("utf-8"))
            candidates = body.get("candidates") or []
            if not candidates:
                continue
            parts = (candidates[0].get("content") or {}).get("parts") or []
            texts = [str(p.get("text", "")).strip() for p in parts if p.get("text")]
            out = "\n".join(texts).strip()
            if out:
                return out
        except urllib.error.HTTPError as exc:
            log.warning("Gemini model=%s HTTP %s", candidate, exc.code)
            continue
        except Exception as exc:
            log.warning("Gemini model=%s failed: %s", candidate, type(exc).__name__)
            continue
    return None


def ask_gemini(
    *,
    api_key: str,
    model: str,
    system_prompt: str,
    user_message: str,
    timeout_s: float = 12.0,
) -> Optional[str]:
    """Call Gemini generateContent across the free-model fallback chain."""
    return _call_gemini_raw(
        api_key=api_key,
        model=model,
        system_prompt=system_prompt,
        user_message=user_message,
        generation_config={"temperature": 0.4, "maxOutputTokens": 512},
        timeout_s=timeout_s,
    )


def _coerce_valid_spec(raw: dict[str, Any], fallback_title: str) -> Optional[dict[str, Any]]:
    try:
        return LessonSpec.model_validate(raw).model_dump()
    except Exception:
        pass

    blocks = raw.get("blocks")
    if not isinstance(blocks, list):
        return None

    title = str(raw.get("title") or fallback_title)[:160]
    if len(title) < 2:
        title = fallback_title
    theme = str(raw.get("theme") or "#10A37F")
    if not re.match(r"^#[0-9A-Fa-f]{6}$", theme):
        theme = "#10A37F"
    style = raw.get("style") if raw.get("style") in ("manim", "lowpoly") else "manim"

    valid_blocks: list[dict[str, Any]] = []
    for blk in blocks[:120]:
        if not isinstance(blk, dict):
            continue
        try:
            spec = LessonSpec.model_validate({"title": title, "theme": theme, "style": style, "blocks": [blk]})
            valid_blocks.append(spec.model_dump()["blocks"][0])
        except Exception:
            continue

    if not valid_blocks:
        return None
    return LessonSpec.model_validate({"title": title, "theme": theme, "style": style, "blocks": valid_blocks}).model_dump()


def generate_lesson_spec(
    *,
    api_key: str,
    model: str,
    topic_title: str,
    prompt: str,
    course_title: str = "NILA.edu",
    length_preset: str = "standard",
    style: str = "manim",
    timeout_s: Optional[float] = None,
) -> Optional[dict[str, Any]]:
    """Use Gemini models to generate a validated ManimGL or Low-Poly 3D LessonSpec JSON."""
    len_cfg = VIDEO_LENGTH_CONFIG.get(length_preset, VIDEO_LENGTH_CONFIG["standard"])
    scene_range = len_cfg["scene_range"]
    max_tokens = int(len_cfg["max_tokens"])
    effective_timeout = float(timeout_s if timeout_s is not None else len_cfg["timeout_s"])
    style_mode = "lowpoly" if style == "lowpoly" else "manim"

    style_note = (
        "This is for NILA.edu Low-Poly 3D Studio (PS1/N64 3D character explainer stage, NO LaTeX). "
        "Include character-friendly flow handoffs, crisp pixel-panel bullet points, equations, or graphs."
        if style_mode == "lowpoly"
        else "This is for NILA.edu ManimGL renderer (NO LaTeX)."
    )

    sys_prompt = (
        f"You are an educational animation scriptwriter. {style_note} "
        "Return ONLY a single JSON object matching this exact schema:\n"
        f'{{"title": string (2-120 chars), "theme": "#10A37F", "style": "{style_mode}", "blocks": [{scene_range} block objects]}}.\n'
        "Every block MUST include 'type' and 'narration' (spoken voiceover sentence, 25-450 chars, plain English).\n"
        "Allowed block types and their required fields:\n"
        '1) {"type":"title","title":str,"subtitle":str,"narration":str}\n'
        '2) {"type":"bullets","heading":str,"items":[1 to 5 short strings],"narration":str}\n'
        '3) {"type":"equation","lines":[1 to 4 unicode math lines],"highlight":0,"narration":str}\n'
        '4) {"type":"graph","expression":str,"x_range":[min,max],"y_range":[min,max],"label":str,"narration":str} '
        "(expression uses ONLY variable x, numbers, + - * / **, sin cos tan exp log sqrt abs, pi e; e.g. 'x**2 + 1' or 'sin(x)')\n"
        '5) {"type":"number_line","min":num,"max":num,"points":[numbers],"narration":str}\n'
        '6) {"type":"bar_chart","labels":[strings],"values":[numbers],"narration":str}\n'
        '7) {"type":"flow","nodes":[2 to 5 short labels],"edges":[[0,1],[1,2]],"narration":str}\n'
        '8) {"type":"summary","text":str,"narration":str}\n'
        "Include varied visual blocks (graph, equation, flow, number_line, or bar_chart) with worked examples and finish with summary."
    )
    user_msg = (
        f"Course: {course_title}\nTopic: {topic_title}\nStyle: {style_mode}\n"
        f"Length target: {scene_range} scenes\nRequest: {prompt}"
    )
    raw_text = _call_gemini_raw(
        api_key=api_key,
        model=model,
        system_prompt=sys_prompt,
        user_message=user_msg,
        generation_config={
            "temperature": 0.35,
            "maxOutputTokens": max_tokens,
            "responseMimeType": "application/json",
        },
        timeout_s=effective_timeout,
    )
    if not raw_text:
        return None

    cleaned = _CODE_FENCE_RE.sub("", raw_text).strip()
    try:
        parsed = json.loads(cleaned)
    except json.JSONDecodeError:
        start = cleaned.find("{")
        end = cleaned.rfind("}")
        if start == -1 or end <= start:
            return None
        try:
            parsed = json.loads(cleaned[start : end + 1])
        except json.JSONDecodeError:
            return None

    if not isinstance(parsed, dict):
        return None
    parsed["style"] = style_mode
    return _coerce_valid_spec(parsed, topic_title or "Visual Lesson")


def test_gemini_connection(*, api_key: str, model: str) -> dict[str, Any]:
    """Verify the exact configured Gemini API key and model without leaking secrets."""
    key = api_key.strip()
    target_model = model.strip() or FREE_MODEL_CHAIN[0]
    if not key:
        return {"ok": False, "model": target_model, "error": "No Gemini API key configured."}

    url = f"{_GEMINI_BASE}/{target_model}:generateContent?key={key}"
    payload = {
        "contents": [{"role": "user", "parts": [{"text": "Reply with OK."}]}],
        "generationConfig": {"temperature": 0.0, "maxOutputTokens": 16},
    }
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=12.0) as resp:
            body = json.loads(resp.read().decode("utf-8"))
        cands = body.get("candidates") or []
        if not cands:
            return {"ok": False, "model": target_model, "error": "Empty response from Gemini."}
        return {"ok": True, "model": target_model, "error": None}
    except urllib.error.HTTPError as exc:
        return {"ok": False, "model": target_model, "error": f"HTTP {exc.code}"}
    except Exception as exc:
        return {"ok": False, "model": target_model, "error": type(exc).__name__}
