import { Link } from 'react-router-dom';
import {
  useCompleteReview,
  useMyReviews,
  useMyStats,
  useRescueReview,
  useRescues,
} from '../lib/queries';
import { CountdownTimer } from '../components/CountdownTimer';
import {
  BadgeToken,
  EmptyState,
  ErrorNote,
  Loading,
  PointsChip,
  StatBlock,
} from '../components/Primitives';
import { pct } from '../lib/format';

export default function MyDashboard() {
  const reviews = useMyReviews();
  const stats = useMyStats();
  const rescues = useRescues();
  const complete = useCompleteReview();
  const rescue = useRescueReview();

  const all = (reviews.data ?? []).filter((r) => r.status !== 'completed');
  const open = all.filter((r) => r.status !== 'pending');
  const waiting = all.filter((r) => r.status === 'pending');
  const s = stats.data;

  return (
    <>
      <div className="page-head">
        <div>
          <h1 className="page-title">
            {s ? `Afternoon, ${s.user.display_name.split(' ')[0]}` : 'Your reviews'}
          </h1>
          <p className="page-sub">
            {open.length === 0
              ? waiting.length
                ? `No clocks running. ${waiting.length} review${
                    waiting.length === 1 ? '' : 's'
                  } assigned to you but not started yet.`
                : 'Nothing is waiting on you.'
              : `${open.length} review${open.length === 1 ? '' : 's'} on the clock, most urgent first.`}
          </p>
        </div>
        {s?.points_to_next_rank != null && s.rank && s.rank > 1 && (
          <div style={{ textAlign: 'right' }}>
            <div className="eyebrow">Next place</div>
            <div className="mono" style={{ fontSize: 20, fontWeight: 700 }}>
              {s.points_to_next_rank} pts
            </div>
          </div>
        )}
      </div>

      {stats.isLoading ? (
        <Loading rows={1} height={92} />
      ) : (
        s && (
          <div className="grid-stats">
            <StatBlock label="Points this sprint" value={s.points} tone="var(--brand)" />
            <StatBlock
              label="Rank"
              value={s.rank ? `#${s.rank}` : '-'}
              hint={s.rank === 1 ? 'Top of the board' : undefined}
            />
            <StatBlock
              label="On-time rate"
              value={pct(s.sla_hit_rate)}
              hint={`${s.reviews_completed} completed`}
            />
            <StatBlock
              label="Streak"
              value={s.current_streak}
              hint={`best ${s.best_streak}`}
              tone={s.current_streak >= 5 ? 'var(--warning)' : undefined}
            />
            <StatBlock label="Rescues" value={s.rescues} tone="var(--rescued)" />
          </div>
        )
      )}

      <section className="section">
        <div className="section-head">
          <h2 className="section-title">Waiting on you</h2>
          <Link to="/board" style={{ fontSize: 12, color: 'var(--ink-4)' }}>
            See the whole board
          </Link>
        </div>

        {reviews.isLoading && <Loading rows={2} height={110} />}
        {reviews.isError && <ErrorNote message="Could not load your reviews." />}

        {!reviews.isLoading && open.length === 0 && waiting.length === 0 && (
          <EmptyState
            title="You are all caught up"
            body="No reviews are assigned to you. When a pull request needs eyes, it will land here with its clock already running."
            action={
              <Link className="btn" to="/board">
                Look at the board
              </Link>
            }
          />
        )}

        <div className="grid-cards">
          {open.map((r) => {
            const urgent =
              r.sla && (r.sla.breached || r.sla.percent_remaining < 0.15);
            return (
              <div className={`queue-item${urgent ? ' urgent' : ''}`} key={r.id}>
                <div style={{ minWidth: 0 }}>
                  <div className="queue-key">
                    {r.story?.jira_key} · PR Review {r.slot}
                  </div>
                  <div className="queue-title">
                    <Link to={`/stories/${r.story?.id}`}>{r.story?.summary}</Link>
                  </div>
                  <div className="queue-meta">
                    <PointsChip points={r.potential_points} variant="potential" />
                    <span className="mono" style={{ fontSize: 11, color: 'var(--ink-5)' }}>
                      {r.story?.lines_changed} lines · {r.story?.files_changed} files
                    </span>
                    {r.was_rescue && (
                      <span
                        className="badge-token silver"
                        style={{ color: 'var(--rescued)', borderColor: 'var(--rescued)' }}
                      >
                        Rescue
                      </span>
                    )}
                  </div>
                </div>

                {r.sla && <CountdownTimer sla={r.sla} size="row" />}

                <div className="queue-actions">
                  {r.story?.pr_url && (
                    <a
                      className="btn btn-quiet"
                      href={r.story.pr_url}
                      target="_blank"
                      rel="noreferrer"
                    >
                      Open PR
                    </a>
                  )}
                  <button
                    className="btn btn-primary"
                    disabled={complete.isPending}
                    onClick={() => complete.mutate(r.id)}
                  >
                    Mark reviewed
                  </button>
                </div>
              </div>
            );
          })}
        </div>
      </section>

      {waiting.length > 0 && (
        <section className="section">
          <div className="section-head">
            <h2 className="section-title">Assigned, not started</h2>
            <span style={{ fontSize: 12, color: 'var(--ink-4)' }}>
              Yours in Jira — the clock has not begun
            </span>
          </div>
          <div className="grid-cards">
            {waiting.map((r) => (
              <div className="queue-item" key={r.id} style={{ opacity: 0.9 }}>
                <div style={{ minWidth: 0 }}>
                  <div className="queue-key">
                    {r.story?.jira_key} · PR Review {r.slot}
                  </div>
                  <div className="queue-title">
                    <Link to={`/stories/${r.story?.id}`}>{r.story?.summary}</Link>
                  </div>
                  <div
                    style={{
                      fontSize: 12,
                      color: 'var(--paused)',
                      marginTop: 8,
                      lineHeight: 1.5,
                    }}
                  >
                    {r.waiting_reason}
                  </div>
                </div>
                <div>
                  <PointsChip points={r.potential_points} variant="potential" />
                </div>
                <div className="queue-actions">
                  {r.story?.jira_url && (
                    <a
                      className="btn btn-quiet"
                      href={r.story.jira_url}
                      target="_blank"
                      rel="noreferrer"
                    >
                      Open in Jira
                    </a>
                  )}
                </div>
              </div>
            ))}
          </div>
        </section>
      )}

      {(rescues.data?.length ?? 0) > 0 && (
        <section className="section">
          <div className="section-head">
            <h2 className="section-title">Up for grabs</h2>
            <span style={{ fontSize: 12, color: 'var(--ink-4)' }}>
              Stalled reviews. Picking one up pays a bonus.
            </span>
          </div>
          <div className="grid-cards">
            {rescues.data!.map((r) => (
              <div className="queue-item" key={r.id}>
                <div style={{ minWidth: 0 }}>
                  <div className="queue-key">
                    {r.story?.jira_key} · PR Review {r.slot}
                  </div>
                  <div className="queue-title">{r.story?.summary}</div>
                  <div className="queue-meta">
                    <PointsChip points={r.potential_points} variant="potential" />
                    <span style={{ fontSize: 11, color: 'var(--ink-5)' }}>
                      {r.hop_count > 0 && `reassigned ${r.hop_count}×`}
                    </span>
                  </div>
                </div>
                {r.sla && <CountdownTimer sla={r.sla} size="row" live={false} />}
                <div className="queue-actions">
                  <button
                    className="btn btn-primary"
                    disabled={rescue.isPending}
                    onClick={() => rescue.mutate(r.id)}
                  >
                    Pick this up
                  </button>
                </div>
              </div>
            ))}
          </div>
        </section>
      )}

      {(s?.badges.length ?? 0) > 0 && (
        <section className="section">
          <div className="section-head">
            <h2 className="section-title">Badges</h2>
          </div>
          <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
            {s!.badges.map((b) => (
              <BadgeToken key={b.code + b.earned_at} name={b.name} tier={b.tier} title={b.description} />
            ))}
          </div>
        </section>
      )}
    </>
  );
}