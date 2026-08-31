import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { api } from './api';
import type {
  ActivityEvent,
  HandoverCandidate,
  HandoverResult,
  MyStory,
  MyWork,
  AdminUser,
  BitbucketMember,
  Flag,
  LeaderboardRow,
  MyStats,
  Recap,
  Review,
  RosterMember,
  SessionUser,
  Sprint,
  Story,
  StoryDetail,
} from './types';

const LIVE = { refetchInterval: 120_000, staleTime: 60_000 };

const ON_DEMAND = { staleTime: 5 * 60_000 };

export const useSession = () =>
  useQuery({
    queryKey: ['session'],
    queryFn: () => api.get<SessionUser>('/auth/session'),
    retry: false,
    staleTime: 5 * 60_000,
  });

export const useCurrentSprint = () =>
  useQuery({
    queryKey: ['sprint', 'current'],
    queryFn: () => api.get<Sprint | null>('/sprints/current'),
  });

export const useMyReviews = () =>
  useQuery({
    queryKey: ['reviews', 'mine'],
    queryFn: () => api.get<Review[]>('/reviews/mine'),
    ...LIVE,
  });

export const useMyStats = () =>
  useQuery({
    queryKey: ['me', 'stats'],
    queryFn: () => api.get<MyStats>('/me/stats'),
    ...LIVE,
  });

export const useBoard = (sprintId?: string) =>
  useQuery({
    queryKey: ['board', sprintId ?? 'current'],
    queryFn: () =>
      api.get<{ sprint: Sprint; stories: Story[]; paused: boolean }>(
        `/sprints/board${sprintId ? `?sprint_id=${sprintId}` : ''}`,
      ),
    ...LIVE,
  });

export const useLeaderboard = (sprintId?: string) =>
  useQuery({
    queryKey: ['leaderboard', sprintId ?? 'current'],
    queryFn: () =>
      api.get<{ sprint_name: string; rows: LeaderboardRow[] }>(
        `/sprints/leaderboard${sprintId ? `?sprint_id=${sprintId}` : ''}`,
      ),
    ...LIVE,
  });

export const useActivity = (sprintId?: string) =>
  useQuery({
    queryKey: ['activity', sprintId ?? 'current'],
    queryFn: () =>
      api.get<ActivityEvent[]>(
        `/sprints/activity${sprintId ? `?sprint_id=${sprintId}` : ''}`,
      ),
    ...LIVE,
  });

export const useStory = (id: string) =>
  useQuery({
    queryKey: ['story', String(id)],
    queryFn: () => api.get<StoryDetail>(`/stories/${id}`),
    ...ON_DEMAND,
  });

export const useRescues = () =>
  useQuery({
    queryKey: ['rescues'],
    queryFn: () => api.get<Review[]>('/reviews/available/rescues'),
    ...ON_DEMAND,
  });

export const useRecap = (sprintId?: string) =>
  useQuery({
    queryKey: ['recap', sprintId ?? 'current'],
    queryFn: () =>
      api.get<Recap>(`/sprints/recap${sprintId ? `?sprint_id=${sprintId}` : ''}`),
  });

export const useRoster = () =>
  useQuery({
    queryKey: ['admin', 'roster'],
    queryFn: () => api.get<RosterMember[]>('/admin/roster'),
  });

export const useAllUsers = () =>
  useQuery({
    queryKey: ['admin', 'users'],
    queryFn: () => api.get<AdminUser[]>('/admin/users'),
  });

export const useEscalations = () =>
  useQuery({
    queryKey: ['admin', 'escalations'],
    queryFn: () => api.get<Review[]>('/admin/escalations'),
    ...ON_DEMAND,
  });

export const useAnalytics = () =>
  useQuery({
    queryKey: ['admin', 'analytics'],
    queryFn: () =>
      api.get<{
        trend: {
          sprint: string;
          median_review_hours: number | null;
          sla_hit_rate: number;
          reviews_completed: number;
        }[];
        heatmap: Record<string, number>;
        working_days: number[];
        bottlenecks: {
          user: { display_name: string };
          reviews_completed: number;
          sla_hit_rate: number;
        }[];
        current: {
          reviews_completed: number;
          median_review_hours: number | null;
          sla_hit_rate: number;
          breaches: number;
          rescues: number;
        };
        by_repo: {
          repo: string;
          open: number;
          merged: number;
          stories: number;
          lines: number;
          reviews_outstanding: number;
          reviews_done: number;
        }[];
        review_states: Record<string, number>;
        breached_now: number;
        story_states: Record<string, number>;
        progress: {
          sprint: string;
          completed: number;
          in_review: number;
          not_started: number;
          total: number;
        }[];
        totals: {
          stories: number;
          open_prs: number;
          merged_prs: number;
          repos: number;
          reviews_outstanding: number;
        };
      }>('/admin/analytics'),
  });

export const useConfig = () =>
  useQuery({
    queryKey: ['admin', 'config'],
    queryFn: () =>
      api.get<{
        sprint_id: string;
        sla_hours: number;
        max_hops: number;
        working_days: number[];
        timezone: string;
        scoring_weights: Record<string, number>;
        holidays: { id: number; day: string; label: string | null }[];
        defaults: Record<string, number>;
      }>('/admin/config'),
  });

// ---------- Mutations ----------
export function useInvalidateAll() {
  const qc = useQueryClient();
  return () => {
    qc.invalidateQueries({ queryKey: ['reviews'] });
    qc.invalidateQueries({ queryKey: ['board'] });
    qc.invalidateQueries({ queryKey: ['leaderboard'] });
    qc.invalidateQueries({ queryKey: ['me'] });
    qc.invalidateQueries({ queryKey: ['activity'] });
    qc.invalidateQueries({ queryKey: ['rescues'] });
  };
}

export function useCompleteReview() {
  const refresh = useInvalidateAll();
  return useMutation({
    mutationFn: (id: string) => api.post<{ points: number; badges_earned: string[] }>(
      `/reviews/${id}/complete`,
    ),
    onSuccess: refresh,
  });
}

export function useRescueReview() {
  const refresh = useInvalidateAll();
  return useMutation({
    mutationFn: (id: string) => api.post(`/reviews/${id}/rescue`),
    onSuccess: refresh,
  });
}

export function useUpdatePrefs() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: { accepts_reviews?: boolean; max_concurrent_reviews?: number }) =>
      api.patch('/me/preferences', body),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['session'] }),
  });
}

export function useUpdateConfig() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: Record<string, unknown>) => api.patch('/admin/config', body),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['admin', 'config'] });
      qc.invalidateQueries({ queryKey: ['board'] });
    },
  });
}

export function useRosterMutations() {
  const qc = useQueryClient();
  const done = () => qc.invalidateQueries({ queryKey: ['admin'] });
  return {
    add: useMutation({
      mutationFn: (user_id: string) => api.post('/admin/roster', { user_id }),
      onSuccess: done,
    }),
    remove: useMutation({
      mutationFn: (user_id: string) =>
        api.del<{ orphaned_reviews: { id: string; story: string; slot: number }[] }>(
          `/admin/roster/${user_id}`,
        ),
      onSuccess: done,
    }),
  };
}


// ---------- Admin: sprints, roles, people ----------
export const useAdminSprints = () =>
  useQuery({
    queryKey: ['admin', 'sprints'],
    queryFn: () => api.get<Sprint[]>('/admin/sprints'),
  });

export function useSprintControls() {
  const qc = useQueryClient();
  const done = () => qc.invalidateQueries();
  return {
    activate: useMutation({
      mutationFn: (id: string) => api.post(`/admin/sprints/${id}/activate`),
      onSuccess: done,
    }),
    remove: useMutation({
      mutationFn: ({ id, keepScores }: { id: string; keepScores: boolean }) =>
        api.del(`/admin/sprints/${id}?keep_scores=${keepScores}`),
      onSuccess: done,
    }),
    pause: useMutation({
      mutationFn: ({ id, reason }: { id: string; reason: string }) =>
        api.post(`/admin/sprints/${id}/pause`, { reason }),
      onSuccess: done,
    }),
    resume: useMutation({
      mutationFn: (id: string) =>
        api.post<{ frozen_hours: number; reviews_adjusted: number }>(
          `/admin/sprints/${id}/resume`,
        ),
      onSuccess: done,
    }),
  };
}

export function usePeopleControls() {
  const qc = useQueryClient();
  const done = () => qc.invalidateQueries();
  return {
    setRole: useMutation({
      mutationFn: ({ id, role }: { id: string; role: 'admin' | 'member' }) =>
        api.patch(`/admin/users/${id}/role`, { role }),
      onSuccess: done,
    }),
    setAway: useMutation({
      mutationFn: ({
        id,
        until,
        reason,
      }: {
        id: string;
        until: string | null;
        reason?: string;
      }) =>
        api.patch<{ user: string; away_until: string | null; reviews_reassigned: number }>(
          `/admin/users/${id}/away`,
          { until, reason },
        ),
      onSuccess: done,
    }),
  };
}

export function useCreateUser() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: {
      display_name: string;
      email?: string | null;
      role: 'admin' | 'member';
      add_to_sprint: boolean;
    }) =>
      api.post<{
        display_name: string;
        added_to_sprint: string | null;
        pending_signin: boolean;
      }>('/admin/users', body),
    onSuccess: () => qc.invalidateQueries(),
  });
}

export function useRemoveUser() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (id: string) =>
      api.del<{ removed?: string; deactivated?: string; reason?: string }>(
        `/admin/users/${id}`,
      ),
    onSuccess: () => qc.invalidateQueries(),
  });
}

/** Everyone Relay can find - Jira, Bitbucket and existing accounts merged. */
export const useFindablePeople = (enabled = false, q = '') =>
  useQuery({
    queryKey: ['jira', 'people', q],
    queryFn: () =>
      api.get<{
        sources: string[];
        problems: string[];
        people: BitbucketMember[];
      }>(`/jira/people${q ? `?q=${encodeURIComponent(q)}` : ''}`),
    enabled,
    retry: false,
    // The query goes to Jira's user directory, so results are per-term.
    // Keeping the previous list visible avoids a flash of empty while typing.
    placeholderData: (prev) => prev,
    staleTime: 60_000,
  });

export function useAddPeople() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({
      account_ids,
      role = 'member',
    }: {
      account_ids: string[];
      role?: 'member' | 'admin';
    }) =>
      api.post<{
        created: string[];
        already_present: string[];
        added_to_sprint: number;
      }>('/jira/people/add', { account_ids, role, add_to_sprint: true }),
    onSuccess: () => qc.invalidateQueries(),
  });
}

export function useAddStory() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (jira_key: string) =>
      api.post<{ stories_created: number; clocks_started: number; skipped: string[] }>(
        '/jira/stories',
        { jira_key },
      ),
    onSuccess: () => qc.invalidateQueries(),
  });
}

// ---------- Flags and escalation ----------
export const useMyFlags = () =>
  useQuery({
    queryKey: ['flags', 'mine'],
    queryFn: () =>
      api.get<
        (Flag & { story_id: string; jira_key: string; summary: string })[]
      >('/reviews/flags/mine'),
  });

export const useEscalated = () =>
  useQuery({
    queryKey: ['reviews', 'escalated'],
    queryFn: () => api.get<Review[]>('/reviews/escalated'),
    ...ON_DEMAND,
  });

export function useFlagReview() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({
      id,
      message,
      reason,
    }: {
      id: string;
      message: string;
      reason: string;
    }) => api.post(`/reviews/${id}/flag`, { message, reason }),
    onSuccess: () => qc.invalidateQueries(),
  });
}

export function useEscalateReview() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id, note }: { id: string; note: string }) =>
      api.post(`/reviews/${id}/escalate`, { note }),
    onSuccess: () => qc.invalidateQueries(),
  });
}

export const useMyStories = () =>
  useQuery({
    queryKey: ['stories', 'mine'],
    queryFn: () => api.get<MyStory[]>('/reviews/my-stories'),
    ...LIVE,
  });

export const useHandoverCandidates = (reviewId: string | null) =>
  useQuery({
    queryKey: ['handover', reviewId],
    queryFn: () =>
      api.get<HandoverCandidate[]>(`/reviews/${reviewId}/handover/candidates`),
    enabled: !!reviewId,
  });

export function useHandover() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({
      id,
      assignee_id,
      reason,
    }: {
      id: string;
      assignee_id?: string;
      reason?: string;
    }) =>
      api.post<HandoverResult>(`/reviews/${id}/handover`, {
        assignee_id: assignee_id ?? null,
        reason: reason ?? '',
      }),
    onSuccess: () => qc.invalidateQueries(),
  });
}


/** Stories where this person still owes a pull request. */
export const useMyWork = () =>
  useQuery({
    queryKey: ['work', 'mine'],
    queryFn: () => api.get<MyWork>('/reviews/my-work'),
    ...LIVE,
  });


export const useTeamsStatus = () =>
  useQuery({
    queryKey: ['teams', 'status'],
    queryFn: () =>
      api.get<{
        configured: boolean;
        sprint: string | null;
        hint: string;
        sprints_configured?: number;
        sprints_total?: number;
      }>('/admin/teams'),
  });

export function useSetTeamsWebhook() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (webhook: string) =>
      api.put<{ configured: boolean; verified: boolean }>('/admin/teams', {
        webhook,
      }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['teams', 'status'] }),
  });
}

export function useTeamsTest() {
  return useMutation({
    mutationFn: () => api.post<{ sent: boolean }>('/admin/teams/test'),
  });
}