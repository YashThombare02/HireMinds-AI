import React from 'react';
import { Award, CircleSlash, CheckCircle2, XCircle, MinusCircle } from 'lucide-react';
import { Card } from '../ui/Card';
import { Badge } from '../ui/Badge';
import { Alert } from '../ui/Alert';
import type { AnswerResult, AttemptResult } from '../../types/assessment';

const pct = (v: number | null | undefined): string => (v === null || v === undefined ? 'N/A' : `${Math.round(v)}%`);

/** True when part of the attempt (coding) is excluded from the score. */
export function isPartiallyEvaluated(result: Pick<AttemptResult, 'status' | 'evaluation_complete'>): boolean {
  return result.status === 'partially_evaluated' || result.evaluation_complete === false;
}

const AnswerRow: React.FC<{ answer: AnswerResult; index: number }> = ({ answer, index }) => {
  const notEvaluated = answer.evaluation_status === 'not_evaluated';
  const unanswered = answer.evaluation_status === 'unanswered';
  let badge: React.ReactNode;
  if (notEvaluated) {
    // Never shown as wrong: the sandbox was unavailable, so nothing was judged.
    badge = (
      <Badge variant="neutral" icon={<CircleSlash className="w-3 h-3" aria-hidden="true" />}>
        Not evaluated
      </Badge>
    );
  } else if (unanswered) {
    badge = (
      <Badge variant="neutral" icon={<MinusCircle className="w-3 h-3" aria-hidden="true" />}>
        Unanswered
      </Badge>
    );
  } else if (answer.is_correct === true) {
    badge = (
      <Badge variant="success" icon={<CheckCircle2 className="w-3 h-3" aria-hidden="true" />}>
        Correct
      </Badge>
    );
  } else if (answer.is_correct === false) {
    badge = (
      <Badge variant="danger" icon={<XCircle className="w-3 h-3" aria-hidden="true" />}>
        Incorrect
      </Badge>
    );
  } else {
    badge = <Badge variant="neutral">{answer.evaluation_status.replace(/_/g, ' ')}</Badge>;
  }

  return (
    <li className="flex items-center justify-between gap-3 py-2.5 text-xs">
      <div className="flex items-center gap-2 min-w-0">
        <span className="font-semibold text-slate-800">Question {index + 1}</span>
        <Badge variant={answer.question_type === 'mcq' ? 'primary' : 'purple'} size="sm">
          {answer.question_type === 'mcq' ? 'MCQ' : 'Coding'}
        </Badge>
      </div>
      <div className="flex items-center gap-3 shrink-0">
        {notEvaluated ? (
          <span className="text-slate-500">excluded from score</span>
        ) : (
          <span className="text-slate-600">
            {answer.points_awarded}/{answer.max_points} pts
          </span>
        )}
        {badge}
      </div>
    </li>
  );
};

export const AttemptResultView: React.FC<{
  title: string;
  result: AttemptResult;
  /** Unknown when the attempt was reopened without the assessment's settings. */
  passingScore?: number | null;
  notice?: string | null;
  actions?: React.ReactNode;
}> = ({ title, result, passingScore, notice, actions }) => {
  const partial = isPartiallyEvaluated(result);
  const score = result.score ?? null;
  const known = score !== null && passingScore !== null && passingScore !== undefined;
  const passed = known ? (score as number) >= (passingScore as number) : null;

  return (
    <div className="max-w-3xl mx-auto space-y-6">
      {notice && <Alert variant="warning">{notice}</Alert>}
      <Card className="text-center py-8">
        <div className="w-16 h-16 rounded-full bg-slate-100 flex items-center justify-center mx-auto mb-4">
          <Award className={`w-8 h-8 ${passed ? 'text-emerald-700' : 'text-amber-700'}`} aria-hidden="true" />
        </div>
        <h1 className="text-2xl font-bold text-slate-950 mb-1">{title}</h1>
        <p className="text-xs text-slate-600 mb-6">
          {partial ? 'Partially evaluated' : 'Assessment evaluation completed'}
        </p>

        <div className="inline-flex flex-wrap items-center justify-center gap-6 bg-slate-50 p-5 rounded-2xl border border-slate-200">
          <div>
            <div className="text-xs text-slate-600 uppercase tracking-wider font-semibold">
              {partial ? 'Score (evaluated part)' : 'Overall score'}
            </div>
            <div className="text-3xl font-extrabold text-slate-950 mt-1">{pct(score)}</div>
          </div>
          {passingScore !== null && passingScore !== undefined && (
            <>
              <div className="w-px h-10 bg-slate-100 hidden sm:block" />
              <div>
                <div className="text-xs text-slate-600 uppercase tracking-wider font-semibold">
                  Passing threshold
                </div>
                <div className="text-3xl font-extrabold text-slate-700 mt-1">{passingScore}%</div>
              </div>
            </>
          )}
          {passed !== null && (
            <>
              <div className="w-px h-10 bg-slate-100 hidden sm:block" />
              <div>
                <div className="text-xs text-slate-600 uppercase tracking-wider font-semibold">Outcome</div>
                <div className="mt-1">
                  <Badge variant={passed ? 'success' : 'danger'}>{passed ? 'Passed' : 'Below pass mark'}</Badge>
                </div>
              </div>
            </>
          )}
        </div>

        <div className="grid grid-cols-2 gap-4 max-w-md mx-auto mt-6 text-xs text-slate-700">
          <div className="bg-white p-3 rounded-lg border border-slate-200">
            MCQ score: <strong className="text-slate-950">{pct(result.mcq_score)}</strong>
          </div>
          <div className="bg-white p-3 rounded-lg border border-slate-200">
            Coding score:{' '}
            <strong className="text-slate-950">
              {result.coding_score === null || result.coding_score === undefined ? 'Not evaluated' : pct(result.coding_score)}
            </strong>
          </div>
        </div>

        {partial && (
          <div className="max-w-xl mx-auto mt-6 text-left">
            <Alert variant="info" title="Partially evaluated">
              Some answers (usually coding) could not be evaluated because the code sandbox was unavailable. They are
              stored and excluded from the score above; they are not counted as wrong.
            </Alert>
          </div>
        )}

        {result.limitations.length > 0 && (
          <ul className="max-w-xl mx-auto mt-4 text-left text-[11px] text-slate-600 list-disc pl-5 space-y-1">
            {result.limitations.map((l) => (
              <li key={l}>{l}</li>
            ))}
          </ul>
        )}

        {actions && <div className="flex justify-center gap-3 mt-8">{actions}</div>}
      </Card>

      {result.answers.length > 0 && (
        <Card>
          <h2 className="text-sm font-semibold text-slate-900 mb-2">Per-question breakdown</h2>
          <ul className="divide-y divide-slate-200">
            {result.answers.map((a, i) => (
              <AnswerRow key={a.question_id} answer={a} index={i} />
            ))}
          </ul>
        </Card>
      )}
    </div>
  );
};
