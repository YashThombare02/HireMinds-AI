import React, { useEffect, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { AppLayout } from '../../components/layout/AppLayout';
import { Card } from '../../components/ui/Card';
import { Button } from '../../components/ui/Button';
import { Badge } from '../../components/ui/Badge';
import { Alert } from '../../components/ui/Alert';
import { LoadingSpinner } from '../../components/ui/LoadingSpinner';
import { EmptyState } from '../../components/ui/EmptyState';
import { assessmentService } from '../../services/assessmentService';
import type { CandidateAssessmentItem } from '../../types/assessment';
import { getErrorMessage } from '../../services/api';
import {
  Layers,
  Clock,
  Award,
  ArrowRight,
  CheckCircle2,
  Play,
  Briefcase,
  Building,
  MapPin,
  RotateCcw,
  Code,
  CircleSlash,
} from 'lucide-react';
import { parseServerDate } from '../../utils/datetime';

export const CandidateAssessmentsPage: React.FC = () => {
  const navigate = useNavigate();

  const [assessments, setAssessments] = useState<CandidateAssessmentItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    loadAssessments();
  }, []);

  const loadAssessments = async () => {
    setLoading(true);
    setError(null);
    try {
      const data = await assessmentService.getCandidateAssessments();
      setAssessments(data);
    } catch (err) {
      setError(getErrorMessage(err));
    } finally {
      setLoading(false);
    }
  };

  const isDone = (a: CandidateAssessmentItem) =>
    a.attempt_status === 'evaluated' || a.attempt_status === 'submitted' || a.attempt_status === 'partially_evaluated';
  const invitations = assessments.filter((a) => !isDone(a));
  const results = assessments.filter(isDone);

  const renderCard = (ass: CandidateAssessmentItem) => {
    const isCompleted = isDone(ass);
    const isInProgress = ass.attempt_status === 'in_progress';
    const partial = ass.attempt_status === 'partially_evaluated';
    const expires = ass.invite_expires_at ? parseServerDate(ass.invite_expires_at) : null;
    const expired = expires !== null && expires.getTime() < Date.now();
    return (
                <Card
                  key={ass.id}
                  className="flex flex-col justify-between hover:border-slate-300 transition-all duration-200"
                >
                  <div className="space-y-3">
                    <div className="flex items-start justify-between gap-3">
                      <div>
                        <div className="flex items-center gap-2 mb-1">
                          <span className="text-[11px] font-medium text-indigo-700 flex items-center gap-1">
                            <Building className="w-3 h-3" /> {ass.company_name}
                          </span>
                          <span className="text-slate-500">•</span>
                          <span className="text-[11px] text-slate-600 flex items-center gap-1">
                            <MapPin className="w-3 h-3 text-slate-500" /> {ass.location}
                          </span>
                        </div>
                        <h3 className="text-base font-semibold text-slate-950 leading-snug">
                          {ass.title}
                        </h3>
                        <p className="text-xs text-slate-700 mt-0.5">
                          For position:{' '}
                          <span className="text-slate-900 font-medium">{ass.job_title}</span>
                        </p>
                      </div>

                      {/* Status Badge */}
                      {isCompleted ? (
                        <Badge variant={partial ? 'neutral' : ass.passed ? 'success' : 'warning'}>
                          {partial ? 'Partially evaluated' : ass.passed ? 'Passed' : 'Below pass mark'}
                        </Badge>
                      ) : isInProgress ? (
                        <Badge variant="warning">In Progress</Badge>
                      ) : (
                        <Badge variant="cyan">Available</Badge>
                      )}
                    </div>

                    {/* Metadata chips */}
                    <div className="flex flex-wrap items-center gap-2 pt-2 border-t border-slate-200/80 text-[11px] text-slate-600">
                      <span className="inline-flex items-center gap-1 bg-white px-2 py-0.5 rounded border border-slate-200">
                        <Clock className="w-3 h-3 text-indigo-700" />
                        {ass.duration_minutes} mins
                      </span>
                      <span className="inline-flex items-center gap-1 bg-white px-2 py-0.5 rounded border border-slate-200">
                        <Code className="w-3 h-3 text-cyan-700" />
                        {ass.question_count} questions
                      </span>
                      <span className="inline-flex items-center gap-1 bg-white px-2 py-0.5 rounded border border-slate-200">
                        <Award className="w-3 h-3 text-amber-700" />
                        Passing: {ass.passing_score}%
                      </span>
                      {ass.applied && (
                        <span className="inline-flex items-center gap-1 bg-emerald-100/40 text-emerald-700 px-2 py-0.5 rounded border border-emerald-500/30">
                          <CheckCircle2 className="w-3 h-3 text-emerald-700" /> Applied
                        </span>
                      )}
                    </div>

                    {/* Invitation deadline */}
                    {!isCompleted && expires && (
                      <div
                        className={`p-2.5 rounded-lg border text-xs flex items-center gap-2 ${
                          expired
                            ? 'bg-rose-100/30 border-rose-500/30 text-rose-700'
                            : 'bg-amber-100/30 border-amber-500/30 text-amber-700'
                        }`}
                      >
                        <Clock className="w-3.5 h-3.5" aria-hidden="true" />
                        {expired ? 'Invitation expired on ' : 'Start before '}
                        {expires.toLocaleString()}
                      </div>
                    )}

                    {/* Result preview if completed */}
                    {isCompleted && ass.score !== null && ass.score !== undefined && (
                      <div className="p-2.5 rounded-lg bg-slate-50 border border-slate-200 flex items-center justify-between text-xs">
                        <span className="text-slate-600">Your Score:</span>
                        <span
                          className={`font-bold ${
                            ass.passed ? 'text-emerald-700' : 'text-amber-700'
                          }`}
                        >
                          {Math.round(ass.score)}% (Threshold: {ass.passing_score}%)
                        </span>
                      </div>
                    )}

                    {partial && (
                      <div className="p-2.5 rounded-lg bg-slate-50 border border-slate-200 text-[11px] text-slate-600 flex items-start gap-2">
                        <CircleSlash className="w-3.5 h-3.5 mt-0.5 shrink-0" aria-hidden="true" />
                        Some answers could not be evaluated (code sandbox unavailable). They are excluded from this
                        score, not counted as wrong.
                      </div>
                    )}
                  </div>

                  {/* Action Button */}
                  <div className="mt-4 pt-3 border-t border-slate-200 flex items-center justify-between">
                    <Button
                      variant="ghost"
                      size="sm"
                      onClick={() => navigate(`/jobs/${ass.job_id}`)}
                      className="text-slate-600 hover:text-slate-950"
                    >
                      View Position
                    </Button>

                    {isCompleted ? (
                      <Button
                        variant="secondary"
                        size="sm"
                        onClick={() => navigate(`/candidate/assessments/${ass.id}`)}
                        rightIcon={<ArrowRight className="w-3.5 h-3.5" />}
                      >
                        View Results Breakdown
                      </Button>
                    ) : isInProgress ? (
                      <Button
                        variant="primary"
                        size="sm"
                        onClick={() => navigate(`/candidate/assessments/${ass.id}`)}
                        leftIcon={<RotateCcw className="w-3.5 h-3.5" />}
                        className="bg-amber-600 hover:bg-amber-500"
                      >
                        Resume Assessment
                      </Button>
                    ) : (
                      <Button
                        variant="primary"
                        size="sm"
                        onClick={() => navigate(`/candidate/assessments/${ass.id}`)}
                        leftIcon={<Play className="w-3.5 h-3.5" />}
                        disabled={expired}
                      >
                        Start Technical Assessment
                      </Button>
                    )}
                  </div>
                </Card>
              );
  };

  return (
    <AppLayout>
      <div className="space-y-6">
        {/* Header */}
        <div className="flex flex-col md:flex-row md:items-center justify-between gap-4">
          <div>
            <h1 className="text-2xl font-bold text-slate-950 flex items-center gap-2.5">
              <Layers className="w-6 h-6 text-indigo-700" />
              Technical Assessments
            </h1>
            <p className="text-sm text-slate-600 mt-1">
              Assessments you have been invited to, and the results of the ones you finished.
            </p>
          </div>

          <div className="flex items-center gap-2">
            <Button
              variant="secondary"
              size="sm"
              onClick={() => navigate('/candidate/jobs')}
              leftIcon={<Briefcase className="w-4 h-4 text-slate-600" />}
            >
              Browse Open Jobs
            </Button>
          </div>
        </div>

        {error && (
          <Alert variant="danger" onClose={() => setError(null)}>
            {error}
          </Alert>
        )}

        {loading ? (
          <LoadingSpinner label="Loading assessments..." />
        ) : assessments.length === 0 && !error ? (
          <EmptyState
            icon={Layers}
            title="No assessments yet"
            description="When a recruiter invites you to an assessment for a job you applied to, it will appear here."
            action={
              <Button variant="primary" onClick={() => navigate('/candidate/jobs')}>
                Explore Jobs
              </Button>
            }
          />
        ) : (
          <>
            <section aria-labelledby="invitations-heading" className="space-y-3">
              <h2 id="invitations-heading" className="text-lg font-semibold text-slate-950">
                Invitations ({invitations.length})
              </h2>
              {invitations.length === 0 ? (
                <p className="text-sm text-slate-600">No pending invitations.</p>
              ) : (
                <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                  {invitations.map((ass) => renderCard(ass))}
                </div>
              )}
            </section>

            <section aria-labelledby="results-heading" className="space-y-3">
              <h2 id="results-heading" className="text-lg font-semibold text-slate-950">
                Results ({results.length})
              </h2>
              {results.length === 0 ? (
                <p className="text-sm text-slate-600">Finished assessments and their scores will appear here.</p>
              ) : (
                <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                  {results.map((ass) => renderCard(ass))}
                </div>
              )}
            </section>
          </>
        )}
      </div>
    </AppLayout>
  );
};
