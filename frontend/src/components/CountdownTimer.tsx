import { useEffect, useState } from 'react';
import type { Sla } from '../lib/types';
import {
  STATE_COLOR,
  STATE_LABEL,
  formatDue,
  formatRemaining,
  formatResumes,
} from '../lib/format';

/**
 * The countdown is the emotional centre of Relay, so it is the one component
 * ported directly from the design export rather than re-interpreted.
 *
 * Three things are always on screen together: SLA time left, the wall-clock
 * date that lands on, and which policy is running. With a configurable window
 * and a clock that freezes at the weekend, any two of those on their own are
 * ambiguous.
 *
 * The server owns the maths. This component only decrements a local copy
 * between polls so the number feels alive; it never decides state, and a
 * paused clock does not tick at all.
 */

type Size = 'hero' | 'row' | 'compact';

interface Props {
  sla: Sla;
  size?: Size;
  sub?: string;
  live?: boolean;
}

function useLiveSeconds(sla: Sla, live: boolean): number {
  const [seconds, setSeconds] = useState(sla.remaining_seconds);

  useEffect(() => setSeconds(sla.remaining_seconds), [sla.remaining_seconds]);

  useEffect(() => {
    const frozen =
      !live || sla.is_paused || sla.breached || sla.state === 'completed';
    if (frozen) return;
    const id = setInterval(() => setSeconds((s) => Math.max(0, s - 1)), 1000);
    return () => clearInterval(id);
  }, [live, sla.is_paused, sla.breached, sla.state]);

  return seconds;
}

export function CountdownTimer({ sla, size = 'row', sub, live = true }: Props) {
  const seconds = useLiveSeconds(sla, live);
  const colour = STATE_COLOR[sla.state];
  const label = STATE_LABEL[sla.state].toUpperCase();

  // A breached or completed ring reads better full than empty - it is a
  // finished state, not a state with nothing left in it.
  const fill =
    sla.state === 'breached' || sla.state === 'completed'
      ? 100
      : Math.max(0, Math.min(100, sla.percent_remaining * 100));

  const primary = sla.breached ? '0h' : formatRemaining(seconds);
  const secondary = sla.is_paused
    ? `Resumes ${formatResumes(sla.resumes_at)}`
    : `Due ${formatDue(sla.deadline)}`;
  const policy = `${sla.sla_hours}h SLA`;

  const chipBg = `color-mix(in oklch, ${colour} 14%, var(--surface))`;
  const chipBorder = `color-mix(in oklch, ${colour} 34%, transparent)`;

  if (size === 'hero') {
    return (
      <div className="ct-hero">
        <div
          className="ct-ring"
          style={{
            background: `conic-gradient(${colour} 0% ${fill}%, var(--track) ${fill}% 100%)`,
            boxShadow: `0 0 40px -12px ${colour}`,
          }}
        >
          <div className="ct-ring-inner">
            <div className="ct-ring-value mono" style={{ color: colour }}>
              {primary}
            </div>
            <div className="ct-ring-caption">
              {sla.is_paused ? 'on hold' : 'remaining'}
            </div>
          </div>
        </div>

        <div className="ct-hero-meta">
          <span
            className="ct-chip"
            style={{ background: chipBg, borderColor: chipBorder }}
          >
            <i className="ct-dot" style={{ background: colour, boxShadow: `0 0 8px ${colour}` }} />
            <span style={{ color: colour }}>{label}</span>
          </span>
          <div className="ct-secondary mono">{secondary}</div>
          <div className="ct-hero-foot">
            <span className="ct-policy mono">{policy}</span>
            {sub && <span className="ct-sub">{sub}</span>}
          </div>
        </div>
      </div>
    );
  }

  if (size === 'compact') {
    return (
      <span
        className="ct-compact mono"
        style={{ background: chipBg, borderColor: chipBorder }}
        title={secondary}
      >
        <i className="ct-dot sm" style={{ background: colour, boxShadow: `0 0 6px ${colour}` }} />
        <b style={{ color: colour }}>{primary}</b>
        <span className="ct-compact-policy">{policy}</span>
      </span>
    );
  }

  return (
    <div className="ct-row">
      <div className="ct-row-top">
        <div className="ct-row-left">
          <i className="ct-dot" style={{ background: colour, boxShadow: `0 0 7px ${colour}` }} />
          <span className="ct-row-value mono" style={{ color: colour }}>
            {primary}
          </span>
          <span className="ct-row-label" style={{ color: colour }}>
            {label}
          </span>
        </div>
        <span className="ct-policy mono">{policy}</span>
      </div>

      <div className="ct-bar">
        <div className="ct-bar-fill" style={{ width: `${fill}%`, background: colour }} />
      </div>

      <div className="ct-row-bottom">
        <span className="mono ct-row-due">{secondary}</span>
        {sub && <span className="ct-sub">{sub}</span>}
      </div>
    </div>
  );
}
