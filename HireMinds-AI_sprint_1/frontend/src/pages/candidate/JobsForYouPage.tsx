import React, { useCallback, useEffect, useState } from 'react';
import { Link, useNavigate, useParams } from 'react-router-dom';
import { ArrowLeft, Briefcase, CheckCircle2, MapPin, RefreshCw, Sparkles, XCircle } from 'lucide-react';
import { AppLayout } from '../../components/layout/AppLayout';
import { Card } from '../../components/ui/Card';
import { Button } from '../../components/ui/Button';
import { Badge } from '../../components/ui/Badge';
import { Alert } from '../../components/ui/Alert';
import { LoadingSpinner } from '../../components/ui/LoadingSpinner';
import { EmptyState } from '../../components/ui/EmptyState';
import { resumeService } from '../../services/resumeService';
import { getErrorMessage } from '../../services/api';
import type { RecommendedJob } from '../../types/resume';

const barColor = (pct: number) =>
  pct >= 70 ? 'bg-emerald-500' : pct >= 50 ? 'bg-amber-500' : 'bg-indigo-500';

export const JobsForYouPage: React.FC = () => {
  const { resumeId } = useParams<{ resumeId: string }>();
  const navigate = useNavigate();
  const id = Number(resumeId);

  const [jobs, setJobs] = useState<RecommendedJob[]>([]);
  const [cache, setCache] = useState<'HIT' | 'MISS' | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(
    async (refresh: boolean) => {
      if (!Number.isFinite(id)) {
        setError('Invalid resume id.');
        setLoading(false);
        return;
      }
      setLoading(true);
      setError(null);
      try {
        const result = await resumeService.getRecommendedJobs(id, { refresh });
        setJobs(result.jobs);
        setCache(result.cache);
      } catch (err) {
        setError(getErrorMessage(err));
      } finally {
        setLoading(false);
      }
    },
    [id]
  );

  useEffect(() => {
    load(false);
  }, [load]);

  return (
    <AppLayout>
      <div className="max-w-4xl mx-auto space-y-6">
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
          <div>
            <button
              onClick={() => navigate(`/candidate/resumes/${resumeId}`)}
              className="inline-flex items-center gap-1.5 text-xs text-slate-600 hover:text-slate-950 transition-colors cursor-pointer mb-2"
            >
              <ArrowLeft className="w-4 h-4" /> Back to resume
            </button>
            <h1 className="text-2xl font-bold text-slate-950 flex items-center gap-2">
              <Sparkles className="w-6 h-6 text-indigo-700" />
              Jobs For You
            </h1>
            <p className="text-xs text-slate-600 mt-1">
              Active roles ranked by fit with this resume
              {cache ? ` (${cache === 'HIT' ? 'cached' : 'freshly computed'})` : ''}.
            </p>
          </div>
          <Button
            size="sm"
            variant="outline"
            onClick={() => load(true)}
            disabled={loading}
            leftIcon={<RefreshCw className="w-3.5 h-3.5" />}
          >
            Refresh
          </Button>
        </div>

        {error && (
          <Alert type="error" onClose={() => setError(null)}>
            {error}
          </Alert>
        )}

        {loading ? (
          <div className="py-16">
            <LoadingSpinner label="Ranking jobs against your resume..." />
          </div>
        ) : jobs.length === 0 && !error ? (
          <EmptyState
            icon={<Briefcase className="w-6 h-6" />}
            title="No recommendations yet"
            description="No active jobs matched this resume. Verify your skills or check back when new roles are posted."
            actionText="Browse all jobs"
            onAction={() => navigate('/candidate/jobs')}
          />
        ) : (
          <ul className="space-y-4">
            {jobs.map((job) => {
              const pct = Math.min(100, Math.max(0, Math.round(job.match_percent)));
              return (
                <li key={job.job_id}>
                  <Card>
                    <div className="flex flex-col sm:flex-row sm:items-start justify-between gap-3">
                      <div className="min-w-0">
                        <h2 className="text-base font-semibold text-slate-950 truncate">{job.title}</h2>
                        <p className="text-xs text-slate-600 mt-0.5 flex flex-wrap items-center gap-x-3 gap-y-1">
                          <span>{job.company_name}</span>
                          {job.location && (
                            <span className="inline-flex items-center gap-1">
                              <MapPin className="w-3 h-3" />
                              {job.location}
                            </span>
                          )}
                          {job.job_type && <span>{job.job_type}</span>}
                        </p>
                      </div>
                      <div className="flex items-center gap-2 shrink-0">
                        {job.already_applied && <Badge variant="success" size="sm">Applied</Badge>}
                        <span className="text-2xl font-extrabold text-slate-950">{pct}%</span>
                      </div>
                    </div>

                    <div
                      className="w-full bg-slate-100 rounded-full h-2 mt-3 overflow-hidden"
                      role="progressbar"
                      aria-valuenow={pct}
                      aria-valuemin={0}
                      aria-valuemax={100}
                      aria-label={`Match for ${job.title}`}
                    >
                      <div className={`h-full rounded-full ${barColor(pct)}`} style={{ width: `${pct}%` }} />
                    </div>

                    {job.reason && (
                      <p className="text-xs text-slate-700 mt-3 leading-relaxed">{job.reason}</p>
                    )}

                    <div className="grid grid-cols-1 md:grid-cols-2 gap-3 mt-3">
                      <div>
                        <div className="flex items-center gap-1.5 text-[11px] font-semibold text-emerald-700 mb-1.5">
                          <CheckCircle2 className="w-3.5 h-3.5" />
                          Matched skills ({job.matched_skills.length})
                        </div>
                        <div className="flex flex-wrap gap-1.5">
                          {job.matched_skills.length === 0 ? (
                            <span className="text-[11px] text-slate-500 italic">None yet</span>
                          ) : (
                            job.matched_skills.map((s) => (
                              <Badge key={s} variant="success" size="sm">{s}</Badge>
                            ))
                          )}
                        </div>
                      </div>
                      <div>
                        <div className="flex items-center gap-1.5 text-[11px] font-semibold text-rose-700 mb-1.5">
                          <XCircle className="w-3.5 h-3.5" />
                          Missing skills ({job.missing_skills.length})
                        </div>
                        <div className="flex flex-wrap gap-1.5">
                          {job.missing_skills.length === 0 ? (
                            <span className="text-[11px] text-emerald-700">Nothing missing</span>
                          ) : (
                            job.missing_skills.map((s) => (
                              <Badge key={s} variant="danger" size="sm">{s}</Badge>
                            ))
                          )}
                        </div>
                      </div>
                    </div>

                    <div className="flex flex-wrap items-center gap-2 mt-4 pt-3 border-t border-slate-200/80">
                      <Link to={`/candidate/jobs/${job.job_id}`}>
                        <Button size="sm" variant="primary" type="button">View job</Button>
                      </Link>
                      <Link to={`/candidate/jobs/${job.job_id}/match`}>
                        <Button size="sm" variant="secondary" type="button">ATS and match detail</Button>
                      </Link>
                    </div>
                  </Card>
                </li>
              );
            })}
          </ul>
        )}
      </div>
    </AppLayout>
  );
};
