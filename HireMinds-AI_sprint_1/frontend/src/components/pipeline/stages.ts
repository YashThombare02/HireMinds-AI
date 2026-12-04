import type { PipelineStatus, TimelineEvent } from '../../types/pipeline';

export const STAGES = ['Applied', 'Shortlisted', 'Assessment', 'Interview', 'Recommended', 'Decision'] as const;

const STAGE_INDEX: Record<PipelineStatus, number> = {
  applied: 0,
  under_review: 0,
  shortlisted: 1,
  assessment_pending: 2,
  interview_pending: 3,
  interview_scheduled: 3,
  recommended: 4,
  accepted: 5,
  rejected: 5,
  // Stopped state; its stage is derived from the timeline, see buildTracker().
  not_progressed: -1,
};

const isStopped = (s: PipelineStatus) => s === 'not_progressed' || s === 'rejected';

export const STATUS_LABELS: Record<PipelineStatus, string> = {
  applied: 'Applied',
  under_review: 'Under review',
  shortlisted: 'Shortlisted',
  assessment_pending: 'Assessment pending',
  interview_pending: 'Interview pending',
  interview_scheduled: 'Interview scheduled',
  recommended: 'Recommended',
  not_progressed: 'Not progressed',
  accepted: 'Accepted',
  rejected: 'Rejected',
};

export const statusLabel = (status: string): string =>
  STATUS_LABELS[status as PipelineStatus] ?? status.replace(/_/g, ' ');

export interface TrackerModel {
  /** Index of the stage the application is at (or stopped at). */
  current: number;
  stopped: boolean;
  accepted: boolean;
  /** ISO timestamp per stage index, when an event for it exists. */
  reachedAt: Record<number, string>;
}

/**
 * Derives the tracker from the timeline. A stopped application (not_progressed /
 * rejected) is shown at the last non-terminal stage it reached: the highest
 * stage among events that are not themselves stopped states.
 */
export function buildTracker(
  status: PipelineStatus,
  events: TimelineEvent[],
  appliedAt?: string
): TrackerModel {
  const reachedAt: Record<number, string> = {};
  if (appliedAt) reachedAt[0] = appliedAt;
  let highest = 0;
  for (const ev of events) {
    const idx = STAGE_INDEX[ev.to_status];
    if (idx === undefined || isStopped(ev.to_status)) continue;
    if (reachedAt[idx] === undefined) reachedAt[idx] = ev.created_at;
    highest = Math.max(highest, idx);
  }

  if (isStopped(status)) {
    // Short timelines: the stopping event's from_status still names the stage reached.
    const stopEvent = [...events].reverse().find((e) => e.to_status === status);
    const fromIdx = stopEvent?.from_status ? STAGE_INDEX[stopEvent.from_status] : undefined;
    const fromStage = fromIdx !== undefined && fromIdx >= 0 && fromIdx < 5 ? fromIdx : 0;
    return { current: Math.min(4, Math.max(highest, fromStage)), stopped: true, accepted: false, reachedAt };
  }

  const idx = STAGE_INDEX[status] ?? highest;
  return { current: Math.max(idx, highest), stopped: false, accepted: status === 'accepted', reachedAt };
}

/** Position of a status in the pipeline, for "later stage" checks. not_progressed is -1. */
export const stageIndexOf = (status: PipelineStatus): number => STAGE_INDEX[status] ?? 0;
