import {
  CartesianGrid,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { useAnalytics } from '../../lib/queries';
import { Loading } from '../../components/Primitives';
import { pct } from '../../lib/format';

const DAY_NAMES = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'];

export default function Analytics() {
  const { data, isLoading } = useAnalytics();
  if (isLoading || !data) return <Loading rows={3} height={160} />;

  const max = Math.max(1, ...Object.values(data.heatmap));

  return (
    <>
      <div className="page-head">
        <div>
          <h1 className="page-title">Team analytics</h1>
          <p className="page-sub">
            Where reviews are slowing down, and whether it is getting better.
          </p>
        </div>
      </div>

      <div className="grid-stats">
        <div className="card" style={{ padding: '16px 18px' }}>
          <div className="eyebrow">Median review time</div>
          <div className="mono" style={{ fontSize: 26, fontWeight: 700 }}>
            {data.current.median_review_hours ?? '-'}h
          </div>
        </div>
        <div className="card" style={{ padding: '16px 18px' }}>
          <div className="eyebrow">On-time rate</div>
          <div className="mono" style={{ fontSize: 26, fontWeight: 700, color: 'var(--completed)' }}>
            {pct(data.current.sla_hit_rate)}
          </div>
        </div>
        <div className="card" style={{ padding: '16px 18px' }}>
          <div className="eyebrow">Missed windows</div>
          <div className="mono" style={{ fontSize: 26, fontWeight: 700, color: 'var(--breached)' }}>
            {data.current.breaches}
          </div>
        </div>
        <div className="card" style={{ padding: '16px 18px' }}>
          <div className="eyebrow">Rescues</div>
          <div className="mono" style={{ fontSize: 26, fontWeight: 700, color: 'var(--rescued)' }}>
            {data.current.rescues}
          </div>
        </div>
      </div>

      <section className="section">
        <div className="section-head">
          <h2 className="section-title">Review time across sprints</h2>
        </div>
        <div className="card" style={{ padding: 20, height: 280 }}>
          <ResponsiveContainer width="100%" height="100%">
            <LineChart data={data.trend}>
              <CartesianGrid stroke="var(--hairline)" strokeDasharray="3 3" />
              <XAxis
                dataKey="sprint"
                stroke="var(--ink-5)"
                tick={{ fontSize: 11, fontFamily: 'JetBrains Mono' }}
              />
              <YAxis
                stroke="var(--ink-5)"
                tick={{ fontSize: 11, fontFamily: 'JetBrains Mono' }}
                unit="h"
              />
              <Tooltip
                contentStyle={{
                  background: 'var(--surface)',
                  border: '1px solid var(--hairline-strong)',
                  borderRadius: 10,
                  fontSize: 12,
                }}
              />
              <Line
                type="monotone"
                dataKey="median_review_hours"
                name="Median hours"
                stroke="var(--brand)"
                strokeWidth={2.5}
                dot={{ r: 3 }}
              />
            </LineChart>
          </ResponsiveContainer>
        </div>
      </section>

      <section className="section">
        <div className="section-head">
          <h2 className="section-title">When windows close</h2>
          <span style={{ fontSize: 12, color: 'var(--ink-4)' }}>
            Non-working days are left out entirely - a blank Saturday would imply the
            team is doing well on Saturdays rather than that Saturday does not count.
          </span>
        </div>
        <div className="card" style={{ padding: 20 }}>
          <div className="heatmap">
            {data.working_days.map((day) => (
              <div className="heat-col" key={day}>
                <span
                  style={{
                    fontSize: 10,
                    color: 'var(--ink-5)',
                    fontWeight: 700,
                    marginBottom: 3,
                  }}
                >
                  {DAY_NAMES[day]}
                </span>
                {Array.from({ length: 24 }).map((_, hour) => {
                  const n = data.heatmap[`${day}:${hour}`] ?? 0;
                  return (
                    <span
                      key={hour}
                      className="heat-cell"
                      title={`${DAY_NAMES[day]} ${hour}:00 - ${n} missed`}
                      style={
                        n
                          ? {
                              background: `color-mix(in oklch, var(--breached) ${
                                20 + (n / max) * 80
                              }%, var(--surface-2))`,
                            }
                          : undefined
                      }
                    />
                  );
                })}
              </div>
            ))}
          </div>
        </div>
      </section>

      <section className="section">
        <div className="section-head">
          <h2 className="section-title">Where reviews sit longest</h2>
        </div>
        <div className="card" style={{ padding: '18px 12px 6px' }}>
          <table className="table">
            <thead>
              <tr>
                <th>Reviewer</th>
                <th style={{ textAlign: 'right' }}>Completed</th>
                <th style={{ textAlign: 'right' }}>On time</th>
              </tr>
            </thead>
            <tbody>
              {data.bottlenecks.map((b, i) => (
                <tr key={i}>
                  <td>
                    <b>{b.user.display_name}</b>
                  </td>
                  <td className="mono" style={{ textAlign: 'right' }}>
                    {b.reviews_completed}
                  </td>
                  <td
                    className="mono"
                    style={{
                      textAlign: 'right',
                      color: b.sla_hit_rate < 0.6 ? 'var(--critical)' : 'var(--ink-2)',
                    }}
                  >
                    {pct(b.sla_hit_rate)}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <p style={{ fontSize: 11, color: 'var(--ink-5)', marginTop: 12, lineHeight: 1.6 }}>
          This view is admin-only and deliberately not shown on any shared screen.
          It is for spotting someone who is overloaded, not for ranking people
          downward.
        </p>
      </section>
    </>
  );
}
