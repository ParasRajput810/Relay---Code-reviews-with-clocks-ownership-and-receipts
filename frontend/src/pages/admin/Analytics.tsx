import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  Legend,
  Line,
  LineChart,
  Pie,
  PieChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { useAnalytics } from '../../lib/queries';
import { Loading } from '../../components/Primitives';
import { pct } from '../../lib/format';

const DAY_NAMES = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'];

const COLOURS: Record<string, string> = {
  pending: 'var(--paused)',
  active: 'var(--fresh)',
  completed: 'var(--completed)',
  escalated: 'var(--breached)',
  open: 'var(--warning)',
  merged: 'var(--completed)',
  not_started: 'var(--ink-5)',
  in_review: 'var(--warning)',
};

const LABELS: Record<string, string> = {
  pending: 'Not started',
  active: 'On the clock',
  completed: 'Done',
  escalated: 'Escalated',
  not_started: 'Not picked up',
  in_review: 'In review',
};
const label = (k: string) => LABELS[k] ?? k;

const tooltipStyle = {
  background: 'var(--surface)',
  border: '1px solid var(--hairline-strong)',
  borderRadius: 10,
  fontSize: 12,
};

const axis = {
  stroke: 'var(--ink-5)',
  tick: { fontSize: 11, fontFamily: 'JetBrains Mono' },
};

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
          <div className="eyebrow">Open pull requests</div>
          <div className="mono" style={{ fontSize: 26, fontWeight: 700, color: 'var(--warning)' }}>
            {data.totals.open_prs}
          </div>
          <div style={{ fontSize: 11, color: 'var(--ink-5)' }}>
            across {data.totals.repos} repo{data.totals.repos === 1 ? '' : 's'}
          </div>
        </div>
        <div className="card" style={{ padding: '16px 18px' }}>
          <div className="eyebrow">Reviews outstanding</div>
          <div className="mono" style={{ fontSize: 26, fontWeight: 700, color: 'var(--paused)' }}>
            {data.totals.reviews_outstanding}
          </div>
          <div style={{ fontSize: 11, color: 'var(--ink-5)' }}>
            of {data.totals.stories} stories
          </div>
        </div>
        <div className="card" style={{ padding: '16px 18px' }}>
          <div className="eyebrow">Past their window</div>
          <div
            className="mono"
            style={{
              fontSize: 26,
              fontWeight: 700,
              color: data.breached_now ? 'var(--breached)' : 'var(--ink)',
            }}
          >
            {data.breached_now}
          </div>
        </div>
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
          <h2 className="section-title">Pull requests by repository</h2>
          <span style={{ fontSize: 12, color: 'var(--ink-4)' }}>
            Sorted by outstanding reviews — the top row is where the sprint is stuck
          </span>
        </div>
        <div className="card" style={{ padding: 20, height: 300 }}>
          <ResponsiveContainer width="100%" height="100%">
            <BarChart data={data.by_repo} layout="vertical" margin={{ left: 20 }}>
              <CartesianGrid stroke="var(--hairline)" strokeDasharray="3 3" />
              <XAxis type="number" allowDecimals={false} {...axis} />
              <YAxis dataKey="repo" type="category" width={120} {...axis} />
              <Tooltip contentStyle={tooltipStyle} cursor={{ fill: 'var(--surface-2)' }} />
              <Legend wrapperStyle={{ fontSize: 11 }} />
              <Bar dataKey="open" name="Open PRs" stackId="pr" fill={COLOURS.open} />
              <Bar dataKey="merged" name="Merged" stackId="pr" fill={COLOURS.merged} />
            </BarChart>
          </ResponsiveContainer>
        </div>
      </section>

      <section className="section">
        <div className="section-head">
          <h2 className="section-title">Reviews outstanding by repository</h2>
        </div>
        <div className="card" style={{ padding: 20, height: 280 }}>
          <ResponsiveContainer width="100%" height="100%">
            <BarChart data={data.by_repo}>
              <CartesianGrid stroke="var(--hairline)" strokeDasharray="3 3" />
              <XAxis dataKey="repo" {...axis} />
              <YAxis allowDecimals={false} {...axis} />
              <Tooltip contentStyle={tooltipStyle} cursor={{ fill: 'var(--surface-2)' }} />
              <Legend wrapperStyle={{ fontSize: 11 }} />
              <Bar
                dataKey="reviews_outstanding"
                name="Waiting"
                fill={COLOURS.pending}
                radius={[4, 4, 0, 0]}
              />
              <Bar
                dataKey="reviews_done"
                name="Completed"
                fill={COLOURS.completed}
                radius={[4, 4, 0, 0]}
              />
            </BarChart>
          </ResponsiveContainer>
        </div>
      </section>

      <div className="grid-2" style={{ marginTop: 32 }}>
        <div>
          <div className="section-head">
            <h2 className="section-title">Every review, right now</h2>
          </div>
          <div className="card" style={{ padding: 20, height: 280 }}>
            <ResponsiveContainer width="100%" height="100%">
              <PieChart>
                <Pie
                  data={Object.entries(data.review_states)
                    .filter(([, n]) => n > 0)
                    .map(([name, value]) => ({ name, value }))}
                  dataKey="value"
                  nameKey="name"
                  innerRadius={55}
                  outerRadius={95}
                  paddingAngle={3}
                >
                  {Object.entries(data.review_states)
                    .filter(([, n]) => n > 0)
                    .map(([name]) => (
                      <Cell key={name} fill={COLOURS[name]} stroke="var(--surface)" />
                    ))}
                </Pie>
                <Tooltip
                  contentStyle={tooltipStyle}
                  formatter={(v: number, n: string) => [v, label(n)]}
                />
                <Legend wrapperStyle={{ fontSize: 11 }} formatter={label} />
              </PieChart>
            </ResponsiveContainer>
          </div>
        </div>

        <div>
          <div className="section-head">
            <h2 className="section-title">Stories in this sprint</h2>
          </div>
          <div className="card" style={{ padding: 20, height: 280 }}>
            <ResponsiveContainer width="100%" height="100%">
              <PieChart>
                <Pie
                  data={Object.entries(data.story_states)
                    .filter(([, n]) => n > 0)
                    .map(([name, value]) => ({ name, value }))}
                  dataKey="value"
                  nameKey="name"
                  innerRadius={55}
                  outerRadius={95}
                  paddingAngle={3}
                >
                  {Object.entries(data.story_states)
                    .filter(([, n]) => n > 0)
                    .map(([name]) => (
                      <Cell key={name} fill={COLOURS[name]} stroke="var(--surface)" />
                    ))}
                </Pie>
                <Tooltip
                  contentStyle={tooltipStyle}
                  formatter={(v: number, n: string) => [v, label(n)]}
                />
                <Legend wrapperStyle={{ fontSize: 11 }} formatter={label} />
              </PieChart>
            </ResponsiveContainer>
          </div>
        </div>
      </div>

      <section className="section">
        <div className="section-head">
          <h2 className="section-title">Story progress across sprints</h2>
          <span style={{ fontSize: 12, color: 'var(--ink-4)' }}>
            A growing grey band means work is being committed but not reviewed
          </span>
        </div>
        <div className="card" style={{ padding: 20, height: 300 }}>
          <ResponsiveContainer width="100%" height="100%">
            <BarChart data={data.progress}>
              <CartesianGrid stroke="var(--hairline)" strokeDasharray="3 3" />
              <XAxis dataKey="sprint" {...axis} />
              <YAxis allowDecimals={false} {...axis} />
              <Tooltip contentStyle={tooltipStyle} cursor={{ fill: 'var(--surface-2)' }} />
              <Legend wrapperStyle={{ fontSize: 11 }} />
              <Bar dataKey="completed" name="Reviewed" stackId="s" fill={COLOURS.completed} />
              <Bar dataKey="in_review" name="In review" stackId="s" fill={COLOURS.in_review} />
              <Bar
                dataKey="not_started"
                name="Not picked up"
                stackId="s"
                fill={COLOURS.not_started}
                radius={[4, 4, 0, 0]}
              />
            </BarChart>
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