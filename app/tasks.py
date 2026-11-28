from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError

from app.celery_app import celery_app
from app.ai_classifier import classify_message
from app.core.config import settings
from app.correlation import correlate_report
from app.db import SessionLocal
from app.embeddings import create_message_embedding
from app.investigation import analyze_prepared
from app.models import AIAnalysis, MessageEmbedding, OutboxEvent, Report, utc_now
from app.threat_intel import check_report_domains
from app.search_index import index_report as index_report_document


@celery_app.task(name="trustcircle.dispatch_outbox")
def dispatch_outbox(batch_size: int = 50) -> int:
    db = SessionLocal()
    dispatched = 0
    try:
        statement = (
            select(OutboxEvent)
            .where(OutboxEvent.published_at.is_(None), OutboxEvent.dead_lettered_at.is_(None))
            .order_by(OutboxEvent.created_at.asc())
            .limit(batch_size)
            .with_for_update(skip_locked=True)
        )
        events = list(db.scalars(statement))
        for event in events:
            if event.event_type == "report.search_index.requested":
                try:
                    index_report_task.delay(event.aggregate_id, event.id)
                    event.published_at = utc_now()
                    event.attempts += 1
                    event.last_error = None
                    dispatched += 1
                    continue
                except Exception as exc:
                    event.attempts += 1
                    event.last_error = str(exc)[:2000]
                    if event.attempts >= settings.outbox_max_attempts:
                        event.dead_lettered_at = utc_now()
                    continue
            if event.event_type != "report.investigation.requested":
                event.attempts += 1
                event.last_error = f"Unsupported outbox event: {event.event_type}"
                if event.attempts >= settings.outbox_max_attempts:
                    event.dead_lettered_at = utc_now()
                continue
            try:
                process_report.delay(event.aggregate_id, event.id)
                event.published_at = utc_now()
                event.attempts += 1
                event.last_error = None
                dispatched += 1
            except Exception as exc:
                event.attempts += 1
                event.last_error = str(exc)[:2000]
                if event.attempts >= settings.outbox_max_attempts:
                    event.dead_lettered_at = utc_now()
        db.commit()
        return dispatched
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


@celery_app.task(bind=True, name="trustcircle.process_report", max_retries=5)
def process_report(self, report_id: str, outbox_event_id: str | None = None) -> dict:
    db = SessionLocal()
    try:
        report = db.scalar(select(Report).where(Report.id == report_id).with_for_update())
        if report is None:
            return {"report_id": report_id, "status": "missing"}
        if report.status in {"completed", "failed"}:
            return {"report_id": report_id, "status": report.status}

        intel_matches = check_report_domains(db, report)
        result = analyze_prepared(report.sanitized_content, report.indicators or {}, intel_matches)
        ai_result = classify_message(report.sanitized_content)
        db.add(AIAnalysis(report_id=report.id, **ai_result))
        embedding_result = create_message_embedding(report.sanitized_content)
        db.add(MessageEmbedding(report_id=report.id, **embedding_result))
        db.flush()
        prior = db.scalar(
            select(Report.id).where(
                Report.owner_id == report.owner_id,
                Report.fingerprint == report.fingerprint,
                Report.id != report.id,
            ).limit(1)
        )
        if prior:
            result["findings"].append({
                "type": "duplicate_report",
                "severity": "low",
                "evidence": "This normalized message matches a report previously submitted by this account",
                "rule_version": "rules-1",
            })

        report.findings = result["findings"]
        report.assessment = result["assessment"]
        correlate_report(db, report)
        report.status = "completed"
        db.add(OutboxEvent(
            event_type="report.search_index.requested",
            aggregate_id=report.id,
            payload={"report_id": report.id},
        ))
        db.commit()
        return {"report_id": report_id, "status": "completed"}
    except SQLAlchemyError as exc:
        db.rollback()
        if self.request.retries >= self.max_retries:
            failed = db.get(Report, report_id)
            if failed is not None:
                failed.status = "failed"
            if outbox_event_id:
                event = db.get(OutboxEvent, outbox_event_id)
                if event is not None:
                    event.dead_lettered_at = utc_now()
                    event.last_error = type(exc).__name__
            db.commit()
            raise
        raise self.retry(exc=exc, countdown=min(60, 2 ** (self.request.retries + 1)))
    except Exception:
        db.rollback()
        failed = db.get(Report, report_id)
        if failed is not None:
            failed.status = "failed"
        if outbox_event_id:
            event = db.get(OutboxEvent, outbox_event_id)
            if event is not None:
                event.dead_lettered_at = utc_now()
                event.last_error = "ProcessingError"
        db.commit()
        raise
    finally:
        db.close()


@celery_app.task(bind=True, name="trustcircle.index_report", max_retries=5)
def index_report_task(self, report_id: str, outbox_event_id: str) -> dict:
    db = SessionLocal()
    try:
        report = db.get(Report, report_id)
        if report is None:
            event = db.get(OutboxEvent, outbox_event_id)
            if event is not None:
                event.dead_lettered_at = utc_now()
                event.last_error = "Report no longer exists in PostgreSQL"
                db.commit()
            return {"report_id": report_id, "status": "missing"}
        index_report_document(report)
        return {"report_id": report_id, "status": "indexed"}
    except Exception as exc:
        db.rollback()
        if self.request.retries >= self.max_retries:
            event = db.get(OutboxEvent, outbox_event_id)
            if event is not None:
                event.dead_lettered_at = utc_now()
                event.last_error = type(exc).__name__
                db.commit()
            raise
        raise self.retry(exc=exc, countdown=min(120, 2 ** (self.request.retries + 1)))
    finally:
        db.close()
