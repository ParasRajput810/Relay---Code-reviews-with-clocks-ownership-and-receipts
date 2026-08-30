// Mirrors app/schemas/api.py. Kept hand-written rather than generated so the
// names read like the product rather than like the ORM.

export type SlaState =
  | 'fresh'
  | 'warning'
  | 'critical'
  | 'paused'
  | 'breached'
  | 'rescued'
  | 'completed';

export interface Sla {
  state: SlaState;
  sla_hours: number;
  elapsed_seconds: number;
  remaining_seconds: number;
  percent_remaining: number;
  deadline: string;
  is_paused: boolean;
  resumes_at: string | null;
  breached: boolean;
  breached_at: string | null;
  display: string;
}

export interface UserBrief {
  id: string;
  display_name: string;
  avatar_url: string | null;
}

export interface ReceiptLine {
  key: string;
  label: string;
  detail: string;
  points: number;
  multiplier: number | null;
}

export interface ScoreReceipt {
  total: number;
  lines: ReceiptLine[];
  complexity_multiplier: number;
  slot_multiplier: number;
  speed_ratio: number;
  depth_ratio: number;
}

export type ReviewStatus =
  | 'pending'
  | 'active'
  | 'completed'
  | 'escalated'
  | 'cancelled';

export interface Review {
  id: string;
  slot: number;
  status: ReviewStatus;
  sla_hours: number;
  hop_count: number;
  breach_count: number;
  was_rescue: boolean;
  assignee: UserBrief | null;
  started_at: string | null;
  deadline_at: string | null;
  completed_at: string | null;
  points_awarded: number;
  potential_points: number;
  jira_subtask_key: string | null;
  sla: Sla | null;
  receipt: ScoreReceipt | null;
  escalation_note: string | null;
  escalated_at: string | null;
  waiting_reason: string | null;
  escalated_by?: UserBrief | null;
  story?: Story;
}

export interface PullRequestRef {
  id: string | null;
  repo: string | null;
  url: string | null;
  title: string | null;
  lines_changed: number;
  files_changed: number;
  state: string | null;
}

export interface Flag {
  raised_by: UserBrief | null;
  against: UserBrief | null;
  slot: number;
  reason: string;
  message: string;
  created_at: string;
  resolved: boolean;
  resolution_note: string | null;
}

export interface Story {
  id: string;
  jira_key: string;
  summary: string;
  author: UserBrief | null;
  pr_url: string | null;
  pr_title: string | null;
  lines_changed: number;
  files_changed: number;
  review_count: number;
  blocked_on_review: boolean;
  jira_url: string | null;
  added_manually: boolean;
  flag_count: number;
  flags: Flag[];
  prs: PullRequestRef[];
  repo_count: number;
  reviews: Review[];
}

export interface TimelineEntry {
  at: string;
  kind: string;
  title: string;
  detail: string;
  user?: UserBrief | null;
  slot?: number;
}

export interface BlockingReview {
  id: string;
  slot: number;
  status: ReviewStatus;
  reviewer: UserBrief | null;
  sla: Sla | null;
  waiting_reason: string | null;
  breached: boolean;
  hop_count: number;
  breach_count: number;
  can_reassign: boolean;
}

export interface SubTaskRef {
  key: string;
  summary: string;
  done?: boolean;
  status?: string;
}

export interface WorkStory extends Story {
  reason: string;
  jira_status: string;
  my_tasks: SubTaskRef[];
  outstanding_work: SubTaskRef[];
}

export interface MyWork {
  sprint: Sprint | null;
  needs_pr: WorkStory[];
  in_progress: WorkStory[];
}

export interface MyStory extends Story {
  blocking_review?: BlockingReview;
}

export interface HandoverCandidate {
  id: string;
  display_name: string;
  avatar_url: string | null;
  open_reviews: number;
  max_concurrent: number;
  eligible: boolean;
  blocked_because: string | null;
}

export interface HandoverResult {
  action: string;
  from: string | null;
  to: string;
  reason: string;
  writeback: {
    jira_updated: boolean;
    jira_commented: boolean;
    bitbucket_updated: boolean;
    notes: string[];
  };
}

export interface StoryDetail extends Story {
  timeline: TimelineEntry[];
  sprint: { id: string | null; name: string | null };
}

export interface Sprint {
  id: string;
  name: string;
  state: 'future' | 'active' | 'closed';
  goal: string | null;
  starts_at: string | null;
  ends_at: string | null;
  sla_hours: number;
  max_hops: number;
  working_days: number[];
  timezone: string;
  member_count: number;
  is_paused: boolean;
  pause_reason: string | null;
  paused_at: string | null;
  site_url: string | null;
  jira_sprint_id: string | null;
  jira_board_id: string | null;
  story_count?: number;
}

export interface LeaderboardRow {
  rank: number;
  previous_rank: number | null;
  movement: number;
  user: UserBrief;
  points: number;
  reviews_completed: number;
  sla_hit_rate: number;
  avg_speed_ratio: number;
  rescues: number;
  badges: string[];
}

export interface EarnedBadge {
  code: string;
  name: string;
  description: string;
  icon: string | null;
  tier: 'bronze' | 'silver' | 'gold';
  earned_at: string;
}

export interface MyStats {
  user: UserBrief;
  points: number;
  rank: number | null;
  points_to_next_rank: number | null;
  reviews_completed: number;
  sla_hit_rate: number;
  current_streak: number;
  best_streak: number;
  rescues: number;
  open_reviews: number;
  badges: EarnedBadge[];
  trend: { sprint: string; points: number }[];
}

export interface AdminUser {
  id: string;
  display_name: string;
  email: string | null;
  avatar_url: string | null;
  role: 'member' | 'admin';
  is_active: boolean;
  away_until?: string | null;
  away_reason?: string | null;
  /** True until they have signed in with Atlassian themselves. */
  pending_signin?: boolean;
}

export interface BitbucketMember {
  account_id: string;
  display_name: string;
  nickname: string | null;
  avatar_url: string | null;
  email?: string | null;
  /** assignee / reporter / creator, when the person came from Jira */
  roles?: string[];
  /** which systems this person was found in */
  sources?: string[];
  in_relay: boolean;
  relay_id: string | null;
  role: string | null;
}

export interface SessionUser {
  id: string;
  display_name: string;
  email: string | null;
  avatar_url: string | null;
  role: 'member' | 'admin';
  is_active: boolean;
  accepts_reviews: boolean;
  max_concurrent_reviews: number;
}

export interface ActivityEvent {
  id: string;
  type: string;
  message: string;
  created_at: string;
  actor: UserBrief | null;
  subject_user: UserBrief | null;
  story_id: string | null;
  payload: Record<string, unknown> | null;
}

export interface RosterMember {
  id: string;
  display_name: string;
  avatar_url: string | null;
  open_reviews: number;
  max_concurrent: number;
  at_capacity: boolean;
  is_active: boolean;
  accepts_reviews: boolean;
}

export interface Award {
  code: string;
  title: string;
  user: UserBrief | null;
  value: number | null;
  detail: string | null;
}

export interface Recap {
  sprint: Sprint;
  champion: LeaderboardRow | null;
  podium: LeaderboardRow[];
  awards: Award[];
  team_stats: {
    reviews_completed: number;
    median_review_hours: number | null;
    sla_hit_rate: number;
    breaches: number;
    rescues: number;
  };
  comparison: Record<string, { now: number | null; before: number | null }> & {
    previous_sprint?: string;
  };
  carried_over: Story[];
}