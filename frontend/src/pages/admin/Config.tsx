import { useState } from 'react';
import { useConfig, useUpdateConfig } from '../../lib/queries';
import { api } from '../../lib/api';
import { useQueryClient } from '@tanstack/react-query';
import { Loading } from '../../components/Primitives';
import { WebhookSettings } from '../../components/WebhookSettings';

const DAYS = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'];
const SLA_OPTIONS = [24, 48, 72];

const WEIGHT_LABELS: Record<string, string> = {
  speed: 'Speed weight',
  on_time: 'On-time weight',
  depth: 'Depth weight',
  slot_weight_review_1: 'PR Review 1 multiplier (equal by default)',
  slot_weight_review_2: 'PR Review 2 multiplier (equal by default)',
  rescue_bonus: 'Rescue bonus',
  breach_penalty: 'Breach deduction',
  empty_approval_multiplier: 'Empty-approval multiplier',
};

export default function Config() {
  const { data, isLoading } = useConfig();
  const update = useUpdateConfig();
  const qc = useQueryClient();
  const [holiday, setHoliday] = useState('');
  const [label, setLabel] = useState('');

  if (isLoading || !data) return <Loading rows={3} height={120} />;

  const toggleDay = (day: number) => {
    const next = data.working_days.includes(day)
      ? data.working_days.filter((d) => d !== day)
      : [...data.working_days, day].sort();
    if (next.length) update.mutate({ working_days: next });
  };

  return (
    <>
      <div className="page-head">
        <div>
          <h1 className="page-title">Sprint settings</h1>
          <p className="page-sub">
            Changes apply to reviews scored from here on. Nothing already earned is
            recalculated.
          </p>
        </div>
      </div>

      <div className="card" style={{ padding: 22 }}>
        <div className="eyebrow">Review window</div>
        <div style={{ display: 'flex', gap: 8, marginTop: 12 }}>
          {SLA_OPTIONS.map((h) => (
            <button
              key={h}
              className={`btn${data.sla_hours === h ? ' btn-primary' : ''}`}
              onClick={() => update.mutate({ sla_hours: h })}
            >
              {h} hours
            </button>
          ))}
        </div>
        <p style={{ fontSize: 12, color: 'var(--ink-4)', marginTop: 12, lineHeight: 1.6 }}>
          Counted in working hours. The clock runs through weekday nights and freezes
          outside working days.
        </p>
      </div>

      <div className="card" style={{ padding: 22, marginTop: 16 }}>
        <div className="eyebrow">Working days</div>
        <div style={{ display: 'flex', gap: 6, marginTop: 12, flexWrap: 'wrap' }}>
          {DAYS.map((d, i) => (
            <button
              key={d}
              className={`btn${data.working_days.includes(i) ? ' btn-primary' : ' btn-quiet'}`}
              onClick={() => toggleDay(i)}
            >
              {d}
            </button>
          ))}
        </div>
      </div>

      <div className="card" style={{ padding: 22, marginTop: 16 }}>
        <div className="eyebrow">Non-working days</div>
        <p style={{ fontSize: 12, color: 'var(--ink-4)', margin: '10px 0 14px', lineHeight: 1.6 }}>
          Public holidays and shutdowns. Without these, the first holiday recreates
          exactly the unfairness excluding weekends was meant to fix.
        </p>
        <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', alignItems: 'center' }}>
          <input type="date" value={holiday} onChange={(e) => setHoliday(e.target.value)} />
          <input
            placeholder="What is it?"
            value={label}
            onChange={(e) => setLabel(e.target.value)}
          />
          <button
            className="btn"
            disabled={!holiday}
            onClick={async () => {
              await api.post('/admin/holidays', { day: holiday, label: label || null });
              setHoliday('');
              setLabel('');
              qc.invalidateQueries({ queryKey: ['admin', 'config'] });
            }}
          >
            Add
          </button>
        </div>
        <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', marginTop: 16 }}>
          {data.holidays.map((h) => (
            <span
              key={h.id}
              className="badge-token silver"
              style={{ color: 'var(--paused)', borderColor: 'var(--paused)' }}
            >
              {h.day} {h.label && `· ${h.label}`}
              <button
                onClick={async () => {
                  await api.del(`/admin/holidays/${h.id}`);
                  qc.invalidateQueries({ queryKey: ['admin', 'config'] });
                }}
                style={{ color: 'inherit', opacity: 0.6 }}
                aria-label={`Remove ${h.day}`}
              >
                ×
              </button>
            </span>
          ))}
        </div>
      </div>

      <div className="card" style={{ padding: 22, marginTop: 16 }}>
        <div className="eyebrow">Reassignment limit</div>
        <div style={{ display: 'flex', gap: 8, marginTop: 12 }}>
          {[1, 2, 3].map((n) => (
            <button
              key={n}
              className={`btn${data.max_hops === n ? ' btn-primary' : ''}`}
              onClick={() => update.mutate({ max_hops: n })}
            >
              {n} hop{n === 1 ? '' : 's'}
            </button>
          ))}
        </div>
        <p style={{ fontSize: 12, color: 'var(--ink-4)', marginTop: 12, lineHeight: 1.6 }}>
          After this many reassignments a review stops circulating and goes to the
          escalation queue for you to place by hand.
        </p>
      </div>

      <div className="card" style={{ padding: 22, marginTop: 16 }}>
        <div className="eyebrow">Scoring weights</div>
        <div style={{ display: 'grid', gap: 12, marginTop: 14 }}>
          {Object.entries(WEIGHT_LABELS).map(([key, labelText]) => (
            <label
              key={key}
              style={{
                display: 'grid',
                gridTemplateColumns: '1fr 110px',
                gap: 12,
                alignItems: 'center',
                fontSize: 13,
              }}
            >
              <span>{labelText}</span>
              <input
                type="number"
                step="0.05"
                defaultValue={data.scoring_weights[key]}
                onBlur={(e) =>
                  update.mutate({
                    scoring_weights: { [key]: Number(e.target.value) },
                  })
                }
                className="mono"
                style={{ textAlign: 'right' }}
              />
            </label>
          ))}
        </div>
      </div>

      {/* Per-sprint Teams webhook. Targets the current board sprint; no .env fallback. */}
      <div style={{ marginTop: 16 }}>
        <WebhookSettings />
      </div>
    </>
  );
}