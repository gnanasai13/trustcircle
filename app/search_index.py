from elasticsearch import Elasticsearch

from app.core.config import settings
from app.models import Report


class SearchUnavailable(Exception):
    pass


def create_search_client() -> Elasticsearch:
    options = {"request_timeout": settings.elasticsearch_timeout_seconds, "max_retries": 0, "retry_on_timeout": False}
    if settings.elasticsearch_api_key:
        options["api_key"] = settings.elasticsearch_api_key
    return Elasticsearch(settings.elasticsearch_url, **options)


def ensure_report_index(client: Elasticsearch) -> None:
    if client.indices.exists(index=settings.elasticsearch_index):
        return
    try:
        client.indices.create(
            index=settings.elasticsearch_index,
            mappings={
                "properties": {
                    "report_id": {"type": "keyword"},
                    "owner_id": {"type": "keyword"},
                    "report_type": {"type": "keyword"},
                    "source": {"type": "keyword"},
                    "status": {"type": "keyword"},
                    "assessment": {"type": "keyword"},
                    "sanitized_content": {"type": "text"},
                    "finding_text": {"type": "text"},
                    "ai_category": {"type": "keyword"},
                    "ai_explanation": {"type": "text"},
                    "domains": {"type": "keyword"},
                    "indicator_hashes": {"type": "keyword", "index": False},
                    "created_at": {"type": "date"},
                }
            },
        )
    except Exception as exc:
        if "resource_already_exists_exception" not in str(exc):
            raise


def report_document(report: Report) -> dict:
    indicators = report.indicators or {}
    return {
        "report_id": report.id,
        "owner_id": report.owner_id,
        "report_type": report.report_type,
        "source": report.source,
        "status": report.status,
        "assessment": report.assessment,
        "sanitized_content": report.sanitized_content,
        "finding_text": " ".join(item.get("evidence", "") for item in report.findings or []),
        "ai_category": report.ai_analysis.category if report.ai_analysis else "unclear",
        "ai_explanation": report.ai_analysis.explanation if report.ai_analysis else "",
        "domains": indicators.get("domains", []),
        "indicator_hashes": indicators.get("phone_hashes", []) + indicators.get("email_hashes", []) + indicators.get("upi_hashes", []),
        "created_at": report.created_at.isoformat(),
    }


def index_report(report: Report) -> None:
    client = create_search_client()
    try:
        ensure_report_index(client)
        client.index(index=settings.elasticsearch_index, id=report.id, document=report_document(report))
    finally:
        client.close()


def search_reports(query: str, owner_id: str, limit: int, offset: int, status_filter: str | None = None, created_from: str | None = None, created_to: str | None = None) -> tuple[list[str], int]:
    filters = [{"term": {"owner_id": owner_id}}]
    if status_filter:
        filters.append({"term": {"status": status_filter}})
    date_range = {}
    if created_from:
        date_range["gte"] = created_from
    if created_to:
        date_range["lte"] = created_to
    if date_range:
        filters.append({"range": {"created_at": date_range}})

    client = None
    try:
        client = create_search_client()
        ensure_report_index(client)
        response = client.search(
            index=settings.elasticsearch_index,
            from_=offset,
            size=limit,
            query={
                "bool": {
                    "must": [{
                        "multi_match": {
                            "query": query.lower(),
                            "fields": ["sanitized_content^2", "finding_text", "ai_explanation", "domains"],
                            "type": "best_fields",
                        }
                    }],
                    "filter": filters,
                }
            },
            sort=[{"created_at": {"order": "desc"}}],
        )
        hits = response["hits"]
        total = hits["total"]["value"] if isinstance(hits["total"], dict) else hits["total"]
        return [hit["_id"] for hit in hits["hits"]], total
    except Exception as exc:
        raise SearchUnavailable(type(exc).__name__) from exc
    finally:
        if client is not None:
            client.close()
