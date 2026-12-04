import { api } from './api';
import type {
  AssessmentAdmin,
  AssessmentAttemptsResult,
  AssessmentGenerateParams,
  AssessmentListResult,
  AttemptAnswerInput,
  AttemptProgress,
  AttemptResult,
  AttemptStart,
  AttemptSummary,
  CandidateAssessmentItem,
} from '../types/assessment';

// The server stores coding answers in `answer_text`; the UI calls it `code`.
const toWire = (answers: AttemptAnswerInput[]) => ({
  answers: answers.map((a) => ({
    question_id: a.question_id,
    selected_option: a.selected_option,
    answer_text: a.code,
  })),
});

export const assessmentService = {
  // Recruiter: generate assessment
  async generateAssessment(params: AssessmentGenerateParams): Promise<AssessmentAdmin> {
    const res = await api.post<AssessmentAdmin>('/assessments/generate', params);
    return res.data;
  },

  // Recruiter: list assessments
  async getMyAssessments(): Promise<AssessmentListResult> {
    const res = await api.get<AssessmentListResult | AssessmentAdmin[]>('/assessments');
    if (Array.isArray(res.data)) {
      return { items: res.data, total: res.data.length };
    }
    if (res.data && Array.isArray(res.data.items)) {
      return res.data;
    }
    return { items: [], total: 0 };
  },

  // Recruiter: get full assessment with answers
  async getAssessment(assessmentId: number): Promise<AssessmentAdmin> {
    const res = await api.get<AssessmentAdmin>(`/assessments/${assessmentId}`);
    return res.data;
  },

  // Recruiter: publish so shortlisted candidates are invited
  async publishAssessment(assessmentId: number, inviteDeadlineHours?: number): Promise<AssessmentAdmin> {
    const res = await api.post<AssessmentAdmin>(
      `/assessments/${assessmentId}/publish`,
      inviteDeadlineHours ? { invite_deadline_hours: inviteDeadlineHours } : {}
    );
    return res.data;
  },

  async unpublishAssessment(assessmentId: number): Promise<AssessmentAdmin> {
    const res = await api.post<AssessmentAdmin>(`/assessments/${assessmentId}/unpublish`);
    return res.data;
  },

  // Recruiter: get assessment candidate attempts
  async getAssessmentAttempts(assessmentId: number): Promise<AssessmentAttemptsResult> {
    const res = await api.get<Partial<AssessmentAttemptsResult> & { attempts?: AttemptSummary[] }>(
      `/assessments/${assessmentId}/attempts`
    );
    const items = res.data?.items ?? res.data?.attempts ?? [];
    return {
      assessment_id: res.data?.assessment_id ?? assessmentId,
      total: res.data?.total ?? items.length,
      items,
    };
  },

  // Candidate: start or resume attempt (the server returns the same attempt and the live clock)
  async startAttempt(assessmentId: number): Promise<AttemptStart> {
    const res = await api.post<AttemptStart>(`/assessments/${assessmentId}/start`);
    return res.data;
  },

  // Candidate: autosave without grading
  async saveProgress(attemptId: number, answers: AttemptAnswerInput[]): Promise<AttemptProgress> {
    const res = await api.put<AttemptProgress>(`/assessments/attempts/${attemptId}/answers`, toWire(answers));
    return res.data;
  },

  // Candidate: submit answers
  async submitAttempt(attemptId: number, answers: AttemptAnswerInput[]): Promise<AttemptResult> {
    const res = await api.post<AttemptResult>(`/assessments/attempts/${attemptId}/submit`, toWire(answers));
    return res.data;
  },

  // Candidate & Recruiter: view attempt result
  async getAttemptResult(attemptId: number): Promise<AttemptResult> {
    const res = await api.get<AttemptResult>(`/assessments/attempts/${attemptId}/result`);
    return res.data;
  },

  // Candidate: invitations, in-progress and finished assessments
  async getCandidateAssessments(): Promise<CandidateAssessmentItem[]> {
    const res = await api.get<CandidateAssessmentItem[]>('/assessments/candidate/my-assessments');
    return Array.isArray(res.data) ? res.data : [];
  },

  // Candidate/Recruiter: get active assessment for a specific job.
  // The shape is built ad hoc server-side (assessment summary plus optional attempt).
  async getAssessmentForJob(jobId: number): Promise<any> {
    const res = await api.get<any>(`/assessments/job/${jobId}`);
    return res.data;
  },

  // Candidate: the finished attempt's result for an assessment, or null if there is none
  async getMyAttemptForAssessment(assessmentId: number): Promise<AttemptResult | null> {
    try {
      const res = await api.get<AttemptResult>(`/assessments/${assessmentId}/my-attempt`);
      return res.data;
    } catch {
      return null;
    }
  },
};
