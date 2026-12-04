import React, { useCallback, useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { ArrowRight, Briefcase, ClipboardList } from 'lucide-react';
import { AppLayout } from '../../components/layout/AppLayout';
import { Card } from '../../components/ui/Card';
import { Button } from '../../components/ui/Button';
import { Alert } from '../../components/ui/Alert';
import { LoadingSpinner } from '../../components/ui/LoadingSpinner';
import { EmptyState } from '../../components/ui/EmptyState';
import { StageTracker } from '../../components/pipeline/StageTracker';
import { PipelineStatusBadge } from '../../components/pipeline/StatusBadge';
import { jobService } from '../../services/jobService';
import { getErrorMessage } from '../../services/api';
import type { PaginatedApplications, PipelineApplication, TimelineEvent } from '../../types/pipeline';
import { parseServerDate } from '../../utils/datetime';

const PAGE_SIZE = 10;

const ApplicationCard: React.FC<{ app: PipelineApplication }> = ({ app }) => {
  const [events, setEvents] = useState<TimelineEvent[]>([]);
  const [timelineError, setTimelineError] = useState(false);

  useEffect(() => {
    let cancelled = false;
    jobService
      .getApplicationTimeline(app.id)
      .then((t) => !cancelled && setEvents(t.events))
      .catch(() => !cancelled && setTimelineError(true));
    return () => {
      cancelled = true;
    };
  }, [app.id, app.status]);

  const cta =
    app.status === 'assessment_pending'
      ? { to: '/candidate/assessments', label: 'Take your assessment' }
      : app.status === 'interview_pending'
      ? { to: `/candidate/applications/${app.id}/interview`, label: 'Start your interview' }
      : null;

  return (
    <Card>
      <div className="flex flex-col sm:flex-row sm:items-start justify-between gap-3 mb-5">
        <div>
          <h3 className="text-sm font-semibold text-slate-950">{app.job_title || `Job #${app.job_id}`}</h3>
          <p className="text-xs text-slate-600">
            {app.company_name || 'Company'} · Applied {parseServerDate(app.created_at).toLocaleDateString()}
          </p>
        </div>
        <PipelineStatusBadge status={app.status} />
      </div>

      <StageTracker status={app.status} events={events} appliedAt={app.created_at} />
      {timelineError && (
        <p className="text-[11px] text-slate-500 mt-2">Stage dates are unavailable right now.</p>
      )}

      <div className="flex flex-wrap items-center justify-between gap-3 mt-5 pt-4 border-t border-slate-200">
        <div className="flex gap-4 text-xs">
          <Link to={`/candidate/jobs/${app.job_id}`} className="text-indigo-700 hover:text-indigo-700 font-medium">
            View job
          </Link>
          <Link
            to={`/candidate/reports/${app.job_id}/${app.resume_id}`}
            className="text-indigo-700 hover:text-indigo-700 font-medium"
          >
            View report
          </Link>
        </div>
        {cta && (
          <Link to={cta.to}>
            <Button size="sm" rightIcon={<ArrowRight className="w-3.5 h-3.5" />}>
              {cta.label}
            </Button>
          </Link>
        )}
      </div>
    </Card>
  );
};

export const MyApplicationsPage: React.FC = () => {
  const [page, setPage] = useState(1);
  const [data, setData] = useState<PaginatedApplications | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      setData(await jobService.getMyApplicationsPage(page, PAGE_SIZE));
    } catch (err) {
      setError(getErrorMessage(err));
    } finally {
      setLoading(false);
    }
  }, [page]);

  useEffect(() => {
    load();
  }, [load]);

  return (
    <AppLayout>
      <div className="max-w-4xl mx-auto space-y-6">
        <div>
          <h1 className="text-2xl font-bold text-slate-950 flex items-center gap-2">
            <ClipboardList className="w-6 h-6 text-indigo-700" />
            My Applications
          </h1>
          <p className="text-xs text-slate-600 mt-1">
            See where each application stands and what to do next.
          </p>
        </div>

        {error && (
          <Alert variant="danger" onClose={() => setError(null)}>
            {error}
          </Alert>
        )}

        {loading ? (
          <LoadingSpinner label="Loading your applications..." className="py-12" />
        ) : !data || data.items.length === 0 ? (
          <EmptyState
            icon={Briefcase}
            title="No applications yet"
            description="Apply to a job and you will be able to follow its progress here."
            action={
              <Link to="/candidate/jobs">
                <Button size="sm">Browse jobs</Button>
              </Link>
            }
          />
        ) : (
          <>
            <div className="space-y-4">
              {data.items.map((app) => (
                <ApplicationCard key={app.id} app={app} />
              ))}
            </div>
            {data.total_pages > 1 && (
              <div className="flex items-center justify-between text-xs text-slate-600">
                <span>
                  Page {data.page} of {data.total_pages}
                </span>
                <div className="flex gap-2">
                  <Button size="sm" variant="secondary" disabled={page <= 1} onClick={() => setPage(page - 1)}>
                    Previous
                  </Button>
                  <Button
                    size="sm"
                    variant="secondary"
                    disabled={page >= data.total_pages}
                    onClick={() => setPage(page + 1)}
                  >
                    Next
                  </Button>
                </div>
              </div>
            )}
          </>
        )}
      </div>
    </AppLayout>
  );
};
