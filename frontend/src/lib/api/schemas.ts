import { z } from 'zod';

export const DatasetKeySchema = z.enum(['pilot', 'rollout']);
export type DatasetKey = z.infer<typeof DatasetKeySchema>;

export const ErrorResponseSchema = z.object({
  error: z.string(),
  detail: z.string(),
  code: z.string(),
});
export type ErrorResponse = z.infer<typeof ErrorResponseSchema>;

export const HealthResponseSchema = z.object({
  status: z.literal('ok'),
  application: z.string(),
  version: z.string(),
  ready: z.boolean(),
  loaded_datasets: z.array(z.string()),
  available_datasets: z.array(z.string()),
});
export type HealthResponse = z.infer<typeof HealthResponseSchema>;

export const DatasetInfoSchema = z.object({
  name: z.string(),
  size_label: z.string(),
  loaded: z.boolean(),
  record_counts: z.record(z.number()),
  total_table_records: z.number(),
  question_count: z.number(),
});
export type DatasetInfo = z.infer<typeof DatasetInfoSchema>;

export const DatasetListResponseSchema = z.object({
  datasets: z.array(DatasetInfoSchema),
});
export type DatasetListResponse = z.infer<typeof DatasetListResponseSchema>;

export const AgreementGroupSchema = z.object({
  source: z.string(),
  riders: z.array(z.string()),
  lot: z.string(),
  desk: z.string(),
  cutoff: z.string(),
  original: z.number(),
  current: z.number(),
});
export type AgreementGroup = z.infer<typeof AgreementGroupSchema>;

export const PriceGroupSchema = z.object({
  quote: z.string(),
  letter: z.string(),
  annual: z.number(),
  increase: z.number(),
  bps: z.number(),
  year_one: z.number(),
});
export type PriceGroup = z.infer<typeof PriceGroupSchema>;

export const ApprovalGroupSchema = z.object({
  instruction: z.string().nullable(),
  paused: z.boolean(),
  policy: z.string(),
  vp: z.string().nullable(),
  finance: z.string().nullable(),
  over_limit: z.boolean(),
  cleared: z.boolean(),
});
export type ApprovalGroup = z.infer<typeof ApprovalGroupSchema>;

export const FollowupGroupSchema = z.object({
  owner: z.string(),
  handoff: z.string().nullable(),
  due: z.string(),
  state: z.string(),
  receipt: z.string().nullable(),
});
export type FollowupGroup = z.infer<typeof FollowupGroupSchema>;

export const NextGroupSchema = z.object({
  action: z.string(),
  reminder: z.string(),
  ring: z.string().nullable(),
  ledger: z.string().nullable(),
});
export type NextGroup = z.infer<typeof NextGroupSchema>;

export const OfficialDecisionSchema = z.object({
  q: z.string(),
  agreement: AgreementGroupSchema.nullable(),
  price: PriceGroupSchema.nullable(),
  approval: ApprovalGroupSchema.nullable(),
  followup: FollowupGroupSchema.nullable(),
  next: NextGroupSchema.nullable(),
});
export type OfficialDecision = z.infer<typeof OfficialDecisionSchema>;

export const SummaryResponseSchema = z.object({
  dataset: z.string(),
  scope: z.enum(['viewer', 'admin_demo_overview']),
  org: z.string().nullable().default(null),
  viewer: z.string().nullable().default(null),
  total_questions: z.number(),
  authorized_questions: z.number(),
  unauthorized_or_unavailable: z.number(),
  unique_authorized_tasks: z.number(),
  reservation_states: z.record(z.number()),
  approval_statuses: z.record(z.number()),
  next_actions: z.record(z.number()),
  reminder_actions: z.record(z.number()),
  financial_risk_distribution: z.record(z.number()),
  pending_actions_count: z.number(),
  pending_actions_by_type: z.record(z.number()),
});
export type SummaryResponse = z.infer<typeof SummaryResponseSchema>;

export const QuestionDecisionSummarySchema = z.object({
  action: z.string(),
  state: z.string(),
  over_limit: z.boolean().nullable(),
  cleared: z.boolean().nullable(),
  paused: z.boolean().nullable(),
  reminder: z.string(),
  owner: z.string(),
});
export type QuestionDecisionSummary = z.infer<typeof QuestionDecisionSummarySchema>;

export const QuestionListItemSchema = z.object({
  id: z.string(),
  at: z.string(),
  task: z.string().nullable(),
  org: z.string(),
  viewer: z.string(),
  text: z.string().nullable(),
  authorized: z.boolean(),
  decision_summary: QuestionDecisionSummarySchema.nullable(),
});
export type QuestionListItem = z.infer<typeof QuestionListItemSchema>;

export const QuestionListResponseSchema = z.object({
  dataset: z.string(),
  total: z.number(),
  limit: z.number(),
  offset: z.number(),
  task_filter: z.string().nullable(),
  sort_by: z.string().default('default'),
  sort_dir: z.string().default('asc'),
  items: z.array(QuestionListItemSchema),
});
export type QuestionListResponse = z.infer<typeof QuestionListResponseSchema>;

export const ViewerSessionResponseSchema = z.object({
  dataset: z.string(),
  org: z.string(),
  viewer: z.string(),
  name: z.string().nullable(),
  role: z.string().nullable(),
  authorized_questions: z.number(),
  total_questions: z.number(),
});
export type ViewerSessionResponse = z.infer<typeof ViewerSessionResponseSchema>;

export const AdminViewerItemSchema = z.object({
  org: z.string(),
  viewer: z.string(),
  name: z.string().nullable(),
  role: z.string().nullable(),
  authorized_questions: z.number(),
  total_questions: z.number(),
  unique_authorized_tasks: z.number(),
});
export type AdminViewerItem = z.infer<typeof AdminViewerItemSchema>;

export const AdminViewerListResponseSchema = z.object({
  dataset: z.string(),
  total: z.number(),
  limit: z.number(),
  offset: z.number(),
  org_filter: z.string().nullable(),
  items: z.array(AdminViewerItemSchema),
});
export type AdminViewerListResponse = z.infer<typeof AdminViewerListResponseSchema>;

export type QuestionSortField =
  | 'default'
  | 'at'
  | 'id'
  | 'task'
  | 'action'
  | 'state'
  | 'risk'
  | 'authorized';

export type QuestionSortDir = 'asc' | 'desc';

export const QuestionMetadataSchema = z.object({
  id: z.string(),
  org: z.string(),
  viewer: z.string(),
  task: z.string().nullable(),
  at: z.string(),
  text: z.string().nullable().default(null),
});
export type QuestionMetadata = z.infer<typeof QuestionMetadataSchema>;

export const QuestionDetailResponseSchema = z.object({
  dataset: z.string(),
  authorized: z.boolean(),
  question: QuestionMetadataSchema,
  at: z.string(),
  decision: OfficialDecisionSchema,
});
export type QuestionDetailResponse = z.infer<typeof QuestionDetailResponseSchema>;

export const TraceSupportingRecordSchema = z.object({
  record_id: z.string(),
  table: z.string(),
  record_type: z.string(),
  recorded_at: z.string().nullable(),
  effective_at: z.string().nullable(),
  is_effective_at_question: z.boolean(),
  why_qualified: z.string(),
  decision: z.string().nullable().default(null),
  private_content_redacted: z.boolean().default(false),
});
export type TraceSupportingRecord = z.infer<typeof TraceSupportingRecordSchema>;

export const TraceRejectedCandidateSchema = z.object({
  record_id: z.string(),
  table: z.string(),
  record_type: z.string(),
  recorded_at: z.string().nullable(),
  effective_at: z.string().nullable(),
  is_effective_at_question: z.boolean(),
  reason_code: z.string(),
  reason: z.string(),
  decision: z.string().nullable().default(null),
  private_content_redacted: z.boolean().default(false),
});
export type TraceRejectedCandidate = z.infer<typeof TraceRejectedCandidateSchema>;

export const ClaimTraceSchema = z.object({
  group: z.string(),
  claim: z.string(),
  rules_applied: z.array(z.string()),
  supporting_records: z.array(TraceSupportingRecordSchema),
  rejected_candidates: z.array(TraceRejectedCandidateSchema),
  conclusion: z.string(),
});
export type ClaimTrace = z.infer<typeof ClaimTraceSchema>;

export const EvidenceItemSchema = z.object({
  record_id: z.string(),
  record_type: z.string(),
  table: z.string(),
  timestamp: z.string().nullable(),
  recorded_at: z.string().nullable(),
  effective_at: z.string().nullable(),
  is_effective_at_question: z.boolean(),
  referenced_by: z.array(z.string()),
  fields: z.record(z.unknown()),
});
export type EvidenceItem = z.infer<typeof EvidenceItemSchema>;

export const EvidenceResponseSchema = z.object({
  dataset: z.string(),
  question_id: z.string(),
  at: z.string(),
  org: z.string(),
  room: z.string(),
  viewer: z.string(),
  authorized: z.boolean(),
  evidence_count: z.number(),
  items: z.array(EvidenceItemSchema),
  claims: z.array(ClaimTraceSchema),
  summary_explanation: z.string(),
});
export type EvidenceResponse = z.infer<typeof EvidenceResponseSchema>;

export const ExplainResponseSchema = z.object({
  dataset: z.string(),
  q: z.string(),
  at: z.string(),
  authorized: z.boolean(),
  decision: OfficialDecisionSchema,
  claims: z.array(ClaimTraceSchema),
  summary_explanation: z.string(),
});
export type ExplainResponse = z.infer<typeof ExplainResponseSchema>;

export const SupplierDraftSchema = z.object({
  to: z.string(),
  subject: z.string(),
  body: z.string(),
  contains_pricing_or_internal_limits: z.literal(false),
});
export type SupplierDraft = z.infer<typeof SupplierDraftSchema>;

export const InternalReminderPreviewSchema = z.object({
  action: z.string(),
  ring: z.string().nullable(),
  owner: z.string(),
  ledger: z.string().nullable(),
});
export type InternalReminderPreview = z.infer<typeof InternalReminderPreviewSchema>;

export const ActionDraftResponseSchema = z.object({
  dataset: z.string(),
  question_id: z.string(),
  at: z.string(),
  authorized: z.boolean(),
  action: z.string(),
  requires_human_review: z.literal(true),
  side_effects_executed: z.literal(false),
  supplier_draft: SupplierDraftSchema.nullable(),
  internal_note: z.string(),
  internal_reminder: InternalReminderPreviewSchema,
  supporting_ids: z.record(z.unknown()),
});
export type ActionDraftResponse = z.infer<typeof ActionDraftResponseSchema>;

export const TimelineItemSchema = z.object({
  timestamp: z.string(),
  recorded_at: z.string(),
  effective_at: z.string().nullable().default(null),
  is_effective_at_question: z.boolean().nullable().default(null),
  category: z.string(),
  table: z.string(),
  record_id: z.string(),
  description: z.string(),
});
export type TimelineItem = z.infer<typeof TimelineItemSchema>;

export const TimelineResponseSchema = z.object({
  dataset: z.string(),
  question_id: z.string(),
  at: z.string(),
  org: z.string(),
  room: z.string(),
  viewer: z.string(),
  authorized: z.boolean(),
  event_count: z.number(),
  items: z.array(TimelineItemSchema),
});
export type TimelineResponse = z.infer<typeof TimelineResponseSchema>;

export const ALLOWED_TABLES = [
  'staff',
  'access',
  'tasks',
  'documents',
  'mail',
  'policy',
  'signoffs',
  'chat',
  'handoffs',
  'reminders',
] as const;

export const EventEnvelopeRequestSchema = z.object({
  schema_version: z.literal('1.0'),
  event_id: z.string().trim().min(1).nullable().optional(),
  sequence: z.number().int().nullable().optional(),
  emitted_at: z.string().trim().min(1).nullable().optional(),
  table: z.enum(ALLOWED_TABLES),
  operation: z.enum(['insert', 'replace']),
  record: z.record(z.unknown()),
});
export type EventEnvelopeRequest = z.infer<typeof EventEnvelopeRequestSchema>;

export const EventReevaluationSummarySchema = z.object({
  question_id: z.string(),
  question_at: z.string(),
  changed: z.boolean(),
  decision: OfficialDecisionSchema,
});
export type EventReevaluationSummary = z.infer<typeof EventReevaluationSummarySchema>;

export const EventIngestResponseSchema = z.object({
  dataset: z.string(),
  status: z.literal('accepted'),
  event_id: z.string(),
  table: z.string(),
  operation: z.string(),
  record_id: z.string(),
  duplicate_replay: z.boolean(),
  message: z.string(),
  relevant_questions_count: z.number(),
  changed_question_ids: z.array(z.string()),
  reevaluated_sample: z.array(EventReevaluationSummarySchema),
});
export type EventIngestResponse = z.infer<typeof EventIngestResponseSchema>;
