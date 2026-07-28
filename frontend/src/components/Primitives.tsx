import type { ReactNode } from 'react';
import type { UserBrief } from '../lib/types';
import { initials } from '../lib/format';

export function Avatar({
  user,
  size = 32,
  load,
  max,
}: {
  user: UserBrief | null | undefined;
  size?: number;
  load?: number;
  max?: number;
}) {
  if (!user) {
    return (
      <span
        className="avatar"
        style={{ width: size, height: size, fontSize: size * 0.36, opacity: 0.5 }}
        aria-label="Unassigned"
      >
        -
      </span>
    );
  }
  const full = load !== undefined && max !== undefined && load >= max;
  return (
    <span
      className="avatar"
      style={{ width: size, height: size, fontSize: size * 0.36 }}
      title={user.display_name}
    >
      {user.avatar_url ? (
        <img src={user.avatar_url} alt="" />
      ) : (
        initials(user.display_name)
      )}
      {load !== undefined && (
        <span className={`avatar-load${full ? ' full' : ''}`}>{load}</span>
      )}
    </span>
  );
}

export function AvatarGroup({ users, size = 26 }: { users: UserBrief[]; size?: number }) {
  return (
    <span className="avatar-group">
      {users.slice(0, 4).map((u) => (
        <Avatar key={u.id} user={u} size={size} />
      ))}
      {users.length > 4 && (
        <span className="avatar" style={{ width: size, height: size, fontSize: 10 }}>
          +{users.length - 4}
        </span>
      )}
    </span>
  );
}

/** Shows what a review is worth *before* it is done, so picking one up is
 *  an informed choice rather than a lottery. */
export function PointsChip({
  points,
  variant = 'potential',
}: {
  points: number;
  variant?: 'potential' | 'earned' | 'live';
}) {
  const label = variant === 'potential' ? 'up to' : null;
  return (
    <span
      className={`points-chip ${variant}`}
      title={variant === 'potential' ? 'Best case if you review it now, thoroughly' : undefined}
    >
      {label && <span className="unit">{label}</span>}
      {points}
      <span className="unit">pts</span>
    </span>
  );
}

export function BadgeToken({
  name,
  tier = 'bronze',
  title,
}: {
  name: string;
  tier?: 'bronze' | 'silver' | 'gold';
  title?: string;
}) {
  return (
    <span className={`badge-token ${tier}`} title={title}>
      {name}
    </span>
  );
}

export function Eyebrow({ children }: { children: ReactNode }) {
  return <div className="eyebrow">{children}</div>;
}

export function EmptyState({
  title,
  body,
  action,
}: {
  title: string;
  body: string;
  action?: ReactNode;
}) {
  return (
    <div
      className="card"
      style={{
        padding: '48px 28px',
        textAlign: 'center',
        display: 'grid',
        gap: 10,
        justifyItems: 'center',
      }}
    >
      <div style={{ fontSize: 17, fontWeight: 800 }}>{title}</div>
      <div style={{ color: 'var(--ink-4)', fontSize: 13, maxWidth: 420, lineHeight: 1.55 }}>
        {body}
      </div>
      {action}
    </div>
  );
}

export function Loading({ rows = 3, height = 92 }: { rows?: number; height?: number }) {
  return (
    <div style={{ display: 'grid', gap: 12 }}>
      {Array.from({ length: rows }).map((_, i) => (
        <div key={i} className="skeleton" style={{ height }} />
      ))}
    </div>
  );
}

export function ErrorNote({ message }: { message: string }) {
  return (
    <div
      className="card"
      style={{
        padding: 16,
        borderColor: 'color-mix(in oklch, var(--breached) 45%, transparent)',
        color: 'var(--ink-2)',
        fontSize: 13,
      }}
    >
      {message}
    </div>
  );
}

export function StatBlock({
  label,
  value,
  hint,
  tone,
}: {
  label: string;
  value: ReactNode;
  hint?: string;
  tone?: string;
}) {
  return (
    <div className="card" style={{ padding: '16px 18px', display: 'grid', gap: 4 }}>
      <div className="eyebrow">{label}</div>
      <div
        className="mono"
        style={{ fontSize: 26, fontWeight: 700, color: tone || 'var(--ink)' }}
      >
        {value}
      </div>
      {hint && <div style={{ fontSize: 11, color: 'var(--ink-5)' }}>{hint}</div>}
    </div>
  );
}
