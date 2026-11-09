# Architecture

```
Browser (React SPA, nginx in Docker)  --HTTPS/JSON-->  FastAPI /api/v1  -->  PostgreSQL
   access token: memory                                   |  \--> private workspace (storage/): ZIP extraction + static analysis only
   refresh token: sessionStorage                          \--> [not built] Redis/Celery --> Jenkins --> Trivy --> ECR --> EC2
Prometheus <-- cAdvisor / Blackbox ; Grafana --> Prometheus      (compose profile "monitoring"; not yet fed into the API)
```

## Frontend
React 18 + TypeScript + Vite + Tailwind (class-based dark mode) + React Router + Axios + Recharts.
* `services/api.ts`: one Axios instance. Request interceptor adds the bearer token; response interceptor performs a
  single-flight refresh on 401 and retries once; failures are normalised into `ApiError` using the backend's
  `{error:{message,details}}` shape.
* `context/`: Auth (session restore from refresh token), Theme, Toast. Data fetching: `hooks/useFetch` (loading/error/poll).
* Honesty rules baked into the UI: a metric the backend reports as `null` renders "N/A" with a reason, never `0`; empty
  chart series render an explicit "No data" state; deployment stages are shown exactly as stored; GitHub "connected"
  state comes from `/github/status`.
* Token trade-off: the backend returns tokens in JSON, so httpOnly cookies are not used. The refresh token in
  sessionStorage is readable by injected script (XSS); mitigations are the short access-token life, rotation with reuse
  detection, no third-party scripts, and nginx security headers. Moving to httpOnly cookies would need a backend change.

## Backend security decisions
* Argon2id password hashes; 15-min JWT access tokens; opaque refresh tokens stored as SHA-256, rotated on use, reuse
  revokes the family. Password change/reset revokes all refresh tokens. Forgot-password never reveals whether an e-mail exists.
* Ownership: every project/deployment/log/report/endpoint/notification query is scoped to the caller; foreign IDs give 404.
  PostgreSQL Row-Level Security is not enabled yet.
* Environment variables: encrypted at rest (Fernet), **write-only through the API** (names and masks only), changes audited
  without values.
* Health-check endpoints: GET/HEAD only, relative paths only, validated.
* ZIP upload: signature + MIME + extension, streamed size cap, entry/ratio/byte caps measured on real bytes, traversal,
  symlink and `.git` rejection, exec bits stripped; uploaded code is never executed by the API.
* Webhooks: HMAC-SHA256, constant-time compare, de-duplicated deliveries.

## Known limitations
No rate limiting. No e-mail delivery. ZIP extraction runs in the request. No worker, so deployments stay `queued`.
No metric collectors, so monitoring series are empty until data is written to `monitoring_metrics`/`health_checks`.
