// Lane V types: structured resume parse, suggestions, recommended jobs and
// requirement-level ATS evidence. Mirrors backend/app/schemas/resume*.py and
// backend/app/services/matching_engine.py. Kept out of types/index.ts on purpose.
import type { AtsExplanation, Resume } from './index';

// ---- Parsed resume (resume_parser.parse_resume) -------------------------

export interface ParsedExperience {
  title?: string | null;
  company?: string | null;
  /** "YYYY-MM" */
  start?: string | null;
  /** "YYYY-MM" */
  end?: string | null;
  is_current?: boolean;
  months?: number | null;
  description?: string[];
}

export interface ParsedEducation {
  degree?: string | null;
  field?: string | null;
  institution?: string | null;
  start_year?: number | null;
  end_year?: number | null;
  grade?: string | null;
}

export interface ParsedProject {
  title?: string | null;
  description?: string | null;
  tech_stack?: string[];
}

export interface ParsedCertification {
  name?: string | null;
  issuer?: string | null;
  year?: number | null;
}

export interface ParsedResume {
  parser_version?: string;
  sections_found?: string[];
  experience?: ParsedExperience[];
  total_experience_months?: number;
  total_experience_years?: number;
  education?: ParsedEducation[];
  projects?: ParsedProject[];
  certifications?: ParsedCertification[];
}

/** What the candidate may send to PUT /resumes/{id}/correct. The backend stores
 *  it wholesale as candidate_corrected_data, so every save sends all sections. */
export interface ResumeCorrection {
  skills?: string[];
  education?: ParsedEducation[];
  experience?: { entries: ParsedExperience[]; total_experience_months?: number };
  projects?: ParsedProject[];
  notes?: string;
}

export interface CorrectedResumeData extends ResumeCorrection {
  experience_years?: number;
  education_level?: string;
}

/** Resume as returned by the API, including the V4 structured parse. */
export interface ResumeDetail extends Resume {
  parsed_resume?: ParsedResume | null;
  total_experience_months?: number | null;
  parser_version?: string | null;
  candidate_corrected_data?: CorrectedResumeData | null;
}

// ---- Suggestions (GET /resumes/{id}/suggestions) ------------------------

export type SuggestionSeverity = 'high' | 'medium' | 'low';

export interface ResumeSuggestion {
  id: string;
  category: string;
  severity: SuggestionSeverity | string;
  title: string;
  detail: string;
  /** Shape varies by rule (examples, skill, months ...). */
  evidence?: unknown;
}

export interface SuggestionsResult {
  suggestions: ResumeSuggestion[];
  /** From the X-Cache response header; null when absent. */
  cache: 'HIT' | 'MISS' | null;
}

// ---- Recommended jobs (GET /resumes/{id}/recommended-jobs) --------------

export interface RecommendedJob {
  job_id: number;
  title: string;
  company_name: string;
  location?: string | null;
  job_type?: string | null;
  match_percent: number;
  reason: string;
  match_score: number;
  matched_skills: string[];
  missing_skills: string[];
  reasons: string[];
  min_experience_years: number;
  already_applied: boolean;
}

export interface RecommendedJobsResult {
  jobs: RecommendedJob[];
  cache: 'HIT' | 'MISS' | null;
}

// ---- Requirement-level evidence (breakdown.requirement_matches) ---------

export type RequirementStatus = 'covered' | 'partial' | 'missing';

export interface RequirementItem {
  requirement: string;
  kind: 'skill' | 'statement' | string;
  importance: 'required' | 'preferred' | string;
  score: number;
  status: RequirementStatus;
  matched_via?: string | null;
  /** The resume sentence supporting the requirement; null when missing. */
  evidence?: string | null;
  related_skill?: string;
  skills?: string[];
  missing_skills?: string[];
  similarity?: number;
  overlap?: number;
}

export interface RequirementMatches {
  items: RequirementItem[];
  summary: {
    covered: number;
    partial: number;
    missing: number;
    required_coverage_pct: number | null;
  };
}

export type SectionVerdict = 'strong' | 'adequate' | 'weak' | 'unknown';

export interface SectionComparison {
  section: string;
  status: SectionVerdict | string;
  detail: string;
  coverage_pct?: number;
  years_found?: number;
  years_required?: number;
  shared_skills?: string[];
}

// ---- ATS response (backend AtsScoreResponse, breakdown nested) ----------

export interface AtsComponentRaw {
  key: string;
  label: string;
  effective_weight: number;
  score: number | null;
  rationale: string;
  evidence: Array<Record<string, unknown> | string>;
  missing_information: string[];
}

export interface AtsScoreRaw {
  ats_score: number | null;
  confidence: string;
  breakdown?: {
    components?: AtsComponentRaw[];
    component_scores?: Record<string, number | null>;
    effective_weights?: Record<string, number>;
    disclaimer?: string;
    limitations?: string[];
    requirement_matches?: RequirementMatches;
    section_comparison?: SectionComparison[];
  };
}

/** The flat AtsExplanation the pages already use, plus requirement evidence. */
export interface AtsExplanationDetailed extends AtsExplanation {
  requirement_matches?: RequirementMatches | null;
  section_comparison?: SectionComparison[];
}
