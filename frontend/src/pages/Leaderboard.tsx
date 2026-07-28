import { useState } from 'react';
import { useLeaderboard, useSession } from '../lib/queries';
import { Avatar, BadgeToken, EmptyState, Loading } from '../components/Primitives';
import { pct } from '../lib/format';
import type { LeaderboardRow } from '../lib/types';

type SortKey = 'points' | 'reviews_completed' | 'sla_hit_rate' | 'avg_speed_ratio' | 'rescues';

const COLUMNS: { key: SortKey; label: string; render: (r: LeaderboardRow) => string }[] = [
  { key: 'points', label: 'Points', render: (r) => String(r.points) },
  { key: 'reviews_completed', label: 'Reviews', render: (r) => String(r.reviews_completed) },
  { key: 'sla_hit_rate', label: 'On time', render: (r) => pct(r.sla_hit_rate) },
  { key: 'avg_speed_ratio', label: 'Window left', render: (r) => pct(r.avg_speed_ratio) },
];

function Movement({ n }: { n: number }) {
  if (n === 0) return <span className="lb-move flat">-</span>;
  return (
    <span className={`lb-move ${n > 0 ? 'up' : 'down'}`}>
      {n > 0 ? '▲' : '▼'}
      {Math.abs(n)}
    </span>
  );
}

export default function Leaderboard() {
  const { data, isLoading } = useLeaderboard();
  const { data: me } = useSession();
  const [sort, setSort] = useState<SortKey>('points');

  const rows = [...(data?.rows ?? [])].sort((a, b) => b[sort] - a[sort]);
  const podium = [...(data?.rows ?? [])].sort((a, b) => a.rank - b.rank).slice(0, 3);

  return (
    <>
      <div className="page-head">
        <div>
          <h1 className="page-title">Standings</h1>
          <p className="page-sub">
            {data?.sprint_name} · live. Points come from speed, depth, PR size and
            which review slot it was - sort by whichever column you are winning.
          </p>
        </div>
      </div>

      {isLoading && <Loading rows={5} height={56} />}

      {!isLoading && rows.length === 0 && (
        <EmptyState
          title="No scores yet"
          body="The board fills up as reviews land. First one completed sets the pace."
        />
      )}

      {podium.length === 3 && (
        <div className="podium" style={{ marginBottom: 30 }}>
          {[podium[1], podium[0], podium[2]].map((row, i) => {
            const place = i === 1 ? 1 : i === 0 ? 2 : 3;
            const tone =
              place === 1 ? 'var(--gold)' : place === 2 ? 'var(--silver)' : 'var(--bronze)';
            return (
              <div className={`podium-slot p${place}`} key={row.user.id}>
                <span className="podium-place" style={{ color: tone }}>
                  {place === 1 ? 'CHAMPION' : `#${place}`}
                </span>
                <Avatar user={row.user} size={place === 1 ? 60 : 46} />
                <div style={{ fontWeight: 800, fontSize: 14 }}>{row.user.display_name}</div>
                <div className="podium-points" style={{ color: tone }}>
                  {row.points}
                </div>
                <div style={{ fontSize: 11, color: 'var(--ink-5)' }}>
                  {row.reviews_completed} reviews · {pct(row.sla_hit_rate)} on time
                </div>
              </div>
            );
          })}
        </div>
      )}

      <div className="card" style={{ padding: '18px 8px 8px' }}>
        <div className="lb-head">
          <span />
          <span />
          {COLUMNS.map((c) => (
            <button
              key={c.key}
              className={sort === c.key ? 'active' : ''}
              onClick={() => setSort(c.key)}
            >
              {c.label}
            </button>
          ))}
          <span />
        </div>

        {rows.map((row) => (
          <div
            className={`lb-row${row.user.id === me?.id ? ' me' : ''}`}
            key={row.user.id}
          >
            <span
              className={`lb-rank${row.rank <= 3 ? ` top${row.rank}` : ''}`}
            >
              {row.rank}
            </span>

            <span className="lb-who">
              <Avatar user={row.user} size={32} />
              <span style={{ minWidth: 0 }}>
                <span className="lb-name">{row.user.display_name}</span>
                {row.badges.length > 0 && (
                  <span style={{ display: 'flex', gap: 4, marginTop: 3 }}>
                    {row.badges.slice(0, 3).map((b) => (
                      <BadgeToken key={b} name={b.replace(/_/g, ' ')} tier="silver" />
                    ))}
                  </span>
                )}
              </span>
            </span>

            {COLUMNS.map((c) => (
              <span
                className="lb-stat"
                key={c.key}
                style={{ color: c.key === sort ? 'var(--brand)' : undefined }}
              >
                {c.render(row)}
                <small>{c.label}</small>
              </span>
            ))}

            <Movement n={row.movement} />
          </div>
        ))}
      </div>
    </>
  );
}
