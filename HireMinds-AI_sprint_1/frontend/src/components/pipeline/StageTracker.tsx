import React from 'react';
import { Check, Ban } from 'lucide-react';
import type { PipelineStatus, TimelineEvent } from '../../types/pipeline';
import { STAGES, buildTracker } from './stages';
import { parseServerDate } from '../../utils/datetime';

interface StageTrackerProps {
  status: PipelineStatus;
  events: TimelineEvent[];
  appliedAt?: string;
}

const fmt = (iso?: string) => (iso ? parseServerDate(iso).toLocaleDateString() : '');

export const StageTracker: React.FC<StageTrackerProps> = ({ status, events, appliedAt }) => {
  const model = buildTracker(status, events, appliedAt);
  const lastIndex = STAGES.length - 1;

  return (
    <ol className="grid grid-cols-3 sm:grid-cols-6 gap-2" aria-label="Application progress">
      {STAGES.map((label, i) => {
        const isDecision = i === lastIndex;
        const stoppedHere = model.stopped && i === model.current;
        const done = model.accepted || i < model.current;
        const active = !model.stopped && !model.accepted && i === model.current;
        const upcoming = !done && !active && !stoppedHere;
        const stageLabel = isDecision && model.accepted ? 'Accepted' : label;
        const state = stoppedHere ? 'stopped' : done ? 'complete' : active ? 'current' : 'upcoming';

        const dot = stoppedHere
          ? 'bg-amber-500/20 border-amber-500/50 text-amber-300'
          : done
          ? 'bg-emerald-500/20 border-emerald-500/50 text-emerald-300'
          : active
          ? 'bg-indigo-500/20 border-indigo-400 text-indigo-200 ring-2 ring-indigo-500/30'
          : 'bg-slate-900 border-slate-700 text-slate-600';

        return (
          <li
            key={label}
            className="flex flex-col items-center text-center gap-1"
            aria-current={active ? 'step' : undefined}
          >
            <span className={`w-7 h-7 rounded-full border flex items-center justify-center text-[11px] font-bold ${dot}`}>
              {stoppedHere ? <Ban className="w-3.5 h-3.5" /> : done ? <Check className="w-3.5 h-3.5" /> : i + 1}
            </span>
            <span className={`text-[11px] font-medium ${upcoming ? 'text-slate-500' : 'text-slate-200'}`}>
              {stageLabel}
            </span>
            <span className="text-[10px] text-slate-500 min-h-[14px]">
              {stoppedHere ? 'Stopped here' : fmt(model.reachedAt[i])}
            </span>
            <span className="sr-only">{state}</span>
          </li>
        );
      })}
    </ol>
  );
};
