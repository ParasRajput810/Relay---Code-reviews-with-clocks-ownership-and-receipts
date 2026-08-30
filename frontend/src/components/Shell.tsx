import { NavLink, useLocation } from 'react-router-dom';
import type { SessionUser } from '../lib/types';
import { useCurrentSprint, useMyStats } from '../lib/queries';
import { Avatar } from './Primitives';
import { api } from '../lib/api';

// Everyone sees these.
const NAV = [
  { to: '/', label: 'My reviews', end: true },
  { to: '/my-work', label: 'My work' },
  { to: '/my-stories', label: 'My stories' },
  { to: '/board', label: 'Sprint board' },
  { to: '/escalations', label: 'Escalations' },
  { to: '/activity', label: 'Activity' },
];

// Admin-only. Standings and analytics are management views: on a small team
// a permanent public ranking reads as surveillance rather than a game.
const ADMIN_NAV = [
  { to: '/leaderboard', label: 'Standings' },
  { to: '/admin/jira', label: 'Jira' },
  { to: '/admin/sprints', label: 'Sprints' },
  { to: '/admin/people', label: 'People' },
  { to: '/admin/roster', label: 'Roster' },
  { to: '/admin/analytics', label: 'Analytics' },
  { to: '/admin/config', label: 'Settings' },
];

export function Shell({
  user,
  children,
}: {
  user: SessionUser;
  children: React.ReactNode;
}) {
  const { data: sprint } = useCurrentSprint();
  const { data: stats } = useMyStats();
  const { pathname } = useLocation();
  const admin = user.role === 'admin';

  return (
    <div className="shell">
      <header className="topbar">
        <div className="topbar-inner">
          <div className="brand">
            <span className="brand-mark" aria-hidden>
              R
            </span>
            <span className="brand-word">Relay</span>
          </div>

          <nav className="nav">
            {NAV.map((item) => (
              <NavLink
                key={item.to}
                to={item.to}
                end={item.end}
                className={({ isActive }) => `nav-link${isActive ? ' active' : ''}`}
              >
                {item.label}
              </NavLink>
            ))}
            {admin && (
              <span className="nav-divider" aria-hidden />
            )}
            {admin &&
              ADMIN_NAV.map((item) => (
                <NavLink
                  key={item.to}
                  to={item.to}
                  className={({ isActive }) => `nav-link admin${isActive ? ' active' : ''}`}
                >
                  {item.label}
                </NavLink>
              ))}
          </nav>

          <div className="topbar-right">
            {sprint?.is_paused && (
              <span
                className="rank-pill mono"
                style={{
                  background: 'color-mix(in oklch, var(--paused) 16%, var(--surface))',
                  borderColor: 'var(--paused)',
                  color: 'var(--paused)',
                }}
                title={sprint.pause_reason || 'Clocks are paused'}
              >
                PAUSED
              </span>
            )}
            {sprint && (
              <span className="sprint-pill mono" title={`${sprint.sla_hours}h SLA · ${sprint.timezone}`}>
                {sprint.name}
              </span>
            )}
            {stats?.rank && (
              <span className="rank-pill mono" title="Your current rank">
                #{stats.rank}
              </span>
            )}
            <button
              className="who"
              onClick={async () => {
                await api.post('/auth/logout');
                window.location.href = '/login';
              }}
              title="Sign out"
            >
              <Avatar user={{ id: user.id, display_name: user.display_name, avatar_url: user.avatar_url }} size={30} />
            </button>
          </div>
        </div>
      </header>

      <main className="page" key={pathname}>
        {children}
      </main>
    </div>
  );
}