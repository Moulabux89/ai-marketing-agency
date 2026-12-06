# Security and maintenance

## In place
- Passwords hashed with bcrypt; minimum 10 characters
- Expiring signed tokens; app will not start with a missing or short secret
- Tenant isolation and role checks, covered by tests
- Audit log with no edit or delete endpoint (database administrators can still change it)
- Login rate limit per email and address

- Website audits cannot be used to reach private networks (SSRF protection): only http/https on
  ports 80 and 443, every address and every redirect is checked, the address actually connected to
  is checked again, pages are cut at 1 MB, 10 second timeouts, 10 audits an hour per client
- The audit report page escapes every text that came from the audited website, and is sent with a
  Content-Security-Policy that blocks scripts
- Approval gate: ad proposals cannot run before an owner or admin approves
- AI budget per client (default $5 a month, 0 switches AI off); cost recorded per call

## Known gaps
- Website audit: the check of the connected address happens after the connection is made, so in a
  rare DNS-swap attack one read-only request could still reach a private address (the answer is
  discarded). Running the server in a network without access to internal systems closes this fully
- The audit identifies itself as AIMarketingAgencyBot and does not read robots.txt rules for the
  page itself. It reads one public page per audit, like a browser would. The competitor comparison
  reads one public page of each competitor the same way. Do not use it on sites you have no right to
  read, and do not host this service publicly yet
- No rate limit on registration or per address across many emails
- Rate limit is per process and resets on restart; behind a proxy it needs
  trusted forwarded-address settings
- No email verification, password reset, logout/token revocation or 2FA
- Registration reveals whether an email already has an account
- Members are added without an invitation they accept
- No PostgreSQL row-level security
- Budget is a soft limit: a call that starts under the limit can end slightly over it
- A task left in `running` after a server crash is not recovered automatically
- Agents run inside the web request. Slow real AI calls will need background workers (Step 7)
- Business details go into AI prompts. When real models and tools are added, agent output must
  be treated as untrusted and any action must go through approval
- Ollama address comes only from server settings, never from users. Agent text from small local models can be wrong or odd and must be reviewed
- Token counts are estimates (characters / 4) until a real provider reports exact numbers
- HTTPS must be provided by the hosting platform

## Not yet built
Encrypted storage of client API keys, advertising spend limits (no ad spending exists yet).

## Backup and recovery (PostgreSQL)

    docker compose exec -T db pg_dump -U agency -Fc agency > backup.dump
    docker compose exec -T db pg_restore -U agency -d agency --clean --if-exists < backup.dump

These commands are not yet tested here. Practise a restore before relying on it.
