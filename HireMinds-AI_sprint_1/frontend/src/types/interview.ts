// Shapes mirror backend/app/schemas/interview.py and the dict built by
// official_interview_service.build_report.

export type InterviewRunStatus = 'in_progress' | 'completed' | string;

export interface InterviewQuestionPublic {
  id: number;
  session_id: number;
  order_index: number;
  is_follow_up: boolean;
  parent_question_id?: number | null;
  prompt: string;
  skill_tag?: string | null;
  difficulty: string;
  created_at: string;
}

export interface InterviewAnswerRecord {
  id: number;
  session_id: number;
  question_id: number;
  answer_text: string;
  overall_score: number;
  feedback: string;
  created_at: string;
}

/** Session as returned by /interviews/start and /interviews/official/start. */
export interface InterviewSessionInfo {
  id: number;
  job_id: number;
  candidate_id: number;
  application_id?: number | null;
  deadline_at?: string | null;
  status: InterviewRunStatus;
  title: string;
  target_question_count: number;
  max_follow_ups: number;
  started_at: string;
  completed_at?: string | null;
  questions?: InterviewQuestionPublic[];
  answers?: InterviewAnswerRecord[];
  current_question?: InterviewQuestionPublic | null;
}

export interface CurrentQuestionInfo {
  session_id: number;
  session_status: InterviewRunStatus;
  current_question: InterviewQuestionPublic | null;
  answered_count: number;
  target_question_count: number;
  is_completed: boolean;
}

export interface OfficialAnswerResult {
  answer: InterviewAnswerRecord;
  session_status: InterviewRunStatus;
  has_next_question: boolean;
  next_question: InterviewQuestionPublic | null;
  is_completed: boolean;
  message: string;
}

export type RubricCriterion = 'correctness' | 'relevance' | 'clarity' | 'reasoning' | string;

export interface RubricEntry {
  criterion: RubricCriterion;
  score: number | null;
  justification: string;
  justification_source?: string;
}

export interface TranscriptEntry {
  order: number;
  is_follow_up: boolean;
  skill_tag?: string | null;
  question: string;
  answer: string | null;
  overall_score: number | null;
  feedback: string | null;
  scoring_method: string | null;
  rubric: RubricEntry[];
}

export interface InterviewReport {
  session_id: number;
  application_id?: number | null;
  status: InterviewRunStatus;
  started_at?: string;
  completed_at?: string | null;
  needs_review: boolean;
  needs_review_reasons: string[];
  rubric_order: RubricCriterion[];
  transcript: TranscriptEntry[];
  overall_score: number | null;
  criteria: Array<{ criterion: RubricCriterion; average: number | null }>;
  summary: string | null;
  strengths: string[];
  weaknesses: string[];
  disclaimer: string | null;
}
