"""NILA.edu FastAPI application factory."""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Optional

from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.config import Settings, get_settings
from app.db import create_engine_for_url, init_db, make_session_factory
from app.errors import register_exception_handlers
from app.pipeline.runner import PipelineRunner
from app.routers import admin, analytics, assessments, assistant, auth, courses, lessons, media, pipeline, planner, topics
from app.seed import seed_demo_data


def create_app(
    settings: Optional[Settings] = None,
    *,
    start_worker: bool = True,
    runner_overrides: Optional[dict] = None,
) -> FastAPI:
    cfg = settings or get_settings()
    logging.basicConfig(level=getattr(logging, cfg.log_level.upper(), logging.INFO))
    cfg.data_dir.mkdir(parents=True, exist_ok=True)

    engine = create_engine_for_url(cfg.resolved_database_url)
    init_db(engine)
    session_factory = make_session_factory(engine)

    with session_factory() as db:
        seed_demo_data(db, data_dir=cfg.data_dir)

    overrides = runner_overrides or {}
    runner = PipelineRunner(
        session_factory=session_factory,
        data_dir=cfg.data_dir,
        tts_engine=cfg.tts_engine,
        resolution=cfg.render_resolution,
        fps=cfg.fps,
        scene_font=cfg.effective_scene_font,
        manim_timeout_s=cfg.manim_timeout_s,
        **overrides,
    )

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        if start_worker:
            runner.start()
        try:
            yield
        finally:
            runner.stop()

    app = FastAPI(title="NILA.edu API", version="0.1.0", lifespan=lifespan)
    app.state.settings = cfg
    app.state.engine = engine
    app.state.session_factory = session_factory
    app.state.pipeline_runner = runner

    register_exception_handlers(app)

    for mod in (auth, courses, topics, lessons, assessments, planner, pipeline, analytics, media, admin, assistant):
        app.include_router(mod.router)

    @app.get("/api/health")
    def health():
        return {
            "status": "ok",
            "service": "NILA.edu",
            "tts_engine": cfg.tts_engine,
            "gemini_configured": bool(cfg.resolved_gemini_api_key),
            "gemini_model": cfg.gemini_model,
        }

    dist_dir = Path(__file__).resolve().parent.parent.parent / "frontend" / "dist"
    if dist_dir.exists() and (dist_dir / "index.html").exists():
        assets_dir = dist_dir / "assets"
        if assets_dir.exists():
            app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="assets")

        @app.get("/{full_path:path}")
        def spa_fallback(full_path: str):
            candidate = (dist_dir / full_path).resolve()
            if full_path and candidate.is_relative_to(dist_dir.resolve()) and candidate.is_file():
                return FileResponse(str(candidate))
            return FileResponse(str(dist_dir / "index.html"))

    return app
