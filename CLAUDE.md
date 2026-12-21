# CLAUDE.md

## Project Overview

Open Karaoke Studio is a self-hosted AI-powered karaoke app for small gatherings (5–10 users):
- YouTube download + AI vocal separation (Demucs)
- Real-time WebSocket synchronization
- Session-based queue management
- Background processing (own worker, queue in PostgreSQL)

Don't take shortcuts for the sake of simplicity. Don't aim for enterprise-level solutions, but don't cut corners due to the app's small size either.

**Stack**: FastAPI + React 19 + TypeScript | PostgreSQL (data and task queue) | Vite + Tailwind CSS v4

**Monorepo** with independent frontend/backend services.

## Critical Invariant

**All session state (player state, performance controls, queue) MUST be keyed by `session_id`. NEVER use global state dictionaries.** Full WebSocket detail in `.claude/rules/websocket.md`.

## Scale

Optimized for 5–10 concurrent users, not enterprise.

## Development Environment (applies everywhere)

- Backend: `http://0.0.0.0:5123` · Frontend: `http://localhost:5193`
- Services usually already run via tmux. **Do NOT start dev servers unless explicitly asked.**
- **NEVER restart services via tmux** — API, frontend and worker reload on file changes (the worker finishes the task it's on first).
- Prod is built from the working tree (`./scripts/docker-prod.sh update`), uncommitted files included. Git status and commits say nothing about what's deployed.
- tmux session `open-karaoke-studio`, window 0 (`services`): pane 0.0 = API, 0.1 = Worker, 0.2 = Frontend.

```bash
# Capture logs (console output for the worker is also in logs/worker.log)
tmux capture-pane -t open-karaoke-studio:0.0 -p | tail -20   # API server
tmux capture-pane -t open-karaoke-studio:0.1 -p | tail -20   # Worker
tmux capture-pane -t open-karaoke-studio:0.2 -p | tail -20   # Frontend

# Setup: see README "Getting Started" (first admin comes from ADMIN_USERNAME/ADMIN_PASSWORD)
./scripts/dev-tmux.sh         # Start all services
```

## Path-Scoped Rules

Topic conventions live in `.claude/rules/` and load automatically when Claude reads matching files:
- `backend.md` (`backend/**`) — venv, pytest, style, logging, errors, DB/Alembic, background tasks.
- `frontend.md` (`frontend/**`) — pnpm commands, logging, state, components.
- `websocket.md` (`backend/app/ws/**`, `frontend/src/{services,stores}/**`) — endpoints + session isolation.
- `docs.md` (`backend/app/**`, `frontend/src/**`, `docs/**`) — which domain doc each code area updates, and how docs are written.

## Documentation

The docs are a VitePress site in `docs/` (`cd docs && pnpm run build`).

- **[docs/architecture.md](docs/architecture.md)** — Overview and map of the domain docs
- **[docs/domains/](docs/domains/)** — One doc per slice (ingestion, song library, lyrics, sessions, player/stage, platform): how it works, diagrams, known debt
- **[docs/features.md](docs/features.md)** — What a user can do
- **[docs/api/](docs/api/)**, **[docs/websocket-protocol.md](docs/websocket-protocol.md)** — Endpoint and message reference
- **[docs/tech-debt.md](docs/tech-debt.md)** · **[docs/roadmap.md](docs/roadmap.md)**
- **[docs/plans/](docs/plans/)** — Working plans, local only (gitignored, not published)
- **[docs/discussions/](docs/discussions/)** — Ongoing discussions, local only. Ideas and findings, not decisions: only what a doc says Spencer decided is decided

Plans and discussions are context, not rules. Many plans were written by earlier agents and never reviewed by Spencer. Read the code for how things work now, think from the goal, and treat a plan's rule or order of work as a suggestion unless Spencer agreed to it. New ideas and open questions go in a discussion doc, not a plan; a plan is written only when Spencer asks for one.
