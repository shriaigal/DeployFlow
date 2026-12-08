from fastapi import APIRouter

from app.api.v1 import (auth, dashboard, deployments, envvars, logs, monitoring, notifications, projects,
                        security, settings, terminal, uploads, webhooks, workspace)

api_router = APIRouter(prefix="/api/v1")
for m in (auth, projects, envvars, uploads, webhooks, deployments, notifications, dashboard, monitoring, logs, security, settings, workspace, terminal):
    api_router.include_router(m.router)
