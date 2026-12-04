import React, { useEffect, useState } from 'react';
import { useParams, useNavigate } from 'react-router-dom';
import { AppLayout } from '../../components/layout/AppLayout';
import { Card, CardHeader } from '../../components/ui/Card';
import { Button } from '../../components/ui/Button';
import { Badge } from '../../components/ui/Badge';
import { Alert } from '../../components/ui/Alert';
import { LoadingSpinner } from '../../components/ui/LoadingSpinner';
import { EmptyState } from '../../components/ui/EmptyState';
import { assessmentService } from '../../services/assessmentService';
import type { AssessmentAdmin, AttemptSummary } from '../../types/assessment';
import type { AssessmentQuestion } from '../../types';
import { getErrorMessage } from '../../services/api';
import {
  Layers,
  ArrowLeft,
  Clock,
  Award,
  CheckCircle2,
  XCircle,
  Code,
  Users,
  BookOpen,
  FileQuestion,
} from 'lucide-react';
import { parseServerDate } from '../../utils/datetime';

export const AssessmentDetailPage: React.FC = () => {
  const { assessmentId } = useParams<{ assessmentId: string }>();
  const navigate = useNavigate();

  const [assessment, setAssessment] = useState<AssessmentAdmin | null>(null);
  const [attempts, setAttempts] = useState<AttemptSummary[]>([]);
  const [activeTab, setActiveTab] = useState<'questions' | 'attempts'>('questions');
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [inviteHours, setInviteHours] = useState<string>('');
  const [publishing, setPublishing] = useState(false);
  const [info, setInfo] = useState<string | null>(null);

  useEffect(() => {
    if (!assessmentId) return;
    loadAssessmentDetails();
  }, [assessmentId]);

  const loadAssessmentDetails = async () => {
    setLoading(true);
    setError(null);
    try {
      const id = parseInt(assessmentId!, 10);
      const [assessmentData, attemptsData] = await Promise.all([
        assessmentService.getAssessment(id),
        assessmentService.getAssessmentAttempts(id).catch(() => ({
          assessment_id: id,
          total: 0,
          items: [],
        })),
      ]);
      setAssessment(assessmentData);
      setAttempts(attemptsData.items);
    } catch (err) {
      setError(getErrorMessage(err));
    } finally {
      setLoading(false);
    }
  };

  const togglePublish = async (publish: boolean) => {
    if (!assessment) return;
    const hours = inviteHours.trim() === '' ? undefined : Number(inviteHours);
    if (publish && hours !== undefined && (!Number.isInteger(hours) || hours < 1 || hours > 720)) {
      setError('Invite deadline must be a whole number of hours between 1 and 720.');
      return;
    }
    setPublishing(true);
    setError(null);
    setInfo(null);
    try {
      const updated = publish
        ? await assessmentService.publishAssessment(assessment.id, hours)
        : await assessmentService.unpublishAssessment(assessment.id);
      setAssessment(updated);
      setInfo(
        publish
          ? 'Published. Shortlisted candidates of this job receive it; any other assessment of the job was unpublished.'
          : 'Unpublished. Newly shortlisted candidates will not receive it.'
      );
    } catch (err) {
      setError(getErrorMessage(err));
    } finally {
      setPublishing(false);
    }
  };

  if (loading) {
    return (
      <AppLayout>
        <LoadingSpinner fullPage label="Loading assessment specifications and attempts..." />
      </AppLayout>
    );
  }

  if (!assessment) {
    return (
      <AppLayout>
        <div className="text-center py-12">
          <p className="text-slate-600">Assessment not found.</p>
          <Button
            variant="secondary"
            className="mt-4"
            onClick={() => navigate('/recruiter/assessments')}
          >
            Back to Assessments
          </Button>
        </div>
      </AppLayout>
    );
  }

  const questions: AssessmentQuestion[] = assessment.questions || [];

  return (
    <AppLayout>
      <div className="space-y-6">
        {/* Header */}
        <div>
          <button
            onClick={() => navigate('/recruiter/assessments')}
            className="inline-flex items-center gap-1.5 text-xs text-slate-600 hover:text-slate-950 transition-colors cursor-pointer mb-2"
          >
            <ArrowLeft className="w-4 h-4" /> Back to assessments
          </button>
          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
            <div>
              <div className="flex items-center gap-2">
                <h1 className="text-2xl font-bold text-slate-950 flex items-center gap-2">
                  <Layers className="w-6 h-6 text-indigo-700" />
                  {assessment.title}
                </h1>
                <Badge variant={assessment.status === 'active' ? 'success' : 'neutral'}>
                  {assessment.status}
                </Badge>
                <Badge variant={assessment.is_published ? 'success' : 'warning'}>
                  {assessment.is_published ? 'Published' : 'Draft'}
                </Badge>
              </div>
              <div className="flex flex-wrap items-center gap-4 text-xs text-slate-600 mt-1">
                <span>Assessment #{assessment.id}</span>
                <span>•</span>
                <span className="flex items-center gap-1">
                  <Clock className="w-3.5 h-3.5 text-indigo-700" />
                  {assessment.duration_minutes} Minutes
                </span>
                <span>•</span>
                <span className="flex items-center gap-1">
                  <Award className="w-3.5 h-3.5 text-emerald-700" />
                  {assessment.passing_score}% Passing Threshold
                </span>
                <span>•</span>
                <span>{questions.length} Questions</span>
              </div>
            </div>

            <div className="flex items-center gap-2">
              <div className="flex bg-white border border-slate-200 rounded-lg p-1">
                <button
                  onClick={() => setActiveTab('questions')}
                  className={`px-3 py-1 text-xs font-medium rounded-md transition-colors cursor-pointer ${
                    activeTab === 'questions'
                      ? 'bg-indigo-600 text-white'
                      : 'text-slate-600 hover:text-slate-950'
                  }`}
                >
                  Questions & Solutions ({questions.length})
                </button>
                <button
                  onClick={() => setActiveTab('attempts')}
                  className={`px-3 py-1 text-xs font-medium rounded-md transition-colors cursor-pointer ${
                    activeTab === 'attempts'
                      ? 'bg-indigo-600 text-white'
                      : 'text-slate-600 hover:text-slate-950'
                  }`}
                >
                  Candidate Attempts ({attempts.length})
                </button>
              </div>
            </div>
          </div>
        </div>

        {error && (
          <Alert variant="danger" onClose={() => setError(null)}>
            {error}
          </Alert>
        )}

        {info && (
          <Alert variant="success" onClose={() => setInfo(null)}>
            {info}
          </Alert>
        )}

        <Card>
          <CardHeader
            title="Publishing"
            subtitle={
              assessment.is_published
                ? `Published${assessment.published_at ? ` on ${parseServerDate(assessment.published_at).toLocaleString()}` : ''}${
                    assessment.invite_deadline_hours ? ` - candidates have ${assessment.invite_deadline_hours} h to start` : ''
                  }`
                : 'Draft: review the questions below, then publish to send it to shortlisted candidates of this job.'
            }
          />
          <div className="flex flex-wrap items-end gap-3">
            {!assessment.is_published ? (
              <>
                <div>
                  <label htmlFor="invite-hours" className="block text-xs font-medium text-slate-700 mb-1.5">
                    Invite deadline (hours, optional)
                  </label>
                  <input
                    id="invite-hours"
                    type="number"
                    min={1}
                    max={720}
                    value={inviteHours}
                    onChange={(e) => setInviteHours(e.target.value)}
                    placeholder="Platform default"
                    disabled={publishing}
                    className="w-44 bg-slate-50 border border-slate-200 rounded-lg px-3 py-2 text-sm text-slate-800 focus:outline-none focus:border-indigo-500"
                  />
                </div>
                <Button
                  variant="primary"
                  size="sm"
                  onClick={() => void togglePublish(true)}
                  isLoading={publishing}
                  disabled={publishing || questions.length === 0}
                >
                  Publish assessment
                </Button>
              </>
            ) : (
              <Button
                variant="secondary"
                size="sm"
                onClick={() => void togglePublish(false)}
                isLoading={publishing}
                disabled={publishing}
              >
                Unpublish
              </Button>
            )}
          </div>
        </Card>

        {/* TAB 1: Questions & Solution Keys */}
        {activeTab === 'questions' && (
          <div className="space-y-4">
            {questions.map((q, idx) => (
              <Card key={q.id} className="p-5 space-y-4">
                <div className="flex items-center justify-between">
                  <div className="flex items-center gap-2">
                    <span className="text-xs font-bold text-slate-800">Question #{idx + 1}</span>
                    <Badge variant={q.question_type === 'mcq' ? 'primary' : 'purple'}>
                      {q.question_type === 'mcq' ? 'Multiple Choice' : 'Coding Challenge'}
                    </Badge>
                    {q.skill_tag && <Badge variant="neutral">{q.skill_tag}</Badge>}
                    <Badge variant="cyan">{q.difficulty}</Badge>
                  </div>
                  <span className="text-xs text-indigo-700 font-semibold">{q.points} Points</span>
                </div>

                <div className="text-sm font-medium text-slate-900 whitespace-pre-line leading-relaxed">
                  {q.prompt}
                </div>

                {/* MCQ Options with marked correct answer */}
                {q.question_type === 'mcq' && q.options && (
                  <div className="space-y-2 pt-2">
                    {q.options.map((opt) => {
                      const isCorrect = opt.key === q.correct_answer;
                      return (
                        <div
                          key={opt.key}
                          className={`p-3 rounded-lg text-xs flex items-start gap-2 border ${
                            isCorrect
                              ? 'bg-emerald-100/30 border-emerald-500/40 text-emerald-700 font-medium'
                              : 'bg-slate-50/60 border-slate-200 text-slate-700'
                          }`}
                        >
                          <span className="font-bold">{opt.key}.</span>
                          <span>{opt.text}</span>
                          {isCorrect && (
                            <span className="ml-auto text-emerald-700 font-bold shrink-0">
                              ✓ Correct Answer
                            </span>
                          )}
                        </div>
                      );
                    })}
                  </div>
                )}

                {/* Coding Details */}
                {q.question_type === 'coding' && (
                  <div className="space-y-3 pt-2">
                    {q.starter_code && (
                      <div className="bg-slate-50 p-3 rounded-lg border border-slate-200">
                        <div className="text-[10px] text-slate-600 font-mono mb-1">Starter Template:</div>
                        <pre className="text-xs font-mono text-slate-700 overflow-x-auto">
                          {q.starter_code}
                        </pre>
                      </div>
                    )}

                    {q.sample_test_cases && q.sample_test_cases.length > 0 && (
                      <div className="bg-slate-50/70 p-3 rounded-lg border border-slate-200 text-xs">
                        <div className="text-[10px] text-slate-600 font-semibold mb-2">
                          Sample Test Cases:
                        </div>
                        <div className="space-y-1.5 font-mono text-[11px]">
                          {q.sample_test_cases.map((tc, i) => (
                            <div key={i} className="flex gap-4 text-slate-700">
                              <span>Input: {JSON.stringify(tc.input)}</span>
                              <span className="text-indigo-700">
                                Expected: {JSON.stringify(tc.expected)}
                              </span>
                            </div>
                          ))}
                        </div>
                      </div>
                    )}
                  </div>
                )}

                {/* Explanation */}
                {q.explanation && (
                  <div className="bg-indigo-100/20 border border-indigo-500/20 rounded-lg p-3 text-xs text-indigo-700">
                    <strong className="block mb-0.5 text-indigo-700">Explanation & Rubric:</strong>
                    {q.explanation}
                  </div>
                )}
              </Card>
            ))}
          </div>
        )}

        {/* TAB 2: Candidate Attempts */}
        {activeTab === 'attempts' && (
          <Card>
            <CardHeader
              title="Candidate Test Submissions"
              subtitle="Logged attempts, automated scores, and passing records"
            />

            {attempts.length === 0 ? (
              <EmptyState
                icon={Users}
                title="No attempts recorded yet"
                description="When candidates begin or submit this assessment, their scores will be logged here."
              />
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full text-left border-collapse text-xs">
                  <thead>
                    <tr className="border-b border-slate-200 text-[11px] font-semibold text-slate-600 uppercase tracking-wider">
                      <th className="py-3 px-3">Attempt ID</th>
                      <th className="py-3 px-3">Candidate ID</th>
                      <th className="py-3 px-3">Status</th>
                      <th className="py-3 px-3">Overall Score</th>
                      <th className="py-3 px-3">Evaluation</th>
                      <th className="py-3 px-3">Outcome</th>
                      <th className="py-3 px-3">Started At</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-200/60">
                    {attempts.map((att) => {
                      const attId = att.attempt_id;
                      const score = att.score !== undefined && att.score !== null ? Math.round(att.score) : null;
                      const isPassed =
                        score !== null && score >= (assessment.passing_score || 60);

                      return (
                        <tr key={attId} className="hover:bg-slate-100/40 transition-colors">
                          <td className="py-3 px-3 font-mono text-slate-700">#{attId}</td>
                          <td className="py-3 px-3 font-semibold text-slate-900">
                            {att.candidate_name || `Candidate #${att.candidate_id}`}
                          </td>
                          <td className="py-3 px-3 capitalize">
                            <Badge variant={att.status === 'evaluated' ? 'primary' : 'neutral'}>
                              {att.status.replace(/_/g, ' ')}
                            </Badge>
                          </td>
                          <td className="py-3 px-3">
                            <span className="text-sm font-bold text-slate-950">
                              {score !== null ? `${score}%` : 'Pending'}
                            </span>
                          </td>
                          <td className="py-3 px-3 text-slate-600">
                            {att.status === 'partially_evaluated'
                              ? 'Partially evaluated (coding not scored)'
                              : '—'}
                          </td>
                          <td className="py-3 px-3">
                            {score !== null ? (
                              <Badge variant={isPassed ? 'success' : 'danger'}>
                                {isPassed ? 'Passed' : 'Failed'}
                              </Badge>
                            ) : (
                              <span className="text-slate-500">—</span>
                            )}
                          </td>
                          <td className="py-3 px-3 text-slate-600">
                            {parseServerDate(att.started_at).toLocaleDateString()}
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            )}
          </Card>
        )}
      </div>
    </AppLayout>
  );
};
