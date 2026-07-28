import type { TimelineEntry } from '../lib/types';
import { Avatar } from './Primitives';

/**
 * The reassignment history, rendered so it reads as a sequence of decisions
 * rather than a mystery. Renders identically whether a story has one review
 * or two - there is no ghost slot for the review that was never required.
 */
export function SlaTimeline({ entries }: { entries: TimelineEntry[] }) {
  if (!entries.length) {
    return (
      <div style={{ fontSize: 13, color: 'var(--ink-4)' }}>
        Nothing has happened yet. The clock starts when the pull request goes up.
      </div>
    );
  }

  return (
    <div className="timeline">
      {entries.map((entry, i) => (
        <div className="tl-item" data-kind={entry.kind} key={`${entry.at}-${i}`}>
          <span className="tl-node">
            <i />
          </span>
          <div style={{ display: 'flex', alignItems: 'flex-start', gap: 10 }}>
            {entry.user && <Avatar user={entry.user} size={26} />}
            <div>
              <div className="tl-title">{entry.title}</div>
              {entry.user && (
                <div className="tl-detail">{entry.user.display_name}</div>
              )}
              {entry.detail && <div className="tl-detail">{entry.detail}</div>}
              <div className="tl-when">
                {new Date(entry.at).toLocaleString(undefined, {
                  weekday: 'short',
                  day: 'numeric',
                  month: 'short',
                  hour: '2-digit',
                  minute: '2-digit',
                })}
              </div>
            </div>
          </div>
        </div>
      ))}
    </div>
  );
}
