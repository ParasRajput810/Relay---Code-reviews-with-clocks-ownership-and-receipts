import { useRecap } from '../lib/queries';
import { Avatar, EmptyState, Loading } from '../components/Primitives';
import { StoryCard } from '../components/StoryCard';
import { pct } from '../lib/format';

function Delta({ now, before, invert }: { now: number | null; before: number | null; invert?: boolean }) {
  if (now == null || before == null) return null;
  const diff = now - before;
  if (Math.abs(diff) < 0.01) return <span className="lb-move flat">no change</span>;
  const good = invert ? diff < 0 : diff > 0;
  return (
    <span className={`lb-move ${good ? 'up' : 'down'}`}>
      {diff > 0 ? '▲' : '▼'} {Math.abs(diff).toFixed(1)}
    </span>
  );
}

export default function SprintRecap() {
  const { data, isLoading } = useRecap();

  if (isLoading) return <Loading rows={3} height={140} />;
  if (!data) return <EmptyState title="No recap yet" body="A recap appears once a sprint has reviews in it." />;

  const { champion, podium, awards, team_stats, comparison, carried_over } = data;

  return (
    <>
      <div className="page-head">
        <div>
          <div className="eyebrow">Sprint recap</div>
          <h1 className="page-title" style={{ marginTop: 5 }}>
            {data.sprint.name}
          </h1>
        </div>
      </div>

      {champion && (
        <div
          className="card rise"
          style={{
            padding: '38px 28px',
            display: 'grid',
            justifyItems: 'center',
            gap: 12,
            textAlign: 'center',
            borderColor: 'color-mix(in oklch, var(--gold) 40%, transparent)',
            background:
              'linear-gradient(180deg, color-mix(in oklch, var(--gold) 9%, var(--surface)), var(--surface))',
          }}
        >
          <div className="eyebrow" style={{ color: 'var(--gold)' }}>
            Champion
          </div>
          <Avatar user={champion.user} size={76} />
          <div style={{ fontSize: 26, fontWeight: 800, letterSpacing: '-0.5px' }}>
            {champion.user.display_name}
          </div>
          <div className="mono" style={{ fontSize: 38, fontWeight: 700, color: 'var(--gold)' }}>
            {champion.points}
          </div>
          <div style={{ fontSize: 12, color: 'var(--ink-4)' }}>
            {champion.reviews_completed} reviews · {pct(champion.sla_hit_rate)} on time
            {champion.rescues > 0 && ` · ${champion.rescues} rescued`}
          </div>
        </div>
      )}

      {podium.length === 3 && (
        <div className="podium" style={{ marginTop: 22 }}>
          {[podium[1], podium[0], podium[2]].map((row, i) => {
            const place = i === 1 ? 1 : i === 0 ? 2 : 3;
            const tone = place === 1 ? 'var(--gold)' : place === 2 ? 'var(--silver)' : 'var(--bronze)';
            return (
              <div className={`podium-slot p${place}`} key={row.user.id}>
                <span className="podium-place" style={{ color: tone }}>
                  #{place}
                </span>
                <Avatar user={row.user} size={44} />
                <div style={{ fontWeight: 700, fontSize: 13 }}>{row.user.display_name}</div>
                <div className="podium-points" style={{ color: tone, fontSize: 20 }}>
                  {row.points}
                </div>
              </div>
            );
          })}
        </div>
      )}

      <section className="section">
        <div className="section-head">
          <h2 className="section-title">Awards</h2>
        </div>
        <div className="awards">
          {awards.map((a) => (
            <div className="award" key={a.code}>
              <span className="award-title">{a.title}</span>
              <span className="award-who">
                <Avatar user={a.user} size={30} />
                {a.user?.display_name ?? 'Nobody this time'}
              </span>
              {a.detail && <span className="award-detail">{a.detail}</span>}
            </div>
          ))}
        </div>
      </section>

      <section className="section">
        <div className="section-head">
          <h2 className="section-title">The team</h2>
          {comparison.previous_sprint && (
            <span style={{ fontSize: 12, color: 'var(--ink-4)' }}>
              vs {String(comparison.previous_sprint)}
            </span>
          )}
        </div>
        <div className="grid-stats">
          <div className="card" style={{ padding: '16px 18px' }}>
            <div className="eyebrow">Reviews completed</div>
            <div className="mono" style={{ fontSize: 26, fontWeight: 700 }}>
              {team_stats.reviews_completed}
            </div>
            <Delta
              now={comparison.reviews_completed?.now ?? null}
              before={comparison.reviews_completed?.before ?? null}
            />
          </div>
          <div className="card" style={{ padding: '16px 18px' }}>
            <div className="eyebrow">Median review time</div>
            <div className="mono" style={{ fontSize: 26, fontWeight: 700 }}>
              {team_stats.median_review_hours ?? '-'}h
            </div>
            <Delta
              now={comparison.median_review_hours?.now ?? null}
              before={comparison.median_review_hours?.before ?? null}
              invert
            />
          </div>
          <div className="card" style={{ padding: '16px 18px' }}>
            <div className="eyebrow">On-time rate</div>
            <div className="mono" style={{ fontSize: 26, fontWeight: 700, color: 'var(--completed)' }}>
              {pct(team_stats.sla_hit_rate)}
            </div>
          </div>
          <div className="card" style={{ padding: '16px 18px' }}>
            <div className="eyebrow">Rescues</div>
            <div className="mono" style={{ fontSize: 26, fontWeight: 700, color: 'var(--rescued)' }}>
              {team_stats.rescues}
            </div>
          </div>
        </div>
      </section>

      {carried_over.length > 0 && (
        <section className="section">
          <div className="section-head">
            <h2 className="section-title">Still in flight</h2>
            <span style={{ fontSize: 12, color: 'var(--ink-4)' }}>
              Raised in this sprint, finishing in the next. Points land here, where the
              work was committed.
            </span>
          </div>
          <div className="grid-cards">
            {carried_over.map((s) => (
              <StoryCard key={s.id} story={s} />
            ))}
          </div>
        </section>
      )}
    </>
  );
}
