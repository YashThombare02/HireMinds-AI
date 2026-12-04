import React, { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { Lightbulb, Sparkles } from 'lucide-react';
import { Card, CardHeader } from '../ui/Card';
import { Badge } from '../ui/Badge';
import { Alert } from '../ui/Alert';
import { LoadingSpinner } from '../ui/LoadingSpinner';
import { resumeService } from '../../services/resumeService';
import { getErrorMessage } from '../../services/api';
import type { RecommendedJob, ResumeSuggestion } from '../../types/resume';

interface AsyncState<T> {
  data: T;
  loading: boolean;
  error: string | null;
}

function useResumeResource<T>(
  resumeId: number,
  fetcher: (id: number) => Promise<T>,
  initial: T
): AsyncState<T> {
  const [state, setState] = useState<AsyncState<T>>({ data: initial, loading: true, error: null });
  useEffect(() => {
    let cancelled = false;
    setState((s) => ({ ...s, loading: true, error: null }));
    fetcher(resumeId)
      .then((data) => !cancelled && setState({ data, loading: false, error: null }))
      .catch((err) => !cancelled && setState({ data: initial, loading: false, error: getErrorMessage(err) }));
    return () => {
      cancelled = true;
    };
    // fetcher and initial are module-level constants at the call sites below.
  }, [resumeId]);
  return state;
}

const fetchRecommended = async (id: number) => (await resumeService.getRecommendedJobs(id, { limit: 4 })).jobs;
const fetchSuggestions = async (id: number) => (await resumeService.getSuggestions(id)).suggestions;
const NO_JOBS: RecommendedJob[] = [];
const NO_SUGGESTIONS: ResumeSuggestion[] = [];

export const RecommendedJobsPanel: React.FC<{ resumeId: number }> = ({ resumeId }) => {
  const { data, loading, error } = useResumeResource(resumeId, fetchRecommended, NO_JOBS);

  return (
    <Card>
      <CardHeader
        title="Recommended for you"
        subtitle="Open roles that fit your most recent resume"
        action={
          <Link to="/candidate/jobs" className="text-xs text-indigo-400 hover:text-indigo-300 font-medium">
            Browse all
          </Link>
        }
      />
      {loading ? (
        <LoadingSpinner size="sm" label="Finding matches..." className="py-6" />
      ) : error ? (
        <Alert variant="danger">{error}</Alert>
      ) : data.length === 0 ? (
        <p className="text-xs text-slate-500 py-4 text-center">
          No recommendations yet. Check back as new jobs are posted.
        </p>
      ) : (
        <ul className="space-y-2.5">
          {data.map((j) => (
            <li key={j.job_id}>
              <Link
                to={`/candidate/jobs/${j.job_id}`}
                className="block p-3 rounded-lg border border-slate-800 bg-slate-950/40 hover:border-slate-700 transition-colors"
              >
                <div className="flex items-start justify-between gap-3">
                  <div className="min-w-0">
                    <p className="text-xs font-semibold text-slate-200 truncate">{j.title}</p>
                    <p className="text-[11px] text-slate-400 truncate">
                      {j.company_name}
                      {j.location ? ` · ${j.location}` : ''}
                    </p>
                  </div>
                  <div className="flex flex-col items-end gap-1 shrink-0">
                    <Badge variant={j.match_percent >= 70 ? 'success' : 'primary'} size="sm" icon={<Sparkles className="w-3 h-3" />}>
                      {Math.round(j.match_percent)}% match
                    </Badge>
                    {j.already_applied && (
                      <Badge variant="neutral" size="sm">
                        Applied
                      </Badge>
                    )}
                  </div>
                </div>
                {j.reason && <p className="text-[11px] text-slate-500 mt-1.5 line-clamp-2">{j.reason}</p>}
              </Link>
            </li>
          ))}
        </ul>
      )}
    </Card>
  );
};

const SEVERITY_VARIANT: Record<string, 'danger' | 'warning' | 'neutral'> = {
  high: 'danger',
  medium: 'warning',
  low: 'neutral',
};

export const ResumeSuggestionsPanel: React.FC<{ resumeId: number }> = ({ resumeId }) => {
  const { data, loading, error } = useResumeResource(resumeId, fetchSuggestions, NO_SUGGESTIONS);
  const top = data.slice(0, 4);

  return (
    <Card>
      <CardHeader
        title="Improve your resume"
        subtitle="Top suggestions to strengthen it"
        action={
          <Link
            to={`/candidate/resumes/${resumeId}`}
            className="text-xs text-indigo-400 hover:text-indigo-300 font-medium"
          >
            Open
          </Link>
        }
      />
      {loading ? (
        <LoadingSpinner size="sm" label="Analysing resume..." className="py-6" />
      ) : error ? (
        <Alert variant="danger">{error}</Alert>
      ) : top.length === 0 ? (
        <p className="text-xs text-slate-500 py-4 text-center">Nothing to fix right now. Nice work.</p>
      ) : (
        <ul className="space-y-2.5">
          {top.map((s) => (
            <li key={s.id} className="p-3 rounded-lg border border-slate-800 bg-slate-950/40">
              <div className="flex items-start gap-2">
                <Lightbulb className="w-3.5 h-3.5 text-amber-400 mt-0.5 shrink-0" />
                <div className="min-w-0">
                  <div className="flex items-center gap-2">
                    <p className="text-xs font-semibold text-slate-200">{s.title}</p>
                    <Badge variant={SEVERITY_VARIANT[s.severity] ?? 'neutral'} size="sm">
                      {s.severity}
                    </Badge>
                  </div>
                  <p className="text-[11px] text-slate-400 mt-0.5 line-clamp-3">{s.detail}</p>
                </div>
              </div>
            </li>
          ))}
        </ul>
      )}
    </Card>
  );
};
