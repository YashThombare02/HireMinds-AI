import React from 'react';
import type { TimelineEvent } from '../../types/pipeline';
import { statusLabel } from './stages';
import { parseServerDate } from '../../utils/datetime';

/** Recruiter view of the audit trail: what moved the application, with reasons. */
export const ApplicationTimeline: React.FC<{ events: TimelineEvent[] }> = ({ events }) => {
  if (events.length === 0) {
    return <p className="text-xs text-slate-500">No status changes recorded yet.</p>;
  }
  return (
    <ol className="space-y-3 border-l border-slate-800 pl-4">
      {events.map((ev) => (
        <li key={ev.id} className="relative">
          <span className="absolute -left-[21px] top-1 w-2.5 h-2.5 rounded-full bg-indigo-500 border-2 border-slate-900" />
          <p className="text-xs text-slate-200">
            {ev.from_status ? `${statusLabel(ev.from_status)} → ` : ''}
            <strong>{statusLabel(ev.to_status)}</strong>
            <span className="text-slate-500"> · {ev.actor_type.replace(/_/g, ' ')}</span>
          </p>
          <p className="text-[10px] text-slate-500">{parseServerDate(ev.created_at).toLocaleString()}</p>
          {ev.reason && <p className="text-[11px] text-slate-400 mt-0.5">Reason: {ev.reason}</p>}
        </li>
      ))}
    </ol>
  );
};
