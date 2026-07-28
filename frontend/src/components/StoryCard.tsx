import { Link } from 'react-router-dom';
import type { Review, Story } from '../lib/types';
import { CountdownTimer } from './CountdownTimer';
import { Avatar, PointsChip } from './Primitives';

/**
 * Many stories legitimately have only PR Review 1.
 *
 * That is handled by rendering exactly the review slots that exist - no
 * placeholder row, no greyed-out "PR Review 2", nothing that implies the
 * story is missing a step it never needed. A two-review story simply shows
 * two rows.
 */

function SlotRow({ review }: { review: Review }) {
  const pending = review.status === 'pending';
  const escalated = review.status === 'escalated';
  const done = review.status === 'completed';

  return (
    <div className="slot">
      <span className="slot-name">PR Review {review.slot}</span>

      <div style={{ minWidth: 0 }}>
        {pending && (
          <span className="slot-pending">
            {review.slot === 1
              ? 'Waiting on the pull request'
              : `Starts when review ${review.slot - 1} lands`}
          </span>
        )}
        {escalated && (
          <span className="slot-pending" style={{ color: 'var(--breached)' }}>
            Out of reassignments - waiting on an admin
          </span>
        )}
        {!pending && !escalated && review.sla && (
          <CountdownTimer
            sla={review.sla}
            size="row"
            sub={review.hop_count > 0 ? `hop ${review.hop_count}` : undefined}
          />
        )}
      </div>

      <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
        {done ? (
          <PointsChip points={review.points_awarded} variant="earned" />
        ) : (
          <PointsChip points={review.potential_points} variant="potential" />
        )}
        <Avatar user={review.assignee} size={28} />
      </div>
    </div>
  );
}

export function StoryCard({ story }: { story: Story }) {
  return (
    <article className={`story-card${story.blocked_on_review ? ' blocked' : ''}`}>
      <header className="story-head">
        <div style={{ minWidth: 0 }}>
          <span className="story-key">{story.jira_key}</span>
          <h3 className="story-summary">
            <Link to={`/stories/${story.id}`}>{story.summary}</Link>
          </h3>
          <div className="story-meta" style={{ marginTop: 8 }}>
            <span>{story.lines_changed} lines</span>
            <span>·</span>
            <span>{story.files_changed} files</span>
            <span>·</span>
            <span>
              {story.review_count} review{story.review_count === 1 ? '' : 's'}
            </span>
            {story.repo_count > 1 && (
              <>
                <span>·</span>
                <span style={{ color: 'var(--rescued)' }}>
                  {story.repo_count} repos
                </span>
              </>
            )}
            {story.author && (
              <>
                <span>·</span>
                <span>{story.author.display_name}</span>
              </>
            )}
          </div>
        </div>

        <span style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>
          {story.flag_count > 0 && (
            <span
              className="blocked-flag"
              style={{
                background: 'color-mix(in oklch, var(--warning) 16%, var(--surface))',
                borderColor: 'color-mix(in oklch, var(--warning) 40%, transparent)',
                color: 'var(--warning)',
              }}
              title="A concern was raised about a review here"
            >
              {story.flag_count} flag{story.flag_count === 1 ? '' : 's'}
            </span>
          )}
          {story.blocked_on_review && (
            <span className="blocked-flag">Blocked on review</span>
          )}
        </span>
      </header>

      <div className="story-reviews">
        {story.reviews.map((review) => (
          <SlotRow key={review.id} review={review} />
        ))}
      </div>
    </article>
  );
}