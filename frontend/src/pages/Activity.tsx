import { useActivity } from '../lib/queries';
import { Avatar, EmptyState, Loading } from '../components/Primitives';
import { relativeTime } from '../lib/format';

export default function Activity() {
  const { data, isLoading } = useActivity();

  return (
    <>
      <div className="page-head">
        <div>
          <h1 className="page-title">Activity</h1>
          <p className="page-sub">
            Reviews landing, badges unlocking, stalled work getting picked up.
            Missed windows are handled privately and do not appear here.
          </p>
        </div>
      </div>

      {isLoading && <Loading rows={5} height={48} />}

      {!isLoading && (data?.length ?? 0) === 0 && (
        <EmptyState
          title="Quiet so far"
          body="Completed reviews and unlocked badges show up here as they happen."
        />
      )}

      <div className="card" style={{ padding: '4px 20px' }}>
        {(data ?? []).map((e) => (
          <div className="feed-item" key={e.id}>
            <Avatar user={e.subject_user ?? e.actor} size={30} />
            <div>
              <div className="feed-text">
                {e.subject_user && <b>{e.subject_user.display_name}</b>}{' '}
                {e.message}
                {typeof e.payload?.points === 'number' && (
                  <span className="mono" style={{ color: 'var(--completed)', fontWeight: 700 }}>
                    {' '}
                    +{String(e.payload.points)}
                  </span>
                )}
              </div>
              <div className="feed-when">{relativeTime(e.created_at)}</div>
            </div>
          </div>
        ))}
      </div>
    </>
  );
}
