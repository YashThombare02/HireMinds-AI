// Lane Y: hiring pipeline, notifications and applicant tooling.
// Suggestion / RecommendedJob types live in ./resume and are reused as-is.
import type { Job } from './index';

// ---- Pipeline settings on a job ----------------------------------------

export interface PipelineSettings {
  pipeline_enabled: boolean;
  /** Minimum ATS score (0-100) to shortlist automatically. */
  shortlist_threshold: number;
  /** Minimum interview score (0-100) to be recommended. */
  interview_pass_score: number;
}

// src/types/index.ts is not ours to edit, so the pipeline fields ride on top of Job.
export type JobWithPipeline = Job & Partial<PipelineSettings>;

// ---- Applications --------------------------------------------------------

export type PipelineStatus =
  | 'applied'
  | 'under_review'
  | 'shortlisted'
  | 'assessment_pending'
  | 'interview_pending'
  | 'interview_scheduled'
  | 'recommended'
  | 'not_progressed'
  | 'accepted'
  | 'rejected';

export interface SkillMatch {
  matched_must_have?: string[];
  missing_must_have?: string[];
  matched_nice_to_have?: string[];
  missing_nice_to_have?: string[];
}

export interface PipelineApplication {
  id: number;
  job_id: number;
  candidate_id: number;
  resume_id: number;
  cover_letter?: string | null;
  status: PipelineStatus;
  recruiter_notes?: string | null;
  created_at: string;
  updated_at: string;
  job_title?: string | null;
  company_name?: string | null;
  candidate_name?: string | null;
  candidate_email?: string | null;
  // Recruiter-only; null on candidate-facing responses.
  screening_score?: number | null;
  stage_failed?: string | null;
  pipeline_flag?: string | null;
  interview_session_id?: number | null;
  skill_match?: SkillMatch | null;
}

export interface PaginatedApplications {
  items: PipelineApplication[];
  total: number;
  page: number;
  page_size: number;
  total_pages: number;
}

export interface ApplicantFilters {
  status?: PipelineStatus | '';
  mustHave: string[];
  niceToHave: string[];
  page: number;
  pageSize: number;
}

export interface TimelineEvent {
  id: number;
  from_status: PipelineStatus | null;
  to_status: PipelineStatus;
  actor_type: string;
  created_at: string;
  // Recruiter view only.
  actor_id?: number | null;
  reason?: string | null;
  details?: Record<string, unknown> | null;
}

export interface ApplicationTimeline {
  application_id: number;
  status: PipelineStatus;
  events: TimelineEvent[];
}

export interface OverrideRequest {
  to_status: PipelineStatus;
  reason: string;
}

export interface DecisionRequest {
  decision: 'accepted' | 'rejected';
  reason?: string;
}

export interface RescreenPreview {
  application_id: number;
  current_status: PipelineStatus;
  current_score: number | null;
  proposed_score: number | null;
  proposed_ats_status?: string | null;
  confidence?: string | null;
  threshold: number;
  eligible: boolean;
  would_change_status: boolean;
  would_screen: boolean;
}

// ---- Notifications -------------------------------------------------------

export interface AppNotification {
  id: number;
  type: string;
  title: string;
  message: string;
  link?: string | null;
  application_id?: number | null;
  is_read: boolean;
  created_at: string;
}

export interface NotificationList {
  items: AppNotification[];
  total: number;
  unread_count: number;
}

export interface NotificationPreferences {
  email_enabled: boolean;
  muted_email_types: string[];
  email_available: boolean;
}
