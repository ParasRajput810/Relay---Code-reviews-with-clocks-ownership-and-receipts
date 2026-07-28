import { useState } from 'react';
import type { ScoreReceipt as Receipt } from '../lib/types';

/**
 * Every completed review shows its receipt.
 *
 * Once points depend on speed, SLA, PR size, review depth and which slot it
 * was, a bare number on a leaderboard reads as rigged - and a leaderboard
 * people think is rigged is one they stop looking at. So the arithmetic is
 * always one click away.
 */
export function ScoreReceipt({
  receipt,
  defaultOpen = false,
}: {
  receipt: Receipt;
  defaultOpen?: boolean;
}) {
  const [open, setOpen] = useState(defaultOpen);

  return (
    <div className="receipt">
      <button
        className="receipt-head"
        onClick={() => setOpen((o) => !o)}
        aria-expanded={open}
        style={{ width: '100%' }}
      >
        <span style={{ display: 'grid', gap: 2, textAlign: 'left' }}>
          <span style={{ fontSize: 13, fontWeight: 700 }}>Score breakdown</span>
          <span style={{ fontSize: 11, color: 'var(--ink-4)' }}>
            {open ? 'Hide the arithmetic' : 'See how this was calculated'}
          </span>
        </span>
        <span className="receipt-total">{receipt.total}</span>
      </button>

      {open && (
        <>
          <div className="receipt-body">
            {receipt.lines.map((line) => {
              const isMultiplier = line.multiplier != null && line.points === 0;
              const cls = isMultiplier ? 'mult' : line.points < 0 ? 'neg' : 'pos';
              const value = isMultiplier
                ? `×${line.multiplier!.toFixed(2)}`
                : `${line.points > 0 ? '+' : ''}${line.points.toFixed(0)}`;
              return (
                <div className="receipt-line" key={line.key}>
                  <span className="receipt-label">{line.label}</span>
                  <span className={`receipt-points ${cls}`}>{value}</span>
                  <span className="receipt-detail">{line.detail}</span>
                </div>
              );
            })}
          </div>
          <div className="receipt-foot">
            <span>Weekend and holiday hours are not counted in speed.</span>
            <a href="/points" style={{ color: 'var(--brand)', fontWeight: 700 }}>
              How points work
            </a>
          </div>
        </>
      )}
    </div>
  );
}
