import type { SlaState } from './types';

export const STATE_COLOR: Record<SlaState, string> = {
  fresh: 'var(--fresh)',
  warning: 'var(--warning)',
  critical: 'var(--critical)',
  paused: 'var(--paused)',
  breached: 'var(--breached)',
  rescued: 'var(--rescued)',
  completed: 'var(--completed)',
};

export const STATE_LABEL: Record<SlaState, string> = {
  fresh: 'Fresh',
  warning: 'Warning',
  critical: 'Critical',
  paused: 'Paused',
  breached: 'Breached',
  rescued: 'Rescued',
  completed: 'Completed',
};

/** Compact countdown form: 18h, 4h 20m, 12m. Matches the backend exactly. */
export function formatRemaining(seconds: number): string {
  if (seconds <= 0) return '0h';
  const h = Math.floor(seconds / 3600);
  const m = Math.floor((seconds % 3600) / 60);
  if (h >= 10) return `${h}h`;
  if (h > 0) return m ? `${h}h ${String(m).padStart(2, '0')}m` : `${h}h`;
  return `${m}m`;
}

/** Wall-clock due date. Shown beside every countdown - "18h left" that
 *  actually lands on Monday afternoon reads as a bug without it. */
export function formatDue(iso: string | null | undefined): string {
  if (!iso) return '-';
  const d = new Date(iso);
  return d.toLocaleString(undefined, {
    weekday: 'short',
    day: 'numeric',
    month: 'short',
    hour: 'numeric',
    minute: '2-digit',
  });
}

export function formatResumes(iso: string | null | undefined): string {
  if (!iso) return '';
  const d = new Date(iso);
  return d.toLocaleString(undefined, {
    weekday: 'short',
    hour: '2-digit',
    minute: '2-digit',
  });
}

export function relativeTime(iso: string): string {
  const diff = Date.now() - new Date(iso).getTime();
  const mins = Math.round(diff / 60000);
  if (mins < 1) return 'just now';
  if (mins < 60) return `${mins}m ago`;
  const hrs = Math.round(mins / 60);
  if (hrs < 24) return `${hrs}h ago`;
  return `${Math.round(hrs / 24)}d ago`;
}

export const pct = (n: number) => `${Math.round(n * 100)}%`;

export function initials(name: string): string {
  return name
    .split(/\s+/)
    .slice(0, 2)
    .map((w) => w[0])
    .join('')
    .toUpperCase();
}
