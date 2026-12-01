# Pi Video Agent Harness Implementation Plan

> **For agentic workers:** Implement each task with a failing test, a minimal change, and a passing test before proceeding.

**Goal:** Make Pi run the production Planner → Executor → Critic loop while FastAPI supervises tasks and verifies evidence.

**Architecture:** `AnalysisProcessor` keeps the queue and media context pipeline. A Python `VideoAgentHarness` calls a scoped Pi HTTP runtime, validates the returned artifact against the complete context, and records the existing Checkpoints. Pi's TypeScript runner controls bounded analysis rounds and can call the existing video search tool.

**Tech Stack:** Python 3.11, FastAPI, pytest, TypeScript, Node 22, Pi SDK, Redis, MySQL.

## Global Constraints

- Preserve the existing `/analysis/ai`, status, SSE, plan, evaluation, and feedback contracts.
- Never expose browser credentials, MySQL, Redis, media files, or shell tools to Pi.
- Default to Pi; allow `AGENT_RUNTIME=python` for rollback.

---

### Task 1: Python harness seam

**Files:** `server-python/app/video_agent_harness.py`, `server-python/app/analysis_worker.py`, `server-python/tests/test_video_agent_harness.py`.

- [ ] Add a failing test that calls the harness with a fake Pi client, checks plan/result persistence, and rejects unsupported evidence.
- [ ] Run `python -m pytest -q tests/test_video_agent_harness.py` and confirm the missing harness failure.
- [ ] Implement the harness and switch the worker pipeline to it.
- [ ] Run the focused test and affected worker tests.

### Task 2: Pi analysis runtime

**Files:** `pi-agent/src/analysis.ts`, `pi-agent/src/server.ts`, `pi-agent/src/analysis.test.ts`, `pi-agent/package.json`.

- [ ] Add a failing TypeScript test for two bounded Planner/Executor/Critic rounds and revised plans.
- [ ] Run `node --import tsx --test src/analysis.test.ts` and confirm the missing runner failure.
- [ ] Implement structured stage prompts, safe parsing, result validation, and `/agent/analyze`.
- [ ] Run the focused tests and `npm run typecheck`.

### Task 3: Scoped transport and integration

**Files:** `server-python/app/pi_agent.py`, `server-python/tests/test_pi_adapters.py`, `server-python/tests/test_analysis_worker.py`, `server-python/README.md`, `.env.example`, `pi-agent/package.json`.

- [ ] Add a failing transport test for media/user/capability/revised plan and response shape.
- [ ] Implement the Pi client method and document its configuration.
- [ ] Verify the default worker uses Pi with an injected fake and Python rollback remains possible.
- [ ] Run Python, Pi, Web, and extension test/build commands once at the end.
