import { useState } from 'react';
import { Link } from 'react-router-dom';
import {
  useEscalated,
  useMyFlags,
  useRoster,
  useSession,
} from '../lib/queries';
import { api } from '../lib/api';
import { useQueryClient } from '@tanstack/react-query';
import { Avatar, EmptyState, Loading } from '../components/Primitives';
import { CountdownTimer } from '../components/CountdownTimer';
import { relativeTime } from '../lib/format';

/**
 * Escalations are visible to everyone: a stuck story is a coordination
 * problem, and hiding it from the team helps nobody.
 *
 * Flags are the opposite - private feedback between the person who raised it,
 * the reviewer named, and admins.
 */
export default function Escalations() {
  const { data: me } = useSession();
  const escalated = useEscalated();
  const flags = useMyFlags();
  const roster = useRoster();
  const qc = useQueryClient();
  const admin = me?.role === 'admin';

  const [assigning, setAssigning] = useState<string | null>(null);

  async function assign(reviewId: string, userId: string) {
    await api.post(`/reviews/${reviewId}/reassign?assignee_id=${userId}`);
    setAssigning(null);
    qc.invalidateQueries();
  }

  return (
    <>
      <div className="page-head">
        <div>
          <h1 className="page-title">Escalations</h1>
          <p className="page-sub">
            Reviews that stopped moving - either out of automatic reassignments,
            or parked by an admin with a reason.
          </p>
        </div>
      </div>

      {escalated.isLoading && <Loading rows={2} height={120} />}

      {!escalated.isLoading && (escalated.data?.length ?? 0) === 0 && (
        <EmptyState
          title="Nothing is stuck"
          body="Reviews appear here when they run out of reassignments, or when an admin parks one for a decision."
        />
      )}

      <div className="grid-cards">
        {(escalated.data ?? []).map((r) => (
          <div className="card" style={{ padding: 18 }} key={r.id}>
            <div
              style={{
                display: 'flex',
                justifyContent: 'space-between',
                gap: 16,
                flexWrap: 'wrap',
              }}
            >
              <div style={{ minWidth: 0 }}>
                <div className="queue-key">
                  {r.story?.jira_key} · PR Review {r.slot}
                </div>
                <div className="queue-title">
                  <Link to={`/stories/${r.story?.id}`}>{r.story?.summary}</Link>
                </div>
                <div style={{ fontSize: 12, color: 'var(--ink-4)', marginTop: 8 }}>
                  Reassigned {r.hop_count}× · {r.breach_count} missed window
                  {r.breach_count === 1 ? '' : 's'}
                </div>
                {r.escalation_note && (
                  <div
                    style={{
                      marginTop: 12,
                      padding: 12,
                      borderRadius: 'var(--r-md)',
                      background: 'var(--surface-2)',
                      fontSize: 13,
                      lineHeight: 1.6,
                    }}
                  >
                    <div className="eyebrow" style={{ marginBottom: 6 }}>
                      Why it is parked
                    </div>
                    {r.escalation_note}
                    {r.escalated_by && (
                      <div style={{ fontSize: 11, color: 'var(--ink-5)', marginTop: 6 }}>
                        - {r.escalated_by.display_name}
                        {r.escalated_at && `, ${relativeTime(r.escalated_at)}`}
                      </div>
                    )}
                  </div>
                )}
              </div>
              {r.sla && <CountdownTimer sla={r.sla} size="row" live={false} />}
            </div>

            {admin && (
              <div
                style={{
                  marginTop: 16,
                  borderTop: '1px solid var(--hairline)',
                  paddingTop: 14,
                }}
              >
                {assigning === r.id ? (
                  <>
                    <div className="eyebrow" style={{ marginBottom: 10 }}>
                      Assign to
                    </div>
                    <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
                      {(roster.data ?? [])
                        .filter(
                          (m) => m.id !== r.story?.author?.id && m.accepts_reviews,
                        )
                        .sort((a, b) => a.open_reviews - b.open_reviews)
                        .map((m) => (
                          <button
                            key={m.id}
                            className="btn"
                            onClick={() => assign(r.id, m.id)}
                            title={`${m.open_reviews} open review(s)`}
                            style={{ paddingLeft: 8 }}
                          >
                            <Avatar
                              user={{
                                id: m.id,
                                display_name: m.display_name,
                                avatar_url: m.avatar_url,
                              }}
                              size={22}
                              load={m.open_reviews}
                              max={m.max_concurrent}
                            />
                            {m.display_name.split(' ')[0]}
                          </button>
                        ))}
                      <button
                        className="btn btn-quiet"
                        onClick={() => setAssigning(null)}
                      >
                        Cancel
                      </button>
                    </div>
                  </>
                ) : (
                  <button className="btn btn-primary" onClick={() => setAssigning(r.id)}>
                    Assign a reviewer
                  </button>
                )}
              </div>
            )}
          </div>
        ))}
      </div>

      {(flags.data?.length ?? 0) > 0 && (
        <section className="section">
          <div className="section-head">
            <h2 className="section-title">
              {admin ? 'Flagged reviews' : 'Flags involving you'}
            </h2>
            <span style={{ fontSize: 12, color: 'var(--ink-4)' }}>
              Private - seen by admins and the people named
            </span>
          </div>
          <div className="card" style={{ padding: '4px 20px' }}>
            {(flags.data ?? []).map((flag, i) => (
              <div className="feed-item" key={i}>
                <Avatar user={flag.raised_by} size={30} />
                <div style={{ minWidth: 0 }}>
                  <div className="feed-text">
                    <b>{flag.raised_by?.display_name ?? 'Someone'}</b> flagged PR
                    Review {flag.slot} on{' '}
                    <Link to={`/stories/${flag.story_id}`}>{flag.jira_key}</Link>
                    {flag.against && (
                      <>
                        {' '}- <b>{flag.against.display_name}</b>
                      </>
                    )}
                  </div>
                  <div
                    style={{
                      fontSize: 13,
                      color: 'var(--ink-2)',
                      marginTop: 6,
                      lineHeight: 1.6,
                    }}
                  >
                    {flag.message}
                  </div>
                  <div className="feed-when">
                    {relativeTime(flag.created_at)}
                    {flag.resolved && ' · resolved'}
                  </div>
                </div>
              </div>
            ))}
          </div>
        </section>
      )}
    </>
  );
}