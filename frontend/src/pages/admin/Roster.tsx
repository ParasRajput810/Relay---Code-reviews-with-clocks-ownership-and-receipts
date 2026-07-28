import { useState } from 'react';
import { useAllUsers, useRoster, useRosterMutations } from '../../lib/queries';
import { Avatar, EmptyState, Loading } from '../../components/Primitives';

export default function Roster() {
  const roster = useRoster();
  const users = useAllUsers();
  const { add, remove } = useRosterMutations();
  const [orphans, setOrphans] = useState<{ id: string; story: string; slot: number }[]>([]);

  const onRoster = new Set((roster.data ?? []).map((m) => m.id));
  const available = (users.data ?? []).filter((u) => !onRoster.has(u.id));

  return (
    <>
      <div className="page-head">
        <div>
          <h1 className="page-title">Sprint roster</h1>
          <p className="page-sub">
            Only people on this list can be assigned a review. Current load is shown
            before you add anyone, so you are not handing a fourth review to whoever
            is already drowning.
          </p>
        </div>
      </div>

      {orphans.length > 0 && (
        <div className="paused-banner" style={{ borderColor: 'var(--warning)' }}>
          <span>
            <b style={{ color: 'var(--warning)' }}>
              {orphans.length} review{orphans.length === 1 ? '' : 's'} left behind.
            </b>{' '}
            {orphans.map((o) => `${o.story} (review ${o.slot})`).join(', ')} - reassign
            these from the escalation queue so they do not stall silently.
          </span>
        </div>
      )}

      {roster.isLoading && <Loading rows={3} height={56} />}

      <div className="card" style={{ padding: '18px 12px 6px' }}>
        <table className="table">
          <thead>
            <tr>
              <th>Member</th>
              <th style={{ textAlign: 'right' }}>Open reviews</th>
              <th style={{ textAlign: 'right' }}>Capacity</th>
              <th>Status</th>
              <th />
            </tr>
          </thead>
          <tbody>
            {(roster.data ?? []).map((m) => (
              <tr key={m.id}>
                <td>
                  <span style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
                    <Avatar
                      user={{ id: m.id, display_name: m.display_name, avatar_url: m.avatar_url }}
                      size={30}
                      load={m.open_reviews}
                      max={m.max_concurrent}
                    />
                    <b>{m.display_name}</b>
                  </span>
                </td>
                <td className="mono" style={{ textAlign: 'right' }}>
                  {m.open_reviews}
                </td>
                <td className="mono" style={{ textAlign: 'right', color: 'var(--ink-4)' }}>
                  {m.max_concurrent}
                </td>
                <td>
                  {!m.accepts_reviews ? (
                    <span style={{ color: 'var(--paused)', fontSize: 12, fontWeight: 700 }}>
                      Paused by choice
                    </span>
                  ) : m.at_capacity ? (
                    <span style={{ color: 'var(--critical)', fontSize: 12, fontWeight: 700 }}>
                      At capacity
                    </span>
                  ) : (
                    <span style={{ color: 'var(--fresh)', fontSize: 12, fontWeight: 700 }}>
                      Available
                    </span>
                  )}
                </td>
                <td style={{ textAlign: 'right' }}>
                  <button
                    className="btn btn-quiet"
                    onClick={async () => {
                      const res = await remove.mutateAsync(m.id);
                      setOrphans(res.orphaned_reviews ?? []);
                    }}
                  >
                    Remove
                  </button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      <section className="section">
        <div className="section-head">
          <h2 className="section-title">Add to the sprint</h2>
        </div>
        {available.length === 0 ? (
          <EmptyState
            title="Everyone is already here"
            body="Anyone who signs in with their Atlassian account shows up in this list."
          />
        ) : (
          <div className="card" style={{ padding: '18px 12px 6px' }}>
            <table className="table">
              <tbody>
                {available.map((u) => (
                  <tr key={u.id}>
                    <td>
                      <span style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
                        <Avatar
                          user={{ id: u.id, display_name: u.display_name, avatar_url: u.avatar_url }}
                          size={28}
                        />
                        <b>{u.display_name}</b>
                        <span style={{ color: 'var(--ink-5)', fontSize: 12 }}>{u.email}</span>
                      </span>
                    </td>
                    <td style={{ textAlign: 'right' }}>
                      <button className="btn" onClick={() => add.mutate(u.id)}>
                        Add
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </>
  );
}
