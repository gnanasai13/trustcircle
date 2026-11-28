from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field


class RegisterRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=10, max_length=128)


class LoginRequest(BaseModel):
    email: EmailStr
    password: str


class UserResponse(BaseModel):
    id: str
    email: EmailStr
    role: str
    created_at: datetime
    model_config = ConfigDict(from_attributes=True)


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int


class ReportCreate(BaseModel):
    report_type: Literal["message", "url"] = "message"
    source: str = Field(default="other", min_length=1, max_length=40)
    content: str = Field(min_length=3, max_length=20_000)


class Finding(BaseModel):
    type: str
    severity: Literal["low", "medium", "high"]
    evidence: str
    rule_version: str


class ThreatIntelMatchResponse(BaseModel):
    provider: str
    indicator_value: str
    status: str
    details: dict
    cached: bool
    checked_at: datetime
    source_checked_at: datetime
    model_config = ConfigDict(from_attributes=True)


class AIAnalysisResponse(BaseModel):
    status: str
    category: str
    tactics: list[str]
    explanation: str
    evidence: list[str]
    provider: str
    model: str | None
    prompt_version: str
    failure_type: str | None
    created_at: datetime
    model_config = ConfigDict(from_attributes=True)


class MessageEmbeddingResponse(BaseModel):
    status: str
    provider: str
    model: str | None
    dimensions: int | None
    normalization_version: str
    failure_type: str | None
    created_at: datetime
    model_config = ConfigDict(from_attributes=True)


class ReportResponse(BaseModel):
    id: str
    report_type: str
    source: str
    status: str
    assessment: str
    sanitized_content: str
    indicators: dict
    findings: list[Finding]
    threat_intel_matches: list[ThreatIntelMatchResponse] = Field(default_factory=list)
    ai_analysis: AIAnalysisResponse | None = None
    message_embedding: MessageEmbeddingResponse | None = None
    created_at: datetime
    model_config = ConfigDict(from_attributes=True)


class ReportSearchResponse(BaseModel):
    items: list[ReportResponse]
    total: int
    offset: int
    limit: int


class CampaignSummary(BaseModel):
    id: str
    status: str
    member_count: int
    corroboration_count: int = Field(description="Count of accounts that corroborated; accounts are not independently verified")
    created_at: datetime


class CampaignReportSummary(BaseModel):
    id: str
    assessment: str
    sanitized_content: str
    findings: list[Finding]
    created_at: datetime


class CampaignLink(BaseModel):
    score: int
    evidence: dict
    algorithm_version: str
    review_status: str


class CampaignDetail(BaseModel):
    id: str
    status: str
    created_at: datetime
    corroboration_count: int = Field(description="Count of accounts that corroborated; accounts are not independently verified")
    reports: list[CampaignReportSummary]
    relationships: list[CampaignLink]


class CorroborationResponse(BaseModel):
    campaign_id: str
    corroboration_count: int
    message: str


class FeedbackCreate(BaseModel):
    feedback_type: Literal["false_positive"] = "false_positive"


class FeedbackResponse(BaseModel):
    id: str
    report_id: str
    feedback_type: str
    status: str
    created_at: datetime
    model_config = ConfigDict(from_attributes=True)


class CampaignDecision(BaseModel):
    decision: Literal["confirm", "reject"]
    note: str | None = Field(default=None, max_length=1000)


class FeedbackDecision(BaseModel):
    decision: Literal["acknowledge", "dismiss"]
    note: str | None = Field(default=None, max_length=1000)


class FeedbackQueueItem(BaseModel):
    feedback_id: str
    report_id: str
    feedback_type: str
    feedback_status: str
    assessment: str
    sanitized_content: str
    findings: list[Finding]
    created_at: datetime


class ReportAssessmentDecision(BaseModel):
    assessment: Literal["insufficient_evidence", "suspicious"]
    note: str = Field(min_length=3, max_length=1000)


class OutboxEventSummary(BaseModel):
    id: str
    event_type: str
    aggregate_id: str
    attempts: int
    last_error: str | None
    created_at: datetime
    dead_lettered_at: datetime | None
    model_config = ConfigDict(from_attributes=True)
