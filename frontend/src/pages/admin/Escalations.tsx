import { useEscalations, useRoster } from '../../lib/queries';
import { api } from '../../lib/api';
import { useQueryClient } from '@tanstack/react-query';
import { Avatar, EmptyState, Loading } from '../../components/Primitives';
import { CountdownTimer } from '../../components/CountdownTimer';

export default function Escalations() {
  const { data, isLoading } = useEscalations();
  const roster = useRoster();
  const qc = useQueryClient();

  async function assign(reviewId: string, userId: string) {
    await api.post(`/reviews/${reviewId}/reassign?assignee_id=${userId}`);
    qc.invalidateQueries();
  }

  return (
    <>
      <div className="page-head">
        <div>
          <h1 className="page-title">Escalations</h1>
          <p className="page-sub">
            These reviews ran out of automatic reassignments. Rather than keep
            circulating them, Relay stopped and handed them to you.
          </p>
        </div>
      </div>

      {isLoading && <Loading rows={2} height={120} />}

      {!isLoading && (data?.length ?? 0) === 0 && (
        <EmptyState
          title="Nothing needs you"
          body="When a review has been reassigned to its limit without anyone picking it up, it appears here."
        />
      )}

      <div className="grid-cards">
        {(data ?? []).map((r) => (
          <div className="card" style={{ padding: 18 }} key={r.id}>
            <div style={{ display: 'flex', justifyContent: 'space-between', gap: 16, flexWrap: 'wrap' }}>
              <div>
                <div className="queue-key">
                  {r.story?.jira_key} · PR Review {r.slot}
                </div>
                <div className="queue-title">{r.story?.summary}</div>
                <div style={{ fontSize: 12, color: 'var(--ink-4)', marginTop: 8 }}>
                  Reassigned {r.hop_count}× · {r.breach_count} missed window
                  {r.breach_count === 1 ? '' : 's'}
                </div>
              </div>
              {r.sla && <CountdownTimer sla={r.sla} size="row" live={false} />}
            </div>

            <div style={{ marginTop: 16, borderTop: '1px solid var(--hairline)', paddingTop: 14 }}>
              <div className="eyebrow" style={{ marginBottom: 10 }}>
                Assign to
              </div>
              <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
                {(roster.data ?? [])
                  .filter((m) => m.id !== r.story?.author?.id && m.accepts_reviews)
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
                        user={{ id: m.id, display_name: m.display_name, avatar_url: m.avatar_url }}
                        size={22}
                        load={m.open_reviews}
                        max={m.max_concurrent}
                      />
                      {m.display_name.split(' ')[0]}
                    </button>
                  ))}
              </div>
            </div>
          </div>
        ))}
      </div>
    </>
  );
}
