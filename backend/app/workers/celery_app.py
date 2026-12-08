
from celery import Celery
from celery.schedules import schedule

from app.core.config import get_settings

settings = get_settings()

celery_app = Celery(
    "deployflow",
    broker=settings.redis_url,
    backend=settings.redis_url,
    include=[
        "app.workers.tasks",
        "app.workers.monitoring_tasks",
    ],
)

celery_app.conf.update(
    task_serializer="json",
    accept_content=["json"],
    result_serializer="json",
    timezone="UTC",
    enable_utc=True,
    task_track_started=True,
    broker_connection_retry_on_startup=True,

    beat_schedule={
        "collect-application-health-every-15-seconds": {
            "task": "app.workers.monitoring_tasks.collect_due_health_checks",
            "schedule": schedule(run_every=15.0),
        },
        "collect-container-metrics-every-30-seconds": {
            "task": "app.workers.monitoring_tasks.collect_container_metrics",
            "schedule": schedule(run_every=30.0),
        },
    },
)
