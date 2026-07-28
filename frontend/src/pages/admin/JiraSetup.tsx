import { useState } from 'react';
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import { api } from '../../lib/api';
import { Loading } from '../../components/Primitives';

/**
 * Connect a real Jira board.
 *
 * Import pulls stories and their PR Review sub-tasks. Sync re-reads them and
 * moves anything that changed - that polling loop is what lets the whole
 * lifecycle run without an internet-reachable webhook URL.
 */

interface Board {
  id: string;
  name: string;
  type: string;
  project_key: string | null;
  project_name: string | null;
}
interface Project { key: string; name: string; boards: number }
interface JiraSprint { id: string; name: string; state: string; start: string | null; end: string | null }
interface Report {
  sprint: string;
  stories_created: number;
  stories_updated: number;
  reviews_created: number;
  members_added: number;
  clocks_started: number;
  reviews_completed: number;
  skipped: string[];
  notes: string[];
}

export default function JiraSetup() {
  const qc = useQueryClient();
  const [project, setProject] = useState<string>('');
  const [board, setBoard] = useState<string>('');
  const [sprint, setSprint] = useState<string>('');
  const [sla, setSla] = useState(24);
  const [tz, setTz] = useState(Intl.DateTimeFormat().resolvedOptions().timeZone || 'UTC');
  const [report, setReport] = useState<Report | null>(null);
  const [error, setError] = useState<string | null>(null);

  const status = useQuery({
    queryKey: ['jira', 'status'],
    queryFn: () =>
      api.get<{
        connected: boolean;
        detail: string;
        cloud_id: string | null;
        granted_scopes: string[];
        missing_scopes: string[];
        stored_cloud_id: string | null;
        accessible_sites: { id?: string; name?: string; url?: string; error?: string }[];
        bitbucket_connected: boolean;
        bitbucket_detail: string;
        bitbucket_available: boolean;
        bitbucket_workspace: string | null;
        bitbucket_username: string | null;
        jira_writeback: boolean;
        imported_sprints: { id: string; name: string; state: string }[];
        story_count: number;
      }>('/jira/status'),
  });

  const projects = useQuery({
    queryKey: ['jira', 'projects'],
    queryFn: () => api.get<Project[]>('/jira/projects'),
    enabled: status.data?.connected === true,
    retry: false,
  });

  const boards = useQuery({
    queryKey: ['jira', 'boards', project],
    queryFn: () =>
      api.get<Board[]>(
        `/jira/boards${project ? `?project=${encodeURIComponent(project)}` : ''}`,
      ),
    enabled: status.data?.connected === true,
    retry: false,
  });

  const sprints = useQuery({
    queryKey: ['jira', 'sprints', board],
    queryFn: () => api.get<JiraSprint[]>(`/jira/boards/${board}/sprints`),
    enabled: !!board,
    retry: false,
  });

  const doImport = useMutation({
    mutationFn: () =>
      api.post<Report>('/jira/import', {
        board_id: board,
        sprint_id: sprint,
        sla_hours: sla,
        timezone: tz,
      }),
    onSuccess: (data) => {
      setReport(data);
      setError(null);
      qc.invalidateQueries();
    },
    onError: (e: Error) => setError(e.message),
  });

  const doSync = useMutation({
    mutationFn: () => api.post<Report>('/jira/sync'),
    onSuccess: (data) => {
      setReport(data);
      setError(null);
      qc.invalidateQueries();
    },
    onError: (e: Error) => setError(e.message),
  });

  const clearDemo = useMutation({
    mutationFn: () => api.del<{ removed_sprints: string[] }>('/jira/demo-data'),
    onSuccess: () => qc.invalidateQueries(),
    onError: (e: Error) => setError(e.message),
  });

  if (status.isLoading) return <Loading rows={2} height={120} />;

  const connected = status.data?.connected;

  return (
    <>
      <div className="page-head">
        <div>
          <h1 className="page-title">Connect Jira</h1>
          <p className="page-sub">
            Import a sprint and its PR Review sub-tasks. Relay then polls Jira so
            clocks start and reviews close without needing a public webhook URL.
          </p>
        </div>
      </div>

      <div
        className="card"
        style={{
          padding: 18,
          borderColor: connected
            ? 'color-mix(in oklch, var(--fresh) 40%, transparent)'
            : 'color-mix(in oklch, var(--warning) 40%, transparent)',
        }}
      >
        <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
          <i
            className="ct-dot"
            style={{
              background: connected ? 'var(--fresh)' : 'var(--warning)',
              boxShadow: `0 0 8px ${connected ? 'var(--fresh)' : 'var(--warning)'}`,
            }}
          />
          <b style={{ fontSize: 14 }}>
            {connected ? 'Jira connected' : 'Not connected'}
          </b>
        </div>
        {!connected && (
          <>
            <p style={{ fontSize: 12, color: 'var(--ink-4)', marginTop: 10, lineHeight: 1.6 }}>
              {status.data?.detail || 'Sign in with Atlassian to connect.'}
            </p>
            <p style={{ fontSize: 12, color: 'var(--ink-4)', marginTop: 10, lineHeight: 1.6 }}>
              If you authorised this app before its Jira permissions were added,
              Atlassian is reusing that older approval and the Jira scopes never
              arrived. Reconnecting forces a fresh consent screen.
            </p>

            <div
              style={{
                marginTop: 12,
                padding: 12,
                borderRadius: 'var(--r-md)',
                background: 'var(--surface-2)',
                fontSize: 11,
                lineHeight: 1.7,
              }}
            >
              <div className="eyebrow" style={{ marginBottom: 6 }}>
                Your stored token
              </div>
              <div className="mono" style={{ color: 'var(--ink-3)' }}>
                {status.data?.granted_scopes.length
                  ? status.data.granted_scopes.join('  ')
                  : 'no scopes recorded'}
              </div>
              {(status.data?.missing_scopes.length ?? 0) > 0 && (
                <div
                  className="mono"
                  style={{ color: 'var(--breached)', marginTop: 6 }}
                >
                  missing: {status.data!.missing_scopes.join('  ')}
                </div>
              )}

              <div className="eyebrow" style={{ marginTop: 12, marginBottom: 6 }}>
                Sites this token can reach
              </div>
              <div className="mono" style={{ color: 'var(--ink-3)' }}>
                {status.data?.accessible_sites.length
                  ? status.data.accessible_sites.map((site, i) => (
                      <div key={i}>
                        {site.error
                          ? site.error
                          : `${site.name ?? '?'} - ${site.id ?? '?'}`}
                      </div>
                    ))
                  : 'none - the token is valid but no Jira site is attached to it'}
              </div>

              <div className="eyebrow" style={{ marginTop: 12, marginBottom: 6 }}>
                Cloud id in use
              </div>
              <div className="mono" style={{ color: 'var(--ink-3)' }}>
                {status.data?.stored_cloud_id ?? 'not set'}
              </div>

              <div className="eyebrow" style={{ marginTop: 12, marginBottom: 6 }}>
                Error from Jira
              </div>
              <div
                className="mono"
                style={{ color: 'var(--breached)', whiteSpace: 'pre-wrap' }}
              >
                {status.data?.detail || 'none'}
              </div>
            </div>
            <a
              className="btn btn-primary"
              href="/api/v1/auth/login?reconnect=1"
              style={{ marginTop: 14 }}
            >
              Reconnect Atlassian
            </a>
          </>
        )}
        {connected && (
          <p style={{ fontSize: 12, color: 'var(--ink-4)', marginTop: 10 }}>
            {status.data?.story_count} story record(s) in Relay
            {status.data?.imported_sprints.length
              ? ` · imported: ${status.data.imported_sprints.map((s) => s.name).join(', ')}`
              : ' · nothing imported yet'}
          </p>
        )}
      </div>

      <div
        className="card"
        style={{
          padding: 18,
          marginTop: 12,
          borderColor: status.data?.bitbucket_connected
            ? 'color-mix(in oklch, var(--fresh) 40%, transparent)'
            : 'color-mix(in oklch, var(--warning) 40%, transparent)',
        }}
      >
        <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
          <i
            className="ct-dot"
            style={{
              background: status.data?.bitbucket_connected
                ? 'var(--fresh)'
                : 'var(--warning)',
            }}
          />
          <b style={{ fontSize: 14 }}>
            {status.data?.bitbucket_connected
              ? `Bitbucket connected as ${status.data.bitbucket_username ?? 'you'}`
              : 'Bitbucket not connected'}
          </b>
        </div>

        <p style={{ fontSize: 12, color: 'var(--ink-4)', marginTop: 10, lineHeight: 1.6 }}>
          {status.data?.bitbucket_connected
            ? `Reading ${status.data.bitbucket_workspace} as you. Pull requests are matched to stories by the Jira key in the branch name or title.`
            : status.data?.bitbucket_detail ||
              'Without Bitbucket no pull requests can be linked, so no review clock can start.'}
        </p>

        {status.data?.bitbucket_available && !status.data?.bitbucket_connected && (
          <a
            className="btn btn-primary"
            href="/api/v1/auth/bitbucket/login"
            style={{ marginTop: 12 }}
          >
            Connect Bitbucket
          </a>
        )}

        {status.data?.bitbucket_connected && (
          <div style={{ display: 'flex', gap: 8, marginTop: 12, flexWrap: 'wrap' }}>
            <a className="btn btn-quiet" href="/api/v1/auth/bitbucket/login">
              Reconnect
            </a>
            <button
              className="btn btn-quiet"
              onClick={async () => {
                await api.post('/auth/bitbucket/disconnect');
                qc.invalidateQueries({ queryKey: ['jira', 'status'] });
              }}
            >
              Disconnect
            </button>
          </div>
        )}

        <p style={{ fontSize: 11, color: 'var(--ink-5)', marginTop: 12, lineHeight: 1.6 }}>
          Every member connects their own Bitbucket account, the same way they
          sign in to Jira. Nobody's access depends on a colleague's credential
          still existing.
        </p>
      </div>

      {connected && (
        <>
          <section className="section">
            <div className="section-head">
              <h2 className="section-title">Import a sprint</h2>
            </div>

            <div className="card" style={{ padding: 22, display: 'grid', gap: 16 }}>
              <label style={{ display: 'grid', gap: 6 }}>
                <span className="eyebrow">Project</span>
                <select
                  value={project}
                  onChange={(e) => {
                    setProject(e.target.value);
                    setBoard('');
                    setSprint('');
                  }}
                >
                  <option value="">
                    {projects.isLoading
                      ? 'Loading projects…'
                      : `All projects (${projects.data?.length ?? 0})`}
                  </option>
                  {(projects.data ?? []).map((p) => (
                    <option key={p.key} value={p.name}>
                      {p.name} - {p.boards} board{p.boards === 1 ? '' : 's'}
                    </option>
                  ))}
                </select>
              </label>

              <label style={{ display: 'grid', gap: 6 }}>
                <span className="eyebrow">
                  Board{' '}
                  {boards.data ? `(${boards.data.length})` : ''}
                </span>
                <select
                  value={board}
                  onChange={(e) => {
                    setBoard(e.target.value);
                    setSprint('');
                  }}
                >
                  <option value="">
                    {boards.isLoading ? 'Loading boards…' : 'Pick a board'}
                  </option>
                  {(boards.data ?? []).map((b) => (
                    <option key={b.id} value={b.id}>
                      {b.project_name ? `${b.project_name} · ` : ''}
                      {b.name} ({b.type})
                    </option>
                  ))}
                </select>
                {boards.isError && (
                  <span style={{ fontSize: 11, color: 'var(--breached)' }}>
                    {(boards.error as Error).message}
                  </span>
                )}
              </label>

              <label style={{ display: 'grid', gap: 6 }}>
                <span className="eyebrow">Sprint</span>
                <select
                  value={sprint}
                  onChange={(e) => setSprint(e.target.value)}
                  disabled={!board}
                >
                  <option value="">
                    {sprints.isLoading ? 'Loading sprints…' : 'Pick a sprint'}
                  </option>
                  {(sprints.data ?? []).map((s) => (
                    <option key={s.id} value={s.id}>
                      {s.name} - {s.state}
                    </option>
                  ))}
                </select>
              </label>

              <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 12 }}>
                <label style={{ display: 'grid', gap: 6 }}>
                  <span className="eyebrow">Review window</span>
                  <select value={sla} onChange={(e) => setSla(Number(e.target.value))}>
                    <option value={24}>24 hours</option>
                    <option value={48}>48 hours</option>
                    <option value={72}>72 hours</option>
                  </select>
                </label>
                <label style={{ display: 'grid', gap: 6 }}>
                  <span className="eyebrow">Team timezone</span>
                  <input value={tz} onChange={(e) => setTz(e.target.value)} />
                </label>
              </div>

              <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
                <button
                  className="btn btn-primary"
                  disabled={!board || !sprint || doImport.isPending}
                  onClick={() => doImport.mutate()}
                >
                  {doImport.isPending ? 'Importing…' : 'Import sprint'}
                </button>
                <button
                  className="btn"
                  disabled={doSync.isPending}
                  onClick={() => doSync.mutate()}
                >
                  {doSync.isPending ? 'Syncing…' : 'Sync now'}
                </button>
                <button
                  className="btn btn-quiet"
                  disabled={clearDemo.isPending}
                  onClick={() => clearDemo.mutate()}
                  title="Removes the seeded demo sprint, leaving only imported data"
                >
                  Clear demo data
                </button>
              </div>
            </div>
          </section>

          {error && (
            <div
              className="card"
              style={{
                padding: 16,
                marginTop: 16,
                borderColor: 'color-mix(in oklch, var(--breached) 45%, transparent)',
                fontSize: 13,
              }}
            >
              {error}
            </div>
          )}

          {report && (
            <section className="section">
              <div className="section-head">
                <h2 className="section-title">Last run - {report.sprint || 'no sprint'}</h2>
              </div>
              <div className="grid-stats">
                {[
                  ['Stories created', report.stories_created],
                  ['Stories updated', report.stories_updated],
                  ['Reviews created', report.reviews_created],
                  ['Members added', report.members_added],
                  ['Clocks started', report.clocks_started],
                  ['Reviews closed', report.reviews_completed],
                ].map(([label, value]) => (
                  <div className="card" style={{ padding: '14px 16px' }} key={String(label)}>
                    <div className="eyebrow">{label}</div>
                    <div className="mono" style={{ fontSize: 24, fontWeight: 700 }}>
                      {value}
                    </div>
                  </div>
                ))}
              </div>

              {(report.notes.length > 0 || report.skipped.length > 0) && (
                <div className="card" style={{ padding: 18, marginTop: 14 }}>
                  {report.notes.map((n) => (
                    <p key={n} style={{ fontSize: 13, color: 'var(--ink-2)', lineHeight: 1.6 }}>
                      {n}
                    </p>
                  ))}
                  {report.skipped.length > 0 && (
                    <>
                      <div className="eyebrow" style={{ marginTop: report.notes.length ? 14 : 0 }}>
                        Skipped
                      </div>
                      <ul
                        style={{
                          fontSize: 12,
                          color: 'var(--ink-4)',
                          lineHeight: 1.7,
                          paddingLeft: 18,
                          marginTop: 8,
                        }}
                      >
                        {report.skipped.map((s) => (
                          <li key={s}>{s}</li>
                        ))}
                      </ul>
                      <p style={{ fontSize: 11, color: 'var(--ink-5)', marginTop: 10, lineHeight: 1.6 }}>
                        Stories are skipped when they have no sub-task whose name
                        contains "PR Review". Rename the sub-task in Jira and sync again.
                      </p>
                    </>
                  )}
                </div>
              )}
            </section>
          )}
        </>
      )}
    </>
  );
}