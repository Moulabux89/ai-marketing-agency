# Roadmap and progress

| Step | Content | Status |
|---|---|---|
| 1 | Planning, architecture, repository | Done |
| 2 | Backend, database, login, tenants | Done (Docker and CI not yet run) |
| 3 | Marketing CEO, task planner, approvals, LLM layer with cost limits | Done (placeholder AI only) |
| 4 | Real agent abilities. SEO audit | Done for one page, tested on local test sites; not yet tried on a real website |
| 4b | Content and keyword agents using Ollama | Next |
| 4a | Ollama provider (free local AI) | Written, tested with a fake server; not yet tried with a real Ollama |
| 5 | Integrations, starting with one store platform | Planned |
| 6 | Dashboard (React + TypeScript), billing-ready plans | Planned |
| 7 | Scheduling (Celery, Redis), reports | Planned |
| 8 | Security hardening, end-to-end tests | Planned |
| 9 | Portfolio website | Waiting for owner details |
| 10 | GitHub documentation, screenshots | Planned |
| 11 | Deployment and verification | Planned |
| 12 | Handover | Planned |

**First useful version (MVP):** steps 3 and 4 with the SEO agent, plus a basic dashboard.

## Verified on 2026-12-02
- 72 tests pass on SQLite and on PostgreSQL (the tenant isolation test was checked by breaking it on purpose)
- Upgrade from the Step 2 database keeps existing data
- Migrations apply, roll back and re-apply on PostgreSQL
- Live server: register, create business, plan, run 8 tasks, approval gate, usage report, audit log, 401 without token
- Windows with Python 3.14 confirmed by the owner for Step 2 (18 tests); Step 3 not yet run on Windows
