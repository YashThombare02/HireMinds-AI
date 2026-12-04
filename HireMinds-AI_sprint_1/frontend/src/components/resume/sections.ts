import type {
  ParsedCertification,
  ParsedEducation,
  ParsedExperience,
  ParsedProject,
  ResumeDetail,
} from '../../types/resume';

export interface EffectiveSections {
  experience: ParsedExperience[];
  education: ParsedEducation[];
  projects: ParsedProject[];
  certifications: ParsedCertification[];
  totalMonths: number | null;
}

/** "YYYY-MM" -> "Mar 2021"; anything else is shown as written. */
export const formatMonth = (value?: string | null): string => {
  if (!value) return '';
  const m = /^(\d{4})-(\d{2})$/.exec(value);
  if (!m) return value;
  const date = new Date(Number(m[1]), Number(m[2]) - 1, 1);
  return date.toLocaleDateString(undefined, { month: 'short', year: 'numeric' });
};

export const formatDuration = (months?: number | null): string => {
  if (!months || months <= 0) return '';
  const y = Math.floor(months / 12);
  const m = months % 12;
  return [y ? `${y} yr${y > 1 ? 's' : ''}` : '', m ? `${m} mo` : ''].filter(Boolean).join(' ');
};

export const formatDateRange = (e: ParsedExperience): string => {
  const start = formatMonth(e.start);
  const end = e.is_current ? 'Present' : formatMonth(e.end);
  if (!start && !end) return '';
  return `${start || '?'} - ${end || '?'}`;
};

/**
 * What the candidate should see: their own corrections where they saved any
 * (the backend keeps them in candidate_corrected_data and never rewrites
 * parsed_resume), otherwise the structured parse, otherwise the legacy
 * extracted_* columns of resumes uploaded before the structured parser.
 */
export const effectiveSections = (resume: ResumeDetail): EffectiveSections => {
  const parsed = resume.parsed_resume ?? null;
  const corrected = resume.candidate_corrected_data ?? null;

  const experience =
    corrected?.experience?.entries ??
    parsed?.experience ??
    (resume.extracted_experience?.roles ?? []).map((role) => ({ title: role }));

  const education =
    corrected?.education ??
    parsed?.education ??
    (resume.extracted_education ?? []).map((e) => ({
      degree: e.degree ?? null,
      institution: e.institution ?? null,
      end_year: e.year ? Number(e.year) || null : null,
      grade: e.cgpa ?? e.percentage ?? null,
    }));

  const projects =
    corrected?.projects ??
    parsed?.projects ??
    (resume.extracted_projects ?? []).map((p) => ({
      title: p.title ?? null,
      description: p.description ?? null,
      tech_stack: p.technologies ?? [],
    }));

  const totalMonths =
    corrected?.experience?.total_experience_months ??
    resume.total_experience_months ??
    parsed?.total_experience_months ??
    null;

  return {
    experience,
    education,
    projects,
    certifications: parsed?.certifications ?? [],
    totalMonths,
  };
};
