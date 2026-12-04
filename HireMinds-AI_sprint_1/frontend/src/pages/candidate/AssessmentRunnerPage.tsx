import React, { useCallback, useEffect, useRef, useState } from 'react';
import { useParams, useNavigate } from 'react-router-dom';
import axios from 'axios';
import { AppLayout } from '../../components/layout/AppLayout';
import { Card } from '../../components/ui/Card';
import { Button } from '../../components/ui/Button';
import { Badge } from '../../components/ui/Badge';
import { Alert } from '../../components/ui/Alert';
import { LoadingSpinner } from '../../components/ui/LoadingSpinner';
import { EmptyState } from '../../components/ui/EmptyState';
import { CountdownBadge, useCountdown } from '../../components/assessment/Countdown';
import { AttemptResultView } from '../../components/assessment/AttemptResultView';
import { assessmentService } from '../../services/assessmentService';
import { getErrorMessage } from '../../services/api';
import type {
  AssessmentQuestionPublic,
  AttemptAnswerInput,
  AttemptResult,
  AttemptStart,
} from '../../types/assessment';
import { Clock, Code, ListOrdered, ArrowRight, ArrowLeft, Send } from 'lucide-react';
import { parseServerDate } from '../../utils/datetime';

type AnswerMap = Record<number, { selected_option?: string; code?: string }>;
type SaveState = 'idle' | 'saving' | 'saved' | 'error';

const AUTOSAVE_DELAY_MS = 1500;
const storageKey = (attemptId: number) => `hm_assessment_answers_${attemptId}`;

const toInputs = (answers: AnswerMap, questionIds?: number[]): AttemptAnswerInput[] => {
  const ids = questionIds ?? Object.keys(answers).map(Number);
  return ids
    .map((id) => ({ question_id: id, selected_option: answers[id]?.selected_option, code: answers[id]?.code }))
    .filter((a) => questionIds !== undefined || a.selected_option !== undefined || Boolean(a.code));
};

const isConflict = (err: unknown): boolean => axios.isAxiosError(err) && err.response?.status === 409;

export const AssessmentRunnerPage: React.FC = () => {
  const { assessmentId } = useParams<{ assessmentId: string }>();
  const navigate = useNavigate();

  const [attempt, setAttempt] = useState<AttemptStart | null>(null);
  const [result, setResult] = useState<AttemptResult | null>(null);
  const [resultTitle, setResultTitle] = useState('Technical Assessment');
  const [resultPassing, setResultPassing] = useState<number | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const [loading, setLoading] = useState(true);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [saveState, setSaveState] = useState<SaveState>('idle');

  const [currentIdx, setCurrentIdx] = useState(0);
  const [userAnswers, setUserAnswers] = useState<AnswerMap>({});
  const [deadlineMs, setDeadlineMs] = useState<number | null>(null);

  const answersRef = useRef<AnswerMap>({});
  const dirtyRef = useRef(false);
  const autoSubmittedRef = useRef(false);
  const finishedRef = useRef(false);
  const saveTimer = useRef<number | undefined>(undefined);

  const secondsLeft = useCountdown(deadlineMs);

  // Finished attempts (submitted, evaluated, or closed by the server clock) show the result.
  const showResult = useCallback(
    async (id: number, message: string | null) => {
      finishedRef.current = true;
      window.clearTimeout(saveTimer.current);
      const mine = await assessmentService.getMyAttemptForAssessment(id);
      // Title and pass mark come from the invitation list; best effort.
      const items = await assessmentService.getCandidateAssessments().catch(() => []);
      const info = items.find((i) => i.id === id);
      if (info) {
        setResultTitle(info.title);
        setResultPassing(info.passing_score);
      }
      if (!mine) throw new Error('Could not load your result. Open the assessment list and try again.');
      setNotice(message);
      setResult(mine);
    },
    []
  );

  const initAssessment = useCallback(async () => {
    if (!assessmentId) return;
    setLoading(true);
    setError(null);
    const id = parseInt(assessmentId, 10);
    try {
      const res = await assessmentService.startAttempt(id);
      if (res.status !== 'in_progress') {
        await showResult(id, null);
        return;
      }
      let restored: AnswerMap = {};
      try {
        // The server does not echo saved answers back, so the autosave also
        // lives in this browser; the server copy is what an auto-submit uses.
        const raw = localStorage.getItem(storageKey(res.attempt_id));
        if (raw) restored = JSON.parse(raw) as AnswerMap;
      } catch {
        restored = {};
      }
      answersRef.current = restored;
      setUserAnswers(restored);
      setAttempt(res);
      setResultTitle(res.title);
      setResultPassing(res.passing_score);
      const secs =
        res.seconds_remaining ??
        (res.expires_at ? Math.round((parseServerDate(res.expires_at).getTime() - Date.now()) / 1000) : res.duration_minutes * 60);
      setDeadlineMs(Date.now() + Math.max(0, secs) * 1000);
    } catch (err) {
      if (isConflict(err)) {
        try {
          await showResult(id, getErrorMessage(err));
        } catch (inner) {
          setError(getErrorMessage(inner));
        }
      } else {
        setError(getErrorMessage(err));
      }
    } finally {
      setLoading(false);
    }
  }, [assessmentId, showResult]);

  useEffect(() => {
    void initAssessment();
    return () => window.clearTimeout(saveTimer.current);
  }, [initAssessment]);

  const timeIsUp = useCallback(
    async (message: string) => {
      if (!attempt || finishedRef.current) return;
      try {
        await showResult(attempt.assessment_id, message);
      } catch (err) {
        setError(getErrorMessage(err));
      }
    },
    [attempt, showResult]
  );

  const flushSave = useCallback(async () => {
    if (!attempt || finishedRef.current || !dirtyRef.current) return;
    dirtyRef.current = false;
    setSaveState('saving');
    try {
      const res = await assessmentService.saveProgress(attempt.attempt_id, toInputs(answersRef.current));
      if (typeof res.seconds_remaining === 'number') {
        setDeadlineMs(Date.now() + res.seconds_remaining * 1000);
      }
      setSaveState('saved');
    } catch (err) {
      if (isConflict(err)) {
        await timeIsUp(getErrorMessage(err));
        return;
      }
      dirtyRef.current = true; // retry on the next change
      setSaveState('error');
    }
  }, [attempt, timeIsUp]);

  const scheduleSave = useCallback(() => {
    dirtyRef.current = true;
    window.clearTimeout(saveTimer.current);
    saveTimer.current = window.setTimeout(() => void flushSave(), AUTOSAVE_DELAY_MS);
  }, [flushSave]);

  const updateAnswer = (questionId: number, patch: { selected_option?: string; code?: string }) => {
    if (!attempt || submitting) return;
    const next = { ...answersRef.current, [questionId]: { ...answersRef.current[questionId], ...patch } };
    answersRef.current = next;
    setUserAnswers(next);
    try {
      localStorage.setItem(storageKey(attempt.attempt_id), JSON.stringify(next));
    } catch {
      // storage full or blocked: the server autosave still covers us
    }
    scheduleSave();
  };

  const submit = useCallback(
    async (auto: boolean) => {
      if (!attempt || submitting || finishedRef.current) return;
      setSubmitting(true);
      setError(null);
      window.clearTimeout(saveTimer.current);
      try {
        const ids = attempt.questions.map((q) => q.id);
        const res = await assessmentService.submitAttempt(attempt.attempt_id, toInputs(answersRef.current, ids));
        finishedRef.current = true;
        localStorage.removeItem(storageKey(attempt.attempt_id));
        setNotice(auto ? 'Time ran out, so your answers were submitted automatically.' : null);
        setResult(res);
      } catch (err) {
        if (isConflict(err)) {
          // The server already closed the attempt (deadline passed or double submit).
          try {
            await showResult(attempt.assessment_id, getErrorMessage(err));
          } catch (inner) {
            setError(getErrorMessage(inner));
          }
        } else {
          setError(getErrorMessage(err));
          if (auto) autoSubmittedRef.current = false; // allow a retry on the next tick
        }
      } finally {
        setSubmitting(false);
      }
    },
    [attempt, submitting, showResult]
  );

  // Auto-submit exactly once when the clock reaches zero.
  useEffect(() => {
    if (secondsLeft === 0 && attempt && !autoSubmittedRef.current && !finishedRef.current) {
      autoSubmittedRef.current = true;
      void submit(true);
    }
  }, [secondsLeft, attempt, submit]);

  const handleManualSubmit = () => {
    if (!window.confirm('Submit your assessment now? You cannot change your answers after submission.')) return;
    void submit(false);
  };

  if (loading) {
    return (
      <AppLayout>
        <LoadingSpinner fullPage label="Loading your assessment..." />
      </AppLayout>
    );
  }

  if (result) {
    return (
      <AppLayout>
        <AttemptResultView
          title={resultTitle}
          result={result}
          passingScore={resultPassing}
          notice={notice}
          actions={
            <>
              <Button variant="secondary" onClick={() => navigate('/candidate/assessments')}>
                My assessments
              </Button>
              <Button variant="primary" onClick={() => navigate('/candidate/dashboard')}>
                Dashboard
              </Button>
            </>
          }
        />
      </AppLayout>
    );
  }

  if (!attempt) {
    return (
      <AppLayout>
        <div className="max-w-xl mx-auto py-12 space-y-4 text-center">
          {error ? <Alert variant="danger">{error}</Alert> : <p className="text-slate-400">Assessment not found or expired.</p>}
          <div className="flex justify-center gap-2">
            <Button variant="secondary" onClick={() => void initAssessment()}>
              Retry
            </Button>
            <Button variant="ghost" onClick={() => navigate('/candidate/assessments')}>
              Back to assessments
            </Button>
          </div>
        </div>
      </AppLayout>
    );
  }

  const questions = attempt.questions;
  const currentQ: AssessmentQuestionPublic | undefined = questions[currentIdx];
  const isAnswered = (q: AssessmentQuestionPublic) =>
    userAnswers[q.id]?.selected_option !== undefined || Boolean(userAnswers[q.id]?.code);
  const answeredCount = questions.filter(isAnswered).length;
  const progressPct = questions.length > 0 ? (answeredCount / questions.length) * 100 : 0;

  const saveLabel =
    saveState === 'saving'
      ? 'Saving...'
      : saveState === 'saved'
      ? 'All answers saved'
      : saveState === 'error'
      ? 'Could not save - will retry on your next change'
      : 'Answers save automatically';

  return (
    <AppLayout>
      <div className="max-w-4xl mx-auto space-y-6">
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 bg-slate-900 border border-slate-800 rounded-xl p-4">
          <div>
            <h1 className="text-lg font-bold text-white">{attempt.title}</h1>
            <div className="flex flex-wrap items-center gap-3 text-xs text-slate-400 mt-1">
              <span>
                Question {currentIdx + 1} of {questions.length}
              </span>
              <span aria-hidden="true">•</span>
              <span className="flex items-center gap-1">
                <Clock className="w-3.5 h-3.5 text-indigo-400" aria-hidden="true" />
                {attempt.duration_minutes} min allowed
              </span>
              <span aria-hidden="true">•</span>
              <span aria-live="polite" className={saveState === 'error' ? 'text-amber-300' : ''}>
                {saveLabel}
              </span>
            </div>
          </div>

          <div className="flex items-center gap-3">
            <CountdownBadge secondsLeft={secondsLeft} />
            <Button
              variant="success"
              size="sm"
              onClick={handleManualSubmit}
              isLoading={submitting}
              disabled={submitting}
              leftIcon={<Send className="w-4 h-4" />}
            >
              Finish & Submit
            </Button>
          </div>
        </div>

        {secondsLeft !== null && secondsLeft > 0 && secondsLeft <= 60 && (
          <Alert variant="error" title="Less than 1 minute left">
            Your answers are submitted automatically when the timer reaches zero.
          </Alert>
        )}
        {secondsLeft !== null && secondsLeft > 60 && secondsLeft <= 300 && (
          <Alert variant="warning" title="5 minutes left">
            Review your answers. They are submitted automatically when the timer reaches zero.
          </Alert>
        )}
        {submitting && <Alert variant="info">Submitting your answers...</Alert>}

        {error && (
          <Alert variant="danger" onClose={() => setError(null)}>
            {error}
          </Alert>
        )}

        <div
          className="w-full bg-slate-800 rounded-full h-1.5 overflow-hidden"
          role="progressbar"
          aria-label="Questions answered"
          aria-valuemin={0}
          aria-valuemax={questions.length}
          aria-valuenow={answeredCount}
        >
          <div className="bg-indigo-500 h-full transition-all duration-300" style={{ width: `${progressPct}%` }} />
        </div>

        {currentQ ? (
          <Card className="p-6">
            <fieldset disabled={submitting} className="border-0 p-0 m-0 min-w-0">
              <legend className="sr-only">
                Question {currentIdx + 1} of {questions.length}
              </legend>
              <div className="flex items-center justify-between mb-4">
                <div className="flex items-center gap-2">
                  <Badge variant={currentQ.question_type === 'mcq' ? 'primary' : 'purple'}>
                    {currentQ.question_type === 'mcq' ? 'Multiple Choice' : 'Coding Challenge'}
                  </Badge>
                  {currentQ.skill_tag && <Badge variant="neutral">{currentQ.skill_tag}</Badge>}
                  <Badge variant="cyan">{currentQ.difficulty}</Badge>
                </div>
                <span className="text-xs text-slate-400 font-medium">{currentQ.points} Points</span>
              </div>

              <h2 className="text-base font-medium text-slate-100 mb-6 leading-relaxed whitespace-pre-line">
                {currentQ.prompt}
              </h2>

              {currentQ.question_type === 'mcq' && (
                <div className="space-y-3" role="radiogroup" aria-label="Answer options">
                  {currentQ.options.map((option) => {
                    const isSelected = userAnswers[currentQ.id]?.selected_option === option.key;
                    return (
                      <label
                        key={option.key}
                        className={`flex items-start gap-3 p-3.5 rounded-xl border transition-all cursor-pointer ${
                          isSelected
                            ? 'bg-indigo-600/15 border-indigo-500 text-white shadow-sm'
                            : 'bg-slate-950/70 border-slate-800 text-slate-300 hover:border-slate-700 hover:bg-slate-900/60'
                        }`}
                      >
                        <input
                          type="radio"
                          name={`question-${currentQ.id}`}
                          checked={isSelected}
                          onChange={() => updateAnswer(currentQ.id, { selected_option: option.key })}
                          className="mt-1 text-indigo-600 focus:ring-indigo-500"
                        />
                        <div className="text-sm">
                          <strong className="text-slate-200 mr-2">{option.label ?? option.key}.</strong>
                          {option.text}
                        </div>
                      </label>
                    );
                  })}
                </div>
              )}

              {currentQ.question_type === 'coding' && (
                <div className="space-y-4">
                  <div className="bg-slate-950 border border-slate-800 rounded-lg p-3">
                    <div className="flex items-center justify-between text-xs text-slate-400 mb-2 pb-2 border-b border-slate-800">
                      <span className="flex items-center gap-1 font-mono">
                        <Code className="w-3.5 h-3.5 text-indigo-400" aria-hidden="true" /> Language:{' '}
                        {currentQ.language || 'python'}
                      </span>
                      {currentQ.function_name && (
                        <span className="font-mono text-indigo-300">Target function: {currentQ.function_name}()</span>
                      )}
                    </div>
                    <label htmlFor={`code-${currentQ.id}`} className="sr-only">
                      Your solution
                    </label>
                    <textarea
                      id={`code-${currentQ.id}`}
                      rows={12}
                      value={userAnswers[currentQ.id]?.code ?? currentQ.starter_code ?? ''}
                      onChange={(e) => updateAnswer(currentQ.id, { code: e.target.value })}
                      placeholder="# Write your solution here..."
                      className="w-full bg-slate-900 text-slate-200 font-mono text-xs p-3 rounded border border-slate-800 focus:outline-none focus:border-indigo-500 resize-y"
                      spellCheck={false}
                    />
                  </div>

                  {currentQ.sample_test_cases && currentQ.sample_test_cases.length > 0 && (
                    <div className="bg-slate-950/60 border border-slate-800/80 rounded-lg p-3">
                      <div className="text-xs font-semibold text-slate-400 mb-2 uppercase tracking-wider">
                        Sample Test Cases:
                      </div>
                      <div className="space-y-2">
                        {currentQ.sample_test_cases.map((tc, i) => (
                          <div
                            key={i}
                            className="text-xs font-mono bg-slate-900/90 p-2 rounded border border-slate-800 text-slate-300 flex items-center justify-between"
                          >
                            <div>
                              <span className="text-slate-500">Input:</span> {JSON.stringify(tc.input)}
                            </div>
                            <div>
                              <span className="text-slate-500">Expected:</span>{' '}
                              <span className="text-indigo-300">{JSON.stringify(tc.expected)}</span>
                            </div>
                          </div>
                        ))}
                      </div>
                    </div>
                  )}
                </div>
              )}

              <div className="flex items-center justify-between gap-4 mt-8 pt-4 border-t border-slate-800">
                <Button
                  variant="secondary"
                  size="sm"
                  onClick={() => setCurrentIdx((prev) => Math.max(0, prev - 1))}
                  disabled={currentIdx === 0 || submitting}
                  leftIcon={<ArrowLeft className="w-4 h-4" />}
                >
                  Previous
                </Button>

                <div className="flex gap-1.5 overflow-x-auto max-w-xs">
                  {questions.map((q, idx) => (
                    <button
                      key={q.id}
                      type="button"
                      onClick={() => setCurrentIdx(idx)}
                      aria-label={`Go to question ${idx + 1}${isAnswered(q) ? ' (answered)' : ''}`}
                      aria-current={idx === currentIdx ? 'step' : undefined}
                      className={`w-7 h-7 rounded text-xs font-medium transition-all ${
                        idx === currentIdx
                          ? 'bg-indigo-600 text-white font-bold ring-2 ring-indigo-400 ring-offset-1 ring-offset-slate-900'
                          : isAnswered(q)
                          ? 'bg-emerald-950/80 text-emerald-400 border border-emerald-500/40'
                          : 'bg-slate-800 text-slate-400 hover:text-white'
                      }`}
                    >
                      {idx + 1}
                    </button>
                  ))}
                </div>

                <Button
                  variant="primary"
                  size="sm"
                  onClick={() => setCurrentIdx((prev) => Math.min(questions.length - 1, prev + 1))}
                  disabled={currentIdx === questions.length - 1 || submitting}
                  rightIcon={<ArrowRight className="w-4 h-4" />}
                >
                  Next
                </Button>
              </div>
            </fieldset>
          </Card>
        ) : (
          <EmptyState
            icon={ListOrdered}
            title="No questions in this assessment"
            description="The assessment doesn't appear to contain any questions."
          />
        )}
      </div>
    </AppLayout>
  );
};
