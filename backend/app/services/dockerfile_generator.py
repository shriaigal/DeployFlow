"""Dynamic multi-stage Dockerfile generator driven by BuildPlan."""
from __future__ import annotations

from pathlib import Path
from typing import Any
from app.buildpacks.base import BuildPlan


def generate_dockerfile(plan: BuildPlan, repo_path: Path | None = None) -> str:
    """Generate a production-ready, multi-stage Dockerfile based on the BuildPlan.
    If the repository has a custom Dockerfile, returns its content unmodified."""
    if repo_path:
        p = Path(repo_path)
        for name in ("Dockerfile", "dockerfile", "Dockerfile.prod"):
            df = p / name
            if df.is_file():
                return df.read_text(encoding="utf-8", errors="ignore")

    lang = plan.language.lower()
    fw = plan.framework.lower()
    port = plan.internal_port or 8000
    health_path = plan.health_path or "/"

    # 1. Static HTML or Frontend SPA (React, Vite, Vue, Angular, Svelte)
    if lang in ("html", "static") or fw in ("static", "static-build", "react-vite", "vue-vite", "svelte-vite", "vite", "create-react-app", "react", "vue", "angular", "svelte"):
        dist_dir = plan.static_output_dir or "dist"
        return f"""FROM nginx:1.27-alpine
COPY {dist_dir}/ /usr/share/nginx/html/
RUN chown -R nginx:nginx /usr/share/nginx/html && chmod -R 755 /usr/share/nginx/html
EXPOSE {port}
HEALTHCHECK --interval=15s --timeout=3s --start-period=5s CMD wget -q --spider http://127.0.0.1:{port}{health_path} || exit 1
CMD ["nginx", "-g", "daemon off;"]
"""

    # 2. Python (Flask, FastAPI, Django, Streamlit, generic)
    if lang == "python":
        start_cmd = plan.start_command or f"gunicorn -b 0.0.0.0:{port} app:app"
        return f"""FROM python:3.12-slim
WORKDIR /app
RUN groupadd -r appuser && useradd -r -g appuser -d /app -s /sbin/nologin appuser
COPY requirements.txt* pyproject.toml* Pipfile* ./
RUN if [ -f requirements.txt ]; then pip install --no-cache-dir -r requirements.txt; fi
COPY . .
RUN chown -R appuser:appuser /app
USER appuser
ENV PORT={port} PYTHONUNBUFFERED=1
EXPOSE {port}
HEALTHCHECK --interval=15s --timeout=3s --start-period=10s CMD python3 -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:{port}{health_path}')" || exit 1
CMD {start_cmd.split()}
"""

    # 3. Node.js (Express, NestJS, Next.js, Nuxt, generic)
    if lang in ("javascript", "typescript", "node"):
        start_cmd = plan.start_command or "node server.js"
        return f"""FROM node:22-bookworm-slim
WORKDIR /app
RUN groupadd -r appuser && useradd -r -g appuser -d /app -s /sbin/nologin appuser
COPY package*.json pnpm-lock.yaml* yarn.lock* ./
RUN if [ -f package-lock.json ]; then npm ci --omit=dev --legacy-peer-deps; elif [ -f yarn.lock ]; then corepack enable && yarn install --production; elif [ -f pnpm-lock.yaml ]; then corepack enable && pnpm install --prod; else npm install --omit=dev --legacy-peer-deps; fi
COPY . .
RUN chown -R appuser:appuser /app
USER appuser
ENV PORT={port} NODE_ENV=production
EXPOSE {port}
HEALTHCHECK --interval=15s --timeout=3s --start-period=10s CMD node -e "require('http').get('http://127.0.0.1:{port}{health_path}', (r) => process.exit(r.statusCode < 400 ? 0 : 1))" || exit 1
CMD {start_cmd.split()}
"""

    # 4. Java (Maven or Gradle)
    if lang in ("java", "kotlin", "jvm"):
        return f"""FROM maven:3.9-eclipse-temurin-17-alpine AS builder
WORKDIR /build
COPY pom.xml ./
RUN mvn dependency:go-offline -B 2>/dev/null || true
COPY src ./src
RUN mvn clean package -DskipTests -B

FROM eclipse-temurin:17-jre-alpine
WORKDIR /app
RUN addgroup -S appgroup && adduser -S appuser -G appgroup
COPY --from=builder /build/target/*.jar app.jar
RUN chown -R appuser:appgroup /app
USER appuser
ENV PORT={port} SERVER_PORT={port}
EXPOSE {port}
HEALTHCHECK --interval=15s --timeout=3s --start-period=15s CMD wget -q --spider http://127.0.0.1:{port}{health_path} || exit 1
ENTRYPOINT ["java", "-jar", "app.jar"]
"""

    # 5. Go (Multi-stage build)
    if lang == "go":
        return f"""FROM golang:1.22-alpine AS builder
WORKDIR /build
COPY go.mod go.sum* ./
RUN go mod download
COPY . .
RUN CGO_ENABLED=0 GOOS=linux go build -ldflags="-s -w" -o app .

FROM alpine:3.20
WORKDIR /app
RUN addgroup -S appgroup && adduser -S appuser -G appgroup
COPY --from=builder /build/app .
RUN chown -R appuser:appgroup /app
USER appuser
ENV PORT={port}
EXPOSE {port}
HEALTHCHECK --interval=15s --timeout=3s --start-period=5s CMD wget -q --spider http://127.0.0.1:{port}{health_path} || exit 1
ENTRYPOINT ["./app"]
"""

    # 6. PHP (Laravel / Symfony / Generic)
    if lang == "php":
        return f"""FROM php:8.2-cli-alpine
WORKDIR /app
RUN addgroup -S appgroup && adduser -S appuser -G appgroup
COPY . .
RUN chown -R appuser:appgroup /app
USER appuser
ENV PORT={port}
EXPOSE {port}
HEALTHCHECK --interval=15s --timeout=3s --start-period=5s CMD php -r "file_get_contents('http://127.0.0.1:{port}{health_path}');" || exit 1
CMD ["php", "-S", "0.0.0.0:{port}"]
"""

    # 7. Ruby (Rails / Sinatra)
    if lang == "ruby":
        start_cmd = plan.start_command or f"bundle exec ruby app.rb -p {port} -o 0.0.0.0"
        return f"""FROM ruby:3.2-slim
WORKDIR /app
RUN groupadd -r appuser && useradd -r -g appuser -d /app -s /sbin/nologin appuser
COPY Gemfile* ./
RUN bundle install --jobs 4 --retry 3
COPY . .
RUN chown -R appuser:appuser /app
USER appuser
ENV PORT={port} RAILS_ENV=production
EXPOSE {port}
HEALTHCHECK --interval=15s --timeout=3s --start-period=10s CMD ruby -e "require 'net/http'; exit(Net::HTTP.get_response(URI('http://127.0.0.1:{port}{health_path}')).code.to_i < 400 ? 0 : 1)" || exit 1
CMD {start_cmd.split()}
"""

    # 8. .NET (ASP.NET Core)
    if lang in ("csharp", "dotnet"):
        return f"""FROM mcr.microsoft.com/dotnet/sdk:8.0 AS build
WORKDIR /src
COPY *.csproj ./
RUN dotnet restore
COPY . .
RUN dotnet publish -c Release -o /app/publish

FROM mcr.microsoft.com/dotnet/aspnet:8.0
WORKDIR /app
COPY --from=build /app/publish .
USER $APP_UID
ENV ASPNETCORE_URLS=http://+:{port} PORT={port}
EXPOSE {port}
HEALTHCHECK --interval=15s --timeout=3s --start-period=10s CMD wget -q --spider http://127.0.0.1:{port}{health_path} || exit 1
ENTRYPOINT ["dotnet", "app.dll"]
"""

    # 9. Rust (Multi-stage build)
    if lang == "rust":
        return f"""FROM rust:1.78-slim AS builder
WORKDIR /build
COPY Cargo.toml Cargo.lock* ./
RUN mkdir src && echo "fn main() {{}}" > src/main.rs && cargo build --release && rm -rf src
COPY . .
RUN cargo build --release

FROM debian:bookworm-slim
WORKDIR /app
RUN groupadd -r appuser && useradd -r -g appuser -d /app -s /sbin/nologin appuser
COPY --from=builder /build/target/release/app .
RUN chown -R appuser:appuser /app
USER appuser
ENV PORT={port}
EXPOSE {port}
HEALTHCHECK --interval=15s --timeout=3s --start-period=5s CMD wget -q --spider http://127.0.0.1:{port}{health_path} || exit 1
ENTRYPOINT ["./app"]
"""

    # Fallback generic container
    return f"""FROM deployflow-runtime-base:1.0
COPY . /app
WORKDIR /app
ENV PORT={port}
EXPOSE {port}
HEALTHCHECK --interval=15s --timeout=3s --start-period=5s CMD wget -q --spider http://127.0.0.1:{port}{health_path} || exit 1
CMD ["python3", "-m", "http.server", "{port}"]
"""
