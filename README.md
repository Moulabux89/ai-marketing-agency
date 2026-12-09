# Autonomous AI Ecommerce Marketing Agency

A multi-client SaaS platform in which a central "Marketing CEO" coordinates
specialised AI agents, with human approval for anything that spends money or
publishes content.

**Status: early development (v0.3).** Backend foundation, the Marketing CEO
engine and one real agent tool (the SEO audit) exist. The other agents still run
on a **placeholder AI** that writes labelled test text, so no real marketing
content is produced yet. No integrations or dashboard have been built.

## Working now
- Registration, login, signed expiring tokens, hashed passwords
- Separate organization (tenant) per client, with isolation tests
- Roles: owner, admin, member, viewer
- Business profiles (website, platform, goals)
- Audit log, login rate limit
- Database migrations (SQLite and PostgreSQL)
- **Marketing CEO:** creates a starter plan of 9 tasks per business, assigns them
  to 8 agents, retries failures (3 attempts), runs tasks in priority order
- **Approvals:** the ad-proposal task cannot run until an owner or admin approves it
- **AI gateway:** token counting, cost per call, monthly budget per client,
  fallback to the next model, easy to add real providers (see `backend/app/llm/`)
- **Whole-site SEO audit (real):** audits the home page plus up to 9 more pages found on it or in its sitemap (product pages first), with a score per page, the problems that repeat, and a printable report page. No AI model needed. It checks basic on-page SEO only.
- **SEO audit (real):** fetches the business's website and reports title, description, headings, image alt text, mobile tag, HTTPS, speed, robots.txt and sitemap with a score and plain-language advice. No AI model needed. Protected against being used to reach private networks.
- **Ollama:** free AI on your own computer, optional. See [docs/OLLAMA.md](docs/OLLAMA.md)

## Technology
Python 3.13, FastAPI, Pydantic, SQLAlchemy, Alembic, PostgreSQL, Pytest.
Planned: Redis, Celery, React + TypeScript.

## Run it (without Docker)
Needs Python 3.11 or newer.

    cd backend
    python -m venv .venv
    source .venv/bin/activate        # Windows: .venv\Scripts\activate
    pip install -r requirements-dev.txt
    cp .env.example .env             # Windows: copy .env.example .env
    python -c "import secrets; print(secrets.token_urlsafe(48))"
    # paste that value after SECRET_KEY= in .env
    alembic upgrade head
    uvicorn app.main:app --reload

Open http://127.0.0.1:8000/docs

## Run it with Docker (not yet verified)

    cp .env.example .env             # fill in both values
    docker compose up --build

## Try the CEO (demonstration)
After creating a business (below), in `/docs`:
1. `POST /api/v1/organizations/{org_id}/businesses/{business_id}/plan`: creates 9 tasks.
2. `POST .../businesses/{business_id}/run-pending`: runs the 8 that need no approval.
3. `GET .../tasks`: see results (they say "MOCK OUTPUT").
4. `POST .../tasks/{task_id}/approve` on the ad task, then `.../run`.
5. `GET .../ai-usage`: tokens, cost and remaining budget.

## Try the SEO audit
`POST /api/v1/organizations/{org_id}/businesses/{business_id}/seo-audit`
audits the business's website address and returns the finished task. The
report is in `result.report` (score, findings, advice). Use a business whose
website is a real public site. Limit: 10 audits an hour per client.

`GET /api/v1/organizations/{org_id}/tasks/{task_id}/report` turns a finished
audit into a printable page for the client (in Swagger press Download, then open
the .html file in a browser and print it to PDF if needed).

## Try it (demonstration)
1. In `/docs`, open `POST /api/v1/auth/register`, press "Try it out", execute.
2. Copy `access_token`, press **Authorize** (top right), paste it.
3. `GET /api/v1/auth/me` shows your organization id.
4. Create a business with `POST /api/v1/organizations/{org_id}/businesses`.
5. See the history in `GET /api/v1/organizations/{org_id}/audit-logs`.

## Test

    cd backend && python -m pytest

To test on PostgreSQL, set `TEST_DATABASE_URL` to an empty test database
(its tables are deleted on every run).

## Documents
- [Using Ollama (free local AI)](docs/OLLAMA.md)
- [Technical assessment](docs/ASSESSMENT.md)
- [Architecture](docs/ARCHITECTURE.md)
- [API](docs/API.md)
- [Security](docs/SECURITY.md)
- [Roadmap and progress](docs/ROADMAP.md)

Screenshots will be added when the dashboard exists.

## License
No license chosen yet; all rights reserved by the owner.
