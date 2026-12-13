import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import {
  AdminViewersQueryParams,
  QuestionsQueryParams,
  renewIqApi,
} from '../api/client';
import { DatasetKey, EventEnvelopeRequest } from '../api/schemas';

export const queryKeys = {
  health: ['renewiq', 'health'] as const,
  datasets: ['renewiq', 'datasets'] as const,
  viewerContext: (dataset: DatasetKey, org?: string | null, viewer?: string | null) =>
    ['renewiq', dataset, 'viewer-context', org ?? '', viewer ?? ''] as const,
  adminViewers: (dataset: DatasetKey, params: AdminViewersQueryParams = {}) =>
    [
      'renewiq',
      dataset,
      'admin-viewers',
      params.limit ?? 20,
      params.offset ?? 0,
      params.org ?? '',
      params.search ?? '',
    ] as const,
  viewerSummary: (dataset: DatasetKey, org: string, viewer: string) =>
    ['renewiq', dataset, 'summary', 'viewer', org, viewer] as const,
  adminSummary: (dataset: DatasetKey) =>
    ['renewiq', dataset, 'summary', 'admin'] as const,
  questions: (dataset: DatasetKey, params: QuestionsQueryParams = {}) =>
    [
      'renewiq',
      dataset,
      'questions',
      params.limit ?? 50,
      params.offset ?? 0,
      params.task ?? '',
      params.org ?? '',
      params.viewer ?? '',
      params.action ?? '',
      params.state ?? '',
      params.risk ?? '',
      params.authorized === undefined || params.authorized === null
        ? 'all'
        : String(params.authorized),
      params.search ?? '',
      params.sort_by ?? 'default',
      params.sort_dir ?? 'asc',
    ] as const,
  questionDetail: (dataset: DatasetKey, questionId: string) =>
    ['renewiq', dataset, 'question', questionId, 'detail'] as const,
  questionEvidence: (dataset: DatasetKey, questionId: string) =>
    ['renewiq', dataset, 'question', questionId, 'evidence'] as const,
  questionExplain: (dataset: DatasetKey, questionId: string) =>
    ['renewiq', dataset, 'question', questionId, 'explain'] as const,
  questionDraft: (dataset: DatasetKey, questionId: string) =>
    ['renewiq', dataset, 'question', questionId, 'draft'] as const,
  questionTimeline: (dataset: DatasetKey, questionId: string) =>
    ['renewiq', dataset, 'question', questionId, 'timeline'] as const,
};

export function useHealthQuery() {
  return useQuery({
    queryKey: queryKeys.health,
    queryFn: ({ signal }) => renewIqApi.getHealth(signal),
    staleTime: 15_000,
  });
}

export function useDatasetsQuery() {
  return useQuery({
    queryKey: queryKeys.datasets,
    queryFn: ({ signal }) => renewIqApi.getDatasets(signal),
    staleTime: 30_000,
  });
}

export function useViewerContextQuery(
  dataset: DatasetKey,
  options: { org?: string | null; viewer?: string | null; enabled?: boolean } = {}
) {
  return useQuery({
    queryKey: queryKeys.viewerContext(dataset, options.org, options.viewer),
    queryFn: ({ signal }) =>
      renewIqApi.getViewerContext(dataset, { org: options.org, viewer: options.viewer }, signal),
    enabled: options.enabled ?? true,
    staleTime: 30_000,
  });
}

export function useAdminViewersQuery(
  dataset: DatasetKey,
  options: AdminViewersQueryParams & { enabled?: boolean } = {}
) {
  const { enabled = false, ...params } = options;
  return useQuery({
    queryKey: queryKeys.adminViewers(dataset, params),
    queryFn: ({ signal }) => renewIqApi.getAdminViewers(dataset, params, signal),
    enabled,
    placeholderData: keepPreviousData,
    staleTime: 30_000,
  });
}

export function useViewerSummaryQuery(
  dataset: DatasetKey,
  org: string,
  viewer: string,
  enabled = true
) {
  return useQuery({
    queryKey: queryKeys.viewerSummary(dataset, org, viewer),
    queryFn: ({ signal }) => renewIqApi.getViewerSummary(dataset, org, viewer, signal),
    enabled: enabled && Boolean(org && viewer),
    staleTime: 15_000,
  });
}

export function useAdminSummaryQuery(dataset: DatasetKey, enabled = false) {
  return useQuery({
    queryKey: queryKeys.adminSummary(dataset),
    queryFn: ({ signal }) => renewIqApi.getAdminSummary(dataset, signal),
    enabled,
    staleTime: 15_000,
  });
}

export function useQuestionsQuery(
  dataset: DatasetKey,
  options: QuestionsQueryParams & { enabled?: boolean } = {}
) {
  const { enabled = true, ...params } = options;
  return useQuery({
    queryKey: queryKeys.questions(dataset, params),
    queryFn: ({ signal }) => renewIqApi.getQuestions(dataset, params, signal),
    enabled,
    placeholderData: keepPreviousData,
    staleTime: 15_000,
  });
}

export function useQuestionDetailQuery(dataset: DatasetKey, questionId: string | undefined) {
  return useQuery({
    queryKey: queryKeys.questionDetail(dataset, questionId ?? ''),
    queryFn: ({ signal }) => renewIqApi.getQuestionDetail(dataset, questionId!, signal),
    enabled: Boolean(questionId),
    staleTime: 15_000,
  });
}

export function useQuestionEvidenceQuery(
  dataset: DatasetKey,
  questionId: string | undefined,
  enabled = true
) {
  return useQuery({
    queryKey: queryKeys.questionEvidence(dataset, questionId ?? ''),
    queryFn: ({ signal }) => renewIqApi.getQuestionEvidence(dataset, questionId!, signal),
    enabled: Boolean(questionId) && enabled,
    staleTime: 15_000,
  });
}

export function useQuestionExplainQuery(
  dataset: DatasetKey,
  questionId: string | undefined,
  enabled = true
) {
  return useQuery({
    queryKey: queryKeys.questionExplain(dataset, questionId ?? ''),
    queryFn: ({ signal }) => renewIqApi.getQuestionExplain(dataset, questionId!, signal),
    enabled: Boolean(questionId) && enabled,
    staleTime: 15_000,
  });
}

export function useQuestionDraftQuery(
  dataset: DatasetKey,
  questionId: string | undefined,
  enabled = true
) {
  return useQuery({
    queryKey: queryKeys.questionDraft(dataset, questionId ?? ''),
    queryFn: ({ signal }) => renewIqApi.getQuestionDraft(dataset, questionId!, signal),
    enabled: Boolean(questionId) && enabled,
    staleTime: 15_000,
  });
}

export function useQuestionTimelineQuery(
  dataset: DatasetKey,
  questionId: string | undefined,
  enabled = true
) {
  return useQuery({
    queryKey: queryKeys.questionTimeline(dataset, questionId ?? ''),
    queryFn: ({ signal }) => renewIqApi.getQuestionTimeline(dataset, questionId!, signal),
    enabled: Boolean(questionId) && enabled,
    staleTime: 15_000,
  });
}

export function useIngestEventMutation(dataset: DatasetKey) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (envelope: EventEnvelopeRequest) => renewIqApi.ingestEvent(dataset, envelope),
    onSuccess: async () => {
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: ['renewiq', dataset] }),
        queryClient.invalidateQueries({ queryKey: queryKeys.health }),
        queryClient.invalidateQueries({ queryKey: queryKeys.datasets }),
      ]);
    },
  });
}
