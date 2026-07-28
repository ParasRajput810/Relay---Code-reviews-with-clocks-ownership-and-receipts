/**
 * One button. Identity comes from the same place the work does, so there is
 * nothing to remember and no password to reset.
 *
 * Consent is asked for once. Atlassian reuses the existing grant on every
 * later sign-in, so returning users go straight through.
 */
export default function Login() {
  return (
    <div className="login">
      <div className="login-card rise">
        <span className="login-mark" aria-hidden>
          R
        </span>

        <div>
          <h1 className="login-title">Relay</h1>
          <p className="login-line" style={{ margin: '10px auto 0' }}>
            Pull request reviews, on a clock. See what is waiting on you, what it
            is worth, and where you stand.
          </p>
        </div>

        <a className="login-btn" href="/api/v1/auth/login">
          Continue with Atlassian
        </a>

        <div className="login-states" aria-hidden>
          {[
            ['Fresh', 'var(--fresh)'],
            ['Warning', 'var(--warning)'],
            ['Critical', 'var(--critical)'],
            ['Paused', 'var(--paused)'],
          ].map(([label, colour]) => (
            <span
              key={label}
              className="ct-chip"
              style={{
                background: `color-mix(in oklch, ${colour} 12%, var(--surface))`,
                borderColor: `color-mix(in oklch, ${colour} 30%, transparent)`,
                fontSize: 10,
              }}
            >
              <i className="ct-dot sm" style={{ background: colour }} />
              <span style={{ color: colour }}>{label}</span>
            </span>
          ))}
        </div>

        <p className="login-foot">
          Uses your existing Jira account. Nothing new to sign up for.
        </p>
      </div>
    </div>
  );
}
