// Shapes mirror backend/app/schemas/assessment.py. Candidate-facing questions
// never carry answer keys; the admin variant (recruiter only) does.
import type { Assessment, AssessmentQuestion } from './index';

export type AssessmentQuestionType = 'mcq' | 'coding';
export type AttemptStatus = 'in_progress' | 'submitted' | 'evaluated' | 'partially_evaluated' | string;

export interface AssessmentOption {
  key: string;
  text: string;
  label?: string;
}

export interface AssessmentTestCase {
  input: unknown;
  expected: unknown;
  hidden?: boolean;
}

export interface AssessmentQuestionPublic {
  id: number;
  question_type: AssessmentQuestionType;
  prompt: string;
  options: AssessmentOption[];
  points: number;
  skill_tag?: string | null;
  difficulty: string;
  order_index: number;
  language?: string | null;
  function_name?: string | null;
  starter_code?: string | null;
  sample_test_cases?: AssessmentTestCase[];
  time_limit_ms?: number | null;
  memory_limit_mb?: number | null;
}

/** Recruiter view: extends the shared type so existing dashboards keep compiling. */
export type AssessmentQuestionAdmin = AssessmentQuestion;

export interface AssessmentAdmin extends Assessment {
  is_published?: boolean;
  published_at?: string | null;
  invite_deadline_hours?: number | null;
  question_count?: number;
  updated_at?: string;
}

export interface AssessmentGenerateParams {
  job_id: number;
  resume_id?: number;
  mcq_count: number;
  coding_count: number;
  title?: string;
  duration_minutes: number;
  passing_score: number;
  difficulty?: string;
  additional_instructions?: string;
}

export interface AssessmentListResult {
  items: AssessmentAdmin[];
  total: number;
}

/** Response of POST /assessments/{id}/start (start or resume). */
export interface AttemptStart {
  attempt_id: number;
  assessment_id: number;
  title: string;
  duration_minutes: number;
  passing_score: number;
  status: AttemptStatus;
  started_at: string;
  expires_at?: string | null;
  seconds_remaining?: number | null;
  questions: AssessmentQuestionPublic[];
  instructions: string;
}

export interface AttemptAnswerInput {
  question_id: number;
  selected_option?: string;
  /** Candidate source code; sent to the server as answer_text. */
  code?: string;
}

export interface AttemptProgress {
  attempt_id: number;
  saved: number;
  expires_at?: string | null;
  seconds_remaining?: number | null;
}

export interface AnswerResult {
  question_id: number;
  question_type: AssessmentQuestionType;
  selected_option?: string | null;
  is_correct?: boolean | null;
  points_awarded: number;
  max_points: number;
  /** e.g. evaluated, unanswered, not_evaluated (sandbox unavailable). */
  evaluation_status: string;
  details?: Record<string, unknown>;
}

export interface AttemptResult {
  attempt_id: number;
  assessment_id: number;
  candidate_id: number;
  status: AttemptStatus;
  score?: number | null;
  mcq_score?: number | null;
  coding_score?: number | null;
  earned_points?: number | null;
  total_points?: number | null;
  evaluated_points?: number | null;
  evaluation_complete: boolean;
  sandbox_available: boolean;
  submitted_at?: string | null;
  evaluated_at?: string | null;
  answers: AnswerResult[];
  limitations: string[];
}

export interface AttemptSummary {
  attempt_id: number;
  candidate_id: number;
  candidate_name?: string | null;
  candidate_email?: string | null;
  status: AttemptStatus;
  score?: number | null;
  started_at: string;
  submitted_at?: string | null;
  evaluated_at?: string | null;
}

export interface AssessmentAttemptsResult {
  assessment_id: number;
  total: number;
  items: AttemptSummary[];
}

/** One row of GET /assessments/candidate/my-assessments (an untyped dict server-side). */
export interface CandidateAssessmentItem {
  id: number;
  title: string;
  job_id: number;
  job_title: string;
  company_name?: string | null;
  location?: string | null;
  duration_minutes: number;
  passing_score: number;
  question_count: number;
  applied: boolean;
  application_status?: string | null;
  attempt_id?: number | null;
  attempt_status: AttemptStatus | 'not_started';
  score?: number | null;
  passed?: boolean | null;
  is_published?: boolean;
  invite_expires_at?: string | null;
}
