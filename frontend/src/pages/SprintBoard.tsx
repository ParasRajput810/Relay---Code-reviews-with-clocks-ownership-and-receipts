import { useState } from 'react';
import { useBoard, useSession } from '../lib/queries';
import { useQueryClient } from '@tanstack/react-query';
import { StoryCard } from '../components/StoryCard';
import { EmptyState, Loading } from '../components/Primitives';
import { api } from '../lib/api';

export default function SprintBoard() {
  const { data, isLoading } = useBoard();
  const { data: me } = useSession();
  const qc = useQueryClient();
  const [escalatingId, setEscalatingId] = useState<string | null>(null);
  const stories = data?.stories ?? [];
  const blocked = stories.filter((s) => s.blocked_on_review).length;
  const isAdmin = me?.role === 'admin';

  const escalate = async (storyId: string) => {
    const note = window.prompt('Why are you escalating this story?');
    if (!note || note.trim().length < 3) return;
    setEscalatingId(storyId);
    try {
      await api.post(`/admin/stories/${storyId}/escalate`, {
        note: note.trim(),
        slot: null,
      });
      qc.invalidateQueries({ queryKey: ['board'] });
      qc.invalidateQueries({ queryKey: ['escalations'] });
    } catch (e: any) {
      window.alert(e?.message || 'Could not escalate this story.');
    } finally {
      setEscalatingId(null);
    }
  };

  return (
    <>
      <div className="page-head">
        <div>
          <h1 className="page-title">{data?.sprint.name ?? 'Sprint board'}</h1>
          <p className="page-sub">
            {blocked > 0
              ? `${blocked} ${blocked === 1 ? 'story is' : 'stories are'} blocked on review. Those are at the top.`
              : 'Nothing is blocked on review right now.'}
          </p>
        </div>
        {data?.sprint && (
          <div style={{ textAlign: 'right' }}>
            <div className="eyebrow">SLA policy</div>
            <div className="mono" style={{ fontSize: 18, fontWeight: 700 }}>
              {data.sprint.sla_hours}h
            </div>
            <div style={{ fontSize: 11, color: 'var(--ink-5)' }}>
              {data.sprint.timezone}, weekdays only
            </div>
          </div>
        )}
      </div>

      {/* An admin froze this sprint deliberately. Distinct from the weekend
          pause below, and worth saying plainly - people will otherwise assume
          their clock is still running. */}
      {data?.sprint.is_paused && (
        <div
          className="paused-banner"
          style={{ borderColor: 'var(--paused)' }}
        >
          <i
            className="ct-dot"
            style={{ background: 'var(--paused)', boxShadow: '0 0 8px var(--paused)' }}
          />
          <span>
            <b>An admin has paused this sprint.</b>{' '}
            {data.sprint.pause_reason
              ? `${data.sprint.pause_reason}. `
              : ''}
            No review can breach until the clocks are resumed, and time spent
            paused will be added back to every deadline.
          </span>
        </div>
      )}

      {/* On a Saturday every timer on this board is frozen. Saying so once at
          the top stops the whole page reading as broken. */}
      {data?.paused && !data.sprint.is_paused && (
        <div className="paused-banner">
          <i
            className="ct-dot"
            style={{ background: 'var(--paused)', boxShadow: '0 0 8px var(--paused)' }}
          />
          <span>
            <b>Clocks are paused.</b> It is outside working days, so no review can
            breach right now. Everything resumes on the next working morning.
          </span>
        </div>
      )}

      {isLoading && <Loading rows={3} height={190} />}

      {!isLoading && stories.length === 0 && (
        <EmptyState
          title="No stories in this sprint yet"
          body="Stories appear here once they are on the board in Jira and a pull request has been raised."
        />
      )}

      <div className="grid-cards">
        {stories.map((s) => (
          <div key={s.id} className="board-card-wrap">
            <StoryCard story={s} />
            {isAdmin && (
              <div style={{ marginTop: 6, textAlign: 'right' }}>
                <button
                  className="btn btn-quiet"
                  disabled={escalatingId === s.id}
                  onClick={() => escalate(s.id)}
                  title="Escalate this story regardless of review state"
                >
                  {escalatingId === s.id ? 'Escalating…' : 'Escalate'}
                </button>
              </div>
            )}
          </div>
        ))}
      </div>
    </>
  );
}