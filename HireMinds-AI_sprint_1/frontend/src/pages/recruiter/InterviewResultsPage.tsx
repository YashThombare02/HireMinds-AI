import React, { useCallback, useEffect, useState } from 'react';
import { useNavigate, useParams } from 'react-router-dom';
import { AlertTriangle, ArrowLeft, ClipboardCheck, Info } from 'lucide-react';
import { AppLayout } from '../../components/layout/AppLayout';
import { Card, CardHeader } from '../../components/ui/Card';
import { Button } from '../../components/ui/Button';
import { Badge } from '../../components/ui/Badge';
import { Alert } from '../../components/ui/Alert';
import { LoadingSpinner } from '../../components/ui/LoadingSpinner';
import { EmptyState } from '../../components/ui/EmptyState';
import { interviewService } from '../../services/interviewService';
import { getErrorMessage } from '../../services/api';
import type { InterviewReport, RubricEntry } from '../../types/interview';

const CRITERION_LABEL: Record<string, string> = {
  correctness: 'Correctness',
  relevance: 'Relevance',
  clarity: 'Clarity',
  reasoning: 'Reasoning',
};
const label = (c: string) => CRITERION_LABEL[c] ?? c.charAt(0).toUpperCase() + c.slice(1);
const SOURCE_LABEL: Record<string, string> = {
  llm: 'Written by the AI evaluator',
  deterministic: 'Rule-based fallback',
  none: 'No written justification stored',
};

const scoreText = (v: number | null | undefined, max = 5) =>
  v === null || v === undefined ? 'N/A' : `${Number.isInteger(v) ? v : v.toFixed(1)}/${max}`;

/** Order rows by the server's fixed rubric order, keeping any unexpected criterion at the end. */
function orderRubric(rubric: RubricEntry[], order: string[]): RubricEntry[] {
  const rank = (c: string) => {
    const i = order.indexOf(c);
    return i === -1 ? order.length : i;
  };
  return [...rubric].sort((a, b) => rank(a.criterion) - rank(b.criterion));
}

export const InterviewResultsPage: React.FC = () => {
  const { sessionId } = useParams<{ sessionId: string }>();
  const navigate = useNavigate();
  const [report, setReport] = useState<InterviewReport | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    if (!sessionId) return;
    setLoading(true);
    setError(null);
    try {
      setReport(await interviewService.getReport(parseInt(sessionId, 10)));
    } catch (err) {
      setError(getErrorMessage(err));
    } finally {
      setLoading(false);
    }
  }, [sessionId]);

  useEffect(() => {
    void load();
  }, [load]);

  if (loading) {
    return (
      <AppLayout>
        <LoadingSpinner fullPage label="Loading interview results..." />
      </AppLayout>
    );
  }

  if (!report) {
    return (
      <AppLayout>
        <div className="max-w-xl mx-auto py-12 space-y-4 text-center">
          <Alert variant="danger">{error ?? 'Interview report not found.'}</Alert>
          <div className="flex justify-center gap-2">
            <Button variant="secondary" onClick={() => void load()}>
              Retry
            </Button>
            <Button variant="ghost" onClick={() => navigate(-1)}>
              Go back
            </Button>
          </div>
        </div>
      </AppLayout>
    );
  }

  const completed = report.status === 'completed';

  return (
    <AppLayout>
      <div className="max-w-4xl mx-auto space-y-6">
        <div>
          <button
            type="button"
            onClick={() => navigate(-1)}
            className="inline-flex items-center gap-1.5 text-xs text-slate-600 hover:text-slate-950 transition-colors cursor-pointer mb-2"
          >
            <ArrowLeft className="w-4 h-4" aria-hidden="true" /> Back
          </button>
          <h1 className="text-2xl font-bold text-slate-950 flex items-center gap-2">
            <ClipboardCheck className="w-6 h-6 text-indigo-700" aria-hidden="true" />
            Interview results
          </h1>
          <p className="text-xs text-slate-600 mt-1">
            Session #{report.session_id}
            {report.application_id ? ` - application #${report.application_id}` : ''}
            {' - '}
            <Badge variant={completed ? 'success' : 'warning'} size="sm">
              {completed ? 'Completed' : 'In progress'}
            </Badge>
          </p>
        </div>

        {report.needs_review && (
          <div
            className="flex items-start gap-3 p-4 rounded-xl border border-amber-500/50 bg-amber-100/40 text-amber-700"
            role="alert"
          >
            <AlertTriangle className="w-5 h-5 text-amber-700 shrink-0 mt-0.5" aria-hidden="true" />
            <div className="text-sm">
              <p className="font-semibold text-amber-700">Needs human review</p>
              <p className="text-xs text-amber-700/90 mt-0.5">
                This result was not allowed to move the application on its own. Please read the transcript and decide.
              </p>
              {report.needs_review_reasons.length > 0 && (
                <ul className="list-disc pl-5 mt-2 text-xs space-y-1">
                  {report.needs_review_reasons.map((r) => (
                    <li key={r}>{r}</li>
                  ))}
                </ul>
              )}
            </div>
          </div>
        )}

        {!completed && (
          <Alert variant="info">This interview is still in progress; scores and the summary appear once it is completed.</Alert>
        )}

        {completed && (
          <Card>
            <CardHeader title="Overall" subtitle="Average of the answers, scored 1-5 per criterion" />
            <div className="grid grid-cols-2 md:grid-cols-5 gap-3">
              <div className="bg-slate-50 border border-slate-200 rounded-lg p-3">
                <div className="text-[10px] uppercase tracking-wider text-slate-500">Overall score</div>
                <div className="text-2xl font-extrabold text-slate-950 mt-1">
                  {report.overall_score === null ? 'N/A' : `${Math.round(report.overall_score)}/100`}
                </div>
              </div>
              {report.criteria.map((c) => (
                <div key={c.criterion} className="bg-slate-50 border border-slate-200 rounded-lg p-3">
                  <div className="text-[10px] uppercase tracking-wider text-slate-500">{label(c.criterion)}</div>
                  <div className="text-2xl font-bold text-slate-900 mt-1">{scoreText(c.average)}</div>
                </div>
              ))}
            </div>

            {report.summary && <p className="text-sm text-slate-700 leading-relaxed mt-4">{report.summary}</p>}

            {(report.strengths.length > 0 || report.weaknesses.length > 0) && (
              <div className="grid md:grid-cols-2 gap-4 mt-4">
                <div>
                  <h3 className="text-xs font-semibold text-emerald-700 mb-1.5">Strengths</h3>
                  <ul className="list-disc pl-5 text-xs text-slate-700 space-y-1">
                    {report.strengths.map((s) => (
                      <li key={s}>{s}</li>
                    ))}
                  </ul>
                </div>
                <div>
                  <h3 className="text-xs font-semibold text-amber-700 mb-1.5">Weaknesses</h3>
                  <ul className="list-disc pl-5 text-xs text-slate-700 space-y-1">
                    {report.weaknesses.map((w) => (
                      <li key={w}>{w}</li>
                    ))}
                  </ul>
                </div>
              </div>
            )}
          </Card>
        )}

        <section aria-labelledby="transcript-heading" className="space-y-4">
          <h2 id="transcript-heading" className="text-lg font-semibold text-slate-950">
            Transcript
          </h2>
          {report.transcript.length === 0 ? (
            <EmptyState icon={ClipboardCheck} title="No questions yet" description="The transcript is empty." />
          ) : (
            report.transcript.map((t, idx) => (
              <Card key={t.order} className="space-y-3">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="text-xs font-bold text-slate-800">Question {idx + 1}</span>
                  {t.is_follow_up && <Badge variant="purple" size="sm">Follow-up</Badge>}
                  {t.skill_tag && <Badge variant="neutral" size="sm">{t.skill_tag}</Badge>}
                  {t.overall_score !== null && (
                    <span className="ml-auto text-xs text-indigo-700 font-semibold">
                      Answer score: {Math.round(t.overall_score)}/100
                    </span>
                  )}
                </div>
                <p className="text-sm font-medium text-slate-900 whitespace-pre-wrap">{t.question}</p>

                {t.answer === null ? (
                  <p className="text-xs text-slate-500 italic">Not answered.</p>
                ) : (
                  <div className="bg-slate-50 border border-slate-200 rounded-lg p-3 text-sm text-slate-700 whitespace-pre-wrap">
                    <div className="text-[10px] uppercase tracking-wider text-slate-500 mb-1">Candidate answer</div>
                    {t.answer}
                  </div>
                )}

                {t.rubric.length > 0 && (
                  <table className="w-full text-left text-xs border-collapse">
                    <caption className="sr-only">Rubric for question {idx + 1}</caption>
                    <thead>
                      <tr className="border-b border-slate-200 text-[10px] uppercase tracking-wider text-slate-500">
                        <th scope="col" className="py-2 pr-3 w-28">Criterion</th>
                        <th scope="col" className="py-2 pr-3 w-16">Score</th>
                        <th scope="col" className="py-2">Justification</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-slate-200/60 align-top">
                      {orderRubric(t.rubric, report.rubric_order).map((r) => (
                        <tr key={r.criterion}>
                          <th scope="row" className="py-2 pr-3 font-semibold text-slate-800">{label(r.criterion)}</th>
                          <td className="py-2 pr-3 font-mono text-slate-900">{scoreText(r.score)}</td>
                          <td className="py-2 text-slate-700">
                            {r.justification ? (
                              <>
                                {r.justification}
                                {r.justification_source && SOURCE_LABEL[r.justification_source] && (
                                  <span className="block text-[10px] text-slate-500 mt-0.5">
                                    {SOURCE_LABEL[r.justification_source]}
                                  </span>
                                )}
                              </>
                            ) : (
                              <span className="text-slate-500 italic">No written justification stored.</span>
                            )}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                )}

                {t.feedback && <p className="text-xs text-slate-600">Feedback: {t.feedback}</p>}
              </Card>
            ))
          )}
        </section>

        {report.disclaimer && (
          <Alert variant="info" title="Disclaimer">
            <span className="inline-flex items-start gap-1.5">
              <Info className="w-3.5 h-3.5 mt-0.5 shrink-0" aria-hidden="true" />
              {report.disclaimer}
            </span>
          </Alert>
        )}
      </div>
    </AppLayout>
  );
};
