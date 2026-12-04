import React, { useEffect, useState } from 'react';
import { Clock } from 'lucide-react';

/**
 * Seconds left until `deadlineMs` (epoch ms), re-evaluated every second.
 * Null while there is no deadline. The caller derives the deadline from the
 * server (now + seconds_remaining, or a deadline timestamp) so a wrong
 * device clock cannot extend the session; the server stays the authority.
 */
export function useCountdown(deadlineMs: number | null): number | null {
  const compute = () => (deadlineMs === null ? null : Math.max(0, Math.ceil((deadlineMs - Date.now()) / 1000)));
  const [left, setLeft] = useState<number | null>(compute);

  useEffect(() => {
    setLeft(compute());
    if (deadlineMs === null) return undefined;
    const timer = window.setInterval(() => setLeft(compute()), 1000);
    return () => window.clearInterval(timer);
    // compute only closes over deadlineMs
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [deadlineMs]);

  return left;
}

export function formatClock(totalSeconds: number): string {
  const h = Math.floor(totalSeconds / 3600);
  const m = Math.floor((totalSeconds % 3600) / 60);
  const s = totalSeconds % 60;
  const mm = String(m).padStart(2, '0');
  const ss = String(s).padStart(2, '0');
  return h > 0 ? `${h}:${mm}:${ss}` : `${mm}:${ss}`;
}

export const CountdownBadge: React.FC<{ secondsLeft: number | null; label?: string }> = ({
  secondsLeft,
  label = 'Time remaining',
}) => {
  if (secondsLeft === null) return null;
  const urgent = secondsLeft <= 60;
  const warn = secondsLeft <= 300;
  const tone = urgent
    ? 'bg-rose-950/60 border-rose-500/50 text-rose-200'
    : warn
    ? 'bg-amber-950/50 border-amber-500/40 text-amber-200'
    : 'bg-slate-950 border-slate-700 text-slate-200';
  return (
    <div
      className={`inline-flex items-center gap-2 px-3 py-1.5 rounded-lg border text-sm font-mono font-semibold ${tone}`}
      role="timer"
      aria-label={`${label}: ${formatClock(secondsLeft)}`}
    >
      <Clock className="w-4 h-4" aria-hidden="true" />
      <span>{formatClock(secondsLeft)}</span>
    </div>
  );
};
