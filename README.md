# DeployFlow: Automated Cloud-Native Deployment Platform

React + FastAPI platform for importing applications (GitHub URL or ZIP), analysing them, and tracking deployments,
monitoring, logs and security reports per user.

> **Honest status.** The UI, API, auth, per-user isolation, ZIP analysis, webhooks, secrets handling and all data views
> are implemented and tested. The **deployment worker is not built**: nothing runs Jenkins, Docker, Trivy, ECR, Terraform
> or EC2 yet. Deployments are created as `queued` with 12 `pending` stages and stay that way; monitoring and security
> pages show real stored data, which is empty until something writes it. Nothing in the UI fakes any of this.

## What is implemented
| Area | State |
|---|---|
| Auth: register, login, refresh rotation, logout, profile update, change password, forgot/reset password | Done, tested |
| Protected routes, dark/light theme, responsive layout, toasts, confirm dialogs | Done |
| Applications: create (GitHub URL or ZIP), list, details, edit, delete, status, env selection, framework override | Done, tested |
| Development Environment: VS Code-style IDE workspace | Done, tested |
| - Project Explorer: directory tree, create/rename/delete files & folders, file & content search, copy path | Done, tested |
| - Code Editor: Monaco editor, tabs, syntax highlighting, zoom, word wrap, debounced auto-save & Ctrl+S, external change conflict detection | Done, tested |
| - Integrated Terminal: xterm.js, PTY shell, multiple tabs, workspace confinement, process stop (SIGINT), resize, live WebSockets | Done, tested |
| - Centralized Environment Config: dev/testing/prod environments, encrypted storage, masked secrets, template comparison against .env.example, apply & import | Done, tested |
| Environment variables: encrypted, write-only, masked, centralized per environment | Done, tested |
| Deployments: history, details, pipeline view, logs viewer (polling), redeploy, local container runtime deployment | Done, tested |
| Rollback | UI present; API returns 501 (not implemented) |
| Dashboard, Monitoring, API Health (CRUD + history), Logs (app/build/deployment/system), Security reports | Done against real stored data; collectors/scanners that produce data are **not built** |
| GitHub tab | Shows real server status; **App install flow not implemented**, repos are recorded as `unlinked` |
| Notification preferences | Stored; alert generation and e-mail not built |
| Terraform, Jenkins, Trivy, ECR, EC2, Nginx per-app routing, Alertmanager, Postgres RLS, rate limiting | Not built |

## Architecture and layout
See `docs/architecture.md`.
```
backend/   FastAPI app, SQLAlchemy models, Alembic migrations (0001, 0002), 40 tests
frontend/  React + TS + Vite + Tailwind SPA, vitest tests, Dockerfile (nginx)
monitoring/ Prometheus, blackbox, alert rules, Grafana datasource      docs/  architecture notes
docker-compose.yml  postgres, redis, backend, frontend (+ profiles: monitoring, ci)
```

## URLs
Frontend http://localhost:5173 · API http://localhost:8000/api/v1 · Swagger http://localhost:8000/docs ·
Prometheus http://localhost:9090 and Grafana http://localhost:3000 (monitoring profile) · Jenkins http://localhost:8080 (ci profile)

## Prerequisites
Python 3.12+, Node.js 20+ (built with 22), and optionally Docker Desktop and PostgreSQL 16.

## Run locally without Docker (Windows PowerShell)
Backend, terminal 1:
```powershell
cd backend
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
$env:JWT_SECRET_KEY = python -c "import secrets; print(secrets.token_urlsafe(48))"
$env:DATABASE_URL   = "sqlite:///./dev.db"       # or postgresql+psycopg://user:pass@localhost:5432/deployflow
$env:FRONTEND_URL   = "http://localhost:5173"
$env:LOG_RESET_LINKS = "true"                    # dev only: prints password-reset links in this console
alembic upgrade head
uvicorn app.main:app --reload
```
Frontend, terminal 2:
```powershell
cd frontend
Copy-Item .env.example .env
npm install
npm run dev
```
Open http://localhost:5173, register, and create an application. Linux/macOS: same steps with `python3 -m venv .venv && source .venv/bin/activate` and `export VAR=value`.

## Run with Docker Compose
```powershell
Copy-Item .env.example .env
notepad .env        # set POSTGRES_PASSWORD, JWT_SECRET_KEY (python -c "import secrets; print(secrets.token_urlsafe(48))"), GRAFANA_ADMIN_PASSWORD
docker compose config                      # validate first
docker compose up --build                  # postgres, redis, backend, frontend
docker compose --profile monitoring up -d  # + Prometheus, Grafana, cAdvisor, blackbox
docker compose --profile ci up -d          # + Jenkins (high RAM, not integrated yet)
```
`VITE_API_BASE_URL` is baked into the frontend image and used by your browser, so it must be reachable from the host.
CORS allows only `FRONTEND_URL`. **Compose has not been run by the author's tooling (no Docker in the build sandbox).**

## Tests
```powershell
cd backend;  pytest -q                     # 40 tests
cd frontend; npm test                      # 7 unit/component tests
# Optional: frontend service layer + every page against a LIVE backend (start it with FRONTEND_URL=http://localhost:3000):
$env:VITE_API_BASE_URL="http://localhost:8000/api/v1"; $env:VITE_INTEGRATION="1"; npm test
npm run build                              # type-check + production build
```
**Executed when this version was built:** backend 40/40; frontend 7/7 unit; the 2 live-integration tests (full user journey
through the real Axios services incl. token refresh and cross-user isolation, and rendering of all 13 authenticated routes
with real data) against a real running backend on SQLite; `tsc` clean; production build. **Not verified:** Docker Compose
startup, PostgreSQL runtime (migrations were checked on SQLite and rendered as PostgreSQL DDL), a real browser (console errors,
visual/responsive layout; layouts use responsive Tailwind classes but were not inspected on screen), ESLint (not configured).

## Configuration needing external credentials
GitHub App (`GITHUB_APP_ID`, `GITHUB_PRIVATE_KEY`, `GITHUB_WEBHOOK_SECRET`; the webhook endpoint already verifies signatures once the
secret is set), Jenkins, AWS and S3 values are listed in `.env.example`. Their integrations are not implemented yet, so the app reports
them as unavailable instead of pretending to be connected. Never commit `.env`.

## Security notes
Passwords are never stored client-side. The access token is held in memory and the refresh token in `sessionStorage`; see the
trade-off in `docs/architecture.md`. Env-var values are encrypted and never returned by the API.

## Remaining work
1. Celery worker + Jenkins pipelines + Docker build + Trivy + ECR, writing stage/log/security records (the UI already displays them).
2. GitHub App install flow and repository listing.
3. Terraform (VPC/EC2/ECR, cost guard, destroy docs), EC2 deploy, Nginx routing, live URL, rollback.
4. Metric collectors and health-check runner feeding `health_checks`/`monitoring_metrics`, alert generation, Alertmanager, Grafana dashboards.
5. E-mail delivery, rate limiting, Postgres RLS, httpOnly-cookie sessions, ESLint, browser E2E tests.
