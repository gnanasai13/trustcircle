from celery import Celery

from app.core.config import settings

celery_app = Celery(
    "trustcircle",
    broker=settings.celery_broker_url,
    backend=settings.celery_result_backend,
    include=["app.tasks"],
)
celery_app.conf.update(
    accept_content=["json"],
    task_serializer="json",
    result_serializer="json",
    timezone="UTC",
    enable_utc=True,
    task_track_started=True,
    beat_schedule={
        "dispatch-report-outbox": {
            "task": "trustcircle.dispatch_outbox",
            "schedule": 5.0,
        }
    },
)
