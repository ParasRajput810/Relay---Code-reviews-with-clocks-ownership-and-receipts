import { Link } from 'react-router-dom';
import { useMyWork } from '../lib/queries';
import { EmptyState, Loading } from '../components/Primitives';


export default function MyWork() {
  const { data, isLoading } = useMyWork();

  if (isLoading) return <Loading rows={3} height={120} />;

  const needsPr = data?.needs_pr ?? [];
  const inProgress = data?.in_progress ?? [];

  return (
    <>
      <div className="page-head">
        <div>
          <h1 className="page-title">My work</h1>
          <p className="page-sub">
            {needsPr.length > 0
              ? `${needsPr.length} ${
                  needsPr.length === 1 ? 'story is' : 'stories are'
                } finished but have no pull request linked.`
              : 'Nothing is waiting on a pull request from you.'}
          </p>
        </div>
      </div>

      {needsPr.length === 0 && inProgress.length === 0 && (
        <EmptyState
          title="Nothing owed"
          body="Stories you raised, or whose work sub-tasks are assigned to you, appear here until their pull request is up."
        />
      )}

      {needsPr.length > 0 && (
        <section className="section" style={{ marginTop: 0 }}>
          <div className="section-head">
            <h2 className="section-title">Raise a pull request</h2>
            <span style={{ fontSize: 12, color: 'var(--ink-4)' }}>
              The work is done — the review cannot start without a PR
            </span>
          </div>
          <div className="grid-cards">
            {needsPr.map((story) => (
              <div
                className="card"
                key={story.id}
                style={{
                  padding: 18,
                  borderColor:
                    'color-mix(in oklch, var(--warning) 45%, transparent)',
                }}
              >
                <div className="queue-key">
                  {story.jira_key}
                  {story.jira_status && ` · ${story.jira_status}`}
                </div>
                <div className="queue-title">
                  <Link to={`/stories/${story.id}`}>{story.summary}</Link>
                </div>
                <p
                  style={{
                    fontSize: 12,
                    color: 'var(--warning)',
                    marginTop: 10,
                    lineHeight: 1.6,
                  }}
                >
                  {story.reason}
                </p>

                {story.my_tasks.length > 0 && (
                  <div style={{ marginTop: 12 }}>
                    <div className="eyebrow" style={{ marginBottom: 6 }}>
                      Your sub-tasks
                    </div>
                    <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>
                      {story.my_tasks.map((task) => (
                        <span
                          key={task.key}
                          className={`badge-token ${task.done ? 'silver' : 'bronze'}`}
                          style={
                            task.done
                              ? {
                                  color: 'var(--completed)',
                                  borderColor: 'var(--completed)',
                                }
                              : undefined
                          }
                        >
                          {task.summary}
                        </span>
                      ))}
                    </div>
                  </div>
                )}

                <div style={{ display: 'flex', gap: 8, marginTop: 14 }}>
                  {story.jira_url && (
                    <a
                      className="btn"
                      href={story.jira_url}
                      target="_blank"
                      rel="noreferrer"
                    >
                      Open in Jira
                    </a>
                  )}
                </div>

                <p
                  style={{
                    fontSize: 11,
                    color: 'var(--ink-5)',
                    marginTop: 12,
                    lineHeight: 1.6,
                  }}
                >
                  Put <b className="mono">{story.jira_key}</b> in the branch name
                  or PR title and Relay will pick it up on the next sync.
                </p>
              </div>
            ))}
          </div>
        </section>
      )}

      {inProgress.length > 0 && (
        <section className="section">
          <div className="section-head">
            <h2 className="section-title">Still in progress</h2>
            <span style={{ fontSize: 12, color: 'var(--ink-4)' }}>
              Not ready for review yet
            </span>
          </div>
          <div className="grid-cards">
            {inProgress.map((story) => (
              <div className="card" key={story.id} style={{ padding: 18 }}>
                <div className="queue-key">
                  {story.jira_key}
                  {story.jira_status && ` · ${story.jira_status}`}
                </div>
                <div className="queue-title">
                  <Link to={`/stories/${story.id}`}>{story.summary}</Link>
                </div>
                {story.outstanding_work.length > 0 && (
                  <div style={{ marginTop: 12 }}>
                    <div className="eyebrow" style={{ marginBottom: 6 }}>
                      Waiting on
                    </div>
                    <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>
                      {story.outstanding_work.map((task) => (
                        <span key={task.key} className="badge-token bronze">
                          {task.summary}
                          {task.status && ` · ${task.status}`}
                        </span>
                      ))}
                    </div>
                  </div>
                )}
              </div>
            ))}
          </div>
        </section>
      )}
    </>
  );
}