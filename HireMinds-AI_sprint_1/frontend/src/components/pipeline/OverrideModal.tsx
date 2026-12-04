import React, { useEffect, useState } from 'react';
import { Modal } from '../ui/Modal';
import { Button } from '../ui/Button';
import { Alert } from '../ui/Alert';
import { LoadingSpinner } from '../ui/LoadingSpinner';
import { jobService } from '../../services/jobService';
import { getErrorMessage } from '../../services/api';
import type { PipelineApplication, PipelineStatus, RescreenPreview, TimelineEvent } from '../../types/pipeline';
import { PipelineStatusBadge } from './StatusBadge';
import { ApplicationTimeline } from './ApplicationTimeline';
import { stageIndexOf, statusLabel } from './stages';

export const MIN_REASON_LENGTH = 5;

const OVERRIDE_TARGETS: PipelineStatus[] = ['shortlisted', 'assessment_pending', 'interview_pending', 'recommended'];

const textareaClass =
  'w-full bg-slate-950 border border-slate-800 rounded-xl p-3 text-xs text-slate-200 focus:outline-none focus:border-indigo-500 resize-none';

interface Props {
  application: PipelineApplication | null;
  onClose: () => void;
  /** Called after any successful change so the list can reload. */
  onChanged: (message: string) => void;
}

export const OverrideModal: React.FC<Props> = ({ application, onClose, onChanged }) => {
  const [events, setEvents] = useState<TimelineEvent[]>([]);
  const [timelineLoading, setTimelineLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);

  const [toStatus, setToStatus] = useState<PipelineStatus>('shortlisted');
  const [overrideReason, setOverrideReason] = useState('');
  const [overrideTouched, setOverrideTouched] = useState(false);

  const [decisionReason, setDecisionReason] = useState('');

  const [preview, setPreview] = useState<RescreenPreview | null>(null);
  const [rescreenReason, setRescreenReason] = useState('');

  const appId = application?.id;

  useEffect(() => {
    if (appId === undefined) return;
    setError(null);
    setPreview(null);
    setOverrideReason('');
    setOverrideTouched(false);
    setDecisionReason('');
    setRescreenReason('');
    let cancelled = false;
    setTimelineLoading(true);
    jobService
      .getApplicationTimeline(appId)
      .then((t) => !cancelled && setEvents(t.events))
      .catch((err) => !cancelled && setError(getErrorMessage(err)))
      .finally(() => !cancelled && setTimelineLoading(false));
    return () => {
      cancelled = true;
    };
  }, [appId]);

  // Default the target to the first stage that is actually later than the current one.
  const currentIdx = application ? stageIndexOf(application.status) : 0;
  const targets = OVERRIDE_TARGETS.filter((s) => application?.status === 'not_progressed' || stageIndexOf(s) > currentIdx);
  useEffect(() => {
    if (targets.length > 0 && !targets.includes(toStatus)) setToStatus(targets[0]);
  }, [targets, toStatus]);

  if (!application) return null;

  const name = application.candidate_name || `Candidate #${application.candidate_id}`;
  const reasonTooShort = overrideReason.trim().length < MIN_REASON_LENGTH;
  const canDecide = application.status !== 'accepted' && application.status !== 'rejected';
  const canRescreen = application.status === 'applied' || application.status === 'not_progressed';

  const run = async (key: string, action: () => Promise<unknown>, doneMessage: string) => {
    setBusy(key);
    setError(null);
    try {
      await action();
      onChanged(doneMessage);
      onClose();
    } catch (err) {
      setError(getErrorMessage(err));
    } finally {
      setBusy(null);
    }
  };

  const handleOverride = (e: React.FormEvent) => {
    e.preventDefault();
    setOverrideTouched(true);
    if (reasonTooShort) return;
    run(
      'override',
      () => jobService.overrideApplication(application.id, { to_status: toStatus, reason: overrideReason.trim() }),
      `Moved ${name} to ${statusLabel(toStatus).toLowerCase()}.`
    );
  };

  const handleDecision = (decision: 'accepted' | 'rejected') =>
    run(
      decision,
      () => jobService.decideApplication(application.id, { decision, reason: decisionReason.trim() || undefined }),
      `${name} was ${decision}.`
    );

  const handlePreview = async () => {
    setBusy('preview');
    setError(null);
    try {
      setPreview(await jobService.rescreenPreview(application.id));
    } catch (err) {
      setError(getErrorMessage(err));
    } finally {
      setBusy(null);
    }
  };

  return (
    <Modal
      isOpen
      onClose={onClose}
      maxWidth="2xl"
      title={`Manage application: ${name}`}
      subtitle={application.candidate_email || undefined}
    >
      <div className="space-y-6">
        <div className="flex items-center gap-2 text-xs text-slate-400">
          Current status: <PipelineStatusBadge status={application.status} />
          {application.screening_score != null && (
            <span>Screening score {Math.round(application.screening_score)}/100</span>
          )}
        </div>

        {error && (
          <Alert variant="danger" onClose={() => setError(null)}>
            {error}
          </Alert>
        )}

        {application.pipeline_flag && (
          <Alert variant="warning" title="Needs a look">
            {application.pipeline_flag}
          </Alert>
        )}

        {/* Override */}
        <form onSubmit={handleOverride} className="space-y-2" noValidate>
          <h4 className="text-sm font-semibold text-slate-100">Override the pipeline</h4>
          <p className="text-[11px] text-slate-500">
            Move this applicant to a later stage. The reason is recorded in the audit trail.
          </p>
          {targets.length === 0 ? (
            <p className="text-xs text-slate-500">No later stage is available for this application.</p>
          ) : (
            <>
              <label htmlFor="override-target" className="block text-xs font-medium text-slate-300">
                Move to
              </label>
              <select
                id="override-target"
                value={toStatus}
                onChange={(e) => setToStatus(e.target.value as PipelineStatus)}
                className="w-full bg-slate-950 border border-slate-800 rounded-lg px-3 py-2 text-xs text-slate-200 focus:outline-none focus:border-indigo-500"
              >
                {targets.map((s) => (
                  <option key={s} value={s}>
                    {statusLabel(s)}
                  </option>
                ))}
              </select>
              <label htmlFor="override-reason" className="block text-xs font-medium text-slate-300">
                Reason <span className="text-rose-400">*</span>
              </label>
              <textarea
                id="override-reason"
                rows={3}
                value={overrideReason}
                onChange={(e) => setOverrideReason(e.target.value)}
                aria-invalid={overrideTouched && reasonTooShort}
                aria-describedby="override-reason-help"
                placeholder="e.g. Strong portfolio that the resume screen under-weighted."
                className={textareaClass}
              />
              <p
                id="override-reason-help"
                className={`text-[11px] ${overrideTouched && reasonTooShort ? 'text-rose-400' : 'text-slate-500'}`}
              >
                At least {MIN_REASON_LENGTH} characters.
              </p>
              <div className="flex justify-end">
                <Button type="submit" size="sm" isLoading={busy === 'override'} disabled={busy !== null}>
                  Override
                </Button>
              </div>
            </>
          )}
        </form>

        {/* Decision */}
        {canDecide && (
          <section className="space-y-2 pt-4 border-t border-slate-800">
            <h4 className="text-sm font-semibold text-slate-100">Final decision</h4>
            <label htmlFor="decision-reason" className="block text-xs font-medium text-slate-300">
              Note (optional)
            </label>
            <textarea
              id="decision-reason"
              rows={2}
              value={decisionReason}
              onChange={(e) => setDecisionReason(e.target.value)}
              className={textareaClass}
            />
            <div className="flex justify-end gap-2">
              <Button
                size="sm"
                variant="danger"
                isLoading={busy === 'rejected'}
                disabled={busy !== null}
                onClick={() => handleDecision('rejected')}
              >
                Reject
              </Button>
              <Button
                size="sm"
                variant="success"
                isLoading={busy === 'accepted'}
                disabled={busy !== null}
                onClick={() => handleDecision('accepted')}
              >
                Accept
              </Button>
            </div>
          </section>
        )}

        {/* Re-screen */}
        {canRescreen && (
          <section className="space-y-2 pt-4 border-t border-slate-800">
            <h4 className="text-sm font-semibold text-slate-100">Re-screen against the job as it is now</h4>
            <p className="text-[11px] text-slate-500">Preview changes nothing until you confirm.</p>
            {preview ? (
              <div className="rounded-lg border border-slate-800 bg-slate-950/60 p-3 text-xs text-slate-300 space-y-1">
                <p>
                  New score:{' '}
                  <strong>{preview.proposed_score != null ? `${Math.round(preview.proposed_score)}/100` : 'n/a'}</strong>
                  {preview.current_score != null && ` (was ${Math.round(preview.current_score)})`}; shortlist
                  threshold {preview.threshold}.
                </p>
                <p>
                  {!preview.eligible
                    ? 'This application cannot be re-screened.'
                    : preview.would_change_status || preview.would_screen
                    ? 'Confirming will update its status.'
                    : 'Confirming will keep its current status.'}
                </p>
                {preview.eligible && (
                  <>
                    <label htmlFor="rescreen-reason" className="block font-medium text-slate-300 pt-1">
                      Reason (optional)
                    </label>
                    <textarea
                      id="rescreen-reason"
                      rows={2}
                      value={rescreenReason}
                      onChange={(e) => setRescreenReason(e.target.value)}
                      className={textareaClass}
                    />
                    <div className="flex justify-end">
                      <Button
                        size="sm"
                        isLoading={busy === 'rescreen'}
                        disabled={busy !== null}
                        onClick={() =>
                          run(
                            'rescreen',
                            () => jobService.rescreen(application.id, rescreenReason.trim()),
                            `Re-screened ${name}.`
                          )
                        }
                      >
                        Confirm re-screen
                      </Button>
                    </div>
                  </>
                )}
              </div>
            ) : (
              <Button
                size="sm"
                variant="secondary"
                isLoading={busy === 'preview'}
                disabled={busy !== null}
                onClick={handlePreview}
              >
                Preview re-screen
              </Button>
            )}
          </section>
        )}

        {/* Timeline */}
        <section className="pt-4 border-t border-slate-800">
          <h4 className="text-sm font-semibold text-slate-100 mb-3">Timeline</h4>
          {timelineLoading ? <LoadingSpinner size="sm" label="Loading timeline..." /> : <ApplicationTimeline events={events} />}
        </section>
      </div>
    </Modal>
  );
};
