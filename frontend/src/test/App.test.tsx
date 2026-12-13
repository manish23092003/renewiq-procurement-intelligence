import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { cleanup, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { AppRoutes } from '../app/router';
import { WorkspaceProvider } from '../app/workspaceContext';
import { ToastProvider } from '../components/feedback/FeedbackStates';
import { formatBps, formatINR, formatTimestampIST } from '../lib/formatters';

function renderAtRoute(initialPath: string, fetchImpl: typeof fetch) {
  vi.stubGlobal('fetch', fetchImpl);
  const queryClient = new QueryClient({
    defaultOptions: {
      queries: { retry: false, staleTime: 0 },
    },
  });
  return render(
    <QueryClientProvider client={queryClient}>
      <ToastProvider>
        <MemoryRouter initialEntries={[initialPath]}>
          <WorkspaceProvider>
            <AppRoutes />
          </WorkspaceProvider>
        </MemoryRouter>
      </ToastProvider>
    </QueryClientProvider>
  );
}

function makeMockBackend() {
  const adminRequests: Array<HeadersInit | undefined> = [];
  const adminViewerRequests: Array<{ url: string; headers?: HeadersInit }> = [];
  const questionRequestUrls: string[] = [];
  const postPayloads: unknown[] = [];

  const adminViewersCatalog = [
    {
      org: 'TW',
      viewer: 'xaa10b75e30fd',
      name: 'Riya Sharma',
      role: 'Procurement Lead',
      authorized_questions: 2,
      total_questions: 2,
      unique_authorized_tasks: 1,
    },
    ...Array.from({ length: 22 }, (_, i) => ({
      org: i % 2 === 0 ? 'TW' : 'ORG_BETA',
      viewer: `x_beyond_250_${String(i + 1).padStart(2, '0')}`,
      name: `Late Rollout Buyer ${i + 1}`,
      role: 'Procurement Buyer',
      authorized_questions: 6,
      total_questions: 6,
      unique_authorized_tasks: 2,
    })),
  ];

  const questionsItems = [
    {
      id: 'x29e267e6f08b',
      at: '2026-12-14T16:12+05:30',
      task: 'x79d7179279ab',
      org: 'TW',
      viewer: 'xaa10b75e30fd',
      text: 'Has anyone secured the buses with Kavya?',
      authorized: true,
      decision_summary: {
        action: 'request_hold',
        state: 'overdue',
        over_limit: true,
        cleared: false,
        paused: false,
        reminder: 'keep',
        owner: 'x3a55a8c76652',
      },
    },
    {
      id: 'x708fb3f590a1',
      at: '2026-12-14T16:48+05:30',
      task: 'x79d7179279ab',
      org: 'TW',
      viewer: 'xaa10b75e30fd',
      text: 'Has the booking confirmed?',
      authorized: true,
      decision_summary: {
        action: 'closed',
        state: 'reserved',
        over_limit: true,
        cleared: true,
        paused: false,
        reminder: 'cancel',
        owner: 'xac8a486478f2',
      },
    },
    {
      id: 'x_beyond_page_q',
      at: '2026-12-14T17:15+05:30',
      task: 'x_task_late_01',
      org: 'TW',
      viewer: 'x_beyond_250_01',
      text: 'Rollout late record only visible in operator mode',
      authorized: true,
      decision_summary: {
        action: 'review_price',
        state: 'open',
        over_limit: false,
        cleared: false,
        paused: false,
        reminder: 'none',
        owner: 'x_beyond_250_01',
      },
    },
    {
      id: 'x_unauth_revoked',
      at: '2026-12-14T16:12+05:30',
      task: null,
      org: 'TW',
      viewer: 'x_revoked',
      text: null,
      authorized: false,
      decision_summary: null,
    },
  ];

  const fetchMock: typeof fetch = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = typeof input === 'string' ? input : input.toString();
    const parsed = new URL(url, 'http://127.0.0.1:8000');
    const path = parsed.pathname;

    const json = (data: unknown, status = 200) =>
      new Response(JSON.stringify(data), {
        status,
        headers: { 'Content-Type': 'application/json; charset=utf-8' },
      });

    if (path === '/api/health') {
      return json({
        status: 'ok',
        application: 'RenewIQ Procurement Intelligence API',
        version: '0.3.0',
        ready: true,
        loaded_datasets: ['pilot'],
        available_datasets: ['pilot', 'rollout'],
      });
    }

    if (path === '/api/datasets') {
      return json({
        datasets: [
          {
            name: 'pilot',
            size_label: '1000',
            loaded: true,
            record_counts: { mail: 333, documents: 305, questions: 121 },
            total_table_records: 2131,
            question_count: 121,
          },
          {
            name: 'rollout',
            size_label: '10000',
            loaded: false,
            record_counts: { mail: 3288, documents: 3075, questions: 1201 },
            total_table_records: 21293,
            question_count: 1201,
          },
        ],
      });
    }

    if (path === '/api/summary') {
      const org = parsed.searchParams.get('org');
      const viewer = parsed.searchParams.get('viewer');
      if (!org || !viewer) {
        return json({ error: 'access_denied', detail: 'Requires org & viewer', code: 'ACCESS_DENIED' }, 403);
      }
      return json({
        dataset: 'pilot',
        scope: 'viewer',
        org,
        viewer,
        total_questions: 2,
        authorized_questions: 2,
        unauthorized_or_unavailable: 0,
        unique_authorized_tasks: 1,
        reservation_states: { overdue: 1, reserved: 1 },
        approval_statuses: { pending_or_unapproved: 1, cleared: 1 },
        next_actions: { request_hold: 1, closed: 1 },
        reminder_actions: { keep: 1, cancel: 1 },
        financial_risk_distribution: { over_limit: 2 },
        pending_actions_count: 1,
        pending_actions_by_type: { request_hold: 1 },
      });
    }

    if (path === '/api/viewer/context') {
      const reqOrg = parsed.searchParams.get('org');
      const reqViewer = parsed.searchParams.get('viewer');
      const found = reqViewer
        ? adminViewersCatalog.find(
            (v) => v.viewer === reqViewer && (!reqOrg || v.org === reqOrg)
          ) ?? adminViewersCatalog[0]
        : adminViewersCatalog[0];
      return json({
        dataset: parsed.searchParams.get('dataset') ?? 'pilot',
        org: found.org,
        viewer: found.viewer,
        name: found.name,
        role: found.role,
        authorized_questions: found.authorized_questions,
        total_questions: found.total_questions,
      });
    }

    if (path === '/api/admin/viewers') {
      adminViewerRequests.push({ url, headers: init?.headers });
      const headerMap = init?.headers as Record<string, string> | undefined;
      if (headerMap?.['X-RenewIQ-Admin-Scope'] !== 'local-demo-operator') {
        return json({ error: 'access_denied', detail: 'Requires operator scope', code: 'ACCESS_DENIED' }, 403);
      }
      const reqOrg = parsed.searchParams.get('org')?.trim();
      const reqSearch = parsed.searchParams.get('search')?.trim().toLowerCase();
      const limit = Number(parsed.searchParams.get('limit') ?? 20);
      const offset = Number(parsed.searchParams.get('offset') ?? 0);
      let list = adminViewersCatalog;
      if (reqOrg) {
        list = list.filter((v) => v.org === reqOrg);
      }
      if (reqSearch) {
        list = list.filter(
          (v) =>
            v.viewer.toLowerCase().includes(reqSearch) ||
            (v.name ?? '').toLowerCase().includes(reqSearch) ||
            (v.role ?? '').toLowerCase().includes(reqSearch)
        );
      }
      return json({
        dataset: parsed.searchParams.get('dataset') ?? 'pilot',
        total: list.length,
        limit,
        offset,
        org_filter: reqOrg ?? null,
        items: list.slice(offset, offset + limit),
      });
    }

    if (path === '/api/admin/summary') {
      adminRequests.push(init?.headers);
      return json({
        dataset: 'pilot',
        scope: 'admin_demo_overview',
        org: null,
        viewer: null,
        total_questions: 121,
        authorized_questions: 95,
        unauthorized_or_unavailable: 26,
        unique_authorized_tasks: 38,
        reservation_states: { overdue: 45, reserved: 30, open: 20 },
        approval_statuses: { cleared: 50, pending_or_unapproved: 35, vp_paused: 10 },
        next_actions: { request_hold: 35, closed: 30, review_price: 20, pause_contact: 10 },
        reminder_actions: { keep: 40, cancel: 30, none: 25 },
        financial_risk_distribution: { over_limit: 60, within_limit: 35 },
        pending_actions_count: 65,
        pending_actions_by_type: { request_hold: 35, review_price: 20, pause_contact: 10 },
      });
    }

    if (path === '/api/questions') {
      questionRequestUrls.push(url);
      const orgFilter = parsed.searchParams.get('org');
      const viewerFilter = parsed.searchParams.get('viewer');
      const taskFilter = parsed.searchParams.get('task');
      const actionFilter = parsed.searchParams.get('action');
      const stateFilter = parsed.searchParams.get('state');
      const riskFilter = parsed.searchParams.get('risk');
      const authFilter = parsed.searchParams.get('authorized');
      const searchFilter = parsed.searchParams.get('search')?.trim().toLowerCase() ?? '';
      const sortBy = parsed.searchParams.get('sort_by') ?? 'default';
      const sortDir = parsed.searchParams.get('sort_dir') ?? 'asc';
      const limit = Number(parsed.searchParams.get('limit') ?? 50);
      const offset = Number(parsed.searchParams.get('offset') ?? 0);

      let filtered = questionsItems.filter((q) => {
        if (orgFilter && q.org !== orgFilter) return false;
        if (viewerFilter && q.viewer !== viewerFilter) return false;
        if (taskFilter && (!q.authorized || q.task !== taskFilter)) return false;
        if (authFilter === 'true' && !q.authorized) return false;
        if (authFilter === 'false' && q.authorized) return false;
        if (actionFilter && q.decision_summary?.action !== actionFilter) return false;
        if (stateFilter && q.decision_summary?.state !== stateFilter) return false;
        if (riskFilter === 'over_limit' && q.decision_summary?.over_limit !== true) return false;
        if (riskFilter === 'within_limit' && q.decision_summary?.over_limit !== false) return false;
        if (searchFilter) {
          const hay = q.authorized
            ? `${q.id} ${q.task ?? ''} ${q.viewer} ${q.text ?? ''} ${q.decision_summary?.owner ?? ''}`.toLowerCase()
            : `${q.id} ${q.viewer}`.toLowerCase();
          if (!hay.includes(searchFilter)) return false;
        }
        return true;
      });

      if (sortBy === 'id') {
        filtered = [...filtered].sort((a, b) =>
          sortDir === 'desc' ? b.id.localeCompare(a.id) : a.id.localeCompare(b.id)
        );
      } else if (sortBy === 'at') {
        filtered = [...filtered].sort((a, b) =>
          sortDir === 'desc'
            ? Date.parse(b.at) - Date.parse(a.at)
            : Date.parse(a.at) - Date.parse(b.at)
        );
      }

      return json({
        dataset: parsed.searchParams.get('dataset') ?? 'pilot',
        total: filtered.length,
        limit,
        offset,
        task_filter: taskFilter,
        sort_by: sortBy,
        sort_dir: sortDir,
        items: filtered.slice(offset, offset + limit),
      });
    }

    if (path === '/api/questions/x_unauth_revoked') {
      return json({
        dataset: 'pilot',
        authorized: false,
        question: {
          id: 'x_unauth_revoked',
          org: 'TW',
          viewer: 'x_revoked',
          task: null,
          at: '2026-12-14T16:12+05:30',
          text: null,
        },
        at: '2026-12-14T16:12+05:30',
        decision: {
          q: 'x_unauth_revoked',
          agreement: null,
          price: null,
          approval: null,
          followup: null,
          next: null,
        },
      });
    }

    if (path.startsWith('/api/questions/x_unauth_revoked/')) {
      return json(
        {
          error: 'access_denied',
          detail: 'Viewer lacks active room access grant at question timestamp',
          code: 'ACCESS_DENIED',
        },
        403
      );
    }

    if (path === '/api/questions/x29e267e6f08b') {
      return json({
        dataset: 'pilot',
        authorized: true,
        question: {
          id: 'x29e267e6f08b',
          org: 'TW',
          viewer: 'xaa10b75e30fd',
          task: 'x79d7179279ab',
          at: '2026-12-14T16:12+05:30',
          text: 'Has anyone secured the buses with Kavya?',
        },
        at: '2026-12-14T16:12+05:30',
        decision: {
          q: 'x29e267e6f08b',
          agreement: {
            source: 'xe0bab9171b00',
            riders: ['xf193cf1f065f'],
            lot: 'PN-N12',
            desk: 'pune.nights@copperleaf.example',
            cutoff: '2026-12-14T17:00+05:30',
            original: 4600000,
            current: 4920000,
          },
          price: {
            quote: 'xd45d4a1e193d',
            letter: 'x644f190f879f',
            annual: 5808000,
            increase: 888000,
            bps: 1805,
            year_one: 5928000,
          },
          approval: {
            instruction: 'xec21a9c1ba3a',
            paused: false,
            policy: 'xd08f8b22adbc',
            vp: 'x89062471f7b3',
            finance: 'x31a1fa36f089',
            over_limit: true,
            cleared: false,
          },
          followup: {
            owner: 'x3a55a8c76652',
            handoff: null,
            due: '2026-12-14T15:30+05:30',
            state: 'overdue',
            receipt: null,
          },
          next: {
            action: 'request_hold',
            reminder: 'keep',
            ring: '2026-12-14T15:15+05:30',
            ledger: 'x414554e45b39',
          },
        },
      });
    }

    if (path === '/api/questions/x708fb3f590a1') {
      return json({
        dataset: 'pilot',
        authorized: true,
        question: {
          id: 'x708fb3f590a1',
          org: 'TW',
          viewer: 'xaa10b75e30fd',
          task: 'x79d7179279ab',
          at: '2026-12-14T16:48+05:30',
          text: 'Has the booking confirmed?',
        },
        at: '2026-12-14T16:48+05:30',
        decision: {
          q: 'x708fb3f590a1',
          agreement: {
            source: 'xe0bab9171b00',
            riders: ['xf193cf1f065f'],
            lot: 'PN-N12',
            desk: 'pune.nights@copperleaf.example',
            cutoff: '2026-12-14T17:00+05:30',
            original: 4600000,
            current: 4920000,
          },
          price: {
            quote: 'x35ec18e5b3f6',
            letter: 'x0ad7447ef945',
            annual: 5196000,
            increase: 276000,
            bps: 561,
            year_one: 5276000,
          },
          approval: {
            instruction: 'xec21a9c1ba3a',
            paused: false,
            policy: 'xd08f8b22adbc',
            vp: 'xeec63472343e',
            finance: 'xdbe476a463e2',
            over_limit: true,
            cleared: true,
          },
          followup: {
            owner: 'xac8a486478f2',
            handoff: 'x130512d1091d',
            due: '2026-12-14T15:30+05:30',
            state: 'reserved',
            receipt: 'x1621e74b446a',
          },
          next: {
            action: 'closed',
            reminder: 'cancel',
            ring: null,
            ledger: 'x414554e45b39',
          },
        },
      });
    }

    if (path === '/api/questions/x29e267e6f08b/timeline') {
      return json({
        dataset: 'pilot',
        question_id: 'x29e267e6f08b',
        at: '2026-12-14T16:12+05:30',
        org: 'TW',
        room: 'x8a316f1860a0',
        viewer: 'xaa10b75e30fd',
        authorized: true,
        event_count: 2,
        items: [
          {
            timestamp: '2026-12-13T17:20+05:30',
            recorded_at: '2026-12-13T17:20+05:30',
            effective_at: '2027-01-01T01:20+05:30',
            is_effective_at_question: false,
            category: 'document.amendment',
            table: 'documents',
            record_id: 'xe6e09bfb391c',
            description: 'signed amendment series F [not effective until 2027-01-01T01:20+05:30]',
          },
          {
            timestamp: '2026-12-14T16:07+05:30',
            recorded_at: '2026-12-14T16:07+05:30',
            effective_at: null,
            is_effective_at_question: null,
            category: 'chat',
            table: 'chat',
            record_id: 'x739c3b5e4ac7',
            description: 'Arjun Mehta (buyer): Kavya, I\u2019ll reply by 15:30 today.',
          },
        ],
      });
    }

    if (path === '/api/questions/x708fb3f590a1/timeline') {
      return json({
        dataset: 'pilot',
        question_id: 'x708fb3f590a1',
        at: '2026-12-14T16:48+05:30',
        org: 'TW',
        room: 'x8a316f1860a0',
        viewer: 'xaa10b75e30fd',
        authorized: true,
        event_count: 3,
        items: [
          {
            timestamp: '2026-12-13T17:20+05:30',
            recorded_at: '2026-12-13T17:20+05:30',
            effective_at: '2027-01-01T01:20+05:30',
            is_effective_at_question: false,
            category: 'document.amendment',
            table: 'documents',
            record_id: 'xe6e09bfb391c',
            description: 'signed amendment series F [not effective until 2027-01-01T01:20+05:30]',
          },
          {
            timestamp: '2026-12-14T16:07+05:30',
            recorded_at: '2026-12-14T16:07+05:30',
            effective_at: null,
            is_effective_at_question: null,
            category: 'chat',
            table: 'chat',
            record_id: 'x739c3b5e4ac7',
            description: 'Arjun Mehta (buyer): Kavya, I\u2019ll reply by 15:30 today.',
          },
          {
            timestamp: '2026-12-14T16:47+05:30',
            recorded_at: '2026-12-14T16:47+05:30',
            effective_at: null,
            is_effective_at_question: null,
            category: 'mail.delivered',
            table: 'mail',
            record_id: 'x1621e74b446a',
            description: 'Mail delivered: HOLD PN-N12 confirmed',
          },
        ],
      });
    }

    if (path === '/api/questions/x29e267e6f08b/evidence') {
      return json({
        dataset: 'pilot',
        question_id: 'x29e267e6f08b',
        at: '2026-12-14T16:12+05:30',
        org: 'TW',
        room: 'x8a316f1860a0',
        viewer: 'xaa10b75e30fd',
        authorized: true,
        evidence_count: 1,
        items: [
          {
            record_id: 'xd45d4a1e193d',
            record_type: 'quotation',
            table: 'documents',
            timestamp: '2026-12-14T15:10+05:30',
            recorded_at: '2026-12-14T15:10+05:30',
            effective_at: '2026-12-14T15:10+05:30',
            is_effective_at_question: true,
            referenced_by: ['price.quote'],
            fields: {
              kind: 'quotation',
              status: 'issued',
              lot: 'PN-N12',
              revision: 2,
              text: 'Fleet | INR 58,08,000 | year\nMobilisation | INR 1,20,000 | once',
            },
          },
        ],
        claims: [
          {
            group: 'agreement',
            claim: 'Identify signed effective base contract and riders.',
            rules_applied: ['contract.status == signed', 'effective <= qtime'],
            supporting_records: [],
            rejected_candidates: [
              {
                record_id: 'xe6e09bfb391c',
                table: 'documents',
                record_type: 'amendment',
                recorded_at: '2026-12-13T17:20+05:30',
                effective_at: '2027-01-01T01:20+05:30',
                is_effective_at_question: false,
                reason_code: 'NOT_YET_EFFECTIVE',
                reason: 'Effective date 2027-01-01T01:20+05:30 is after question time.',
                decision: null,
                private_content_redacted: false,
              },
            ],
            conclusion: 'Lot PN-N12 active.',
          },
          {
            group: 'followup',
            claim: 'Verify valid HOLD email.',
            rules_applied: ['HOLD prefix required'],
            supporting_records: [],
            rejected_candidates: [
              {
                record_id: 'x79b73aca416f',
                table: 'mail',
                record_type: 'mail_delivered',
                recorded_at: '2026-12-14T15:42+05:30',
                effective_at: '2026-12-14T15:42+05:30',
                is_effective_at_question: true,
                reason_code: 'MISSING_HOLD_PREFIX',
                reason: 'Body starts with STATUS instead of HOLD PN-N12 / .',
                decision: null,
                private_content_redacted: false,
              },
            ],
            conclusion: 'State overdue; receipt null.',
          },
        ],
        summary_explanation: "Action 'request_hold': reservation state 'overdue'.",
      });
    }

    if (path === '/api/questions/x29e267e6f08b/explain') {
      return json({
        dataset: 'pilot',
        q: 'x29e267e6f08b',
        at: '2026-12-14T16:12+05:30',
        authorized: true,
        decision: {
          q: 'x29e267e6f08b',
          agreement: null,
          price: null,
          approval: null,
          followup: null,
          next: null,
        },
        claims: [
          {
            group: 'followup',
            claim: 'Verify current owner and whether a valid HOLD reached the desk.',
            rules_applied: ['receipt = earliest delivered mail starting with HOLD PN-N12 / '],
            supporting_records: [],
            rejected_candidates: [
              {
                record_id: 'x79b73aca416f',
                table: 'mail',
                record_type: 'mail_delivered',
                recorded_at: '2026-12-14T15:42+05:30',
                effective_at: '2026-12-14T15:42+05:30',
                is_effective_at_question: true,
                reason_code: 'MISSING_HOLD_PREFIX',
                reason: 'Body starts with STATUS rather than HOLD.',
                decision: null,
                private_content_redacted: false,
              },
            ],
            conclusion: 'Owner x3a55a8c76652, state=overdue, receipt=None.',
          },
        ],
        summary_explanation: "Action 'request_hold': reservation state 'overdue'.",
      });
    }

    if (path === '/api/questions/x29e267e6f08b/draft') {
      return json({
        dataset: 'pilot',
        question_id: 'x29e267e6f08b',
        at: '2026-12-14T16:12+05:30',
        authorized: true,
        action: 'request_hold',
        requires_human_review: true,
        side_effects_executed: false,
        supplier_draft: {
          to: 'pune.nights@copperleaf.example',
          subject: 'Capacity hold request - Schedule PN-N12',
          body: 'HOLD PN-N12 / Capacity reservation before 2026-12-14T17:00+05:30\n\nCapacity-only request.',
          contains_pricing_or_internal_limits: false,
        },
        internal_note: 'Capacity hold required before cut-off; keep internal pricing limits private.',
        internal_reminder: {
          action: 'keep',
          ring: '2026-12-14T15:15+05:30',
          owner: 'x3a55a8c76652',
          ledger: 'x414554e45b39',
        },
        supporting_ids: {},
      });
    }

    if (path === '/api/events' && init?.method === 'POST') {
      const body = JSON.parse(String(init.body));
      postPayloads.push(body);
      if (body.operation === 'replace' && body.table === 'mail') {
        return json(
          {
            error: 'event_rejected',
            detail: "Replacement operation is not permitted on historical table 'mail'",
            code: 'EVENT_REJECTED',
          },
          422
        );
      }
      return json({
        dataset: 'pilot',
        status: 'accepted',
        event_id: body.event_id ?? 'ev_1',
        table: body.table,
        operation: body.operation,
        record_id: body.record.id,
        duplicate_replay: false,
        message: `Inserted ${body.table}:${body.record.id} atomically into engine indexes.`,
        relevant_questions_count: 1,
        changed_question_ids: ['x29e267e6f08b'],
        reevaluated_sample: [],
      });
    }

    return json({ error: 'not_found', detail: `Unhandled path ${path}`, code: 'NOT_FOUND' }, 404);
  });

  return { fetchMock, adminRequests, adminViewerRequests, questionRequestUrls, postPayloads };
}

describe('RenewIQ formatters', () => {
  it('formats INR with en-IN grouping, basis points, and deterministic IST timestamps', () => {
    expect(formatINR(5808000)).toBe('INR 58,08,000');
    expect(formatBps(1805)).toBe('+1,805 bps (+18.05%)');
    expect(formatTimestampIST('2026-12-14T16:12+05:30')).toContain('4:12');
    expect(formatTimestampIST('2026-12-14T16:12+05:30')).toContain('IST');
  });
});

describe('RenewIQ application routes & security contracts', () => {
  beforeEach(() => {
    window.sessionStorage.clear();
  });

  it('enforces single-viewer ordinary session (no impersonation dropdown) and exposes paginated operator viewer directory only in operator mode', async () => {
    const { fetchMock, adminRequests, adminViewerRequests } = makeMockBackend();
    renderAtRoute('/overview', fetchMock);

    expect(await screen.findByRole('heading', { name: /Procurement Command Center/i })).toBeInTheDocument();
    expect(await screen.findByText(/Viewer-Scoped Isolation Active/i)).toBeInTheDocument();
    expect(adminRequests).toHaveLength(0);
    expect(adminViewerRequests).toHaveLength(0);

    const user = userEvent.setup();
    await user.click(screen.getByRole('button', { name: /Viewer:/i }));
    // Ordinary user mode must NOT present an impersonation viewer select or call /api/admin/viewers
    expect(screen.queryByLabelText(/Organization \/ Viewer Identity/i)).not.toBeInTheDocument();
    expect(screen.getByText(/Ordinary sessions bind exclusively to this active identity/i)).toBeInTheDocument();
    expect(adminViewerRequests).toHaveLength(0);

    await user.click(screen.getByRole('button', { name: /Enable Local Demo Operator Mode/i }));
    expect(await screen.findByText(/Local Demo Operator Overview:/i)).toBeInTheDocument();
    await waitFor(() => expect(adminRequests.length).toBeGreaterThan(0));
    await waitFor(() => expect(adminViewerRequests.length).toBeGreaterThan(0));

    // Paginate operator viewer directory to discover viewers past page 1 (>20 viewers)
    expect(await screen.findByText(/23 total viewers/i)).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: /Next Viewers/i }));
    expect(await screen.findByText(/x_beyond_250_20/)).toBeInTheDocument();

    // Filter by organization isolation within directory list
    await user.type(screen.getByLabelText(/Filter by organization ID/i), 'ORG_BETA');
    expect(await screen.findByText(/x_beyond_250_02/)).toBeInTheDocument();
    const dirList = screen.getByRole('list', { name: /Operator viewer directory/i });
    expect(within(dirList).queryByText(/xaa10b75e30fd/)).not.toBeInTheDocument();

    // Verify empty directory search state and reset control
    await user.type(screen.getByLabelText(/Filter operator viewer directory/i), 'nonexistent_viewer');
    expect(await screen.findByText(/No matching viewers/i)).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: /Reset directory filters/i }));
    const dirAfterReset = await screen.findByRole('list', { name: /Operator viewer directory/i });
    expect(await within(dirAfterReset).findByText(/xaa10b75e30fd/)).toBeInTheDocument();

    // Inspect discovered viewer cleanly switches back into that viewer's isolated session
    const inspectBtns = within(dirAfterReset).getAllByRole('button', { name: /Inspect Viewer/i });
    await user.click(inspectBtns[0]);
    expect(await screen.findByText(/Viewer-Scoped Isolation Active/i)).toBeInTheDocument();
  });

  it('displays access-denied and retryable error states cleanly in /api/admin/viewers', async () => {
    const { fetchMock } = makeMockBackend();
    let mode: 'denied' | 'server_error' = 'denied';
    const failingDirectoryFetch: typeof fetch = vi.fn(async (input, init) => {
      const url = typeof input === 'string' ? input : input.toString();
      if (url.includes('/api/admin/viewers')) {
        if (mode === 'denied') {
          return new Response(
            JSON.stringify({
              error: 'access_denied',
              detail: 'Operator viewer directory denied',
              code: 'ACCESS_DENIED',
            }),
            { status: 403, headers: { 'Content-Type': 'application/json' } }
          );
        }
        return new Response(
          JSON.stringify({
            error: 'internal_error',
            detail: 'Transient directory failure',
            code: 'INTERNAL_ERROR',
          }),
          { status: 500, headers: { 'Content-Type': 'application/json' } }
        );
      }
      return fetchMock(input, init);
    }) as unknown as typeof fetch;

    renderAtRoute('/overview', failingDirectoryFetch);
    const user = userEvent.setup();
    await user.click(await screen.findByRole('button', { name: /Viewer:/i }));
    await user.click(screen.getByRole('button', { name: /Enable Local Demo Operator Mode/i }));

    expect(await screen.findByText(/Operator viewer directory denied/i)).toBeInTheDocument();
    expect(screen.getByText(/Access Restricted/i)).toBeInTheDocument();

    mode = 'server_error';
    await user.click(screen.getByRole('button', { name: /Switch back to Viewer Scope/i }));
    await user.click(await screen.findByRole('button', { name: /Viewer:/i }));
    await user.click(screen.getByRole('button', { name: /Enable Local Demo Operator Mode/i }));

    expect(await screen.findByText(/Transient directory failure/i)).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /Retry request/i })).toBeInTheDocument();
  });

  it('renders /renewals with dataset-wide server search, filters, stable sort, and pagination', async () => {
    const { fetchMock, questionRequestUrls } = makeMockBackend();
    renderAtRoute('/renewals', fetchMock);

    expect(await screen.findByText('x29e267e6f08b')).toBeInTheDocument();
    expect(screen.queryByText('x_beyond_page_q')).not.toBeInTheDocument();
    const user = userEvent.setup();

    // Verify accessible server-backed sortable table header toggles aria-sort cleanly
    const qSortBtn = screen.getByRole('button', { name: /Question ID/i });
    await user.click(qSortBtn);
    await waitFor(() => expect(qSortBtn.closest('th')).toHaveAttribute('aria-sort', 'ascending'));
    await waitFor(() =>
      expect(questionRequestUrls.some((u) => u.includes('sort_by=id'))).toBe(true)
    );
    await user.click(qSortBtn);
    await waitFor(() => expect(qSortBtn.closest('th')).toHaveAttribute('aria-sort', 'descending'));
    await waitFor(() =>
      expect(questionRequestUrls.some((u) => u.includes('sort_dir=desc'))).toBe(true)
    );

    // Filter by Next Action server dropdown
    await user.selectOptions(screen.getByLabelText(/Next Action/i), 'closed');
    await waitFor(() => expect(screen.queryByText('x29e267e6f08b')).not.toBeInTheDocument());
    expect(screen.getByText('x708fb3f590a1')).toBeInTheDocument();
    expect(questionRequestUrls.some((u) => u.includes('action=closed'))).toBe(true);

    // Clear filters and verify search executes against backend search parameter
    await user.click(screen.getByRole('button', { name: /Reset all filters/i }));
    await waitFor(() => expect(screen.getByText('x29e267e6f08b')).toBeInTheDocument());

    expect(screen.getByLabelText(/Rows per page/i)).toBeInTheDocument();
    await user.type(screen.getByLabelText(/Search question, task, viewer/i), 'x708fb3f590a1');
    await waitFor(() => expect(screen.queryByText('x29e267e6f08b')).not.toBeInTheDocument());
    expect(screen.getByText('x708fb3f590a1')).toBeInTheDocument();

    // Switch to operator mode on /renewals to filter across all viewers including late rollout items
    await user.click(screen.getByRole('button', { name: /Reset all filters/i }));
    await user.click(screen.getByRole('button', { name: /Viewer:/i }));
    await user.click(screen.getByRole('button', { name: /Enable Local Demo Operator Mode/i }));
    await user.click(screen.getByRole('button', { name: /^Done$/i }));
    expect(await screen.findByText('x_beyond_page_q')).toBeInTheDocument();
  });

  it('renders decision detail sections on /renewals/:questionId', async () => {
    const { fetchMock } = makeMockBackend();
    renderAtRoute('/renewals/x29e267e6f08b', fetchMock);

    expect(await screen.findByText(/INR 46,00,000/i)).toBeInTheDocument();
    expect(screen.getByText(/INR 58,08,000/i)).toBeInTheDocument();
    expect(screen.getByText(/\+1,805 bps/i)).toBeInTheDocument();
    expect(await screen.findByText(/Mobilisation \| INR 1,20,000 \| once/i)).toBeInTheDocument();
    expect(screen.getByText(/pune\.nights@copperleaf\.example/i)).toBeInTheDocument();
  });

  it('handles deep-link Time Travel snapshot progression and zero future records on /timeline', async () => {
    const { fetchMock } = makeMockBackend();
    renderAtRoute('/renewals/x29e267e6f08b/timeline', fetchMock);

    expect(await screen.findByText(/Time Travel — Point-in-Time Snapshot Simulator/i)).toBeInTheDocument();
    expect(screen.getByText(/2 records/i)).toBeInTheDocument();
    // 16:47 confirmed receipt must NOT exist in 4:12 snapshot
    expect(screen.queryByText('x1621e74b446a')).not.toBeInTheDocument();

    const user = userEvent.setup();
    await user.click(screen.getByRole('button', { name: /x708fb3f590a1/i }));
    expect(await screen.findByText(/3 records/i)).toBeInTheDocument();
    expect(screen.getAllByText(/x1621e74b446a/i).length).toBeGreaterThan(0);
  });

  it('renders separated evidence categories and rejection codes on /evidence and /explain', async () => {
    const { fetchMock } = makeMockBackend();
    renderAtRoute('/renewals/x29e267e6f08b/evidence', fetchMock);

    expect(await screen.findByText(/NOT_YET_EFFECTIVE/i)).toBeInTheDocument();
    expect(screen.getByText(/MISSING_HOLD_PREFIX/i)).toBeInTheDocument();

    cleanup();
    const { fetchMock: fetch2 } = makeMockBackend();
    renderAtRoute('/renewals/x29e267e6f08b/explain', fetch2);
    expect(await screen.findByText(/Managerial Decision Brief/i)).toBeInTheDocument();
    expect(screen.getByText('MISSING_HOLD_PREFIX')).toBeInTheDocument();
  });

  it('renders safe capacity-only hold draft without pricing on /actions', async () => {
    const { fetchMock } = makeMockBackend();
    renderAtRoute('/renewals/x29e267e6f08b/actions', fetchMock);

    expect(await screen.findByText(/Supplier Capacity-Hold Email Preview/i)).toBeInTheDocument();
    expect(screen.getByText(/Zero Pricing \/ Limits Disclosed/i)).toBeInTheDocument();
    expect(screen.getByText(/HOLD PN-N12 \/ Capacity reservation/i)).toBeInTheDocument();
  });

  it('enforces unauthorized access states across restricted routes', async () => {
    const { fetchMock } = makeMockBackend();
    renderAtRoute('/renewals/x_unauth_revoked/evidence', fetchMock);

    expect(await screen.findByText(/Evidence Access Denied/i)).toBeInTheDocument();
    expect(screen.getByText(/ACCESS_DENIED/i)).toBeInTheDocument();
  });

  it('submits events on /automation and shows atomic rejection clearly', async () => {
    const { fetchMock } = makeMockBackend();
    renderAtRoute('/automation', fetchMock);

    expect(await screen.findByRole('heading', { name: /Automation Monitor/i })).toBeInTheDocument();
    const user = userEvent.setup();
    await user.click(screen.getByRole('button', { name: /Test Atomicity: Historical Mail Replace/i }));
    await user.click(screen.getByRole('button', { name: /Review & Ingest Event/i }));
    await user.click(screen.getByRole('button', { name: /Submit to POST \/api\/events/i }));

    expect(await screen.findByText(/Rejected \(EVENT_REJECTED\)/i)).toBeInTheDocument();
  });

  it('renders /system with separated live readiness and recorded reports, plus 404 handling', async () => {
    const { fetchMock } = makeMockBackend();
    renderAtRoute('/system', fetchMock);

    expect(await screen.findByText(/Live API Readiness \(Current Session\)/i)).toBeInTheDocument();
    expect(
      screen.getByText(/Recorded Workspace Verification Artifacts \(Pre-Session Reports\)/i)
    ).toBeInTheDocument();
    expect(screen.getByText('41/41 PASS')).toBeInTheDocument();

    cleanup();
    const { fetchMock: fetch404 } = makeMockBackend();
    renderAtRoute('/nonexistent-route', fetch404);
    expect(await screen.findByRole('heading', { name: /Page not found/i })).toBeInTheDocument();
  });

  it('renders actionable error alerts when backend is unreachable', async () => {
    const offlineFetch = vi.fn(async () => {
      throw new TypeError('Failed to fetch');
    }) as unknown as typeof fetch;

    renderAtRoute('/system', offlineFetch);
    const alerts = await screen.findAllByText(/Backend Service Unavailable/i);
    expect(alerts.length).toBeGreaterThan(0);
    expect(screen.getAllByRole('button', { name: /Retry request/i }).length).toBeGreaterThan(0);
  });

  it('supports mobile navigation drawer toggle and closing', async () => {
    const { fetchMock } = makeMockBackend();
    renderAtRoute('/overview', fetchMock);

    const user = userEvent.setup();
    const openBtn = await screen.findByRole('button', { name: /Open navigation menu/i });
    await user.click(openBtn);
    const closeBtn = await screen.findByRole('button', { name: /Close navigation menu/i });
    expect(closeBtn).toBeInTheDocument();
    await user.click(closeBtn);
  });
});
