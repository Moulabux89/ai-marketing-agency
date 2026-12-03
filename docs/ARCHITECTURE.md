# Architecture

Solid boxes exist today. Dashed boxes are planned.

```mermaid
flowchart TB
    U[Client] -->|HTTPS + token| API[FastAPI backend]
    API --> DB[(PostgreSQL)]
    API --> CEO0[Marketing CEO]
    CEO0 --> AG0[8 agents]
    AG0 --> GW[AI gateway: budget, cost, fallback]
    GW --> MOCK[Placeholder AI]
    UI[React dashboard]:::planned -.-> API
    API -.-> Q[(Redis queue)]:::planned
    Q -.-> W[Celery workers]:::planned
    W -.-> CEO0
    GW -.-> LLM[Real AI providers]:::planned
    AG0 -.-> INT[Integration plugins]:::planned
    classDef planned stroke-dasharray: 5 5
```

## Multi-client model

```mermaid
erDiagram
    USER ||--o{ MEMBERSHIP : has
    ORGANIZATION ||--o{ MEMBERSHIP : has
    ORGANIZATION ||--o{ BUSINESS : owns
    ORGANIZATION ||--o{ AUDIT_LOG : records
```

An **organization** is one client. A user reaches its data only through a
membership, and each query on client data filters by `organization_id`.

## Code layout
| Path | Purpose |
|---|---|
| `backend/app/main.py` | Starts the API |
| `backend/app/api/` | Endpoints, one file per subject |
| `backend/app/models.py` | Database tables |
| `backend/app/schemas.py` | Input and output validation |
| `backend/app/deps.py` | Login, role checks, audit |
| `backend/app/security.py` | Passwords, tokens, rate limit |
| `backend/app/ceo.py` | Planner, task runner, retries |
| `backend/app/agents/registry.py` | The 8 agents (text only for now) |
| `backend/app/llm/` | AI providers, prices, gateway with budget |
| `backend/app/seo/` | Safe page fetcher, HTML analysis and scoring, full audit |
| `backend/app/agents/tools.py` | Agent abilities that need no AI model |
| `backend/migrations/` | Database version history |

## Decisions, in simple words
- **One application first** (not many small services): easier to run and learn.
  Agents can move to separate workers later.
- **Shared database with a tenant column**: cheap and simple. PostgreSQL
  row-level security will be added as a second safety wall.
- **SQLite for quick local use**, PostgreSQL for real use.
- **No agent framework yet**: add one only if plain Python becomes insufficient.

## How a task flows (Step 3)
1. The CEO creates tasks for a business. Tasks that need approval start as `awaiting_approval`.
2. A person with the right role approves or rejects.
3. Running a task first *claims* it (so two workers cannot run it twice), then the agent asks the AI gateway.
4. The gateway checks the monthly budget, tries each configured model in order, and records tokens and cost.
5. Temporary AI failure: retry up to 3 times, then `failed`. Budget reached: the task is put back untouched and can resume after the budget is raised.

A task with a `kind` (today: `seo_audit`) runs a real tool instead of asking an AI model.
Agents only return text or reports. None of them can publish, spend or change a store.
The planner is a fixed list, not yet written by an AI model.
