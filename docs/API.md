# API

Interactive documentation: `/docs` on a running server. Machine-readable:
[openapi.json](openapi.json).

Send `Authorization: Bearer <token>` on every non-public request.

| Method | Path | Who |
|---|---|---|
| POST | `/api/v1/auth/register` | public |
| POST | `/api/v1/auth/login` | public |
| GET | `/api/v1/auth/me` | logged in |
| GET | `/api/v1/organizations/{org_id}/members` | any member |
| POST | `/api/v1/organizations/{org_id}/members` | owner, admin |
| DELETE | `/api/v1/organizations/{org_id}/members/{user_id}` | owner, admin |
| GET | `/api/v1/organizations/{org_id}/audit-logs` | owner, admin |
| POST | `/api/v1/organizations/{org_id}/businesses` | owner, admin, member |
| GET | `/api/v1/organizations/{org_id}/businesses` | any member |
| GET | `/api/v1/organizations/{org_id}/businesses/{business_id}` | any member |
| PATCH | `/api/v1/organizations/{org_id}/businesses/{business_id}` | owner, admin, member |
| DELETE | `/api/v1/organizations/{org_id}/businesses/{business_id}` | owner, admin |
| POST | `/api/v1/organizations/{org_id}/businesses/{business_id}/plan` | owner, admin, member |
| POST | `/api/v1/organizations/{org_id}/businesses/{business_id}/seo-audit` | owner, admin, member |
| POST | `/api/v1/organizations/{org_id}/businesses/{business_id}/seo-site-audit` | owner, admin, member |
| POST | `/api/v1/organizations/{org_id}/businesses/{business_id}/product-descriptions` | owner, admin, member |
| POST | `/api/v1/organizations/{org_id}/businesses/{business_id}/social-calendar` | owner, admin, member |
| POST | `/api/v1/organizations/{org_id}/businesses/{business_id}/competitor-compare` | owner, admin, member |
| POST | `/api/v1/organizations/{org_id}/businesses/{business_id}/ads-proposal` | owner, admin, member |
| POST | `/api/v1/organizations/{org_id}/businesses/{business_id}/run-pending` | owner, admin, member |
| GET | `/api/v1/organizations/{org_id}/tasks` | any member |
| GET | `/api/v1/organizations/{org_id}/tasks/{task_id}` | any member |
| GET | `/api/v1/organizations/{org_id}/tasks/{task_id}/report` | any member |
| POST | `/api/v1/organizations/{org_id}/tasks/{task_id}/run` | owner, admin, member |
| POST | `/api/v1/organizations/{org_id}/tasks/{task_id}/approve` | owner, admin |
| POST | `/api/v1/organizations/{org_id}/tasks/{task_id}/reject` | owner, admin |
| GET | `/api/v1/organizations/{org_id}/ai-usage` | owner, admin |
| PUT | `/api/v1/organizations/{org_id}/ai-budget` | owner, admin |
| GET | `/health` | public |

## Task statuses
`awaiting_approval` -> `approved` -> `running` -> `completed`
`pending` -> `running` -> `completed`. A failed attempt goes back to
`pending` or `approved` until `max_attempts` (3) is reached, then `failed`.
`rejected` tasks never run. Approving or rejecting is only possible from
`awaiting_approval`.

Errors: 401 not logged in, 403 role not allowed, 404 not found (also returned
to outsiders), 409 conflict or wrong task state, 422 invalid input, 429 too many logins.
