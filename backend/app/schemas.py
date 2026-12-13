"""Pydantic v2 contracts preserving the RenewIQ official five-group schema."""
from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class ErrorResponse(BaseModel):
    error: str
    detail: str
    code: str


class HealthResponse(BaseModel):
    status: Literal["ok"]
    application: str
    version: str
    ready: bool
    loaded_datasets: list[str]
    available_datasets: list[str]


class DatasetInfo(BaseModel):
    name: str
    size_label: str
    loaded: bool
    record_counts: dict[str, int]
    total_table_records: int
    question_count: int


class DatasetListResponse(BaseModel):
    datasets: list[DatasetInfo]


class AgreementGroup(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source: str
    riders: list[str]
    lot: str
    desk: str
    cutoff: str
    original: int
    current: int


class PriceGroup(BaseModel):
    model_config = ConfigDict(extra="forbid")

    quote: str
    letter: str
    annual: int
    increase: int
    bps: int
    year_one: int


class ApprovalGroup(BaseModel):
    model_config = ConfigDict(extra="forbid")

    instruction: str | None
    paused: bool
    policy: str
    vp: str | None
    finance: str | None
    over_limit: bool
    cleared: bool


class FollowupGroup(BaseModel):
    model_config = ConfigDict(extra="forbid")

    owner: str
    handoff: str | None
    due: str
    state: str
    receipt: str | None


class NextGroup(BaseModel):
    model_config = ConfigDict(extra="forbid")

    action: str
    reminder: str
    ring: str | None
    ledger: str | None


class OfficialDecision(BaseModel):
    model_config = ConfigDict(extra="forbid")

    q: str
    agreement: AgreementGroup | None
    price: PriceGroup | None
    approval: ApprovalGroup | None
    followup: FollowupGroup | None
    next: NextGroup | None


class SummaryResponse(BaseModel):
    dataset: str
    scope: Literal["viewer", "admin_demo_overview"]
    org: str | None = None
    viewer: str | None = None
    total_questions: int
    authorized_questions: int
    unauthorized_or_unavailable: int
    unique_authorized_tasks: int
    reservation_states: dict[str, int]
    approval_statuses: dict[str, int]
    next_actions: dict[str, int]
    reminder_actions: dict[str, int]
    financial_risk_distribution: dict[str, int]
    pending_actions_count: int
    pending_actions_by_type: dict[str, int]


class QuestionDecisionSummary(BaseModel):
    action: str
    state: str
    over_limit: bool | None
    cleared: bool | None
    paused: bool | None
    reminder: str
    owner: str


class QuestionListItem(BaseModel):
    id: str
    at: str
    task: str | None
    org: str
    viewer: str
    text: str | None
    authorized: bool
    decision_summary: QuestionDecisionSummary | None


class ViewerSessionResponse(BaseModel):
    dataset: str
    org: str
    viewer: str
    name: str | None = None
    role: str | None = None
    authorized_questions: int
    total_questions: int


class AdminViewerItem(BaseModel):
    org: str
    viewer: str
    name: str | None = None
    role: str | None = None
    authorized_questions: int
    total_questions: int
    unique_authorized_tasks: int


class AdminViewerListResponse(BaseModel):
    dataset: str
    total: int
    limit: int
    offset: int
    org_filter: str | None
    items: list[AdminViewerItem]


class QuestionListResponse(BaseModel):
    dataset: str
    total: int
    limit: int
    offset: int
    task_filter: str | None
    sort_by: str = "default"
    sort_dir: str = "asc"
    items: list[QuestionListItem]


class QuestionMetadata(BaseModel):
    id: str
    org: str
    viewer: str
    task: str | None
    at: str
    text: str | None = None


class QuestionDetailResponse(BaseModel):
    dataset: str
    authorized: bool
    question: QuestionMetadata
    at: str
    decision: OfficialDecision


class TraceSupportingRecord(BaseModel):
    record_id: str
    table: str
    record_type: str
    recorded_at: str | None
    effective_at: str | None
    is_effective_at_question: bool
    why_qualified: str
    decision: str | None = None
    private_content_redacted: bool = False


class TraceRejectedCandidate(BaseModel):
    record_id: str
    table: str
    record_type: str
    recorded_at: str | None
    effective_at: str | None
    is_effective_at_question: bool
    reason_code: str
    reason: str
    decision: str | None = None
    private_content_redacted: bool = False


class ClaimTrace(BaseModel):
    group: str
    claim: str
    rules_applied: list[str]
    supporting_records: list[TraceSupportingRecord]
    rejected_candidates: list[TraceRejectedCandidate]
    conclusion: str


class EvidenceItem(BaseModel):
    record_id: str
    record_type: str
    table: str
    timestamp: str | None
    recorded_at: str | None
    effective_at: str | None
    is_effective_at_question: bool
    referenced_by: list[str]
    fields: dict[str, Any]


class EvidenceResponse(BaseModel):
    dataset: str
    question_id: str
    at: str
    org: str
    room: str
    viewer: str
    authorized: bool
    evidence_count: int
    items: list[EvidenceItem]
    claims: list[ClaimTrace]
    summary_explanation: str


class ExplainResponse(BaseModel):
    dataset: str
    q: str
    at: str
    authorized: bool
    decision: OfficialDecision
    claims: list[ClaimTrace]
    summary_explanation: str


class SupplierDraft(BaseModel):
    to: str
    subject: str
    body: str
    contains_pricing_or_internal_limits: Literal[False] = False


class InternalReminderPreview(BaseModel):
    action: str
    ring: str | None
    owner: str
    ledger: str | None


class ActionDraftResponse(BaseModel):
    dataset: str
    question_id: str
    at: str
    authorized: bool
    action: str
    requires_human_review: Literal[True] = True
    side_effects_executed: Literal[False] = False
    supplier_draft: SupplierDraft | None
    internal_note: str
    internal_reminder: InternalReminderPreview
    supporting_ids: dict[str, Any]


class TimelineItem(BaseModel):
    timestamp: str
    recorded_at: str
    effective_at: str | None = None
    is_effective_at_question: bool | None = None
    category: str
    table: str
    record_id: str
    description: str


class TimelineResponse(BaseModel):
    dataset: str
    question_id: str
    at: str
    org: str
    room: str
    viewer: str
    authorized: bool
    event_count: int
    items: list[TimelineItem]


class EventEnvelopeRequest(BaseModel):
    """Versioned event envelope matching pipeline_runner.py v1.0 contract."""

    model_config = ConfigDict(extra="forbid")

    schema_version: str = Field(default="1.0", description="Envelope schema version ('1.0')")
    event_id: str | None = Field(default=None, description="Optional caller event identifier")
    sequence: int | None = Field(default=None, description="Optional monotonic integer sequence")
    emitted_at: str | None = Field(default=None, description="Optional aware ISO-8601 emission time")
    table: str = Field(description="Target Renewal JSONL table name")
    operation: str = Field(description="'insert' or 'replace' (where permitted)")
    record: dict[str, Any] = Field(description="Complete domain record dictionary")


class EventReevaluationSummary(BaseModel):
    question_id: str
    question_at: str
    changed: bool
    decision: OfficialDecision


class EventIngestResponse(BaseModel):
    dataset: str
    status: Literal["accepted"]
    event_id: str
    table: str
    operation: str
    record_id: str
    duplicate_replay: bool
    message: str
    relevant_questions_count: int
    changed_question_ids: list[str]
    reevaluated_sample: list[EventReevaluationSummary]
