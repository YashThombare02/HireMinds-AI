import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { useNavigate, useParams } from 'react-router-dom';
import axios from 'axios';
import { Bot, CheckCircle2, Clock, Send, User, TimerOff, Info } from 'lucide-react';
import { AppLayout } from '../../components/layout/AppLayout';
import { Card } from '../../components/ui/Card';
import { Button } from '../../components/ui/Button';
import { Badge } from '../../components/ui/Badge';
import { Alert } from '../../components/ui/Alert';
import { LoadingSpinner } from '../../components/ui/LoadingSpinner';
import { CountdownBadge, useCountdown } from '../../components/assessment/Countdown';
import { interviewService } from '../../services/interviewService';
import { getErrorMessage } from '../../services/api';
import type { InterviewQuestionPublic, InterviewSessionInfo } from '../../types/interview';
import { parseServerDate } from '../../utils/datetime';

const MAX_ANSWER_CHARS = 10000;

interface ChatMessage {
  key: string;
  role: 'interviewer' | 'candidate';
  text: string;
  followUp?: boolean;
  skill?: string | null;
}

type Ending = null | { kind: 'completed' } | { kind: 'timeup'; message: string } | { kind: 'unavailable'; message: string };

/** Rebuild the conversation from the session so a reload shows exactly what was already said. */
function buildHistory(session: InterviewSessionInfo): ChatMessage[] {
  const answers = new Map((session.answers ?? []).map((a) => [a.question_id, a.answer_text]));
  const messages: ChatMessage[] = [];
  const ordered = [...(session.questions ?? [])].sort((a, b) => a.order_index - b.order_index);
  for (const q of ordered) {
    const answer = answers.get(q.id);
    // Only questions already shown to the candidate: answered ones and the current one.
    if (answer === undefined && q.id !== session.current_question?.id) continue;
    messages.push({ key: `q${q.id}`, role: 'interviewer', text: q.prompt, followUp: q.is_follow_up, skill: q.skill_tag });
    if (answer !== undefined) messages.push({ key: `a${q.id}`, role: 'candidate', text: answer });
  }
  return messages;
}

export const OfficialInterviewPage: React.FC = () => {
  const { applicationId } = useParams<{ applicationId: string }>();
  const navigate = useNavigate();

  const [session, setSession] = useState<InterviewSessionInfo | null>(null);
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [question, setQuestion] = useState<InterviewQuestionPublic | null>(null);
  const [answeredCount, setAnsweredCount] = useState(0);
  const [draft, setDraft] = useState('');
  const [loading, setLoading] = useState(true);
  const [sending, setSending] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [ending, setEnding] = useState<Ending>(null);

  const bottomRef = useRef<HTMLDivElement | null>(null);

  const deadlineMs = useMemo(
    () => (session?.deadline_at ? parseServerDate(session.deadline_at).getTime() : null),
    [session?.deadline_at]
  );
  const secondsLeft = useCountdown(deadlineMs);
  const timedOut = secondsLeft === 0 && ending === null;

  const load = useCallback(async () => {
    if (!applicationId) return;
    setLoading(true);
    setError(null);
    try {
      // Starting again returns the same in-progress session, so this is also the resume path.
      const s = await interviewService.startOfficialInterview(parseInt(applicationId, 10));
      setSession(s);
      setMessages(buildHistory(s));
      setAnsweredCount(s.answers?.length ?? 0);
      let current = s.current_question ?? null;
      if (!current && s.status !== 'completed') {
        const cq = await interviewService.getCurrentQuestion(s.id);
        current = cq.current_question;
        setAnsweredCount(cq.answered_count);
        if (cq.is_completed) setEnding({ kind: 'completed' });
        if (current) {
          setMessages((m) => [
            ...m,
            { key: `q${current!.id}`, role: 'interviewer', text: current!.prompt, followUp: current!.is_follow_up, skill: current!.skill_tag },
          ]);
        }
      }
      setQuestion(current);
      if (s.status === 'completed') setEnding({ kind: 'completed' });
    } catch (err) {
      const status = axios.isAxiosError(err) ? err.response?.status : undefined;
      if (status === 409) {
        setEnding({ kind: 'unavailable', message: getErrorMessage(err) });
      } else if (status === 404) {
        setEnding({ kind: 'unavailable', message: 'We could not find an interview for this application.' });
      } else {
        setError(getErrorMessage(err));
      }
    } finally {
      setLoading(false);
    }
  }, [applicationId]);

  useEffect(() => {
    void load();
  }, [load]);

  useEffect(() => {
    bottomRef.current?.scrollIntoView?.({ behavior: 'smooth', block: 'end' });
  }, [messages, sending]);

  const send = async () => {
    const text = draft.trim();
    if (!session || !question || !text || sending || timedOut) return;
    setSending(true);
    setError(null);
    try {
      const res = await interviewService.submitAnswer(session.id, question.id, text);
      const next: ChatMessage[] = [{ key: `a${question.id}`, role: 'candidate', text }];
      if (res.next_question) {
        next.push({
          key: `q${res.next_question.id}`,
          role: 'interviewer',
          text: res.next_question.prompt,
          followUp: res.next_question.is_follow_up,
          skill: res.next_question.skill_tag,
        });
      }
      setMessages((m) => [...m, ...next]);
      setAnsweredCount((n) => n + 1);
      setDraft('');
      setQuestion(res.next_question);
      if (res.is_completed || !res.next_question) setEnding({ kind: 'completed' });
    } catch (err) {
      if (axios.isAxiosError(err) && err.response?.status === 409) {
        setEnding({ kind: 'timeup', message: getErrorMessage(err) });
      } else {
        setError(getErrorMessage(err)); // the draft stays so the candidate can retry
      }
    } finally {
      setSending(false);
    }
  };

  if (loading) {
    return (
      <AppLayout>
        <LoadingSpinner fullPage label="Preparing your interview..." />
      </AppLayout>
    );
  }

  if (ending?.kind === 'unavailable') {
    return (
      <AppLayout>
        <div className="max-w-xl mx-auto py-12 space-y-4">
          <Alert variant="warning" title="Interview not available">
            {ending.message}
          </Alert>
          <Button variant="secondary" onClick={() => navigate('/candidate/dashboard')}>
            Back to dashboard
          </Button>
        </div>
      </AppLayout>
    );
  }

  if (!session) {
    return (
      <AppLayout>
        <div className="max-w-xl mx-auto py-12 space-y-4 text-center">
          <Alert variant="danger">{error ?? 'Interview could not be loaded.'}</Alert>
          <div className="flex justify-center gap-2">
            <Button variant="secondary" onClick={() => void load()}>
              Retry
            </Button>
            <Button variant="ghost" onClick={() => navigate('/candidate/dashboard')}>
              Back to dashboard
            </Button>
          </div>
        </div>
      </AppLayout>
    );
  }

  // The recruiter decides the outcome, so a finished interview never shows a verdict or score.
  if (ending?.kind === 'completed' || ending?.kind === 'timeup' || timedOut) {
    const timeup = ending?.kind === 'timeup' || timedOut;
    return (
      <AppLayout>
        <div className="max-w-xl mx-auto py-12">
          <Card className="text-center py-10 space-y-3">
            <div className="w-14 h-14 rounded-full bg-slate-100 flex items-center justify-center mx-auto">
              {timeup ? (
                <TimerOff className="w-7 h-7 text-amber-700" aria-hidden="true" />
              ) : (
                <CheckCircle2 className="w-7 h-7 text-emerald-700" aria-hidden="true" />
              )}
            </div>
            <h1 className="text-xl font-bold text-slate-950">{timeup ? 'Time is up' : 'Interview complete'}</h1>
            <p className="text-sm text-slate-700">
              {timeup
                ? ending?.kind === 'timeup'
                  ? ending.message
                  : 'The interview time has ended. The answers you already gave have been recorded.'
                : 'Thank you. Your answers have been recorded.'}
            </p>
            <p className="text-xs text-slate-600">
              The hiring team will review your interview and decide on next steps. You will be notified of any
              update to your application.
            </p>
            <div className="pt-2">
              <Button variant="primary" onClick={() => navigate('/candidate/dashboard')}>
                Back to dashboard
              </Button>
            </div>
          </Card>
        </div>
      </AppLayout>
    );
  }

  const total = session.target_question_count;

  return (
    <AppLayout>
      <div className="max-w-3xl mx-auto space-y-4">
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 bg-white border border-slate-200 rounded-xl p-4">
          <div>
            <h1 className="text-lg font-bold text-slate-950 flex items-center gap-2">
              <Bot className="w-5 h-5 text-indigo-700" aria-hidden="true" />
              {session.title || 'Interview'}
            </h1>
            <div className="flex flex-wrap items-center gap-2 text-xs text-slate-600 mt-1">
              <Badge variant="primary" size="sm">
                Official interview
              </Badge>
              <span>
                {answeredCount} of about {total} questions answered
              </span>
            </div>
          </div>
          <CountdownBadge secondsLeft={secondsLeft} label="Interview time remaining" />
        </div>

        {secondsLeft !== null && secondsLeft > 0 && secondsLeft <= 60 && (
          <Alert variant="error" title="Less than 1 minute left">
            Send your current answer now. The interview closes when the timer reaches zero.
          </Alert>
        )}
        {secondsLeft !== null && secondsLeft > 60 && secondsLeft <= 300 && (
          <Alert variant="warning" title="5 minutes left">
            Keep your answers focused. The interview closes when the timer reaches zero.
          </Alert>
        )}

        <Alert variant="info">
          <span className="inline-flex items-center gap-1.5">
            <Info className="w-3.5 h-3.5" aria-hidden="true" />
            You can leave and come back: your progress is saved and the timer keeps running.
          </span>
        </Alert>

        {error && (
          <Alert variant="danger" onClose={() => setError(null)}>
            {error}
          </Alert>
        )}

        <Card className="p-0 overflow-hidden">
          <div
            className="max-h-[55vh] overflow-y-auto p-4 space-y-4"
            role="log"
            aria-live="polite"
            aria-label="Interview conversation"
          >
            {messages.map((m) => (
              <div key={m.key} className={`flex gap-3 ${m.role === 'candidate' ? 'flex-row-reverse' : ''}`}>
                <div
                  className={`w-8 h-8 rounded-full flex items-center justify-center shrink-0 ${
                    m.role === 'candidate' ? 'bg-indigo-600' : 'bg-slate-100'
                  }`}
                  aria-hidden="true"
                >
                  {m.role === 'candidate' ? <User className="w-4 h-4 text-slate-950" /> : <Bot className="w-4 h-4 text-indigo-700" />}
                </div>
                <div
                  className={`max-w-[85%] rounded-xl px-3.5 py-2.5 text-sm whitespace-pre-wrap leading-relaxed ${
                    m.role === 'candidate'
                      ? 'bg-indigo-600/20 border border-indigo-500/30 text-slate-900'
                      : 'bg-slate-50 border border-slate-200 text-slate-800'
                  }`}
                >
                  <span className="sr-only">{m.role === 'candidate' ? 'You: ' : 'Interviewer: '}</span>
                  {m.role === 'interviewer' && (m.followUp || m.skill) && (
                    <div className="flex gap-1.5 mb-1.5">
                      {m.followUp && (
                        <Badge variant="purple" size="sm">
                          Follow-up
                        </Badge>
                      )}
                      {m.skill && (
                        <Badge variant="neutral" size="sm">
                          {m.skill}
                        </Badge>
                      )}
                    </div>
                  )}
                  {m.text}
                </div>
              </div>
            ))}
            {sending && (
              <p className="text-xs text-slate-600 flex items-center gap-1.5" role="status">
                <Clock className="w-3.5 h-3.5 animate-pulse" aria-hidden="true" /> Reviewing your answer...
              </p>
            )}
            <div ref={bottomRef} />
          </div>

          <form
            className="border-t border-slate-200 p-3 space-y-2"
            onSubmit={(e) => {
              e.preventDefault();
              void send();
            }}
          >
            <label htmlFor="interview-answer" className="sr-only">
              Your answer
            </label>
            <textarea
              id="interview-answer"
              rows={4}
              value={draft}
              maxLength={MAX_ANSWER_CHARS}
              disabled={sending || !question}
              onChange={(e) => setDraft(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === 'Enter' && (e.ctrlKey || e.metaKey)) {
                  e.preventDefault();
                  void send();
                }
              }}
              placeholder="Type your answer. Press Ctrl+Enter to send."
              className="w-full bg-slate-50 border border-slate-200 rounded-lg p-3 text-sm text-slate-800 focus:outline-none focus:border-indigo-500 resize-y disabled:opacity-60"
            />
            <div className="flex items-center justify-between">
              <span className="text-[11px] text-slate-500">
                {draft.length}/{MAX_ANSWER_CHARS}
              </span>
              <Button
                type="submit"
                size="sm"
                isLoading={sending}
                disabled={sending || !question || draft.trim().length === 0}
                leftIcon={<Send className="w-4 h-4" />}
              >
                Send answer
              </Button>
            </div>
          </form>
        </Card>
      </div>
    </AppLayout>
  );
};
