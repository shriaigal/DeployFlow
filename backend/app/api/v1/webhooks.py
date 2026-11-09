from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.db import get_db
from app.models import Project, Repository, WebhookEvent
from app.services.deployments import create_deployment
from app.services.github_signature import verify_signature

router = APIRouter(prefix="/webhooks", tags=["webhooks"])


@router.post("/github")
async def github_webhook(request: Request, db: Session = Depends(get_db)):
    secret = get_settings().github_webhook_secret
    if not secret:
        raise HTTPException(503, "GitHub webhook secret is not configured")
    body = await request.body()
    if not verify_signature(secret, body, request.headers.get("X-Hub-Signature-256")):
        raise HTTPException(401, "Invalid webhook signature")
    delivery = request.headers.get("X-GitHub-Delivery")
    event = request.headers.get("X-GitHub-Event", "")
    if not delivery:
        raise HTTPException(400, "Missing X-GitHub-Delivery")
    if db.scalar(select(WebhookEvent).where(WebhookEvent.delivery_id == delivery)):
        return {"status": "duplicate"}
    payload = await request.json()

    repo = None
    if event == "push" and isinstance(payload, dict):
        url = (payload.get("repository") or {}).get("html_url")
        branch = (payload.get("ref") or "").removeprefix("refs/heads/")
        if url:
            repo = db.scalar(select(Repository).where(Repository.url == url, Repository.branch == branch))
    db.add(WebhookEvent(repository_id=repo.id if repo else None, delivery_id=delivery, event_type=event,
                        payload={"ref": payload.get("ref"), "after": payload.get("after"),
                                 "repository": (payload.get("repository") or {}).get("full_name")}, processed=bool(repo)))
    if repo:
        sha = payload.get("after")
        repo.last_commit_sha = sha
        create_deployment(db, db.get(Project, repo.project_id), "webhook", sha)
    db.commit()
    return {"status": "queued" if repo else "ignored"}
