import { useState } from 'react';
import { useParams } from 'react-router-dom';
import { useQueryClient } from '@tanstack/react-query';
import { useStory, useFlagReview, useSession } from '../lib/queries';
import { api } from '../lib/api';
import { CountdownTimer } from '../components/CountdownTimer';
import { ScoreReceipt } from '../components/ScoreReceipt';
import { SlaTimeline } from '../components/SlaTimeline';
import { Avatar, Loading, PointsChip } from '../components/Primitives';

export default function StoryDetail() {
  const { id } = useParams();
  const { data: story, isLoading } = useStory(id!);
  const { data: me } = useSession();
  const flagReview = useFlagReview();
  const qc = useQueryClient();

  const [flagging, setFlagging] = useState<number | null>(null);
  const [message, setMessage] = useState('');
  const [reason, setReason] = useState('superficial');
  const [escalating, setEscalating] = useState(false);

  if (isLoading || !story) return <Loading rows={3} height={140} />;

  const live = story.reviews.find((r) => r.status === 'active' || r.status === 'escalated');
  const isAdmin = me?.role === 'admin';

  const escalate = async (slot?: number) => {
    const note = window.prompt(
      slot
        ? `Why are you escalating PR Review ${slot}?`
        : 'Why are you escalating this story?',
    );
    if (!note || note.trim().length < 3) return;
    setEscalating(true);
    try {
      await api.post(`/admin/stories/${story.id}/escalate`, {
        note: note.trim(),
        slot: slot ?? null,
      });
      qc.invalidateQueries({ queryKey: ['story', story.id] });
      qc.invalidateQueries({ queryKey: ['escalations'] });
      qc.invalidateQueries({ queryKey: ['board'] });
    } catch (e: any) {
      window.alert(e?.message || 'Could not escalate this story.');
    } finally {
      setEscalating(false);
    }
  };

  return (
    <>
      <div className="page-head">
        <div>
          <span className="story-key">{story.jira_key}</span>
          <h1 className="page-title" style={{ marginTop: 4 }}>
            {story.summary}
          </h1>
          <div className="story-meta" style={{ marginTop: 10, flexWrap: 'wrap' }}>
            <span>{story.lines_changed} lines</span>
            <span>·</span>
            <span>{story.files_changed} files</span>
            {story.repo_count > 1 && (
              <>
                <span>·</span>
                <span style={{ color: 'var(--rescued)' }}>
                  {story.repo_count} repos
                </span>
              </>
            )}
            <span>·</span>
            <span>
              {story.review_count} review{story.review_count === 1 ? '' : 's'}
            </span>
            {story.added_manually && (
              <>
                <span>·</span>
                <span>added by hand</span>
              </>
            )}
          </div>
        </div>
        <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
          {/* One button per repo - a story can span several. */}
          {story.prs.map((pr) =>
            pr.url ? (
              <a
                className="btn"
                key={`${pr.repo}-${pr.id}`}
                href={pr.url}
                target="_blank"
                rel="noreferrer"
                title={`${pr.lines_changed} lines across ${pr.files_changed} files`}
              >
                {story.prs.length > 1 ? pr.repo : 'Bitbucket PR'}
              </a>
            ) : null,
          )}
          {story.jira_url ? (
            <a
              className="btn btn-quiet"
              href={story.jira_url}
              target="_blank"
              rel="noreferrer"
            >
              Jira issue
            </a>
          ) : (
            <span
              className="btn btn-quiet"
              style={{ opacity: 0.5, cursor: 'default' }}
              title="The Jira site address is recorded when a sprint is imported"
            >
              Jira link unavailable
            </span>
          )}
        </div>
      </div>

      <div className="grid-2">
        <div>
          <div className="section-head">
            <h2 className="section-title">Reviews</h2>
          </div>

          <div className="grid-cards">
            {story.reviews.map((r) => (
              <div className="card" style={{ padding: 18 }} key={r.id}>
                <div
                  style={{
                    display: 'flex',
                    justifyContent: 'space-between',
                    alignItems: 'center',
                    gap: 14,
                    marginBottom: 14,
                  }}
                >
                  <div>
                    <div className="eyebrow">PR Review {r.slot}</div>
                    <div
                      style={{
                        display: 'flex',
                        alignItems: 'center',
                        gap: 9,
                        marginTop: 7,
                      }}
                    >
                      <Avatar user={r.assignee} size={28} />
                      <span style={{ fontWeight: 700, fontSize: 14 }}>
                        {r.assignee?.display_name ?? 'Unassigned'}
                      </span>
                    </div>
                  </div>
                  {r.status === 'completed' ? (
                    <PointsChip points={r.points_awarded} variant="earned" />
                  ) : (
                    <PointsChip points={r.potential_points} variant="potential" />
                  )}
                </div>

                {r.sla && <CountdownTimer sla={r.sla} size="row" />}

                {r.receipt && (
                  <div style={{ marginTop: 14 }}>
                    <ScoreReceipt receipt={r.receipt} />
                  </div>
                )}

                {/* Admin can escalate any individual review from the board,
                    reviewed or not. */}
                {isAdmin && (
                  <button
                    className="btn btn-quiet"
                    style={{ marginTop: 12 }}
                    disabled={escalating}
                    onClick={() => escalate(r.slot)}
                    title="Escalate this review regardless of its state"
                  >
                    Escalate PR Review {r.slot}
                  </button>
                )}

                {/* Anyone but the reviewer can raise a concern about a
                    completed review. It reaches admins and that reviewer,
                    and appears nowhere public. */}
                {r.status === 'completed' &&
                  me &&
                  r.assignee?.id !== me.id &&
                  (flagging === r.slot ? (
                    <div
                      style={{
                        marginTop: 14,
                        paddingTop: 14,
                        borderTop: '1px solid var(--hairline)',
                        display: 'grid',
                        gap: 10,
                      }}
                    >
                      <span className="eyebrow">Flag this review</span>
                      <p
                        style={{
                          fontSize: 11,
                          color: 'var(--ink-4)',
                          lineHeight: 1.6,
                        }}
                      >
                        Seen by admins and {r.assignee?.display_name ?? 'the reviewer'}.
                        Not shown on the board, the standings or the activity feed.
                      </p>
                      <select
                        value={reason}
                        onChange={(e) => setReason(e.target.value)}
                      >
                        <option value="superficial">Approved without real review</option>
                        <option value="missed_issues">Missed issues in the code</option>
                        <option value="wrong_scope">Reviewed the wrong thing</option>
                        <option value="other">Something else</option>
                      </select>
                      <textarea
                        placeholder="What was wrong with it?"
                        value={message}
                        onChange={(e) => setMessage(e.target.value)}
                        rows={3}
                        style={{
                          background: 'var(--surface-2)',
                          border: '1px solid var(--hairline-strong)',
                          borderRadius: 'var(--r-sm)',
                          color: 'var(--ink)',
                          padding: 10,
                          font: 'inherit',
                          resize: 'vertical',
                        }}
                      />
                      <div style={{ display: 'flex', gap: 8 }}>
                        <button
                          className="btn btn-primary"
                          disabled={message.trim().length < 5}
                          onClick={async () => {
                            await flagReview.mutateAsync({
                              id: r.id,
                              message,
                              reason,
                            });
                            setFlagging(null);
                            setMessage('');
                          }}
                        >
                          Raise it
                        </button>
                        <button
                          className="btn btn-quiet"
                          onClick={() => setFlagging(null)}
                        >
                          Cancel
                        </button>
                      </div>
                    </div>
                  ) : (
                    <button
                      className="btn btn-quiet"
                      style={{ marginTop: 12 }}
                      onClick={() => {
                        setFlagging(r.slot);
                        setMessage('');
                      }}
                    >
                      Flag this review
                    </button>
                  ))}
              </div>
            ))}
          </div>

          {story.prs.length > 1 && (
            <div className="section">
              <div className="section-head">
                <h2 className="section-title">Pull requests</h2>
                <span style={{ fontSize: 12, color: 'var(--ink-4)' }}>
                  Sizes are summed - the review covers all of them
                </span>
              </div>
              <div className="card" style={{ padding: '18px 12px 6px' }}>
                <table className="table">
                  <tbody>
                    {story.prs.map((pr) => (
                      <tr key={`${pr.repo}-${pr.id}`}>
                        <td>
                          <b>{pr.repo}</b>
                          <span
                            style={{
                              display: 'block',
                              fontSize: 11,
                              color: 'var(--ink-5)',
                            }}
                          >
                            {pr.title}
                          </span>
                        </td>
                        <td className="mono" style={{ textAlign: 'right' }}>
                          {pr.lines_changed} lines
                        </td>
                        <td style={{ textAlign: 'right' }}>
                          {pr.url && (
                            <a
                              className="btn btn-quiet"
                              href={pr.url}
                              target="_blank"
                              rel="noreferrer"
                            >
                              Open
                            </a>
                          )}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          )}

          {story.flags.length > 0 && (
            <div className="section">
              <div className="section-head">
                <h2 className="section-title">Flags</h2>
                <span style={{ fontSize: 12, color: 'var(--ink-4)' }}>
                  Private to admins and the people named
                </span>
              </div>
              <div className="card" style={{ padding: '4px 20px' }}>
                {story.flags.map((flag, i) => (
                  <div className="feed-item" key={i}>
                    <Avatar user={flag.raised_by} size={28} />
                    <div>
                      <div className="feed-text">
                        <b>{flag.raised_by?.display_name}</b> on PR Review {flag.slot}
                        {flag.against && <> - {flag.against.display_name}</>}
                      </div>
                      <div
                        style={{
                          fontSize: 13,
                          color: 'var(--ink-2)',
                          marginTop: 5,
                          lineHeight: 1.6,
                        }}
                      >
                        {flag.message}
                      </div>
                      {flag.resolved && (
                        <div className="feed-when">
                          resolved{flag.resolution_note ? ` - ${flag.resolution_note}` : ''}
                        </div>
                      )}
                    </div>
                  </div>
                ))}
              </div>
            </div>
          )}

          <div className="section">
            <div className="section-head">
              <h2 className="section-title">What happened</h2>
            </div>
            <div className="card" style={{ padding: 20 }}>
              <SlaTimeline entries={story.timeline} />
            </div>
          </div>
        </div>

        <aside>
          {live?.sla && (
            <div
              className="card"
              style={{ padding: 26, display: 'grid', justifyItems: 'center', gap: 8 }}
            >
              <div className="eyebrow">PR Review {live.slot}</div>
              <CountdownTimer sla={live.sla} size="hero" />
            </div>
          )}

          <div className="card" style={{ padding: 18, marginTop: 16, display: 'grid', gap: 12 }}>
            <div className="eyebrow">Raised by</div>
            <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
              <Avatar user={story.author} size={30} />
              <span style={{ fontWeight: 700, fontSize: 14 }}>
                {story.author?.display_name ?? 'Unknown'}
              </span>
            </div>
            <div style={{ fontSize: 11, color: 'var(--ink-5)', lineHeight: 1.6 }}>
              The author is never eligible to review their own pull request, and is
              skipped automatically when a review is reassigned.
            </div>
          </div>

          {/* Board-level escalation: works whether or not the story has been
              marked reviewed. Escalates the first non-completed review, or the
              first review if all are complete. */}
          {isAdmin && (
            <div
              className="card"
              style={{ padding: 18, marginTop: 16, display: 'grid', gap: 12 }}
            >
              <div className="eyebrow">Admin</div>
              <button
                className="btn btn-primary"
                disabled={escalating}
                onClick={() => escalate()}
              >
                {escalating ? 'Escalating…' : 'Escalate this story'}
              </button>
              <div style={{ fontSize: 11, color: 'var(--ink-5)', lineHeight: 1.6 }}>
                Parks this story in the escalation queue regardless of its review
                state — even if every review is already marked complete.
              </div>
            </div>
          )}
        </aside>
      </div>
    </>
  );
}