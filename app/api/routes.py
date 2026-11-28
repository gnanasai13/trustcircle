from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Header, HTTPException, Query, status
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.deps import get_admin, get_current_user, get_moderator
from app.core.config import settings
from app.db import get_db
from app.investigation import prepare_submission
from app.models import Campaign, CampaignCorroboration, CampaignMember, ModerationAction, OutboxEvent, Report, ReportFeedback, User
from app.schemas import CampaignDecision, CampaignDetail, CampaignLink, CampaignReportSummary, CampaignSummary, CorroborationResponse, FeedbackCreate, FeedbackDecision, FeedbackQueueItem, FeedbackResponse, LoginRequest, OutboxEventSummary, RegisterRequest, ReportAssessmentDecision, ReportCreate, ReportResponse, ReportSearchResponse, TokenResponse, UserResponse
from app.security import create_access_token, hash_password, verify_password
from app.search_index import SearchUnavailable, search_reports as search_index

router = APIRouter()


@router.post("/auth/register", response_model=UserResponse, status_code=status.HTTP_201_CREATED)
def register(payload: RegisterRequest, db: Session = Depends(get_db)):
    user = User(email=str(payload.email).lower(), password_hash=hash_password(payload.password))
    db.add(user)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="An account with this email already exists")
    db.refresh(user)
    return user


@router.post("/auth/login", response_model=TokenResponse)
def login(payload: LoginRequest, db: Session = Depends(get_db)):
    user = db.scalar(select(User).where(User.email == str(payload.email).lower()))
    if not user or not verify_password(payload.password, user.password_hash):
        raise HTTPException(status_code=401, detail="Incorrect email or password", headers={"WWW-Authenticate": "Bearer"})
    return TokenResponse(access_token=create_access_token(user.id), expires_in=settings.access_token_minutes * 60)


@router.get("/auth/me", response_model=UserResponse)
def me(user: User = Depends(get_current_user)):
    return user


@router.post("/reports", response_model=ReportResponse, status_code=status.HTTP_202_ACCEPTED)
def submit_report(
    payload: ReportCreate,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key", min_length=8, max_length=128),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    prepared = prepare_submission(payload.content)
    fingerprint = prepared["indicators"]["fingerprint"]
    if payload.report_type == "url" and not prepared["indicators"]["urls"]:
        raise HTTPException(status_code=422, detail="A URL report must contain a valid http(s) or www URL")
    if idempotency_key:
        prior = db.scalar(select(Report).where(Report.owner_id == user.id, Report.idempotency_key == idempotency_key))
        if prior:
            if prior.fingerprint != fingerprint:
                raise HTTPException(status_code=409, detail="This idempotency key was already used for different report content")
            return prior
    report = Report(
        owner_id=user.id,
        idempotency_key=idempotency_key,
        report_type=payload.report_type,
        source=payload.source.strip().lower(),
        sanitized_content=prepared["sanitized_content"],
        status="processing",
        assessment="insufficient_evidence",
        fingerprint=fingerprint,
        indicators=prepared["indicators"],
        findings=[],
    )
    db.add(report)
    db.flush()
    db.add(OutboxEvent(
        event_type="report.investigation.requested",
        aggregate_id=report.id,
        payload={"report_id": report.id},
    ))
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        if idempotency_key:
            prior = db.scalar(select(Report).where(Report.owner_id == user.id, Report.idempotency_key == idempotency_key))
            if prior and prior.fingerprint == fingerprint:
                return prior
        raise HTTPException(status_code=409, detail="Report conflicts with an existing submission")
    db.refresh(report)
    return report


@router.get("/reports", response_model=list[ReportResponse])
def list_reports(limit: int = Query(default=20, ge=1, le=100), offset: int = Query(default=0, ge=0), db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    statement = select(Report).where(Report.owner_id == user.id).order_by(Report.created_at.desc()).offset(offset).limit(limit)
    return list(db.scalars(statement))


@router.get("/reports/{report_id}", response_model=ReportResponse)
def get_report(report_id: str, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    report = db.scalar(select(Report).where(Report.id == report_id, Report.owner_id == user.id))
    if not report:
        raise HTTPException(status_code=404, detail="Report not found")
    return report


@router.get("/search/reports", response_model=ReportSearchResponse)
def search_user_reports(
    q: str = Query(min_length=2, max_length=256),
    status_filter: str | None = Query(default=None, alias="status", pattern="^(processing|completed|failed)$"),
    created_from: datetime | None = None,
    created_to: datetime | None = None,
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0, le=100_000),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    if created_from and created_from.tzinfo is None:
        created_from = created_from.replace(tzinfo=timezone.utc)
    if created_to and created_to.tzinfo is None:
        created_to = created_to.replace(tzinfo=timezone.utc)
    if created_from and created_to and created_from > created_to:
        raise HTTPException(status_code=422, detail="created_from must be earlier than created_to")
    try:
        report_ids, total = search_index(
            query=q,
            owner_id=user.id,
            limit=limit,
            offset=offset,
            status_filter=status_filter,
            created_from=created_from.isoformat() if created_from else None,
            created_to=created_to.isoformat() if created_to else None,
        )
    except SearchUnavailable:
        raise HTTPException(status_code=503, detail="Search is temporarily unavailable")
    if not report_ids:
        return ReportSearchResponse(items=[], total=total, offset=offset, limit=limit)
    reports = list(db.scalars(select(Report).where(Report.owner_id == user.id, Report.id.in_(report_ids))))
    by_id = {report.id: report for report in reports}
    return ReportSearchResponse(items=[by_id[report_id] for report_id in report_ids if report_id in by_id], total=total, offset=offset, limit=limit)


@router.get("/campaigns", response_model=list[CampaignSummary])
def list_campaigns(limit: int = Query(default=20, ge=1, le=100), offset: int = Query(default=0, ge=0), db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    owned_campaign_ids = select(CampaignMember.campaign_id).join(Report).where(Report.owner_id == user.id)
    campaigns = list(db.scalars(
        select(Campaign).where(Campaign.id.in_(owned_campaign_ids)).order_by(Campaign.created_at.desc()).offset(offset).limit(limit)
    ))
    return [CampaignSummary(id=item.id, status=item.status, member_count=len(item.members), corroboration_count=len(item.corroborations), created_at=item.created_at) for item in campaigns]


@router.get("/campaigns/{campaign_id}", response_model=CampaignDetail)
def get_campaign(campaign_id: str, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    owned_campaign_ids = select(CampaignMember.campaign_id).join(Report).where(Report.owner_id == user.id)
    campaign = db.scalar(select(Campaign).where(Campaign.id == campaign_id, Campaign.id.in_(owned_campaign_ids)))
    if not campaign:
        raise HTTPException(status_code=404, detail="Campaign not found")
    reports = [membership.report for membership in campaign.members]
    return CampaignDetail(
        id=campaign.id,
        status=campaign.status,
        created_at=campaign.created_at,
        corroboration_count=len(campaign.corroborations),
        reports=[CampaignReportSummary(
            id=item.id,
            assessment=item.assessment,
            sanitized_content=item.sanitized_content,
            findings=item.findings,
            created_at=item.created_at,
        ) for item in reports],
        relationships=[CampaignLink(
            score=item.score,
            evidence=item.evidence,
            algorithm_version=item.algorithm_version,
            review_status=item.review_status,
        ) for item in campaign.relationships],
    )


@router.post("/campaigns/{campaign_id}/corroborations", response_model=CorroborationResponse, status_code=status.HTTP_201_CREATED)
def corroborate_campaign(campaign_id: str, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    campaign = db.get(Campaign, campaign_id)
    if not campaign or campaign.status != "candidate":
        raise HTTPException(status_code=404, detail="Candidate campaign not found")
    db.add(CampaignCorroboration(campaign_id=campaign_id, user_id=user.id))
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="This account has already corroborated this campaign")
    count = db.scalar(select(func.count()).select_from(CampaignCorroboration).where(CampaignCorroboration.campaign_id == campaign_id)) or 0
    return CorroborationResponse(campaign_id=campaign_id, corroboration_count=count, message="Recorded as community context; corroboration does not confirm a scam")


@router.post("/reports/{report_id}/feedback", response_model=FeedbackResponse, status_code=status.HTTP_201_CREATED)
def flag_report(report_id: str, payload: FeedbackCreate, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    report = db.scalar(select(Report).where(Report.id == report_id, Report.owner_id == user.id))
    if not report:
        raise HTTPException(status_code=404, detail="Report not found")
    feedback = ReportFeedback(report_id=report_id, reporter_id=user.id, feedback_type=payload.feedback_type)
    db.add(feedback)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="You have already flagged this report")
    db.refresh(feedback)
    return feedback


@router.get("/moderation/campaigns", response_model=list[CampaignSummary])
def moderation_campaign_queue(
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
    moderator: User = Depends(get_moderator),
):
    campaigns = list(db.scalars(
        select(Campaign).where(Campaign.status == "candidate").order_by(Campaign.created_at.asc()).offset(offset).limit(limit)
    ))
    return [CampaignSummary(id=item.id, status=item.status, member_count=len(item.members), corroboration_count=len(item.corroborations), created_at=item.created_at) for item in campaigns]


@router.post("/moderation/campaigns/{campaign_id}/decision", response_model=CampaignSummary)
def review_campaign(campaign_id: str, payload: CampaignDecision, db: Session = Depends(get_db), moderator: User = Depends(get_moderator)):
    campaign = db.get(Campaign, campaign_id)
    if not campaign:
        raise HTTPException(status_code=404, detail="Campaign not found")
    if campaign.status != "candidate":
        raise HTTPException(status_code=409, detail="Only candidate campaigns can be reviewed")
    prior_status = campaign.status
    campaign.status = "related" if payload.decision == "confirm" else "not_related"
    db.add(ModerationAction(
        actor_id=moderator.id,
        campaign_id=campaign.id,
        action=f"campaign_{payload.decision}",
        prior_status=prior_status,
        new_status=campaign.status,
        note=payload.note,
    ))
    db.commit()
    db.refresh(campaign)
    return CampaignSummary(id=campaign.id, status=campaign.status, member_count=len(campaign.members), corroboration_count=len(campaign.corroborations), created_at=campaign.created_at)


@router.get("/moderation/feedback", response_model=list[FeedbackQueueItem])
def moderation_feedback_queue(
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
    moderator: User = Depends(get_moderator),
):
    rows = db.execute(
        select(ReportFeedback, Report).join(Report, Report.id == ReportFeedback.report_id)
        .where(ReportFeedback.status == "open").order_by(ReportFeedback.created_at.asc()).offset(offset).limit(limit)
    ).all()
    return [FeedbackQueueItem(
        feedback_id=feedback.id,
        report_id=report.id,
        feedback_type=feedback.feedback_type,
        feedback_status=feedback.status,
        assessment=report.assessment,
        sanitized_content=report.sanitized_content,
        findings=report.findings,
        created_at=feedback.created_at,
    ) for feedback, report in rows]


@router.post("/moderation/feedback/{feedback_id}/decision", response_model=FeedbackResponse)
def review_feedback(feedback_id: str, payload: FeedbackDecision, db: Session = Depends(get_db), moderator: User = Depends(get_moderator)):
    feedback = db.get(ReportFeedback, feedback_id)
    if not feedback:
        raise HTTPException(status_code=404, detail="Feedback not found")
    if feedback.status != "open":
        raise HTTPException(status_code=409, detail="Feedback has already been reviewed")
    feedback.status = "acknowledged" if payload.decision == "acknowledge" else "dismissed"
    feedback.reviewed_by = moderator.id
    feedback.reviewed_at = datetime.now(timezone.utc)
    db.add(ModerationAction(actor_id=moderator.id, report_id=feedback.report_id, feedback_id=feedback.id, action=f"feedback_{payload.decision}", prior_status="open", new_status=feedback.status, note=payload.note))
    db.commit()
    db.refresh(feedback)
    return feedback


@router.post("/moderation/reports/{report_id}/assessment", response_model=ReportResponse)
def correct_report_assessment(report_id: str, payload: ReportAssessmentDecision, db: Session = Depends(get_db), moderator: User = Depends(get_moderator)):
    report = db.get(Report, report_id)
    if not report:
        raise HTTPException(status_code=404, detail="Report not found")
    if report.status != "completed":
        raise HTTPException(status_code=409, detail="Only completed reports can be corrected")
    prior_assessment = report.assessment
    report.assessment = payload.assessment
    db.add(ModerationAction(
        actor_id=moderator.id,
        report_id=report.id,
        action="report_assessment_corrected",
        prior_assessment=prior_assessment,
        new_assessment=report.assessment,
        note=payload.note,
    ))
    db.add(OutboxEvent(
        event_type="report.search_index.requested",
        aggregate_id=report.id,
        payload={"report_id": report.id},
    ))
    db.commit()
    db.refresh(report)
    return report


@router.get("/admin/outbox/dead-letters", response_model=list[OutboxEventSummary])
def list_dead_letters(limit: int = Query(default=50, ge=1, le=100), offset: int = Query(default=0, ge=0), db: Session = Depends(get_db), admin: User = Depends(get_admin)):
    return list(db.scalars(
        select(OutboxEvent).where(OutboxEvent.dead_lettered_at.is_not(None))
        .order_by(OutboxEvent.dead_lettered_at.desc()).offset(offset).limit(limit)
    ))


@router.post("/admin/outbox/{event_id}/requeue", response_model=OutboxEventSummary)
def requeue_outbox_event(event_id: str, db: Session = Depends(get_db), admin: User = Depends(get_admin)):
    event = db.get(OutboxEvent, event_id)
    if event is None:
        raise HTTPException(status_code=404, detail="Outbox event not found")
    report = db.get(Report, event.aggregate_id)
    if event.dead_lettered_at is None and (report is None or report.status != "failed"):
        raise HTTPException(status_code=409, detail="Only dead-lettered events or failed reports can be requeued")
    event.attempts = 0
    event.last_error = None
    event.published_at = None
    event.dead_lettered_at = None
    if report is not None and event.event_type == "report.investigation.requested":
        report.status = "processing"
        report.findings = []
        report.assessment = "insufficient_evidence"
    db.commit()
    db.refresh(event)
    return event
