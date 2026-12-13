import { z } from 'zod';
import {
  ActionDraftResponseSchema,
  AdminViewerListResponseSchema,
  DatasetKey,
  DatasetListResponseSchema,
  ErrorResponseSchema,
  EventEnvelopeRequest,
  EventIngestResponseSchema,
  EvidenceResponseSchema,
  ExplainResponseSchema,
  HealthResponseSchema,
  QuestionDetailResponseSchema,
  QuestionListResponseSchema,
  QuestionSortDir,
  QuestionSortField,
  SummaryResponseSchema,
  TimelineResponseSchema,
  ViewerSessionResponseSchema,
} from './schemas';

export class ApiClientError extends Error {
  readonly status: number;
  readonly code: string;
  readonly error: string;
  readonly detail: string;

  constructor(params: { status: number; code: string; error: string; detail: string }) {
    super(params.detail);
    this.name = 'ApiClientError';
    this.status = params.status;
    this.code = params.code;
    this.error = params.error;
    this.detail = params.detail;
  }
}

const API_BASE = (import.meta.env.VITE_API_BASE_URL ?? '').replace(/\/+$/, '');
const ADMIN_SCOPE_HEADER = 'X-RenewIQ-Admin-Scope';
const ADMIN_SCOPE_VALUE = 'local-demo-operator';

async function requestJson<T>(
  path: string,
  schema: z.ZodType<T, z.ZodTypeDef, unknown>,
  init?: RequestInit
): Promise<T> {
  const url = `${API_BASE}${path}`;
  let response: Response;
  try {
    response = await fetch(url, {
      ...init,
      headers: {
        Accept: 'application/json',
        ...(init?.headers ?? {}),
      },
    });
  } catch (err) {
    throw new ApiClientError({
      status: 0,
      code: 'BACKEND_UNREACHABLE',
      error: 'network_error',
      detail:
        err instanceof Error
          ? `Unable to reach RenewIQ API (${err.message}). Verify FastAPI is running on 127.0.0.1:8000.`
          : 'Unable to reach RenewIQ API.',
    });
  }

  let payload: unknown;
  try {
    payload = await response.json();
  } catch {
    throw new ApiClientError({
      status: response.status,
      code: 'INVALID_RESPONSE',
      error: 'invalid_json',
      detail: `Server returned HTTP ${response.status} with non-JSON payload.`,
    });
  }

  if (!response.ok) {
    const parsedErr = ErrorResponseSchema.safeParse(payload);
    if (parsedErr.success) {
      throw new ApiClientError({
        status: response.status,
        code: parsedErr.data.code,
        error: parsedErr.data.error,
        detail: parsedErr.data.detail,
      });
    }
    throw new ApiClientError({
      status: response.status,
      code: `HTTP_${response.status}`,
      error: 'request_failed',
      detail: `Request failed with HTTP ${response.status}.`,
    });
  }

  const parsed = schema.safeParse(payload);
  if (!parsed.success) {
    throw new ApiClientError({
      status: response.status,
      code: 'SCHEMA_MISMATCH',
      error: 'schema_validation_error',
      detail: `Response contract mismatch: ${parsed.error.issues[0]?.message ?? 'unknown schema error'}`,
    });
  }
  return parsed.data;
}

export interface QuestionsQueryParams {
  limit?: number;
  offset?: number;
  task?: string | null;
  org?: string | null;
  viewer?: string | null;
  action?: string | null;
  state?: string | null;
  risk?: string | null;
  authorized?: boolean | null;
  search?: string | null;
  sort_by?: QuestionSortField;
  sort_dir?: QuestionSortDir;
}

export interface AdminViewersQueryParams {
  limit?: number;
  offset?: number;
  org?: string | null;
  search?: string | null;
}

export const renewIqApi = {
  getHealth: (signal?: AbortSignal) =>
    requestJson('/api/health', HealthResponseSchema, { signal }),

  getDatasets: (signal?: AbortSignal) =>
    requestJson('/api/datasets', DatasetListResponseSchema, { signal }),

  getViewerContext: (
    dataset: DatasetKey,
    options: { org?: string | null; viewer?: string | null } = {},
    signal?: AbortSignal
  ) => {
    const params = new URLSearchParams({ dataset });
    if (options.org && options.org.trim()) {
      params.set('org', options.org.trim());
    }
    if (options.viewer && options.viewer.trim()) {
      params.set('viewer', options.viewer.trim());
    }
    return requestJson(`/api/viewer/context?${params.toString()}`, ViewerSessionResponseSchema, {
      signal,
    });
  },

  getAdminViewers: (
    dataset: DatasetKey,
    options: AdminViewersQueryParams = {},
    signal?: AbortSignal
  ) => {
    const params = new URLSearchParams({
      dataset,
      limit: String(options.limit ?? 20),
      offset: String(options.offset ?? 0),
    });
    if (options.org && options.org.trim()) {
      params.set('org', options.org.trim());
    }
    if (options.search && options.search.trim()) {
      params.set('search', options.search.trim());
    }
    return requestJson(`/api/admin/viewers?${params.toString()}`, AdminViewerListResponseSchema, {
      signal,
      headers: {
        [ADMIN_SCOPE_HEADER]: ADMIN_SCOPE_VALUE,
      },
    });
  },

  getViewerSummary: (
    dataset: DatasetKey,
    org: string,
    viewer: string,
    signal?: AbortSignal
  ) => {
    const params = new URLSearchParams({ dataset, org, viewer });
    return requestJson(`/api/summary?${params.toString()}`, SummaryResponseSchema, { signal });
  },

  getAdminSummary: (dataset: DatasetKey, signal?: AbortSignal) => {
    const params = new URLSearchParams({ dataset });
    return requestJson(`/api/admin/summary?${params.toString()}`, SummaryResponseSchema, {
      signal,
      headers: {
        [ADMIN_SCOPE_HEADER]: ADMIN_SCOPE_VALUE,
      },
    });
  },

  getQuestions: (
    dataset: DatasetKey,
    options: QuestionsQueryParams = {},
    signal?: AbortSignal
  ) => {
    const params = new URLSearchParams({
      dataset,
      limit: String(options.limit ?? 50),
      offset: String(options.offset ?? 0),
    });
    if (options.task && options.task.trim()) {
      params.set('task', options.task.trim());
    }
    if (options.org && options.org.trim()) {
      params.set('org', options.org.trim());
    }
    if (options.viewer && options.viewer.trim()) {
      params.set('viewer', options.viewer.trim());
    }
    if (options.action && options.action.trim()) {
      params.set('action', options.action.trim());
    }
    if (options.state && options.state.trim()) {
      params.set('state', options.state.trim());
    }
    if (options.risk && options.risk.trim()) {
      params.set('risk', options.risk.trim());
    }
    if (options.authorized !== undefined && options.authorized !== null) {
      params.set('authorized', String(options.authorized));
    }
    if (options.search && options.search.trim()) {
      params.set('search', options.search.trim());
    }
    if (options.sort_by && options.sort_by !== 'default') {
      params.set('sort_by', options.sort_by);
    }
    if (options.sort_dir && options.sort_dir !== 'asc') {
      params.set('sort_dir', options.sort_dir);
    }
    return requestJson(`/api/questions?${params.toString()}`, QuestionListResponseSchema, {
      signal,
    });
  },

  getQuestionDetail: (dataset: DatasetKey, questionId: string, signal?: AbortSignal) => {
    const params = new URLSearchParams({ dataset });
    return requestJson(
      `/api/questions/${encodeURIComponent(questionId)}?${params.toString()}`,
      QuestionDetailResponseSchema,
      { signal }
    );
  },

  getQuestionEvidence: (dataset: DatasetKey, questionId: string, signal?: AbortSignal) => {
    const params = new URLSearchParams({ dataset });
    return requestJson(
      `/api/questions/${encodeURIComponent(questionId)}/evidence?${params.toString()}`,
      EvidenceResponseSchema,
      { signal }
    );
  },

  getQuestionExplain: (dataset: DatasetKey, questionId: string, signal?: AbortSignal) => {
    const params = new URLSearchParams({ dataset });
    return requestJson(
      `/api/questions/${encodeURIComponent(questionId)}/explain?${params.toString()}`,
      ExplainResponseSchema,
      { signal }
    );
  },

  getQuestionDraft: (dataset: DatasetKey, questionId: string, signal?: AbortSignal) => {
    const params = new URLSearchParams({ dataset });
    return requestJson(
      `/api/questions/${encodeURIComponent(questionId)}/draft?${params.toString()}`,
      ActionDraftResponseSchema,
      { signal }
    );
  },

  getQuestionTimeline: (dataset: DatasetKey, questionId: string, signal?: AbortSignal) => {
    const params = new URLSearchParams({ dataset });
    return requestJson(
      `/api/questions/${encodeURIComponent(questionId)}/timeline?${params.toString()}`,
      TimelineResponseSchema,
      { signal }
    );
  },

  ingestEvent: (dataset: DatasetKey, envelope: EventEnvelopeRequest) => {
    const params = new URLSearchParams({ dataset });
    return requestJson(`/api/events?${params.toString()}`, EventIngestResponseSchema, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
      },
      body: JSON.stringify(envelope),
    });
  },
};
