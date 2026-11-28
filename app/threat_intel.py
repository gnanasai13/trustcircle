from datetime import datetime, timedelta, timezone
from typing import Protocol

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models import Report, ThreatIntelMatch


class ThreatIntelProvider(Protocol):
    name: str

    def check_domain(self, domain: str) -> dict: ...


class MockThreatIntelProvider:
    name = "mock"

    def __init__(self, listed_domains: str = "") -> None:
        self.listed_domains = {item.strip().lower() for item in listed_domains.split(",") if item.strip()}

    def check_domain(self, domain: str) -> dict:
        listed = domain.lower() in self.listed_domains
        return {
            "status": "listed" if listed else "not_listed",
            "details": {"source": "local mock provider", "match_count": 1 if listed else 0},
        }


class URLhausProvider:
    name = "urlhaus"
    endpoint = "https://urlhaus-api.abuse.ch/v1/host/"

    def __init__(self, auth_key: str, timeout_seconds: float = 5.0) -> None:
        self.auth_key = auth_key
        self.timeout_seconds = timeout_seconds

    def check_domain(self, domain: str) -> dict:
        response = httpx.post(
            self.endpoint,
            data={"host": domain},
            headers={"Auth-Key": self.auth_key},
            timeout=self.timeout_seconds,
        )
        response.raise_for_status()
        payload = response.json()
        query_status = payload.get("query_status")
        if query_status == "no_results":
            return {"status": "not_listed", "details": {"query_status": query_status}}
        if query_status != "ok":
            raise ValueError(f"URLhaus returned query status {query_status!r}")
        return {
            "status": "listed",
            "details": {
                "reference": payload.get("urlhaus_reference"),
                "first_seen": payload.get("firstseen"),
                "url_count": int(payload.get("url_count", 0)),
                "blacklists": payload.get("blacklists", {}),
            },
        }


class UnconfiguredThreatIntelProvider:
    def __init__(self, name: str) -> None:
        self.name = name

    def check_domain(self, domain: str) -> dict:
        return {"status": "not_configured", "details": {"reason": "Provider credentials are not configured"}}


def get_provider() -> ThreatIntelProvider:
    if settings.threat_intel_provider.lower() == "mock":
        return MockThreatIntelProvider(settings.mock_threat_domains)
    if settings.threat_intel_provider.lower() == "urlhaus":
        if settings.urlhaus_auth_key:
            return URLhausProvider(settings.urlhaus_auth_key, settings.threat_intel_timeout_seconds)
        return UnconfiguredThreatIntelProvider("urlhaus")
    return UnconfiguredThreatIntelProvider(settings.threat_intel_provider.lower() or "disabled")


def check_report_domains(db: Session, report: Report) -> list[ThreatIntelMatch]:
    provider = get_provider()
    now = datetime.now(timezone.utc)
    cache_cutoff = now - timedelta(minutes=settings.threat_intel_cache_minutes)
    domains = sorted(set((report.indicators or {}).get("domains", [])))
    results: list[ThreatIntelMatch] = []

    for index, domain in enumerate(domains):
        if index >= settings.threat_intel_max_domains:
            result = {"status": "not_checked", "details": {"reason": "Per-report domain lookup limit reached"}}
            source_checked_at = now
            cached = False
        else:
            cached_result = db.scalar(
                select(ThreatIntelMatch)
                .where(
                    ThreatIntelMatch.provider == provider.name,
                    ThreatIntelMatch.indicator_value == domain,
                    ThreatIntelMatch.status.in_(["listed", "not_listed"]),
                    ThreatIntelMatch.source_checked_at >= cache_cutoff,
                )
                .order_by(ThreatIntelMatch.source_checked_at.desc())
                .limit(1)
            )
            if cached_result is not None:
                result = {"status": cached_result.status, "details": cached_result.details}
                source_checked_at = cached_result.source_checked_at
                cached = True
            else:
                try:
                    result = provider.check_domain(domain)
                    source_checked_at = now
                except Exception as exc:
                    result = {"status": "unavailable", "details": {"error_type": type(exc).__name__}}
                    source_checked_at = now
                cached = False

        match = ThreatIntelMatch(
            report_id=report.id,
            provider=provider.name,
            indicator_value=domain,
            status=result["status"],
            details=result.get("details", {}),
            checked_at=now,
            source_checked_at=source_checked_at,
            cached=cached,
        )
        db.add(match)
        results.append(match)
    return results
