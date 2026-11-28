# NILA.edu — Adaptive Learning & Narrated Explainer Video Studio

> **CODE-ARENAX: Hack the Vibe 2026 — Educational Problem Solver Track**  
> **Live Web App:** https://nila-edu.vercel.app

NILA.edu solves a core educational bottleneck: learners fail courses not from lack of effort, but because they study prerequisite-dependent topics out of order under unrealistic schedules while static slides fail to build intuition for mathematical and algorithmic ideas.

NILA.edu unifies **prerequisite-guided mastery tracking**, a **deterministic constraint-based study planner (A02)**, an **AI-scripted animated video generator powered by Google Gemini**, a **7-stage checkpointed 3b1b ManimGL + Kokoro-82M neural TTS pipeline (A07)**, a **Windows desktop app & installer**, and a **Low-Poly 3D Studio explainer skill**.

---

## Project Overview & Intended Users

- **Students:** Follow prerequisite-gated topic graphs, receive deterministic spaced-repetition study plans that detect schedule overload and offer verified one-click fixes, ask a DB-grounded Socratic tutor, watch interactive or rendered explainer videos with captions, and download generated animations.
- **Instructors:** Author courses, topic DAG prerequisites, assessments, and structured lesson JSON specs, or generate multi-scene visual explainers directly from prompts with selectable Gemini models and video lengths.
- **Administrators:** Inspect audit logs, manage roles, configure runtime AI/TTS settings, verify live TTS waveforms, and run A07 pipeline fault-injection & checkpoint recovery tests.

---

## Implemented Features

- **Prerequisite-Guided Mastery & Assessments:** Explicit assessment transition state machine (`assigned → in_progress → submitted → graded` / `remediation_required`), ≥ 60% mastery prerequisite gate, idempotent submissions, late penalty decay, Exponential Moving Average (EMA) mastery updates, and automated lesson remediation links.
- **A02 Constraint-Based Adaptive Study Planner:** Validates course prerequisite DAGs (`cycle` detection), computes precedence-adjusted deadlines, schedules study sessions via earliest-deadline-first (EDF), inserts `+1/+3/+7` day spaced reviews, detects infeasibility/overload with shortfall diagnostics, and computes minimal verified relaxations.
- **A07 Fault-Tolerant Video Render Pipeline:** 7 checkpointed stages (`validate_spec` → `synthesize_audio` → `build_soundtrack` → `render_video` → `mux` → `captions` → `publish`) with SHA-256 TTS caching, retry backoff, admin fault injection (`once` / `always`), atomic `.tmp` + `os.replace` publishing, and checkpoint resume without losing prior step work.
- **Gemini AI Tutoring & Multi-Scene Video Scripting:** Selects from free/standard/pro Gemini models (`gemini-3.1-flash-lite`, `gemini-flash-lite-latest`, `gemini-3-flash-preview`, `gemini-2.5-flash`, `gemini-2.5-pro`, or custom model IDs) with optional Bring-Your-Own-Key (`X-Gemini-API-Key`) sent per request from browser storage—never committed to code.
- **Unlimited Long-Video Support & Canvas Export:** Supports up to 120 scenes (`Short`, `Standard`, `Long`, `Extended`) with unlimited ManimGL/FFmpeg render timeouts locally (`NILAEDU_MANIM_TIMEOUT_S=0`) and one-click **Save Video** `.webm` export directly from the 60fps HTML5 canvas player.
- **Dual TTS Architecture:** Offline neural **Kokoro-82M** (`24 kHz` mono WAV) with SAPI and stdlib `wave` silent fallbacks locally, plus browser Web Speech API synthesis in instant canvas playback and a live `/api/assistant/test-tts` verification endpoint.
- **Windows Desktop App & Installer (`desktop/`):** Electron wrapper packaged as both an NSIS installer (`NILA.edu-Setup-1.0.0.exe`) and portable executable (`NILA.edu-1.0.0-portable.exe`) that auto-connects to the local ManimGL + Kokoro engine or falls back to Vercel.
- **Low-Poly Studio Skill & NILA Plugin:** Includes [skills/low-poly-studio/](file:///f:/Nila/NILA.edu/skills/low-poly-studio/SKILL.md) (Three.js PS1/N64 storyboard template, Voice-Over/Fish Audio muxers, 4K/8K nearest-neighbor upscaler, and a timed 60-second explainer script pack) alongside the standalone plugin in [integrations/nila_plugin/](file:///f:/Nila/NILA.edu/integrations/nila_plugin/plugin.yaml).

---

## System Architecture & Main Workflow

```mermaid
flowchart LR
  UI["React 18 + Vite + Tailwind v4 UI"] --> API["FastAPI REST + Static SPA"]
  Desktop["Electron Windows App (.exe / Setup)"] --> API
  Plugin["NILA Plugin (Bearer API Token)"] --> API
  API --> Auth["scrypt + HttpOnly Session + CSRF + RBAC"]
  API --> Planner["A02 Planner: DAG + EDF + Minimal Relaxations"]
  API --> Workflow["Assessment State Machine + EMA Mastery"]
  API --> Gemini["Gemini REST Client (Preset/Custom Model + BYOK)"]
  API --> DB["SQLite (WAL + PRAGMA foreign_keys=ON)"]
  API --> Pipeline["A07 Pipeline Runner (7 Checkpointed Steps)"]
  Pipeline --> TTS["Kokoro-82M 24kHz -> SAPI -> Silent Fallback"]
  Pipeline --> Manim["3b1b/manim (manimgl) Subprocess Renderer"]
  Pipeline --> FFmpeg["FFmpeg Mux + WebVTT Captions + Atomic Publish"]
```

### Main Workflow
1. **Sign In & Select Course:** User authenticates (`scrypt` password verification, `HttpOnly` cookie session + `X-CSRF-Token`) and selects or joins a course (`CALC2026` / `PY2026`).
2. **Plan Study Order (A02):** The planner checks prerequisite edges, propagates deadlines backward, verifies daily hour budgets, builds a study + review schedule, or proposes minimal relaxations if overloaded.
3. **Generate or Edit Explainer Specs:** User prompts NILA Chat or Instructor Studio. Backend resolves active Gemini model & optional custom `X-Gemini-API-Key`, validates returned JSON against AST-whitelisted `LessonSpec` schemas (`safe_expr.py`), and displays an instant 60fps preview with Web Speech narration + `.webm` download.
4. **Render Narrated Video (A07):** When queued on a local/Docker node, the background worker synthesizes cached Kokoro-82M speech per scene, concatenates a `24 kHz` soundtrack, renders headless 3b1b `manimgl` frames (no timeout cap), muxes `h264 + aac` via `ffmpeg`, writes synced `.vtt` subtitles and chapter markers, and atomically publishes the video.
5. **Assess & Remediate:** Prerequisite-locked quizzes grade attempts idempotently, update EMA mastery, and automatically surface the matching explainer video when remediation is needed.

### Project Directory Map

```text
NILA.edu/
├── api/index.py                 # Vercel serverless ASGI adapter
├── backend/
│   ├── pyproject.toml           # Python deps (3b1b/manim pinned SHA, Kokoro-82M, FastAPI, SQLAlchemy)
│   ├── app/
│   │   ├── config.py            # Pydantic settings & environment aliases
│   │   ├── main.py              # FastAPI app factory + SPA static mount
│   │   ├── models.py            # 18 normalized SQLite tables
│   │   ├── security.py / authz.py / audit.py
│   │   ├── pipeline/            # A07 runner, 7 checkpointed steps, Kokoro/SAPI/Silent TTS
│   │   ├── render/              # LessonSpec Pydantic schema, AST math sandbox, ManimGL scenes
│   │   ├── routers/             # auth, courses, topics, lessons, assessments, planner, pipeline, analytics, assistant, media, admin
│   │   └── services/            # A02 DAG/EDF planner, Gemini REST client, workflow & analytics
│   └── tests/                   # 24 pytest unit & E2E behavior tests
├── frontend/                    # React 18 + TypeScript + Vite + Tailwind v4 SPA
├── desktop/                     # Electron Windows app + NSIS Setup / Portable builds
├── integrations/nila_plugin/    # Standalone NILA integration plugin
├── skills/low-poly-studio/      # PS1/N64 Three.js explainer skill & 60s script pack
├── docs/                        # Project documentation & submission checklist
├── Dockerfile & docker-compose.yml
├── vercel.json & requirements.txt
└── .env.example
```

---

## Mandatory Requirements Coverage (`M01`–`M08`)

| ID | Requirement | Implementation in NILA.edu |
|---|---|---|
| **M01** | Complete Functional System | End-to-end Course/DAG Studio, Assessment & Mastery Engine, A02 Planner, A07 Video Pipeline, and AI Assistant |
| **M02** | Database Integration & Persistence | SQLite with `PRAGMA foreign_keys=ON` & WAL mode (`backend/app/models.py`, 18 normalized tables) |
| **M03** | Authentication & Authorization | `scrypt` hashing, `HttpOnly` cookie sessions, `X-CSRF-Token`, 5-attempt lockout, Bearer API tokens, centralized RBAC |
| **M04** | Complex Business Logic | Explicit `TRANSITION_TABLE` assessment state machine, ≥ 60% prerequisite mastery guard, late penalty decay, EMA mastery |
| **M05** | Dynamic Data Processing | Search, filter, sort, pagination across courses/lessons/users/audit logs; cohort mastery & weekly analytics |
| **M06** | Error & Edge-Case Handling | Unified JSON `{error:{code,message,details}}` envelope, AST-whitelisted math parser (`safe_expr.py`), idempotency keys, duplicate render protection |
| **M07** | Responsive UI & Accessibility | Dark/light flat ChatGPT-style UI, collapsible sidebar + mobile drawer, keyboard navigation, ARIA labels, `prefers-reduced-motion`, WebVTT captions |
| **M08** | Deployment & Documentation | Vercel serverless deployment, multi-stage `Dockerfile` (`xvfb-run` + Mesa OpenGL), Windows NSIS `.exe` installer, `.env.example`, and documentation |

---

## Declared Advanced Technical Challenges (`A02` & `A07`)

### A02 — Intelligent Decisions & Optimization (`backend/app/services/planner/`)
- **Implementation:** Validates DAG acyclicity (`graph.py`), propagates tightest successor deadlines $d'(t) = \min(d(t), \min_{s \in \text{succ}(t)} d'(s))$, verifies cumulative feasibility across every distinct adjusted deadline, allocates ready topics via precedence-adjusted EDF (`solver.py`), fills `+1/+3/+7` day spaced reviews in spare capacity, and computes binary-search minimal relaxations (`relax.py`) with human-readable reasons (`explain.py`).
- **How Judges Test A02:** Sign in as a Student → open **Study Planner** → select **Calculus Foundations** → click **Save & Generate Plan** (produces feasible schedule) → click **Test Overload** (`0.25 h/day`) and regenerate (detects overload, shows violated deadlines and ranked relaxations) → click **Apply & Re-Plan**.

### A07 — Automated Multi-Step Workflow (`backend/app/pipeline/`)
- **Implementation:** Deterministic 7-step state machine (`validate_spec`, `synthesize_audio`, `build_soundtrack`, `render_video`, `mux`, `captions`, `publish`) backed by SQLite step checkpoints (`input_hash` + on-disk artifact checks), exponential retry backoff, SHA-256 audio caching, 5-second worker heartbeats for interrupted-run recovery, and atomic staging (`.tmp` directory renamed via `os.replace` inside publish transaction).
- **How Judges Test A07:** Sign in as Admin → open **Video Pipeline** → render a baseline lesson → inject fault on `render_video` mode `once` (fails attempt 1, succeeds automatically on attempt 2) → inject fault mode `always` (fails run while keeping prior published video intact) → click **Resume from Checkpoint** (skips already-succeeded earlier steps and completes publish).

> **Note on Test Access (S03):** Demo/test account credentials for evaluating Student, Instructor, and Admin roles on `https://nila-edu.vercel.app` or local builds are shared privately with hackathon organizers and omitted from this public repository.

---

## Technology Stack

| Layer | Technologies |
|---|---|
| **Frontend & Canvas Player** | React 18, TypeScript, Vite 6, Tailwind CSS v4, TanStack React Query, React Router, Recharts, Lucide Icons, Zod, HTML5 Canvas + `MediaRecorder`, Web Speech API |
| **Backend API & Auth** | Python 3.12, FastAPI, Uvicorn, Pydantic v2, Pydantic Settings, SQLAlchemy 2.x, `scrypt` + HMAC CSRF + Bearer Tokens |
| **Database** | SQLite (WAL mode, `PRAGMA foreign_keys=ON`, 18 normalized models) |
| **Rendering & Voice Synthesis** | `3b1b/manim` (`manimgl` pinned commit `fafa083a...`), `av`, FFmpeg / FFprobe, Kokoro-82M (`kokoro`), Windows SAPI (`pyttsx3`), stdlib `wave` fallback |
| **AI & Extensions** | Google Gemini REST API (`generativelanguage.googleapis.com` zero-extra-dep client), NILA plugin (`integrations/nila_plugin`), Low-Poly 3D Skill (`skills/low-poly-studio`) |
| **Desktop & Cloud** | Electron 35 + `electron-builder` (NSIS Setup + Portable `.exe`), Vercel Serverless Python (`api/index.py`), Docker (`xvfb-run` + Mesa OpenGL) |

---

## Configuration & Setup

Copy `.env.example` to `.env` before running locally. **Never commit real secrets or API keys.**

| Variable | Purpose | Default |
|---|---|---|
| `NILAEDU_SECRET_KEY` | Session signing secret (use strong random value in prod) | `dev-insecure-change-me` |
| `NILAEDU_COOKIE_SECURE` | Set `true` behind HTTPS in production | `false` |
| `NILAEDU_TTS_ENGINE` | `kokoro`, `sapi`, or `silent` | `kokoro` |
| `NILAEDU_MANIM_TIMEOUT_S` | ManimGL subprocess timeout (`0` = unlimited) | `0` |
| `NILAEDU_RENDER_RESOLUTION` | Video width x height | `1280x720` |
| `NILAEDU_FPS` | Video frame rate | `30` |
| `NILAEDU_SCENE_FONT` | Optional font override | OS default |
| `GEMINI_API_KEY` | Optional Google AI Studio API key (`NILAEDU_GEMINI_API_KEY` alias) | empty |
| `NILAEDU_GEMINI_MODEL` | Default Gemini model ID | `gemini-3.1-flash-lite` |

### 1. Run Locally (Full ManimGL + Kokoro-82M + Gemini)

Prerequisites: Python 3.12 + [`uv`](https://docs.astral.sh/uv/), Node.js 20+, `ffmpeg`/`ffprobe` on `PATH` (Linux also needs `xvfb`, `libgl1`, `libpango-1.0-0`, `espeak-ng`).

```bash
cp .env.example .env
uv sync --project backend
npm --prefix frontend install
npm --prefix frontend run build
uv run --project backend uvicorn app.main:create_app --factory --app-dir backend --host 127.0.0.1 --port 8000
```

### 2. Run Automated Tests

```bash
uv run --project backend pytest -c backend/pyproject.toml backend/tests -q
```

### 3. Docker (Headless Linux Container)

```bash
docker compose up --build
```

### 4. Windows Desktop App & Installer (`desktop/`)

```bash
cd desktop
npm install
npm run dist
```

Produces `desktop/dist/NILA.edu-Setup-1.0.0.exe` (NSIS installer) and `desktop/dist/NILA.edu-1.0.0-portable.exe`. The desktop app launches `backend/.venv` automatically when present or connects to `https://nila-edu.vercel.app`.

### 5. Deploy to Vercel

1. Import this repository in Vercel (**Framework Preset: Other**).
2. Configure encrypted environment variables (`GEMINI_API_KEY`, `NILAEDU_GEMINI_MODEL`, `NILAEDU_SECRET_KEY`, `NILAEDU_COOKIE_SECURE=true`).
3. Deploy: Vercel serves `frontend/dist` and routes `/api/*` through `api/index.py`.

---

## Testing, Edge Cases & Known Limitations

- **Verified Automated Suite:** 24 `pytest` tests covering authentication/lockout, CSRF/RBAC boundaries, DAG cycles and infeasibility relaxations, idempotent submissions, prerequisite locks, pipeline fault injection/recovery, AST math expression whitelisting, long 25-block specs, unlimited render timeout (`timeout=None`), custom Gemini headers, and TTS verification.
- **Known Limitations & Environment Constraints:**
  - **Vercel Serverless Media Fallback:** Serverless Functions cannot run OpenGL (`manimgl`), PyTorch (`kokoro`), or `ffmpeg`. On Vercel, Gemini dynamically scripts scenes that play interactively at 60fps in the browser (`AnimatedLessonCanvas` + Web Speech API + `.webm` download), while triggering the A07 MP4 publish endpoint uses a bundled ManimGL+Kokoro sample clip plus freshly generated WebVTT captions and chapters. Full custom `.mp4` rendering requires local or Docker execution.
  - **Ephemeral SQLite on Serverless:** Vercel's `/tmp` filesystem is ephemeral across cold starts; durable multi-user state requires local/Docker volume storage or a managed database.
  - **Low-Poly 3D Studio CLI:** Requires an external Three.js + HyperFrames `kit/` folder (`anim.py`) passed via `--kit` or `LOW_POLY_KIT` when rendering 1080p MP4s from CLI.
  - **Optional / Future Enhancements:** Cloud object storage (S3/Blob) for rendered videos, PostgreSQL backend adapter, and SSO/email verification are outside the current hackathon scope.

---

## Security Notes
- Never commit `.env`, API keys, session secrets, or test credentials.
- Mathematical `graph` expressions are validated through Python `ast` whitelisting (`backend/app/render/safe_expr.py`) and custom recursive-descent parsing on the frontend—no user string reaches `eval()` or `exec()`.
- Always use the placeholder key in `.env.example` or pass a personal key locally via the UI `API Key & Voice` settings modal (`localStorage` + `X-Gemini-API-Key`).
