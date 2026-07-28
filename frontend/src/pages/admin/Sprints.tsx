import { useState } from 'react';
import {
  useAdminSprints,
  useAddStory,
  useSprintControls,
} from '../../lib/queries';
import { EmptyState, Loading } from '../../components/Primitives';

/**
 * Sprint control.
 *
 * A board that cannot be swapped or removed turns a wrong first choice into
 * a permanent one, so every import here is reversible.
 */
export default function Sprints() {
  const sprints = useAdminSprints();
  const { activate, remove, pause, resume } = useSprintControls();
  const addStory = useAddStory();

  const [pauseFor, setPauseFor] = useState<string | null>(null);
  const [reason, setReason] = useState('');
  const [confirmRemove, setConfirmRemove] = useState<string | null>(null);
  const [keepScores, setKeepScores] = useState(true);
  const [storyKey, setStoryKey] = useState('');
  const [note, setNote] = useState<string | null>(null);

  if (sprints.isLoading) return <Loading rows={3} height={110} />;

  const rows = sprints.data ?? [];
  const active = rows.find((s) => s.state === 'active');

  return (
    <>
      <div className="page-head">
        <div>
          <h1 className="page-title">Sprints</h1>
          <p className="page-sub">
            One sprint is active at a time - it is what the board, standings and
            everyone's queue read from. Switch or remove imports freely.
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
          title="Nothing imported yet"
          body="Import a board from the Jira page. You can import several and switch between them."
        />
      )}

      <div className="grid-cards">
        {rows.map((sprint) => {
          const isActive = sprint.state === 'active';
          return (
            <div
              className="card"
              key={sprint.id}
              style={{
                padding: 20,
                borderColor: isActive
                  ? 'color-mix(in oklch, var(--brand) 45%, transparent)'
                  : undefined,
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
                  <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                    <b style={{ fontSize: 16 }}>{sprint.name}</b>
                    {isActive && (
                      <span
                        className="badge-token gold"
                        style={{ color: 'var(--brand)', borderColor: 'var(--brand)' }}
                      >
                        Active
                      </span>
                    )}
                    {sprint.is_paused && (
                      <span
                        className="badge-token silver"
                        style={{ color: 'var(--paused)', borderColor: 'var(--paused)' }}
                      >
                        Paused
                      </span>
                    )}
                  </div>
                  <div
                    className="story-meta"
                    style={{ marginTop: 8, flexWrap: 'wrap' }}
                  >
                    <span>{sprint.story_count ?? 0} stories</span>
                    <span>·</span>
                    <span>{sprint.member_count} members</span>
                    <span>·</span>
                    <span>{sprint.sla_hours}h SLA</span>
                    <span>·</span>
                    <span>{sprint.timezone}</span>
                  </div>
                  {sprint.is_paused && sprint.pause_reason && (
                    <div
                      style={{ fontSize: 12, color: 'var(--paused)', marginTop: 8 }}
                    >
                      Paused: {sprint.pause_reason}
                    </div>
                  )}
                </div>

                <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
                  {!isActive && (
                    <button
                      className="btn btn-primary"
                      onClick={() => activate.mutate(sprint.id)}
                    >
                      Make active
                    </button>
                  )}
                  {sprint.is_paused ? (
                    <button
                      className="btn"
                      onClick={async () => {
                        const res = await resume.mutateAsync(sprint.id);
                        setNote(
                          `Clocks resumed. ${res.reviews_adjusted} review(s) had their deadline pushed out by ${res.frozen_hours}h.`,
                        );
                      }}
                    >
                      Resume clocks
                    </button>
                  ) : (
                    <button
                      className="btn"
                      onClick={() => {
                        setPauseFor(sprint.id);
                        setReason('');
                      }}
                    >
                      Pause clocks
                    </button>
                  )}
                  <button
                    className="btn btn-quiet"
                    onClick={() => setConfirmRemove(sprint.id)}
                  >
                    Remove
                  </button>
                </div>
              </div>

              {pauseFor === sprint.id && (
                <div
                  style={{
                    marginTop: 16,
                    paddingTop: 16,
                    borderTop: '1px solid var(--hairline)',
                    display: 'grid',
                    gap: 10,
                  }}
                >
                  <span className="eyebrow">Why are you pausing?</span>
                  <p style={{ fontSize: 12, color: 'var(--ink-4)', lineHeight: 1.6 }}>
                    No review can breach while paused. On resume, every running
                    clock has its deadline pushed out by however long the freeze
                    lasted - nobody loses time they never had.
                  </p>
                  <input
                    autoFocus
                    placeholder="Release freeze, incident, offsite…"
                    value={reason}
                    onChange={(e) => setReason(e.target.value)}
                  />
                  <div style={{ display: 'flex', gap: 8 }}>
                    <button
                      className="btn btn-primary"
                      onClick={() => {
                        pause.mutate({ id: sprint.id, reason });
                        setPauseFor(null);
                      }}
                    >
                      Pause
                    </button>
                    <button className="btn btn-quiet" onClick={() => setPauseFor(null)}>
                      Cancel
                    </button>
                  </div>
                </div>
              )}

              {confirmRemove === sprint.id && (
                <div
                  style={{
                    marginTop: 16,
                    paddingTop: 16,
                    borderTop: '1px solid var(--hairline)',
                    display: 'grid',
                    gap: 10,
                  }}
                >
                  <span className="eyebrow" style={{ color: 'var(--breached)' }}>
                    Remove {sprint.name}?
                  </span>
                  <p style={{ fontSize: 12, color: 'var(--ink-4)', lineHeight: 1.6 }}>
                    Its {sprint.story_count ?? 0} stories and their review state go.
                    You can re-import the same sprint afterwards.
                  </p>
                  <label
                    style={{
                      display: 'flex',
                      alignItems: 'center',
                      gap: 8,
                      fontSize: 13,
                    }}
                  >
                    <input
                      type="checkbox"
                      checked={keepScores}
                      onChange={(e) => setKeepScores(e.target.checked)}
                      style={{ width: 'auto' }}
                    />
                    Keep points and badges people already earned
                  </label>
                  <div style={{ display: 'flex', gap: 8 }}>
                    <button
                      className="btn"
                      style={{
                        background: 'var(--breached)',
                        color: '#0b0d13',
                        borderColor: 'transparent',
                      }}
                      onClick={async () => {
                        await remove.mutateAsync({ id: sprint.id, keepScores });
                        setConfirmRemove(null);
                        setNote(`${sprint.name} removed.`);
                      }}
                    >
                      Remove it
                    </button>
                    <button
                      className="btn btn-quiet"
                      onClick={() => setConfirmRemove(null)}
                    >
                      Keep it
                    </button>
                  </div>
                </div>
              )}
            </div>
          );
        })}
      </div>

      {active && (
        <section className="section">
          <div className="section-head">
            <h2 className="section-title">Add a story by hand</h2>
            <span style={{ fontSize: 12, color: 'var(--ink-4)' }}>
              For work outside the sprint board that still needs review tracked
            </span>
          </div>
          <div className="card" style={{ padding: 20, display: 'grid', gap: 12 }}>
            <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
              <input
                placeholder="SCC-1234"
                value={storyKey}
                onChange={(e) => setStoryKey(e.target.value.toUpperCase())}
                style={{ maxWidth: 200 }}
              />
              <button
                className="btn btn-primary"
                disabled={!storyKey.trim() || addStory.isPending}
                onClick={async () => {
                  const res = await addStory.mutateAsync(storyKey.trim());
                  setNote(
                    res.stories_created
                      ? `${storyKey} added to ${active.name}. ${res.clocks_started} clock(s) started.`
                      : res.skipped[0] || `${storyKey} could not be added.`,
                  );
                  setStoryKey('');
                }}
              >
                {addStory.isPending ? 'Adding…' : 'Add to sprint'}
              </button>
            </div>
            <p style={{ fontSize: 11, color: 'var(--ink-5)', lineHeight: 1.6 }}>
              The issue needs a sub-task whose name contains "PR Review". Its
              pull requests are linked and clocks started the same way as an
              imported sprint.
            </p>
          </div>
        </section>
      )}
    </>
  );
}