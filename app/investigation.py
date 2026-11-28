import hashlib
import hmac
import re
from urllib.parse import urlsplit, urlunsplit

from app.core.config import settings

URL_RE = re.compile(r"\b(?:https?://|www\.)[^\s<>\]\[(){}\"']+", re.IGNORECASE)
EMAIL_RE = re.compile(r"\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b", re.IGNORECASE)
PHONE_RE = re.compile(r"(?<!\w)(?:\+?\d[\d .()-]{7,}\d)(?!\w)")
UPI_RE = re.compile(r"\b[a-zA-Z0-9._-]{2,256}@[a-zA-Z][a-zA-Z0-9.-]{1,63}\b")
OTP_RE = re.compile(r"(\b(?:OTP|one[- ]time password)(?:\s*(?:is|:|=))?\s*)\d{4,8}\b", re.IGNORECASE)
ACCOUNT_RE = re.compile(r"(\b(?:account(?:\s+number)?|a/c)(?:\s*(?:is|:|=))?\s*)(?:\d[ -]?){8,18}\b", re.IGNORECASE)

URGENCY_TERMS = ("immediately", "urgent", "within 24 hours", "today", "expires", "will be blocked", "suspended")
ACTION_TERMS = ("verify", "update", "confirm", "click", "pay", "transfer", "share", "send")
SENSITIVE_TERMS = ("password", "otp", "pin", "cvv", "card number", "netbanking")
SHORTENERS = {"bit.ly", "tinyurl.com", "t.co", "is.gd", "cutt.ly"}


def keyed_digest(value: str) -> str:
    return hmac.new(settings.indicator_hmac_key.encode(), value.encode(), hashlib.sha256).hexdigest()


def normalize_url(raw: str) -> tuple[str, str] | None:
    candidate = raw.rstrip(".,!?;:")
    if candidate.lower().startswith("www."):
        candidate = "https://" + candidate
    try:
        parts = urlsplit(candidate)
        hostname = (parts.hostname or "").encode("idna").decode("ascii").lower().rstrip(".")
        if not hostname or "." not in hostname or parts.username or parts.password:
            return None
        port = parts.port
        netloc = hostname if port in (None, 80, 443) else f"{hostname}:{port}"
        # Avoid retaining query strings or fragments, which commonly carry tokens or tracking IDs.
        normalized = urlunsplit((parts.scheme.lower() or "https", netloc, "/", "", ""))
        return normalized, hostname
    except (UnicodeError, ValueError):
        return None


def prepare_submission(content: str) -> dict:
    text = " ".join(content.split())
    urls: list[str] = []
    domains: list[str] = []
    for match in URL_RE.findall(text):
        result = normalize_url(match)
        if result:
            url, domain = result
            urls.append(url)
            domains.append(domain)

    emails = sorted({item.lower() for item in EMAIL_RE.findall(text)})
    upis = sorted({item.lower() for item in UPI_RE.findall(text) if item.lower() not in emails})
    phones = sorted({re.sub(r"\D", "", item) for item in PHONE_RE.findall(text)})
    phones = [item for item in phones if 8 <= len(item) <= 15]

    sanitized = OTP_RE.sub(r"\1[OTP_REDACTED]", text)
    sanitized = ACCOUNT_RE.sub(r"\1[ACCOUNT_NUMBER_REDACTED]", sanitized)
    sanitized = URL_RE.sub("[URL]", sanitized)
    sanitized = EMAIL_RE.sub("[EMAIL_REDACTED]", sanitized)
    sanitized = UPI_RE.sub("[UPI_REDACTED]", sanitized)
    sanitized = PHONE_RE.sub("[PHONE_REDACTED]", sanitized)

    normalized_text = sanitized.lower()
    fingerprint_material = "|".join([
        " ".join(normalized_text.split()),
        *sorted(set(domains)),
        *sorted({keyed_digest(item) for item in emails}),
        *sorted({keyed_digest(item) for item in phones}),
        *sorted({keyed_digest(item) for item in upis}),
    ])
    fingerprint = hashlib.sha256(fingerprint_material.encode()).hexdigest()
    indicators = {
        "urls": sorted(set(urls)),
        "domains": sorted(set(domains)),
        "email_hashes": sorted({keyed_digest(item) for item in emails}),
        "phone_hashes": sorted({keyed_digest(item) for item in phones}),
        "upi_hashes": sorted({keyed_digest(item) for item in upis}),
        "fingerprint": fingerprint,
    }

    return {"sanitized_content": sanitized, "indicators": indicators}


def analyze_prepared(sanitized_content: str, indicators: dict, threat_intel_matches=()) -> dict:
    findings = []
    low = sanitized_content.lower()
    for term in URGENCY_TERMS:
        if term in low:
            findings.append({"type": "urgency_language", "severity": "medium", "evidence": f"Contains urgency phrase: {term}", "rule_version": "rules-1"})
            break
    if any(term in low for term in SENSITIVE_TERMS) and any(term in low for term in ACTION_TERMS):
        findings.append({"type": "sensitive_information_request", "severity": "high", "evidence": "Requests an action involving credentials or sensitive financial information", "rule_version": "rules-1"})
    impersonated = next((brand for brand in ("bank", "aadhaar", "income tax", "government", "electricity board", "courier", "delivery service") if brand in low), None)
    if impersonated and any(term in low for term in ACTION_TERMS):
        findings.append({"type": "organization_impersonation_signal", "severity": "medium", "evidence": f"Combines a reference to {impersonated} with a request to take action", "rule_version": "rules-1"})
    for domain in sorted(set(indicators.get("domains", []))):
        if domain in SHORTENERS or domain.startswith("xn--"):
            findings.append({"type": "suspicious_url_pattern", "severity": "medium", "evidence": f"Uses URL shortener or punycode domain: {domain}", "rule_version": "rules-1"})
    for match in threat_intel_matches:
        if match.status == "listed":
            is_live_provider = match.provider != "mock"
            evidence = (
                "URLhaus lists this host as associated with malware distribution"
                if match.provider == "urlhaus"
                else "The mock threat intelligence provider returned a simulated match"
            )
            findings.append({
                "type": "external_intelligence_match",
                "severity": "high" if is_live_provider else "medium",
                "evidence": f"{evidence}: {match.indicator_value}",
                "rule_version": "intel-1",
            })
    assessment = "suspicious" if findings else "insufficient_evidence"
    return {"findings": findings, "assessment": assessment}


def investigate(content: str) -> dict:
    prepared = prepare_submission(content)
    analysis = analyze_prepared(prepared["sanitized_content"], prepared["indicators"])
    return {**prepared, **analysis}
