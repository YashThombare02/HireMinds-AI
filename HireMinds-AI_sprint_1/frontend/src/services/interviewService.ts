import { api } from './api';
import {
  InterviewAnswer,
  InterviewEvaluation,
  InterviewQuestion,
  InterviewSession,
} from '../types';
import type { InterviewReport, InterviewSessionInfo, OfficialAnswerResult } from '../types/interview';

export const interviewService = {
  // Practice: start or resume. Never touches an application.
  async startInterview(params: {
    job_id: number;
    resume_id?: number;
    target_question_count?: number;
    difficulty?: string;
    focus_areas?: string[];
    title?: string;
  }): Promise<InterviewSession> {
    const res = await api.post<InterviewSession>('/interviews/start', params);
    return res.data;
  },

  // Official: 201 for a new session, 200 for the same in-progress one (resume).
  async startOfficialInterview(applicationId: number): Promise<InterviewSessionInfo> {
    const res = await api.post<InterviewSessionInfo>('/interviews/official/start', {
      application_id: applicationId,
    });
    return res.data;
  },

  // List sessions
  async getSessions(params?: { job_id?: number; status?: string }): Promise<{
    items: InterviewSession[];
    total: number;
  }> {
    const res = await api.get('/interviews', { params });
    return res.data;
  },

  // Get session transcript
  async getSession(sessionId: number): Promise<InterviewSession> {
    const res = await api.get<InterviewSession>(`/interviews/${sessionId}`);
    return res.data;
  },

  // Get active question (resume after a disconnect)
  async getCurrentQuestion(sessionId: number): Promise<{
    session_id: number;
    session_status: string;
    current_question: InterviewQuestion | null;
    answered_count: number;
    target_question_count: number;
    is_completed: boolean;
  }> {
    const res = await api.get(`/interviews/${sessionId}/current-question`);
    return res.data;
  },

  // Submit answer. Practice sessions get the full rubric answer back; official ones the same shape.
  async submitAnswer(
    sessionId: number,
    questionId: number,
    answerText: string
  ): Promise<Omit<OfficialAnswerResult, 'answer' | 'next_question'> & {
    answer: InterviewAnswer;
    next_question: InterviewQuestion | null;
  }> {
    const res = await api.post(`/interviews/${sessionId}/questions/${questionId}/answer`, {
      answer_text: answerText,
    });
    return res.data;
  },

  // Complete session manually
  async completeInterview(sessionId: number): Promise<InterviewSession> {
    const res = await api.post<InterviewSession>(`/interviews/${sessionId}/complete`);
    return res.data;
  },

  // Get evaluation
  async getEvaluation(sessionId: number): Promise<InterviewEvaluation> {
    const res = await api.get<InterviewEvaluation>(`/interviews/${sessionId}/evaluation`);
    return res.data;
  },

  // Recruiter: transcript, rubric and review flag
  async getReport(sessionId: number): Promise<InterviewReport> {
    const res = await api.get<InterviewReport>(`/interviews/${sessionId}/report`);
    return res.data;
  },
};
