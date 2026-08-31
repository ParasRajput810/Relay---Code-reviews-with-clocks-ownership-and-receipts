import { useState } from 'react';
import {
  useAllUsers,
  useFindablePeople,
  useCreateUser,
  useAddPeople,
  usePeopleControls,
  useRemoveUser,
} from '../../lib/queries';
import { Avatar, Loading } from '../../components/Primitives';
import { PeoplePicker } from '../../components/PeoplePicker';
import { useTeamsStatus, useTeamsTest } from '../../lib/queries';

/**
 * People: who is an admin, who is available, and pulling the team in from
 * the Bitbucket workspace rather than waiting for each person to sign in.
 */
function TeamsCard() {
  const status = useTeamsStatus();
  const test = useTeamsTest();
  const [msg, setMsg] = useState<string | null>(null);
  // `configured` now means "at least one sprint has a webhook set", since
  // webhooks are held per sprint rather than in a single global .env value.
  const configured = status.data?.configured;
  const sprintsConfigured = status.data?.sprints_configured ?? 0;
  const sprintsTotal = status.data?.sprints_total ?? 0;

  return (
    <div
      className="card"
      style={{
        padding: 18,
        marginBottom: 18,
        borderColor: configured
          ? 'color-mix(in oklch, var(--fresh) 40%, transparent)'
          : 'color-mix(in oklch, var(--warning) 40%, transparent)',
      }}
    >
      <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
        <i
          className="ct-dot"
          style={{ background: configured ? 'var(--fresh)' : 'var(--warning)' }}
        />
        <b style={{ fontSize: 14 }}>
          {configured ? 'Teams notifications on' : 'Teams notifications off'}
        </b>
      </div>
      <p style={{ fontSize: 12, color: 'var(--ink-4)', marginTop: 10, lineHeight: 1.6 }}>
        {configured
          ? `Each sprint sends to its own channel. ${sprintsConfigured} of ${sprintsTotal} sprint${
              sprintsTotal === 1 ? '' : 's'
            } have a webhook set. When a review breaches its SLA, that sprint's channel is asked to reassign. Send a test to confirm.`
          : 'No sprint has a Teams webhook yet. Set one per sprint under Sprint settings → Webhook. In Teams: open the channel → More options → Workflows (or Connectors) → Incoming Webhook → copy the URL, then paste it against the sprint.'}
      </p>
      {configured && (
        <div style={{ display: 'flex', gap: 8, marginTop: 12, alignItems: 'center' }}>
          <button
            className="btn"
            disabled={test.isPending}
            onClick={async () => {
              try {
                await test.mutateAsync();
                setMsg('Sent. Check the channel.');
              } catch (e) {
                setMsg((e as Error).message);
              }
            }}
          >
            {test.isPending ? 'Sending…' : 'Send a test message'}
          </button>
          {msg && <span style={{ fontSize: 12, color: 'var(--ink-3)' }}>{msg}</span>}
        </div>
      )}
    </div>
  );
}

export default function People() {
  const users = useAllUsers();
  const { setRole, setAway } = usePeopleControls();
  const [showBitbucket, setShowBitbucket] = useState(false);
  const [addAs, setAddAs] = useState<'member' | 'admin'>('member');
  const [peopleQuery, setPeopleQuery] = useState('');
  const findable = useFindablePeople(showBitbucket, peopleQuery);
  const addPeople = useAddPeople();

  const createUser = useCreateUser();
  const removeUser = useRemoveUser();
  const [adding, setAdding] = useState(false);
  const [newName, setNewName] = useState('');
  const [newEmail, setNewEmail] = useState('');
  const [newRole, setNewRole] = useState<'member' | 'admin'>('member');
  const [awayFor, setAwayFor] = useState<string | null>(null);
  const [awayUntil, setAwayUntil] = useState('');
  const [awayReason, setAwayReason] = useState('');
  const [note, setNote] = useState<string | null>(null);

  if (users.isLoading) return <Loading rows={4} height={60} />;

  return (
    <>
      <div className="page-head">
        <div>
          <h1 className="page-title">People</h1>
          <p className="page-sub">
            Roles, availability, and who is in Relay at all. Everyone still signs
            in with their own Atlassian account.
          </p>
        </div>
        <div style={{ display: 'flex', gap: 8 }}>
          <button className="btn btn-primary" onClick={() => setAdding((v) => !v)}>
            {adding ? 'Cancel' : 'Add someone'}
          </button>
          <button className="btn" onClick={() => setShowBitbucket((v) => !v)}>
            {showBitbucket ? 'Hide search' : 'Find people'}
          </button>
        </div>
      </div>

      {note && (
        <div className="paused-banner" style={{ marginBottom: 18 }}>
          <span>{note}</span>
        </div>
      )}

      {adding && (
        <div
          className="card"
          style={{ padding: 22, marginBottom: 18, display: 'grid', gap: 12 }}
        >
          <span className="eyebrow">Add someone to Relay</span>
          <p style={{ fontSize: 12, color: 'var(--ink-4)', lineHeight: 1.6 }}>
            They can be rostered and assigned reviews straight away. When they
            first sign in with Atlassian, that login claims this record -
            matched on email - so nothing they were already holding is lost.
          </p>

          <div
            style={{
              display: 'grid',
              gridTemplateColumns: '1.2fr 1.4fr auto auto',
              gap: 10,
              alignItems: 'center',
            }}
          >
            <input
              autoFocus
              placeholder="Full name"
              value={newName}
              onChange={(e) => setNewName(e.target.value)}
            />
            <input
              type="email"
              placeholder="work email (used to match their login)"
              value={newEmail}
              onChange={(e) => setNewEmail(e.target.value)}
            />
            <select
              value={newRole}
              onChange={(e) => setNewRole(e.target.value as 'member' | 'admin')}
            >
              <option value="member">Member</option>
              <option value="admin">Admin</option>
            </select>
            <button
              className="btn btn-primary"
              disabled={newName.trim().length < 2 || createUser.isPending}
              onClick={async () => {
                try {
                  const res = await createUser.mutateAsync({
                    display_name: newName.trim(),
                    email: newEmail.trim() || null,
                    role: newRole,
                    add_to_sprint: true,
                  });
                  setNote(
                    `${res.display_name} added${
                      res.added_to_sprint ? ` and rostered on ${res.added_to_sprint}` : ''
                    }. They will claim the account when they sign in.`,
                  );
                  setNewName('');
                  setNewEmail('');
                  setAdding(false);
                } catch (err) {
                  setNote((err as Error).message);
                }
              }}
            >
              Add
            </button>
          </div>

          <p style={{ fontSize: 11, color: 'var(--ink-5)', lineHeight: 1.6 }}>
            Without an email address their login cannot be matched
            automatically, and they will appear twice.
          </p>
        </div>
      )}

      <TeamsCard />

      <div className="card" style={{ padding: '18px 12px 6px' }}>
        <table className="table">
          <thead>
            <tr>
              <th>Member</th>
              <th>Role</th>
              <th>Availability</th>
              <th />
            </tr>
          </thead>
          <tbody>
            {(users.data ?? []).map((u) => {
              const away =
                u.away_until && new Date(u.away_until) > new Date()
                  ? new Date(u.away_until)
                  : null;
              return (
                <tr key={u.id}>
                  <td>
                    <span style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
                      <Avatar
                        user={{
                          id: u.id,
                          display_name: u.display_name,
                          avatar_url: u.avatar_url,
                        }}
                        size={30}
                      />
                      <span>
                        <b>{u.display_name}</b>
                        {u.pending_signin && (
                          <span
                            className="badge-token bronze"
                            style={{ marginLeft: 8, fontSize: 9 }}
                            title="Added by an admin - has not signed in yet"
                          >
                            Not signed in
                          </span>
                        )}
                        {u.email && (
                          <span
                            style={{
                              display: 'block',
                              fontSize: 11,
                              color: 'var(--ink-5)',
                            }}
                          >
                            {u.email}
                          </span>
                        )}
                      </span>
                    </span>
                  </td>

                  <td>
                    <select
                      value={u.role}
                      onChange={async (e) => {
                        try {
                          await setRole.mutateAsync({
                            id: u.id,
                            role: e.target.value as 'admin' | 'member',
                          });
                          setNote(`${u.display_name} is now ${e.target.value}.`);
                        } catch (err) {
                          setNote((err as Error).message);
                        }
                      }}
                      style={{ padding: '5px 8px', fontSize: 12 }}
                    >
                      <option value="member">Member</option>
                      <option value="admin">Admin</option>
                    </select>
                  </td>

                  <td>
                    {away ? (
                      <span style={{ color: 'var(--paused)', fontSize: 12, fontWeight: 700 }}>
                        Away until {away.toLocaleDateString()}
                      </span>
                    ) : (
                      <span style={{ color: 'var(--fresh)', fontSize: 12, fontWeight: 700 }}>
                        Available
                      </span>
                    )}
                  </td>

                  <td style={{ textAlign: 'right' }}>
                    {away ? (
                      <button
                        className="btn btn-quiet"
                        onClick={async () => {
                          await setAway.mutateAsync({ id: u.id, until: null });
                          setNote(`${u.display_name} is back in the rotation.`);
                        }}
                      >
                        Mark back
                      </button>
                    ) : (
                      <button
                        className="btn btn-quiet"
                        onClick={() => {
                          setAwayFor(u.id);
                          setAwayUntil('');
                          setAwayReason('');
                        }}
                      >
                        Set away
                      </button>
                    )}
                    <button
                      className="btn btn-quiet"
                      style={{ marginLeft: 6 }}
                      onClick={async () => {
                        const res = await removeUser.mutateAsync(u.id);
                        setNote(
                          res.removed
                            ? `${res.removed} removed.`
                            : `${res.deactivated} deactivated - ${res.reason}.`,
                        );
                      }}
                      title="Removes them, or deactivates if they have scoring history"
                    >
                      Remove
                    </button>
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>

        {awayFor && (
          <div
            style={{
              padding: 16,
              borderTop: '1px solid var(--hairline)',
              display: 'grid',
              gap: 10,
            }}
          >
            <span className="eyebrow">Away until</span>
            <p style={{ fontSize: 12, color: 'var(--ink-4)', lineHeight: 1.6 }}>
              They stop being assigned new reviews, and anything they are
              currently holding is handed to someone else with a fresh clock -
              so nothing quietly breaches while they are off.
            </p>
            <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
              <input
                type="date"
                value={awayUntil}
                onChange={(e) => setAwayUntil(e.target.value)}
              />
              <input
                placeholder="Annual leave, on call…"
                value={awayReason}
                onChange={(e) => setAwayReason(e.target.value)}
              />
              <button
                className="btn btn-primary"
                disabled={!awayUntil}
                onClick={async () => {
                  const res = await setAway.mutateAsync({
                    id: awayFor,
                    until: awayUntil,
                    reason: awayReason,
                  });
                  setNote(
                    `${res.user} marked away. ${res.reviews_reassigned} review(s) handed on.`,
                  );
                  setAwayFor(null);
                }}
              >
                Save
              </button>
              <button className="btn btn-quiet" onClick={() => setAwayFor(null)}>
                Cancel
              </button>
            </div>
          </div>
        )}
      </div>

      {showBitbucket && (
        <section className="section">
          <div className="section-head">
            <h2 className="section-title">Find people</h2>
            <span style={{ fontSize: 12, color: 'var(--ink-4)' }}>
              {findable.data?.sources.length
                ? `From ${findable.data.sources.join(' and ')}`
                : 'Searching…'}
            </span>
          </div>

          <div className="card" style={{ padding: 22, display: 'grid', gap: 14 }}>
            <label
              style={{
                display: 'flex',
                alignItems: 'center',
                gap: 10,
                fontSize: 13,
              }}
            >
              <span className="eyebrow" style={{ margin: 0 }}>
                Add as
              </span>
              <select
                value={addAs}
                onChange={(e) => setAddAs(e.target.value as 'member' | 'admin')}
                style={{ padding: '5px 8px', fontSize: 12 }}
              >
                <option value="member">Member</option>
                <option value="admin">Admin - can see standings and analytics</option>
              </select>
            </label>

            <PeoplePicker
              people={findable.data?.people ?? []}
              loading={findable.isLoading}
              error={findable.isError ? (findable.error as Error).message : null}
              onSearch={setPeopleQuery}
              busy={addPeople.isPending}
              onAdd={async (ids) => {
                const res = await addPeople.mutateAsync({
                  account_ids: ids,
                  role: addAs,
                });
                setNote(
                  `Added ${res.created.length} ${
                    res.created.length === 1 ? 'person' : 'people'
                  } as ${addAs}, ${res.added_to_sprint} onto the sprint roster.`,
                );
              }}
            />

            <p style={{ fontSize: 11, color: 'var(--ink-5)', lineHeight: 1.7 }}>
              People come from Jira - anyone assigned, reporting or creating
              stories on the active sprint - and from Bitbucket pull requests.
              Jira is what finds people who do not write code, like a product
              owner who needs to watch reviews rather than do them.
            </p>

            {(findable.data?.problems.length ?? 0) > 0 && (
              <div
                style={{
                  padding: 12,
                  borderRadius: 'var(--r-md)',
                  background: 'var(--surface-2)',
                  fontSize: 11,
                  color: 'var(--ink-4)',
                  lineHeight: 1.7,
                }}
              >
                {findable.data!.problems.map((p) => (
                  <div key={p}>{p}</div>
                ))}
                <div style={{ marginTop: 6 }}>
                  Anyone missing can still be added with <b>Add someone</b> above.
                </div>
              </div>
            )}
          </div>
        </section>
      )}
    </>
  );
}