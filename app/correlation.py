from sqlalchemy import func, select
from sqlalchemy.orm import Session
import re
import math

from app.core.config import settings
from app.models import Campaign, CampaignMember, CampaignRelationship, Indicator, MessageEmbedding, Report, ReportIndicator, ReportToken

ALGORITHM_VERSION = "indicator-token-semantic-3"
SIMILARITY_THRESHOLD = 0.68
STOPWORDS = {
    "about", "after", "again", "also", "and", "are", "been", "before", "being", "but", "can",
    "could", "from", "have", "into", "just", "more", "most", "not", "now", "only", "our",
    "out", "please", "that", "the", "their", "them", "then", "there", "these", "they", "this",
    "those", "through", "today", "your", "with", "will", "would", "you", "[url]", "redacted",
}


def message_tokens(content: str) -> set[str]:
    tokens = set(re.findall(r"[a-z0-9]{3,}", content.lower()))
    return {token for token in tokens if token not in STOPWORDS and not token.isdigit()}


def _cosine_similarity(left: list[float], right: list[float]) -> float:
    dot = sum(a * b for a, b in zip(left, right))
    left_norm = math.sqrt(sum(value * value for value in left))
    right_norm = math.sqrt(sum(value * value for value in right))
    if not left_norm or not right_norm:
        return 0.0
    return dot / (left_norm * right_norm)


def _indicator_values(report: Report) -> dict[str, set[str]]:
    values = report.indicators or {}
    result = {
        "domain": set(values.get("domains", [])),
        "phone_hash": set(values.get("phone_hashes", [])),
        "email_hash": set(values.get("email_hashes", [])),
        "upi_hash": set(values.get("upi_hashes", [])),
    }
    return {kind: items for kind, items in result.items() if items}


def correlate_report(db: Session, report: Report) -> list[str]:
    """Index report indicators and create reviewable candidate campaign links."""
    values = _indicator_values(report)
    tokens = message_tokens(report.sanitized_content)
    for token in tokens:
        db.add(ReportToken(report_id=report.id, token=token))
    indicator_rows: dict[tuple[str, str], Indicator] = {}
    for kind, items in values.items():
        for value in items:
            indicator = db.scalar(select(Indicator).where(Indicator.kind == kind, Indicator.value == value))
            if indicator is None:
                indicator = Indicator(kind=kind, value=value)
                db.add(indicator)
                db.flush()
            indicator_rows[(kind, value)] = indicator
            db.add(ReportIndicator(report_id=report.id, indicator_id=indicator.id))
    db.flush()

    matching_ids = set(db.scalars(
        select(ReportIndicator.report_id)
        .join(Indicator, ReportIndicator.indicator_id == Indicator.id)
        .where(Indicator.id.in_([row.id for row in indicator_rows.values()]), ReportIndicator.report_id != report.id)
    )) if indicator_rows else set()
    matching_ids.update(db.scalars(
        select(Report.id).where(Report.fingerprint == report.fingerprint, Report.id != report.id)
    ))
    semantic_scores: dict[str, float] = {}
    current_embedding = db.get(MessageEmbedding, report.id)
    if current_embedding and current_embedding.status == "completed" and current_embedding.embedding:
        if db.bind and db.bind.dialect.name == "postgresql":
            distance = MessageEmbedding.embedding.cosine_distance(current_embedding.embedding).label("distance")
            neighbors = db.execute(
                select(MessageEmbedding.report_id, distance)
                .where(
                    MessageEmbedding.status == "completed",
                    MessageEmbedding.model == current_embedding.model,
                    MessageEmbedding.normalization_version == current_embedding.normalization_version,
                    MessageEmbedding.embedding.is_not(None),
                    MessageEmbedding.report_id != report.id,
                )
                .order_by(distance)
                .limit(settings.embedding_neighbor_limit)
            ).all()
            for report_id, cosine_distance in neighbors:
                similarity = max(-1.0, min(1.0, 1.0 - float(cosine_distance)))
                if similarity >= settings.embedding_similarity_threshold:
                    semantic_scores[report_id] = similarity
        else:
            prior_embeddings = db.scalars(
                select(MessageEmbedding)
                .join(Report, Report.id == MessageEmbedding.report_id)
                .where(
                    MessageEmbedding.status == "completed",
                    MessageEmbedding.model == current_embedding.model,
                    MessageEmbedding.normalization_version == current_embedding.normalization_version,
                    MessageEmbedding.report_id != report.id,
                )
                .order_by(Report.created_at.desc())
                .limit(500)
            )
            for item in prior_embeddings:
                if item.embedding:
                    similarity = _cosine_similarity(current_embedding.embedding, item.embedding)
                    if similarity >= settings.embedding_similarity_threshold:
                        semantic_scores[item.report_id] = similarity
        matching_ids.update(semantic_scores)
    min_shared_tokens = min(4, max(3, len(tokens) // 5))
    if tokens:
        token_candidates = db.scalars(
            select(ReportToken.report_id)
            .where(ReportToken.token.in_(tokens), ReportToken.report_id != report.id)
            .group_by(ReportToken.report_id)
            .having(func.count(ReportToken.token) >= min_shared_tokens)
        )
        matching_ids.update(token_candidates)
    if not matching_ids:
        return []

    candidates = list(db.scalars(select(Report).where(Report.id.in_(matching_ids))))
    campaign = Campaign(status="candidate")
    db.add(campaign)
    db.flush()
    db.add(CampaignMember(campaign_id=campaign.id, report_id=report.id))
    campaign_report_ids = [report.id]

    for other in candidates:
        other_values = _indicator_values(other)
        shared = {kind: sorted(items & other_values.get(kind, set())) for kind, items in values.items() if items & other_values.get(kind, set())}
        exact_match = report.fingerprint == other.fingerprint
        other_tokens = {row.token for row in other.report_tokens}
        shared_token_count = len(tokens & other_tokens)
        union_token_count = len(tokens | other_tokens)
        token_similarity = shared_token_count / union_token_count if union_token_count else 0.0
        similar_message = shared_token_count >= min_shared_tokens and token_similarity >= SIMILARITY_THRESHOLD
        semantic_similarity = semantic_scores.get(other.id)
        score = (40 if exact_match else 0) + (20 if similar_message and not exact_match else 0) + (25 if semantic_similarity is not None else 0) + sum(35 if kind in {"phone_hash", "email_hash", "upi_hash"} else 30 for kind in shared)
        if score < 20:
            continue
        left_id, right_id = sorted((report.id, other.id))
        db.add(CampaignMember(campaign_id=campaign.id, report_id=other.id))
        db.add(CampaignRelationship(
            campaign_id=campaign.id,
            left_report_id=left_id,
            right_report_id=right_id,
            score=min(score, 100),
            evidence={
                "exact_fingerprint_match": exact_match,
                "token_similarity": round(token_similarity, 3) if similar_message else None,
                "shared_token_count": shared_token_count if similar_message else 0,
                "semantic_similarity": round(semantic_similarity, 3) if semantic_similarity is not None else None,
                "embedding_model": current_embedding.model if semantic_similarity is not None and current_embedding else None,
                "shared_indicator_types": sorted(shared),
                "shared_indicator_counts": {kind: len(items) for kind, items in shared.items()},
                "score_is_heuristic_not_probability": True,
            },
            algorithm_version=ALGORITHM_VERSION,
        ))
        campaign_report_ids.append(other.id)

    if len(campaign_report_ids) == 1:
        db.delete(campaign)
        return []
    return [campaign.id]
