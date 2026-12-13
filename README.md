<div align="center">

# RenewIQ

**Procurement Intelligence Platform**

*Deterministic point-in-time contract evaluation, supplier quote auditing, and safe procurement automation—zero LLM hallucination, complete evidence traceability.*

<p>
  <img src="https://img.shields.io/badge/Python-3.12-3776AB?style=flat-square&logo=python&logoColor=white" alt="Python 3.12" />
  <img src="https://img.shields.io/badge/FastAPI-0.115%2B-009688?style=flat-square&logo=fastapi&logoColor=white" alt="FastAPI" />
  <img src="https://img.shields.io/badge/React-19-61DAFB?style=flat-square&logo=react&logoColor=111827" alt="React 19" />
  <img src="https://img.shields.io/badge/TypeScript-5.7-3178C6?style=flat-square&logo=typescript&logoColor=white" alt="TypeScript 5.7" />
  <img src="https://img.shields.io/badge/Vite-6-646CFF?style=flat-square&logo=vite&logoColor=white" alt="Vite 6" />
  <img src="https://img.shields.io/badge/Tailwind_CSS-4-06B6D4?style=flat-square&logo=tailwindcss&logoColor=white" alt="Tailwind CSS v4" />
</p>

<p>
  <a href="#1-overview">Overview</a> •
  <a href="#4-screenshots">Screenshots</a> •
  <a href="#5-key-features">Key Features</a> •
  <a href="#6-architecture">Architecture</a> •
  <a href="#9-getting-started">Quick Start</a> •
  <a href="#10-run-the-procurement-pipeline">Pipeline &amp; Checker</a> •
  <a href="#11-api-overview">API Reference</a> •
  <a href="#12-testing-and-validation">Verification</a>
</p>

</div>

---

## Table of Contents

- [1. Overview](#1-overview)
- [2. The Problem](#2-the-problem)
- [3. The Solution](#3-the-solution)
- [4. Screenshots](#4-screenshots)
- [5. Key Features](#5-key-features)
- [6. Architecture](#6-architecture)
- [7. Technology Stack](#7-technology-stack)
- [8. Project Structure](#8-project-structure)
- [9. Getting Started](#9-getting-started)
- [10. Run the Procurement Pipeline](#10-run-the-procurement-pipeline)
- [11. API Overview](#11-api-overview)
- [12. Testing and Validation](#12-testing-and-validation)
- [13. Security and Privacy](#13-security-and-privacy)
- [14. Current Limitations](#14-current-limitations)
- [15. Future Improvements](#15-future-improvements)
- [16. Contributing](#16-contributing)
- [17. License](#17-license)

---

## 1. Overview

**RenewIQ** is a full-stack procurement intelligence system built for the **WorkElate Renewal ("The 5 PM Decision")** challenge. It evaluates multi-source vendor renewal timelines—agreements, riders, supplier quotations, approvals, handoffs, and reservation cut-offs—using deterministic integer arithmetic and strict point-in-time access rules rather than probabilistic LLM inference.

Every recommendation exposed in the REST API or React interface traces directly to verified source records inside the deterministic Python evaluation engine (`HardenedRenewalEngine`). No financial calculations, approval gates, or supplier compliance checks are reimplemented client-side.

---

## 2. The Problem

High-urgency vendor renewals break down when critical operational facts sit scattered across emails, chat threads, policy tables, and amended contracts:

- **Temporal Leakage**: Answering a 4:12 PM snapshot using a 4:26 PM supplier quote revision, a 4:42 PM sign-off, or a 4:47 PM hold receipt produces hindsight errors that invalidate historical audits.
- **Misleading Evidence**: Draft emails, bounced deliveries, wrong schedule lots (for example, `PN-N12-B` instead of `PN-N12`), future-effective riders (recorded in December 2026 but effective January 2027), or plain status replies missing the required `HOLD` prefix must be systematically rejected.
- **Price & Approval Complexity**: Calculating annual renewal cost accurately requires summing base fleet fees and effective signed riders, comparing vendor claims against mandatory line items (such as Dispatch charges), computing exact basis-point (`bps`) deltas with half-away-from-zero integer rounding, and separating capacity holds from commercial expenditure approvals.
- **Organizational & Room Privacy**: Users querying renewals without active room access—or prior to task creation—must receive null outputs rather than leaked counterparty pricing or task metadata.

---

## 3. The Solution

RenewIQ separates **deterministic core evaluation**, **batch/event orchestration**, and **interactive explanation & workflow inspection**:

- **Baseline & Hardened Engines ([`renewal_solver.py`](renewal_solver.py), [`renewal_solver_hardened.py`](renewal_solver_hardened.py))**: Pure Python standard-library engines implementing the five-group decision contract (`agreement`, `price`, `approval`, `followup`, `next`). `renewal_solver.py` preserves the untouched baseline; `renewal_solver_hardened.py` adds fail-closed validation, point-in-time availability enforcement, versioned entities, and shared-rule explanation traces.
- **CLI Automation Orchestrator ([`pipeline_runner.py`](pipeline_runner.py))**: Executes UTF-8 ingestion, schema validation, versioned `v1.0` incremental event replay, subprocess official checker verification (`Renewal/check.py`), memory measurement, and JSON execution reporting.
- **FastAPI Backend ([`backend/main.py`](backend/main.py)) & React Workbench ([`frontend/`](frontend/))**: Serves validated decisions cleanly over localhost REST endpoints without duplicating business logic, providing interactive snapshot time travel, rejection reason inspection, non-binding draft previews, and dataset-wide filtering.

---

## 4. Screenshots

Real captures from the running local application (`127.0.0.1:4173` backed by `127.0.0.1:8000` on the Pilot dataset):

### Main Dashboard — Viewer-Scoped Command Center

![RenewIQ Command Center Dashboard](docs/screenshots/renewiq-dashboard.png)

*Single-viewer isolated KPIs (`GET /api/summary`), deterministic action/state/approval/risk distributions, pending procurement queue, and historical feed.*

### Renewal Decision Detail — Opening Case (`x29e267e6f08b`)

![RenewIQ Decision Detail View](docs/screenshots/renewal-detail.png)

*Five-group deterministic breakdown showing verified INR contractual spend (`INR 52,80,000` current baseline including Rider B), quoted `+1,000 bps` (`+10.00%`) increase over limit, Finance/VP approval status, overdue buyer follow-up, and `request_hold` next action.*

### Evidence Explorer — Verified Proofs & Rejection Codes

![RenewIQ Evidence Explorer View](docs/screenshots/evidence-timeline.png)

*Separation of verified supporting proofs, contextual records, and rejected candidate evidence (`NOT_YET_EFFECTIVE`, `MISSING_HOLD_PREFIX`, `WRONG_LOT_IN_HOLD`, etc.) alongside the underlying agreement text.*

---

## 5. Key Features

1. **Deterministic Five-Group Decision Engine**  
   Produces exact `agreement`, `price`, `approval`, `followup`, and `next` JSON structures in integer INR and exact basis points without LLM calls or external API costs.
2. **Temporal Privacy (`visible_at <= qtime`) & Historical Entity Versioning**  
   Evaluates records strictly against point-in-time visibility (`max(record.at, available_at)`), ensuring future events, late backdated arrivals before `emitted_at`, or future-effective riders never leak into earlier snapshots.
3. **Fail-Closed Room & Organization Isolation**  
   Resolves employee identities within the organization, prioritizes revocation when `grant` and `revoke` share identical timestamps, redacts unauthorized rows on list/detail routes, and returns `HTTP 403` across `/evidence`, `/explain`, `/draft`, and `/timeline` for unauthorized viewers.
4. **Structured Decision Explainability**  
   Calls `HardenedRenewalEngine.explain(q)` to surface claim-by-claim rule evaluation, qualified proofs, explicit candidate rejection reason codes, and recorded-vs-effective document timestamps.
5. **Time Travel Snapshot Simulation**  
   Steps cleanly across chronological question snapshots (such as the six Pune 5 PM snapshots from `4:12 PM` through `5:01 PM`) with complete omission of post-snapshot records in historical timelines.
6. **Non-Binding Safe Action Previews**  
   Generates supplier capacity-hold message previews strictly on `request_hold` (`requires_human_review=true`, `side_effects_executed=false`) while keeping internal prices, basis points, and approval thresholds excluded from outbound drafts.
7. **Dataset-Wide Server Filtering, Sorting & Operator Discovery**  
   Executes full-dataset pre-pagination filtering (`action`, `state`, `risk`, `authorized`, `task`, `search`), stable sorting (`sort_by`, `sort_dir`), single-viewer ordinary sessions (`/api/viewer/context`), and gated Local Demo Operator pagination (`/api/admin/viewers` across all 200 Rollout viewers).
8. **12-Stage Pipeline & Atomic Event Ingestion**  
   Supports CLI batch verification (`--dataset`, `--input-dir`, `--events`) and in-memory `v1.0` incremental events (`POST /api/events`) under per-dataset `threading.RLock` concurrency control without modifying official JSONL files on disk.

---

## 6. Architecture

```mermaid
flowchart LR
    Data["Challenge & Custom Datasets (Renewal/data/)"] --> Engine["HardenedRenewalEngine (renewal_solver_hardened.py)"]
    Events["Incremental v1.0 Event Stream"] --> Pipeline["Automation Orchestrator (pipeline_runner.py)"]
    Pipeline --> Engine
    Pipeline --> Checker["Official Subprocess Checker (Renewal/check.py)"]
    Engine --> API["FastAPI Service (backend.main:app)"]
    API --> Registry["EngineRegistry & RLock Cache"]
    API --> Endpoints["Endpoints: /viewer/context, /summary, /questions, /evidence, /explain, /timeline, /draft, /events, /admin/*"]
    Endpoints --> UI["React 19 + TypeScript Workbench (frontend/)"]
```

- **Datasets (`Renewal/data/`)**: Immutable 10-table + `questions.jsonl` directories (`1000` Pilot with 121 queries; `10000` Rollout with 1,201 queries). `checks.jsonl` is consumed solely by `Renewal/check.py` during verification—never by the solver.
- **Core Engine & Orchestrator**: `HardenedRenewalEngine` builds indexed time-sorted structures once per dataset load and updates indexes/caches atomically on `apply_record()`.
- **Backend Registry & Services (`backend/app/`)**: Lazy-loads each dataset into an `EngineRegistry` protected by `RLock`, invalidates versioned summary and evaluation caches on `POST /api/events`, and delegates evidence/explain/draft generation directly to shared engine outputs.
- **React Frontend (`frontend/src/`)**: Uses TanStack Query + Zod runtime schema validation to render typed backend responses across `/overview`, `/renewals`, `/renewals/:questionId/*`, `/automation`, and `/system`.

See [PIPELINE_ARCHITECTURE.md](PIPELINE_ARCHITECTURE.md), [backend/API_ARCHITECTURE.md](backend/API_ARCHITECTURE.md), and [frontend/FRONTEND_ARCHITECTURE.md](frontend/FRONTEND_ARCHITECTURE.md) for detailed component contracts.

---

## 7. Technology Stack

| Layer | Technologies Used |
|---|---|
| **Decision Core & CLI Pipeline** | Python `3.12` (compatible with Python `3.9+` standard library only; zero external dependencies) |
| **Backend REST API** | FastAPI (`>=0.115.0,<1.0.0`), Pydantic v2 (`>=2.9.0,<3.0.0`), Uvicorn (`>=0.30.0,<1.0.0`), HTTPX (`>=0.27.0,<1.0.0`) |
| **Frontend Application** | React `19`, TypeScript `5.7`, Vite `6`, Tailwind CSS `v4`, React Router `v7`, TanStack Query `v5`, Zod `3.24`, Lucide React |
| **Testing & Tooling** | Python `unittest`, FastAPI `TestClient`, Vitest `3`, React Testing Library `16`, JSDOM `26` |

---

## 8. Project Structure

```text
WorkElate-Renewal-Solution/
├── Renewal/                         # Official challenge docs, PDF, check.py & datasets
│   ├── check.py                     # Protected SHA-256 verification checker
│   └── data/                        # Immutable JSONL datasets (1000 Pilot & 10000 Rollout)
├── renewal_solver.py                # Untouched baseline solver (stdlib only)
├── renewal_solver_hardened.py       # Hardened deterministic engine + apply_record + explain
├── pipeline_runner.py               # 12-stage CLI orchestrator & v1.0 event ingestion
├── backend/                         # FastAPI application (backend.main:app)
│   ├── main.py                      # FastAPI factory, CORS, UTF-8 charset middleware & routes
│   ├── requirements.txt             # Backend Python packages
│   ├── app/                         # config, registry (RLock), Pydantic schemas, domain services
│   └── tests/test_api.py            # 22 API, privacy, explainability, concurrency & filter tests
├── frontend/                        # Enterprise React + TypeScript + Vite workbench
│   ├── package.json                 # Scripts (dev, build, preview, test) & frontend packages
│   ├── vite.config.ts               # Local /api -> 127.0.0.1:8000 proxy config
│   └── src/                         # Routes, features, reusable UI, API client & Vitest suite
├── tests/                           # 41 isolated Python hardening, incremental & pipeline tests
├── docs/screenshots/                # Captured live application screenshots
├── requirements.txt                 # Delegates to backend/requirements.txt
├── .env.example                     # Optional frontend proxy/API override placeholders
├── .gitignore                       # Excludes venvs, node_modules, dist & generated outputs
└── RELEASE_REPORT.md                # Release readiness, audit & verification summary
```

---

## 9. Getting Started

### Prerequisites

- **Python** `3.12+` (verified on Windows with `Python 3.12.10`; CLI/engine runs on `3.9+` stdlib)
- **Node.js** `20+` and **npm** (verified with `Node v22.19.0` / `npm 10.9.3`)

### 1. Clone the Repository

```powershell
git clone <YOUR_GITHUB_REPO_URL>
Set-Location WorkElate-Renewal-Solution
```

### 2. Backend Environment & Dependencies

Core CLI tools require no third-party libraries. To run the FastAPI API and backend tests, set up `.venv-api` in the repository root:

```powershell
python -m venv .venv-api
.\.venv-api\Scripts\Activate.ps1
python -m pip install -r backend\requirements.txt
```

*(Or `python -m pip install -r requirements.txt`.)*

### 3. Install Frontend Dependencies

```powershell
Set-Location frontend
npm ci
Set-Location ..
```

No external secrets, database servers, or LLM API keys are needed. Copy `.env.example` to `frontend\.env.local` only if you want to override local proxy defaults (`VITE_PROXY_TARGET` or `VITE_API_BASE_URL`).

### 4. Start the Backend API

From the repository root:

```powershell
.\.venv-api\Scripts\Activate.ps1
python -m uvicorn backend.main:app --host 127.0.0.1 --port 8000 --reload
```

Verify health:

```powershell
Invoke-RestMethod http://127.0.0.1:8000/api/health
```

- **Swagger UI**: `http://127.0.0.1:8000/docs`
- **ReDoc**: `http://127.0.0.1:8000/redoc`

### 5. Start the Frontend Workbench

Open a second PowerShell terminal in `frontend/`:

```powershell
Set-Location frontend
npm run dev
```

- **Development UI**: `http://127.0.0.1:5173` (proxies `/api` to `http://127.0.0.1:8000`)
- **Production Preview**: Run `npm run build` followed by `npm run preview` (`http://127.0.0.1:4173`)

---

## 10. Run the Procurement Pipeline

Run the hardened 12-stage orchestrator with UTF-8 output and automatic subprocess validation against `Renewal/check.py`:

```powershell
python pipeline_runner.py --dataset pilot --check
python pipeline_runner.py --dataset rollout --check
```

Expected verified output:

```text
dataset=pilot status=PASS answered=121/121 events=0 rejected=0 checker=PASS
dataset=rollout status=PASS answered=1201/1201 events=0 rejected=0 checker=PASS
```

Run directly with the official checker on custom folders or baseline solver outputs:

```powershell
# Custom input folder + incremental v1.0 event stream + JSON execution report
python pipeline_runner.py --input-dir path\to\renewal --events path\to\events.jsonl --output out.jsonl --report report.json

# Direct official SHA-256 checker against generated output
python Renewal\check.py renewal 1000 pilot_pipeline.jsonl
python Renewal\check.py renewal 10000 rollout_pipeline.jsonl
```

---

## 11. API Overview

| Method & Endpoint | Description |
|---|---|
| `GET /api/health` | Engine readiness, API version (`0.3.0`), and lazily loaded dataset names |
| `GET /api/datasets` | Allowlisted `pilot` and `rollout` record/question counts |
| `GET /api/viewer/context` | Single active ordinary session identity (`org`, `viewer`, `name`, `role`, counts) |
| `GET /api/summary` | Viewer- & org-scoped KPIs (`org` & `viewer` required; `403 ACCESS_DENIED` otherwise) |
| `GET /api/admin/summary` | Local operator aggregate gated by loopback + `X-RenewIQ-Admin-Scope: local-demo-operator` |
| `GET /api/admin/viewers` | Paginated cross-room viewer directory gated by loopback + operator header |
| `GET /api/questions` | Dataset-wide filtered (`org`, `viewer`, `task`, `action`, `state`, `risk`, `authorized`, `search`), sorted (`sort_by`, `sort_dir`), paginated listing |
| `GET /api/questions/{question_id}` | Official 5-group verdict (`agreement`, `price`, `approval`, `followup`, `next`) with unauthorized redaction |
| `GET /api/questions/{question_id}/evidence` | Supporting/contextual proofs with `recorded_at` vs `effective_at` & claim metadata (`403` if denied) |
| `GET /api/questions/{question_id}/explain` | Shared-rule claim traces with explicit rejection `reason_code` diagnostics (`403` if denied) |
| `GET /api/questions/{question_id}/draft` | Non-binding action preview (`HOLD` supplier capacity draft only on `request_hold`, zero pricing disclosure) |
| `GET /api/questions/{question_id}/timeline` | Strictly historical chronological log (`visible_at <= qtime`, versioned employee labels) |
| `POST /api/events` | Atomic in-memory `v1.0` event ingestion (`insert` on historical tables; timestamped `replace` on `tasks`/`staff`) |

Example verified request on `http://127.0.0.1:8000`:

```powershell
Invoke-RestMethod "http://127.0.0.1:8000/api/questions/x29e267e6f08b?dataset=pilot"
```

---

## 12. Testing and Validation

Run all automated suites cleanly after cloning or modifying code:

```powershell
# Core, hardening, incremental update & pipeline tests (41 tests)
python -m unittest discover -s tests -v

# FastAPI backend security, temporal privacy, filtering & parity tests (22 tests)
.\.venv-api\Scripts\python.exe -m unittest discover -s backend\tests -v

# Pipeline official dataset checks
python pipeline_runner.py --dataset pilot --check
python pipeline_runner.py --dataset rollout --check

# Frontend TypeScript check, Vitest suite (13 tests), and production Vite build
Set-Location frontend
npm test
npm run build
```

Latest verified results observed on this codebase:

| Verification Check | Observed Result |
|---|---|
| `python -m unittest discover -s tests -v` | **41 / 41 PASSED** (`OK` in `3.346s`) |
| `.\.venv-api\Scripts\python.exe -m unittest discover -s backend\tests -v` | **22 / 22 PASSED** (`OK` in `2.337s`) |
| `python pipeline_runner.py --dataset pilot --check` | **PASS** (`answered=121/121`, checker **605/605 groups, 20.00/20**) |
| `python pipeline_runner.py --dataset rollout --check` | **PASS** (`answered=1201/1201`, checker **6005/6005 groups, 20.00/20**) |
| `npm test` (`frontend/`, Vitest `v3.2.7`) | **13 / 13 PASSED** (`5.79s`, total `9.43s`) |
| `npm run build` (`frontend/`, `tsc -b && vite build`) | **PASS** (`0` TypeScript/bundle errors, `3.32s`) |

---

## 13. Security and Privacy

- **Viewer & Organization Isolation**: Ordinary UI sessions resolve strictly one active viewer via `GET /api/viewer/context` and restrict `/overview` and `/renewals` summaries/tables to `(org, viewer)` with no user-switching impersonation dropdown.
- **Explicit Local Operator Scope Boundary**: Cross-room summaries (`/api/admin/summary`) and paginated Rollout viewer discovery (`/api/admin/viewers`) fail closed (`HTTP 403`) unless called from loopback hosts with `X-RenewIQ-Admin-Scope: local-demo-operator`.
- **Fail-Closed Temporal & Room Guards**: Simultaneous grant/revoke events resolve fail-closed to revoke; queries prior to task creation return null groups; protected detail endpoints return `HTTP 403` when unauthorized; future events are omitted completely from timelines and traces.
- **Withdrawn Sanitization & Safe Drafts**: Non-formal text in withdrawn approvals is redacted (`private_content_redacted=true`) while preserving formal approval rejection state, and supplier drafts omit budgets, bps limits, and pricing ceilings (`side_effects_executed=false`).
- **Transport Hardening**: FastAPI defaults to `127.0.0.1:8000`, restricts dataset names to `pilot` / `rollout`, restricts CORS origins to local development ports, serves JSON with explicit `charset=utf-8`, and returns structured errors without tracebacks.

---

## 14. Current Limitations

- **Demo Authentication Only**: Caller identity parameters (`org`, `viewer`) and the local operator scope header are built for single-host hackathon demonstration—not production OIDC, OAuth2, or signed bearer-token multi-tenant authentication.
- **In-Memory Event Persistence**: `POST /api/events` updates exist in server process memory only and reset when Uvicorn restarts; original challenge JSONL files on disk are immutable.
- **Lazy Dataset Evaluation Cache**: The first dataset-wide filtered query or admin viewer directory call on a fresh dataset version builds `ManagedDataset.question_eval_cache` across all dataset questions; subsequent queries serve cached evaluations until an incremental event bumps `managed.version`.
- **Local-Only Execution**: Intended to run locally on `127.0.0.1` (`4173`/`5173` and `8000`); zero production deployment or external API integrations are configured.

---

## 15. Future Improvements

- *Future work (not yet implemented)*: Add OIDC/OAuth2 or JWT caller authentication binding principals server-side to authorized organizations and rooms.
- *Future work (not yet implemented)*: Persist validated `v1.0` incremental event logs to an append-only SQLite/PostgreSQL event store for survival across server restarts.
- *Future work (not yet implemented)*: Add containerization, telemetry/metrics endpoints, and CI workflows for automated PR verification.
- *Future work (not yet implemented)*: Integrate optional read-only adapters for external contract repositories and approval systems behind explicit confirmation gates.

---

## 16. Contributing

1. Preserve the protected baseline solver ([`renewal_solver.py`](renewal_solver.py)), official checker ([`Renewal/check.py`](Renewal/check.py)), and official datasets under [`Renewal/data/`](Renewal/data).
2. Keep all domain decision logic exclusively inside [`renewal_solver_hardened.py`](renewal_solver_hardened.py)—never duplicate financial, contract, or approval calculations in API handlers or frontend TypeScript components.
3. Run the Python root suite, FastAPI API suite, dataset checkers, and frontend Vitest + `npm run build` checks before submitting changes.

---

## 17. License

No license file is currently present in this repository. All third-party dependencies remain governed by their respective open-source licenses.
