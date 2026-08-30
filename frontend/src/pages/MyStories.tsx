import { useState } from 'react';
import { Link } from 'react-router-dom';
import { useMyStories, useHandoverCandidates, useHandover } from '../lib/queries';
import { CountdownTimer } from '../components/CountdownTimer';
import { Avatar, EmptyState, Loading } from '../components/Primitives';

export default function MyStories() {
  const stories = useMyStories();
  const handover = useHandover();
  const [openFor, setOpenFor] = useState<string | null>(null);
  const [reason, setReason] = useState('');
  const [note, setNote] = useState<string | null>(null);

  const candidates = useHandoverCandidates(openFor);

  if (stories.isLoading) return <Loading rows={3} height={140} />;

  const rows = stories.data ?? [];
  const overdue = rows.filter((s) => s.blocking_review?.breached).length;

  return (
    <>
      <div className="page-head">
        <div>
          <h1 className="page-title">My stories</h1>
          <p className="page-sub">
            {rows.length === 0
              ? 'Nothing you raised is waiting on a review.'
              : overdue > 0
                ? `${overdue} of your ${rows.length} ${
                    rows.length === 1 ? 'story is' : 'stories are'
                  } past the review window.`
                : `${rows.length} ${
                    rows.length === 1 ? 'story' : 'stories'
                  } waiting on a reviewer.`}
          </p>
        </div>
      </div>

      {note && (
        <div className="paused-banner" style={{ marginBottom: 18 }}>
          <span>{note}</span>
        </div>
      )}

      {rows.length === 0 && (
        <EmptyState
          title="Nothing waiting on anyone"
          body="Stories you raise appear here while their reviews are outstanding, so you can see who to chase."
        />
      )}

      <div className="grid-cards">
        {rows.map((story) => {
          const blocking = story.blocking_review;
          const reviewer = blocking?.reviewer;
          const breached = blocking?.breached;

          return (
            <div
              className={`card${breached ? ' blocked' : ''}`}
              key={story.id}
              style={{
                padding: 18,
                ...(breached
                  ? {
                      borderColor:
                        'color-mix(in oklch, var(--breached) 50%, transparent)',
                    }
                  : {}),
              }}
            >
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
                    {story.jira_key}
                    {blocking && ` · PR Review ${blocking.slot}`}
                  </div>
                  <div className="queue-title">
                    <Link to={`/stories/${story.id}`}>{story.summary}</Link>
                  </div>

                  <div
                    style={{
                      display: 'flex',
                      alignItems: 'center',
                      gap: 10,
                      marginTop: 12,
                    }}
                  >
                    {reviewer ? (
                      <>
                        <Avatar user={reviewer} size={28} />
                        <span style={{ fontSize: 13 }}>
                          Waiting on <b>{reviewer.display_name}</b>
                        </span>
                      </>
                    ) : (
                      <span style={{ fontSize: 13, color: 'var(--ink-4)' }}>
                        No reviewer assigned yet
                      </span>
                    )}
                  </div>

                  {blocking?.waiting_reason && (
                    <div
                      style={{
                        fontSize: 12,
                        color: 'var(--paused)',
                        marginTop: 8,
                        lineHeight: 1.5,
                      }}
                    >
                      {blocking.waiting_reason}
                    </div>
                  )}

                  {(blocking?.hop_count ?? 0) > 0 && (
                    <div
                      style={{ fontSize: 11, color: 'var(--ink-5)', marginTop: 8 }}
                    >
                      Already reassigned {blocking!.hop_count}×
                    </div>
                  )}
                </div>

                {blocking?.sla && (
                  <CountdownTimer sla={blocking.sla} size="row" live={!breached} />
                )}
              </div>

              {blocking?.can_reassign && (
                <div
                  style={{
                    marginTop: 16,
                    paddingTop: 14,
                    borderTop: '1px solid var(--hairline)',
                  }}
                >
                  {openFor === blocking.id ? (
                    <div style={{ display: 'grid', gap: 12 }}>
                      <span className="eyebrow">Hand this review to</span>
                      <p
                        style={{
                          fontSize: 11,
                          color: 'var(--ink-4)',
                          lineHeight: 1.6,
                        }}
                      >
                        The new reviewer gets a fresh window. Jira and Bitbucket
                        are updated too, so both agree with Relay about who is
                        looking at it.
                      </p>

                      {candidates.isLoading && <Loading rows={1} height={40} />}

                      <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
                        {(candidates.data ?? []).map((person) => (
                          <button
                            key={person.id}
                            className="btn"
                            disabled={!person.eligible || handover.isPending}
                            title={
                              person.blocked_because ??
                              `${person.open_reviews} open review(s)`
                            }
                            style={{
                              paddingLeft: 8,
                              opacity: person.eligible ? 1 : 0.4,
                            }}
                            onClick={async () => {
                              const res = await handover.mutateAsync({
                                id: blocking.id,
                                assignee_id: person.id,
                                reason,
                              });
                              setOpenFor(null);
                              setReason('');
                              setNote(
                                `${story.jira_key} moved to ${res.to}. ` +
                                  (res.writeback.jira_updated
                                    ? 'Jira updated. '
                                    : '') +
                                  (res.writeback.bitbucket_updated
                                    ? 'Bitbucket updated. '
                                    : '') +
                                  res.writeback.notes.join(' '),
                              );
                            }}
                          >
                            <Avatar
                              user={{
                                id: person.id,
                                display_name: person.display_name,
                                avatar_url: person.avatar_url,
                              }}
                              size={22}
                              load={person.open_reviews}
                              max={person.max_concurrent}
                            />
                            {person.display_name.split(' ')[0]}
                          </button>
                        ))}
                      </div>

                      <input
                        placeholder="Why? (optional — goes on the Jira comment)"
                        value={reason}
                        onChange={(e) => setReason(e.target.value)}
                      />

                      <div style={{ display: 'flex', gap: 8 }}>
                        <button
                          className="btn btn-primary"
                          disabled={handover.isPending}
                          onClick={async () => {
                            const res = await handover.mutateAsync({
                              id: blocking.id,
                              reason,
                            });
                            setOpenFor(null);
                            setReason('');
                            setNote(
                              `${story.jira_key} moved to ${res.to}. ` +
                                res.writeback.notes.join(' '),
                            );
                          }}
                        >
                          Pick someone for me
                        </button>
                        <button
                          className="btn btn-quiet"
                          onClick={() => setOpenFor(null)}
                        >
                          Cancel
                        </button>
                      </div>
                    </div>
                  ) : (
                    <button
                      className="btn btn-primary"
                      onClick={() => {
                        setOpenFor(blocking.id);
                        setReason('');
                      }}
                    >
                      Reassign this review
                    </button>
                  )}
                </div>
              )}

              {blocking && !blocking.can_reassign && blocking.sla && (
                <p
                  style={{
                    fontSize: 11,
                    color: 'var(--ink-5)',
                    marginTop: 14,
                    lineHeight: 1.6,
                  }}
                >
                  You can reassign this once the window closes. Until then Relay
                  will move it on automatically if it lapses.
                </p>
              )}
            </div>
          );
        })}
      </div>
    </>
  );
}