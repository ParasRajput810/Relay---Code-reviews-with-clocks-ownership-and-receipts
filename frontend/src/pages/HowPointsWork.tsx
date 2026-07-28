import { useConfig, useCurrentSprint } from '../lib/queries';

/**
 * A leaderboard nobody can audit is one people assume is rigged. This page
 * is the audit: the actual weights, in the same words the receipt uses.
 */

const FACTORS = [
  {
    name: 'Speed',
    weight: '35%',
    body: 'How much of the window was still unspent when the review landed. Measured against the SLA, so a 72-hour window is not automatically easier than a 24-hour one.',
  },
  {
    name: 'On time',
    weight: '25%',
    body: 'A flat bonus for finishing inside the window. Miss it and this goes to zero - but a late review still scores on the other factors, because finishing is always better than abandoning.',
  },
  {
    name: 'Depth',
    weight: '40%',
    body: 'Comments and change requests, scaled to the size of the diff. Weighted highest on purpose: if speed paid best, the winning strategy would be to approve everything on sight.',
  },
];

const MULTIPLIERS = [
  {
    name: 'PR size',
    range: '0.70× – 2.20×',
    body: 'From lines changed and files touched, on a log scale. A 900-line review is worth substantially more than a typo fix, without being worth ten of them.',
  },
  {
    name: 'Review slot',
    range: '1.00× / 0.60×',
    body: 'PR Review 1 is the deep first pass and catches most issues. PR Review 2 is a lighter confirmation and is weighted accordingly.',
  },
  {
    name: 'Approved with no comments',
    range: '0.50×',
    body: 'A pull request over 50 lines waved through without a single remark keeps half credit. This is the rubber-stamp gate.',
  },
];

export default function HowPointsWork() {
  const { data: config } = useConfig();
  const { data: sprint } = useCurrentSprint();

  return (
    <>
      <div className="page-head">
        <div>
          <h1 className="page-title">How points work</h1>
          <p className="page-sub">
            Every completed review shows its own breakdown. This is the rule set
            those breakdowns follow.
          </p>
        </div>
      </div>

      <div className="card" style={{ padding: 22, marginBottom: 24 }}>
        <div className="eyebrow">The clock</div>
        <p style={{ fontSize: 14, lineHeight: 1.7, marginTop: 10, color: 'var(--ink-2)' }}>
          Your window is <b className="mono">{sprint?.sla_hours ?? 24} hours</b>, counted
          in working days only. The clock runs straight through weekday nights - a
          review raised at 9pm keeps burning. It <b>freezes</b> at the end of the last
          working day and resumes on the next working morning, so a Friday afternoon
          pull request is not due until Monday. Public holidays on the sprint calendar
          are skipped the same way.
        </p>
        <p style={{ fontSize: 13, lineHeight: 1.7, marginTop: 12, color: 'var(--ink-4)' }}>
          If you do review something over a weekend, the completion counts in full.
          Only the speed calculation ignores the weekend hours, so volunteering on a
          Sunday can never work against you.
        </p>
      </div>

      <section className="section" style={{ marginTop: 0 }}>
        <div className="section-head">
          <h2 className="section-title">What earns points</h2>
        </div>
        <div className="grid-cards">
          {FACTORS.map((f) => (
            <div className="card" style={{ padding: 18 }} key={f.name}>
              <div style={{ display: 'flex', justifyContent: 'space-between', gap: 12 }}>
                <span style={{ fontWeight: 800, fontSize: 15 }}>{f.name}</span>
                <span className="mono" style={{ color: 'var(--brand)', fontWeight: 700 }}>
                  {f.weight}
                </span>
              </div>
              <p style={{ fontSize: 13, color: 'var(--ink-4)', lineHeight: 1.6, marginTop: 8 }}>
                {f.body}
              </p>
            </div>
          ))}
        </div>
      </section>

      <section className="section">
        <div className="section-head">
          <h2 className="section-title">What scales them</h2>
        </div>
        <div className="grid-cards">
          {MULTIPLIERS.map((m) => (
            <div className="card" style={{ padding: 18 }} key={m.name}>
              <div style={{ display: 'flex', justifyContent: 'space-between', gap: 12 }}>
                <span style={{ fontWeight: 800, fontSize: 15 }}>{m.name}</span>
                <span className="mono" style={{ color: 'var(--rescued)', fontWeight: 700 }}>
                  {m.range}
                </span>
              </div>
              <p style={{ fontSize: 13, color: 'var(--ink-4)', lineHeight: 1.6, marginTop: 8 }}>
                {m.body}
              </p>
            </div>
          ))}
        </div>
      </section>

      <section className="section">
        <div className="section-head">
          <h2 className="section-title">Bonuses</h2>
        </div>
        <div className="card" style={{ padding: 18 }}>
          <p style={{ fontSize: 13, lineHeight: 1.7, color: 'var(--ink-2)' }}>
            <b style={{ color: 'var(--rescued)' }}>Rescue · +{config?.scoring_weights.rescue_bonus ?? 40}</b>
            <br />
            Picking up a review that someone else let lapse. Somebody has to clear the
            backlog, and the person who does should be the one the board notices.
          </p>
          <p style={{ fontSize: 13, lineHeight: 1.7, color: 'var(--ink-2)', marginTop: 14 }}>
            <b style={{ color: 'var(--breached)' }}>Breach · −{config?.scoring_weights.breach_penalty ?? 20}</b>
            <br />
            Deducted from whoever held the review when the window closed. It is a
            deduction, not a zero - and it is never announced publicly.
          </p>
        </div>
      </section>

      <p style={{ fontSize: 12, color: 'var(--ink-5)', marginTop: 26, lineHeight: 1.6 }}>
        Your sprint admin can adjust every weight above. Changes apply to reviews
        scored from that point on; nothing already earned is recalculated.
      </p>
    </>
  );
}
