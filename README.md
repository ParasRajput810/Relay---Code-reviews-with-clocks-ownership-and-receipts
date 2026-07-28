# Relay

PR review SLA tracking, scoring and standings for teams running Jira sprints.

Reviews get a clock. Missed windows move the review on rather than letting the
story stall. Completed reviews earn points from a formula anyone can audit.

There is no demo data and no seeding - everything in Relay came from your Jira
board and your Bitbucket workspace.

---

## Run it

```bash
make up            # production stack on :8080
make up ENV=dev    # same stack + hot reload, API on :8000
```

`make up` writes a `.env` with a generated `SECRET_KEY` if you have not made
one. Fill in the credentials below, then run it again.

## Configure

Nine settings. Everything else is derived, or is a per-sprint policy you set in
the admin UI.

| Setting | Where to get it |
|---|---|
| `PUBLIC_URL` | Where Relay is reachable. The OAuth callback and CORS derive from this. |
| `SECRET_KEY` | `make secret` |
| `ATLASSIAN_CLIENT_ID` / `_SECRET` | developer.atlassian.com → your app → Settings |
| `BITBUCKET_WORKSPACE` | From `bitbucket.org/<workspace>/<repo>` |
| `BITBUCKET_USERNAME` | Your Bitbucket **username**, not your email |
| `BITBUCKET_APP_PASSWORD` | Bitbucket → Personal settings → App passwords |
| `TEAMS_WEBHOOK_URL` | Optional. Notifications are skipped when empty. |
| `JIRA_WRITEBACK` | `false` until you want Relay changing Jira assignees. |

**Atlassian app setup:** OAuth 2.0 (3LO), **Resource-level** access. Scopes:
`read:me`, `read:jira-user`, `read:jira-work`, `write:jira-work`,
`offline_access`. Callback URL must be exactly `<PUBLIC_URL>/api/v1/auth/callback`.

**Bitbucket app password scopes:** Repositories Read, Pull requests Read.

Consent is requested once. Atlassian reuses the grant on later sign-ins.

## First run

1. Open Relay → **Continue with Atlassian**. The first person in becomes admin.
2. **Admin → Jira** → pick board → pick sprint → **Import sprint**.
3. The import report shows what was created, and what was skipped and why.

To make someone else an admin:

```bash
make admin EMAIL=them@company.com
```

---

## How work reaches Relay

Polling, not webhooks. Webhooks need an internet-reachable host; polling reads
the same truth from Jira and Bitbucket and drives the same code, so local and
production behave identically.

Every two minutes Relay:

- re-reads the active sprint's stories and `PR Review` sub-tasks
- matches Bitbucket pull requests to stories by Jira key
- starts clocks for reviews whose PR now exists
- closes reviews Jira says are done, and scores them

All of it is idempotent.

**Two conventions matter:**

- The Jira key must appear in the **branch name, PR title, or description**.
  `feature/PAY-412-ledgers` matches `PAY-412`. No key, no link, no clock.
- Review sub-tasks must contain **"PR Review"**. `PR Review - 1`, `PR review 2`,
  `pr-review-1` all parse. A bare `PR Review` counts as slot 1.

A raised pull request counts as evidence implementation is done, so the clock
starts even if nobody ticked the Implementation sub-task.

---

## The SLA clock

- Window is per sprint: **24, 48 or 72 hours**.
- Runs continuously through **weekday nights**.
- **Freezes** outside working days and on the sprint's holiday list.
- Day boundaries use the **team's timezone**.
- A paused clock **cannot breach** - the sweeper skips non-working moments.

A PR raised Friday 3pm on a 24-hour SLA is due **Monday 3pm**.

Timer states are proportional, not absolute: `fresh` above 50% remaining,
`warning` 50–15%, `critical` below 15%. Twelve hours left is `fresh` on a
72-hour window and `warning` on a 24-hour one.

---

## Scoring

Every completed review shows an itemised receipt.

| Factor | Weight |
|---|---|
| Speed - window unspent, in counted SLA hours | 35% |
| On time - flat bonus inside the window | 25% |
| Depth - comments and change requests, scaled to diff size | 40% |

| Multiplier | Range |
|---|---|
| PR size, log-scaled from lines and files | 0.70× – 2.20× |
| Review slot - 1 is the deep pass, 2 the confirmation | 1.00× / 0.60× |
| Non-trivial PR approved with no remarks | 0.50× |

Rescue **+40**, breach **−20**.

Depth outweighs speed deliberately. Weighted the other way, the optimal
strategy is to approve everything on sight. A late-but-thorough review still
scores positively; zeroing it would just convert breaches into abandonments.

---

## Reassignment

On breach the review moves to a weighted-random member of the same sprint,
excluding the author, anyone who has already held it, anyone who has already
breached it, and anyone at capacity. Selection favours whoever has fewest open
reviews.

If capacity is the only thing blocking everybody, the limit is relaxed - an
overloaded reviewer beats a silently stalled story. After `max_hops` the review
stops circulating and lands in the admin escalation queue.

## Tone

Breach notices are **private**, factual, and go to two people: the reviewer who
had it and the PR author. Public surfaces carry celebrations only. There is no
"slowest reviewer" award.

This is structural, not editorial: `teams.send_channel()` raises if handed a
template marked private.

---

## Architecture

```
backend/app/
├── core/           config (9 settings), security, RBAC, logging
├── db/mongo.py     connection; Beanie builds indexes at startup
├── models/         documents - reviews embedded in stories
├── api/v1/         auth · me · reviews · stories · sprints · admin · jira
├── services/
│   ├── sla_clock   working-time arithmetic
│   ├── scoring     weighted score + receipt
│   ├── assignment  weighted selection + escalation
│   ├── review_engine  lifecycle
│   ├── jira_sync   import, PR linking, reconciliation
│   ├── leaderboard · recap · presenter · notifier
├── workers/        SLA sweep + Jira poll
└── cli.py          tick · sync · admin
```

Reviews are embedded in their story: a review is never read without its story,
so the whole board is one query and a breach-plus-reassignment is one atomic
write. No migrations - Mongo indexes are declared on the documents and created
at boot.

All SLA maths is server-side. The browser renders a snapshot and ticks a local
copy between polls, but never decides state.

## Commands

```bash
make up [ENV=dev]   make down        make destroy
make logs SERVICE=backend            make ps
make sync           make tick        make admin EMAIL=…
make mongo          make backup      make test
make secret
```

## Testing

```bash
make test
```

47 tests: weekend and holiday arithmetic, timezone-dependent day boundaries,
proportional timer states, anti-farming, reassignment exclusions, escalation,
and the full lifecycle including single-review stories.
