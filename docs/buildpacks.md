# DeployFlow Universal Buildpack Architecture

DeployFlow implements a plugin-based Buildpack system providing automated detection, planning, building, and deployment for multi-language, multi-framework applications.

---

## 1. Core Architecture

The Buildpack system is located in `backend/app/buildpacks/`:

```
backend/app/buildpacks/
├── __init__.py           # Package exports
├── base.py               # Buildpack base class, DetectionResult, BuildPlan
├── compose.py            # Docker Compose multi-service buildpack
├── dockerfile.py         # Custom Dockerfile buildpack (Highest priority)
├── dotnet.py             # .NET 8 / ASP.NET Core buildpack
├── frontend.py           # Frontend SPAs (React, Vite, Vue, Angular, Svelte)
├── golang.py             # Go (Gin, Fiber, Echo) buildpack
├── java.py               # Java & Kotlin (Maven, Gradle, Spring Boot, Quarkus)
├── monorepo.py           # Monorepo multi-component scanner
├── node.py               # Node.js (Express, NestJS, Next.js, Nuxt)
├── php.py                # PHP (Laravel, Symfony, Composer)
├── python.py             # Python (Flask, FastAPI, Django, Streamlit)
├── registry.py           # Central BuildpackRegistry
├── ruby.py               # Ruby (Rails, Sinatra, Puma)
├── rust.py               # Rust (Axum, Actix Web, Cargo)
└── static.py             # Static HTML/CSS/JS websites
```

---

## 2. Detection & BuildPlan Schema

When an application is analyzed or uploaded, the `BuildpackRegistry` evaluates registered buildpacks and outputs a deterministic `BuildPlan`:

```json
{
  "language": "python",
  "framework": "fastapi",
  "runtime_image": "python:3.12-slim",
  "install_command": "pip install -r requirements.txt",
  "build_command": "",
  "test_command": "pytest",
  "start_command": "uvicorn main:app --host 0.0.0.0 --port 8000",
  "internal_port": 8000,
  "health_path": "/",
  "required_services": ["postgres", "redis"],
  "env_vars": {
    "PORT": "8000",
    "PYTHONUNBUFFERED": "1"
  },
  "static_output_dir": null,
  "notes": ["Python fastapi application."],
  "status": "supported",
  "unsupported_reason": null,
  "service_role": "backend"
}
```

If an unknown repository with no supported manifests is provided, it is **never** falsely auto-scaffolded as Flask; it cleanly returns `status: "unsupported"` with an actionable `unsupported_reason`.

---

## 3. Supported Technologies Matrix

| Language / Stack | Frameworks / Manifests | Package Manager | Runtime Image | Internal Port |
| :--- | :--- | :--- | :--- | :--- |
| **Custom Docker** | `Dockerfile`, `Dockerfile.prod` | Docker | Preserved custom Dockerfile | From `EXPOSE` or `8080` |
| **Docker Compose** | `docker-compose.yml`, `compose.yaml` | Compose | Multi-container orchestration | `80` |
| **Python** | Flask, FastAPI, Django, Streamlit | pip, poetry, pipenv | `python:3.12-slim` | `8000` / `8501` |
| **Node.js** | Express, NestJS, Next.js, Nuxt, Deno | npm, yarn, pnpm, deno | `node:22-bookworm-slim` | `8000` / `3000` |
| **Frontend SPAs** | React, Vite, Vue, Angular, Svelte | npm, yarn, pnpm | `nginx:1.27-alpine` | `80` |
| **Static HTML** | `index.html` (pure static) | None | `nginx:1.27-alpine` | `80` |
| **Java & Kotlin** | Spring Boot, Quarkus, Maven, Gradle | Maven, Gradle | `eclipse-temurin:17-jre-alpine` | `8080` |
| **Go** | Gin, Fiber, Echo, standard net/http | Go modules | `alpine:3.20` | `8080` / `3000` |
| **PHP** | Laravel, Symfony, Composer | Composer | `php:8.2-cli-alpine` | `8000` |
| **Ruby** | Ruby on Rails, Sinatra, Puma | Bundler | `ruby:3.2-slim` | `3000` |
| **.NET (C#)** | ASP.NET Core, Minimal APIs (`.csproj`) | dotnet CLI | `mcr.microsoft.com/dotnet/aspnet:8.0` | `8080` |
| **Rust** | Axum, Actix Web, Rocket (`Cargo.toml`) | Cargo | `debian:bookworm-slim` | `8080` / `3000` |
| **Monorepos** | Any multi-service subdirectories | Multi-manager | Multi-component orchestration | Primary backend port |

---

## 4. Sidecar Backing Services

When an application requires database or caching services (e.g., Mongoose requires MongoDB, Django requires PostgreSQL):
1. Sidecars (`deployflow-sidecar-mongo`, `deployflow-postgres-1`, `deployflow-redis-1`) run on the shared local Docker network (`deployflow_default`).
2. Standard connection URIs (`DATABASE_URL`, `MONGO_URI`, `REDIS_URL`) are automatically wired into container runtime environment variables.
3. No monkeypatching, no fake `mongomock`, and no mock SQLite overrides. Real database connections are verified.

---

## 5. API Endpoints

- `GET /api/v1/projects/{id}/plan` — Inspect the analyzed BuildPlan for a project.
- `PUT /api/v1/projects/{id}/plan` — Override build commands, environment variables, or test options (`skip_tests: true`).
