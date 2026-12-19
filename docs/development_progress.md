# IT Support Diagnostic & Case Management System

**Document Type:** Development Progress  
**Version:** 1.3  
**Last Updated:** 2026-12-19  
**Project Status:** MVP Completed — Phase 7 QA, Security Hardening, CI & Deployment Prep (In Progress)

---

## 1. Overall Project Status

Phases 0 through 6 (core architecture, JSON knowledge base, deterministic diagnostic engine, cross-OS output parser, SQLite persistence, bilingual Flask workbench, L1→L2 handoff reports, and floating Learning Notes) are **completed and verified**.

The project is currently in **Phase 7 — Quality Assurance, Security Hardening, CI/CD, and Deployment Preparation** on branch `feat/polish-security-ci`.

### Current Status

| Area | Status |
|---|---|
| Project Initialization | Completed |
| Master Project Instructions | Completed |
| Product Specification | Completed |
| System Architecture | Completed (synced with implemented modules) |
| Knowledge Base Design | Completed |
| Development Progress Documentation | Updated (v1.3) |
| JSON Knowledge Base Implementation | Completed (5 workflows: `NET-001`, `NET-002`, `HW-001`, `OS-001`, `OS-002` + full `translations_zh.json`) |
| Diagnostic Engine Implementation | Completed (`ip_config`, `ping`, `dns_lookup` EN/ZH-Hant parsers) |
| Automated Testing | Completed (66 tests passing: KB/Learning + EN/ZH-Hant Parsers + Engine + Classifier + DB/Undo/Resume/Seed + Bilingual Reports + Web/CSRF/Learn) |
| Flask Application | Completed (Bilingual ZH/EN, `/learn` Hub, CSRF, Flash validation, Resume/Undo/Search/Delete) |
| SQLite Integration | Completed |
| Incident Management | Completed |
| Report Generation | Completed (Bilingual ZH/EN Markdown & Printable HTML) |
| Portfolio README Documentation | Completed |
| CI/CD (GitHub Actions) | Added (`.github/workflows/ci.yml`) |
| Deployment Config (Render + `DEMO_SEED`) | Added (`render.yaml`, `gunicorn`, `seed_service.py`) |

---

## 2. Completed Tasks

### Phase 0 — Project Initialization

Completed:

- Created IT_Support_Diagnostic_Assistant project directory.
- Opened the project directory in Visual Studio Code.
- Created AGENTS.md.
- Defined the project direction and development requirements.

### Phase 1 — Product and Technical Design

Completed:

- Created docs directory.
- Created README.md.
- Created project_specification.md.
- Created architecture.md.
- Created knowledge_base_design.md.

### Design Decisions Confirmed

Product direction:

Hybrid — Professional IT Diagnostic Platform + Cross-OS IT Support Learning Platform.

Initial technical scope (Cross-OS):

- PC Hardware (`hardware`)
- Operating Systems (`os` — Windows, Linux, macOS)
- Networking (`network` — Windows, Linux, macOS)

MVP workflow strategy:

- Start with **3 flagship high-depth workflows** (`NET-001`, `HW-001`, `OS-001`) instead of 18 shallow workflows, prioritizing end-to-end depth, cross-OS accuracy, and test coverage.

Key MVP differentiators (vs. generic AI chatbots):

- **Lightweight Command Output Parser** (`output_parser.py`) for key diagnostic commands (`ping`, `ipconfig`/`ifconfig`/`ip a`) to deterministically extract evidence and suggest normalized results.
- **Handoff-Ready Escalation Reports** (Markdown / printable HTML with ruled-out causes and evidence chain for L1-to-L2 handoff).
- **Side-by-Side Cross-OS Learning Panel** (technical principles, command risk badges, and Windows/Linux/macOS equivalent tabs).

MVP technology stack:

- Python
- Flask
- SQLite
- HTML
- CSS
- JavaScript
- JSON
- Pytest
- Git
- GitHub

AI policy:

Core diagnostic functionality will use deterministic Python logic and structured knowledge.

External AI API integration is not required for the MVP.

Architecture:

Modular layered architecture with a data-driven diagnostic engine.

---

## 3. Current Development Stage

Current stage:

**Phase 7 — Quality Assurance, Security Hardening, CI/CD, and Deployment Preparation.**

Phases 0 through 6 are implemented and verified. Current work focuses on UX polish (resume paused sessions, undo last step, incident search/filter/delete, Traditional Chinese Windows output parsing), security hardening (CSRF, safe DOM rendering, environment-controlled `SECRET_KEY` and `FLASK_DEBUG`), automated CI via GitHub Actions, and Render Live Demo readiness.

---

## 4. Phase Status Breakdown

### Phase 2 — Knowledge Base Foundation (Completed)

- Defined and validated formal JSON schema (`app/data/workflow_schema.json`).
- Created 3 flagship MVP workflows: `NET-001`, `HW-001`, `OS-001` plus `translations_zh.json`.
- Implemented `app/knowledge/knowledge_base.py` loading, validation, cycle/reachability checks, and cross-OS resolution.
- Verified with `tests/test_knowledge_base.py`.

### Phase 3 — Diagnostic Engine & Output Parser Foundation (Completed)

- Implemented `app/diagnostic/diagnostic_engine.py` (state machine, multi-outcome & fallback transitions, `max_visits` cycle protection, priority `safety_stop` override).
- Implemented `app/diagnostic/output_parser.py` for cross-OS `ip_config` and `ping` (including Traditional Chinese Windows output).
- Verified with `tests/test_diagnostic_engine.py` and `tests/test_output_parser.py`.

### Phase 4 — Incident and Evidence Management (Completed)

- Implemented SQLite schema and transactional manager (`app/database/db.py`).
- Implemented incident/session lifecycle, evidence records, findings, technician confirmation, resume, undo last step, search/filter, and cascade delete (`app/services/incident_service.py`).
- Implemented optional idempotent `DEMO_SEED=1` demo seeding (`app/services/seed_service.py`).
- Verified with `tests/test_incident_and_report.py`.

### Phase 5 — Flask Application (Completed)

- Implemented application factory (`app/__init__.py`), routes & CSRF guard (`app/routes.py`), and bilingual strings (`app/i18n.py`).
- Built incident submission, workflow selection fallback, single-column diagnostic workbench, command auto-parser API, and safe DOM rendering (`app/static/js/app.js`).
- Verified with `tests/test_web_routes.py`.

### Phase 6 — Reports and Cross-OS Learning Mode (Completed)

- Implemented L1-to-L2 handoff reports in Markdown and printable HTML (`app/services/report_service.py`).
- Built floating slide-over Learning Notes (`學習筆記`) and Diagnostic Progress (`診斷進度`) drawers.

### Phase 7 — Quality Assurance and Deployment (In Progress)

- Expanded automated test coverage (ZH-Hant Windows parser, undo/resume/filter/delete, demo seed, CSRF protection).
- Added GitHub Actions CI (`.github/workflows/ci.yml`).
- Added Render deployment blueprint (`render.yaml`) and `gunicorn`.
- Synced project documentation and `README.md`.
- Branch 2 (`feat/learning-hub-and-workflows`): independent Cross-OS Learning Hub (`/learn`), `NET-002` + `dns_lookup` parser, `OS-002` (BSOD/Kernel Panic), localized Progress drawer, and bilingual ZH/EN report toggle — **Completed (66 tests passing)**.

---

## 5. Immediate Next Action

1. Review & merge `feat/polish-security-ci` and `feat/learning-hub-and-workflows` via GitHub Pull Requests after verifying green CI.
2. Deploy Render Live Demo using `render.yaml` (`DEMO_SEED=1`) and attach the live URL to CV / README.

---

## 6. Development Governance

### Completion Criteria

A task should only be marked Completed when:

- The required implementation or documentation exists.
- Relevant validation has been performed.
- Automated tests pass where applicable.
- The result has been reviewed.

### Change Management

Significant changes to product direction, technical scope, architecture, or diagnostic methodology must be documented.

### Documentation Maintenance

Update this file whenever a major development milestone is completed.

Keep documentation consistent with the actual source code and test results.

Never report planned functionality as implemented functionality.

---

## 7. Project Milestones

| Milestone | Description | Status |
|---|---|---|
| M0 | Project initialization | Completed |
| M1 | Product and technical design | Completed |
| M2 | Knowledge base foundation | Completed |
| M3 | Diagnostic engine | Completed |
| M4 | Incident and evidence management | Completed |
| M5 | Flask application | Completed |
| M6 | Reports and learning mode | Completed |
| M7 | QA, CI/CD, and deployment | In Progress |

---

## 8. Current Project Structure

```text
IT_Support_Diagnostic_Assistant/
├── .github/workflows/ci.yml
├── AGENTS.md
├── README.md
├── render.yaml
├── requirements.txt
├── run.py
├── docs/
│   ├── project_specification.md
│   ├── architecture.md
│   ├── knowledge_base_design.md
│   └── development_progress.md
├── app/
│   ├── __init__.py
│   ├── i18n.py
│   ├── routes.py
│   ├── data/
│   │   ├── workflow_schema.json
│   │   ├── network_rules.json
│   │   ├── hardware_rules.json
│   │   ├── os_rules.json
│   │   └── translations_zh.json
│   ├── database/
│   │   └── db.py
│   ├── diagnostic/
│   │   ├── classifier.py
│   │   ├── diagnostic_engine.py
│   │   ├── keyword_extractor.py
│   │   └── output_parser.py
│   ├── knowledge/
│   │   └── knowledge_base.py
│   ├── services/
│   │   ├── incident_service.py
│   │   ├── report_service.py
│   │   └── seed_service.py
│   ├── static/
│   └── templates/
├── tests/
│   ├── test_classifier.py
│   ├── test_diagnostic_engine.py
│   ├── test_incident_and_report.py
│   ├── test_knowledge_base.py
│   ├── test_output_parser.py
│   └── test_web_routes.py
└── instance/
```

---

## 9. Project Notes

The project prioritizes:

- Evidence-based diagnosis
- Deterministic decision-making
- Reusable diagnostic workflows
- Maintainable architecture
- Safety-aware troubleshooting
- Technical learning
- Professional incident documentation

The core diagnostic engine must remain independent of external AI APIs.

The initial implementation should prioritize correctness, clarity, testability, and extensibility over unnecessary complexity.