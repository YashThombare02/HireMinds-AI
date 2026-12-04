import React, { useState } from 'react';
import { Award, Briefcase, Edit3, FolderGit2, GraduationCap, Plus, Save, Trash2, X } from 'lucide-react';
import { Card, CardHeader } from '../ui/Card';
import { Badge } from '../ui/Badge';
import { Button } from '../ui/Button';
import { Alert } from '../ui/Alert';
import { resumeService } from '../../services/resumeService';
import { getErrorMessage } from '../../services/api';
import type {
  ParsedEducation,
  ParsedExperience,
  ParsedProject,
  ResumeDetail,
} from '../../types/resume';
import { effectiveSections, formatDateRange, formatDuration } from './sections';

interface ExperienceDraft {
  title: string;
  company: string;
  start: string;
  end: string;
  is_current: boolean;
  description: string;
}
interface EducationDraft {
  degree: string;
  field: string;
  institution: string;
  start_year: string;
  end_year: string;
  grade: string;
}
interface ProjectDraft {
  title: string;
  description: string;
  tech_stack: string;
}

const emptyExperience = (): ExperienceDraft => ({
  title: '', company: '', start: '', end: '', is_current: false, description: '',
});
const emptyEducation = (): EducationDraft => ({
  degree: '', field: '', institution: '', start_year: '', end_year: '', grade: '',
});
const emptyProject = (): ProjectDraft => ({ title: '', description: '', tech_stack: '' });

const MONTH_RE = /^\d{4}-(0[1-9]|1[0-2])$/;
const YEAR_RE = /^\d{4}$/;

const fieldClass =
  'block w-full rounded-lg bg-slate-900 border border-slate-700 hover:border-slate-600 text-slate-100 placeholder-slate-500 text-xs py-1.5 px-2.5 focus:outline-none focus:ring-2 focus:ring-indigo-500';

const Field: React.FC<{
  id: string;
  label: string;
  value: string;
  onChange: (v: string) => void;
  placeholder?: string;
  className?: string;
}> = ({ id, label, value, onChange, placeholder, className = '' }) => (
  <div className={className}>
    <label htmlFor={id} className="block text-[11px] font-medium text-slate-400 mb-1">
      {label}
    </label>
    <input
      id={id}
      type="text"
      value={value}
      placeholder={placeholder}
      onChange={(e) => onChange(e.target.value)}
      className={fieldClass}
    />
  </div>
);

const TextArea: React.FC<{
  id: string;
  label: string;
  value: string;
  onChange: (v: string) => void;
  placeholder?: string;
}> = ({ id, label, value, onChange, placeholder }) => (
  <div>
    <label htmlFor={id} className="block text-[11px] font-medium text-slate-400 mb-1">
      {label}
    </label>
    <textarea
      id={id}
      rows={3}
      value={value}
      placeholder={placeholder}
      onChange={(e) => onChange(e.target.value)}
      className={fieldClass}
    />
  </div>
);

const EntryShell: React.FC<{ label: string; onRemove: () => void; children: React.ReactNode }> = ({
  label,
  onRemove,
  children,
}) => (
  <div className="p-3 rounded-lg border border-slate-800 bg-slate-950/40 space-y-2.5">
    <div className="flex justify-end">
      <Button
        type="button"
        size="sm"
        variant="ghost"
        onClick={onRemove}
        aria-label={`Remove ${label}`}
        className="text-rose-400 hover:text-rose-300"
        leftIcon={<Trash2 className="w-3.5 h-3.5" />}
      >
        Remove
      </Button>
    </div>
    {children}
  </div>
);

const toYear = (v: string): number | null => (YEAR_RE.test(v.trim()) ? Number(v.trim()) : null);

interface Props {
  resume: ResumeDetail;
  /** Current skills; sent with every save because the backend replaces the corrections wholesale. */
  skills: string[];
  onSaved: (updated: ResumeDetail) => void;
}

export const ParsedSections: React.FC<Props> = ({ resume, skills, onSaved }) => {
  const sections = effectiveSections(resume);

  const [editing, setEditing] = useState(false);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [expDraft, setExpDraft] = useState<ExperienceDraft[]>([]);
  const [eduDraft, setEduDraft] = useState<EducationDraft[]>([]);
  const [projDraft, setProjDraft] = useState<ProjectDraft[]>([]);

  const startEditing = () => {
    setExpDraft(
      sections.experience.map((e) => ({
        title: e.title ?? '',
        company: e.company ?? '',
        start: e.start ?? '',
        end: e.end ?? '',
        is_current: !!e.is_current,
        description: (e.description ?? []).join('\n'),
      }))
    );
    setEduDraft(
      sections.education.map((e) => ({
        degree: e.degree ?? '',
        field: e.field ?? '',
        institution: e.institution ?? '',
        start_year: e.start_year ? String(e.start_year) : '',
        end_year: e.end_year ? String(e.end_year) : '',
        grade: e.grade ?? '',
      }))
    );
    setProjDraft(
      sections.projects.map((p) => ({
        title: p.title ?? '',
        description: p.description ?? '',
        tech_stack: (p.tech_stack ?? []).join(', '),
      }))
    );
    setError(null);
    setEditing(true);
  };

  const patch = <T,>(list: T[], idx: number, change: Partial<T>): T[] =>
    list.map((item, i) => (i === idx ? { ...item, ...change } : item));

  const validate = (): string | null => {
    for (const [i, e] of expDraft.entries()) {
      if (e.start.trim() && !MONTH_RE.test(e.start.trim()))
        return `Experience ${i + 1}: start date must look like 2021-03.`;
      if (!e.is_current && e.end.trim() && !MONTH_RE.test(e.end.trim()))
        return `Experience ${i + 1}: end date must look like 2023-08.`;
    }
    for (const [i, e] of eduDraft.entries()) {
      for (const v of [e.start_year, e.end_year]) {
        if (v.trim() && !YEAR_RE.test(v.trim())) return `Education ${i + 1}: years must have four digits.`;
      }
    }
    return null;
  };

  const handleSave = async () => {
    const problem = validate();
    if (problem) {
      setError(problem);
      return;
    }
    const experience: ParsedExperience[] = expDraft
      .filter((e) => e.title.trim() || e.company.trim())
      .map((e) => {
        // Months are derived by the backend parser; a hand-edited range invalidates the old value.
        const sameRange = (orig?: ParsedExperience) =>
          orig && (orig.start ?? '') === e.start.trim() && (orig.end ?? '') === e.end.trim();
        const orig = sections.experience.find((o) => o.title === e.title && o.company === e.company);
        return {
          title: e.title.trim() || null,
          company: e.company.trim() || null,
          start: e.start.trim() || null,
          end: e.is_current ? null : e.end.trim() || null,
          is_current: e.is_current,
          months: sameRange(orig) ? (orig?.months ?? null) : null,
          description: e.description.split('\n').map((l) => l.trim()).filter(Boolean),
        };
      });
    const education: ParsedEducation[] = eduDraft
      .filter((e) => e.degree.trim() || e.institution.trim())
      .map((e) => ({
        degree: e.degree.trim() || null,
        field: e.field.trim() || null,
        institution: e.institution.trim() || null,
        start_year: toYear(e.start_year),
        end_year: toYear(e.end_year),
        grade: e.grade.trim() || null,
      }));
    const projects: ParsedProject[] = projDraft
      .filter((p) => p.title.trim())
      .map((p) => ({
        title: p.title.trim(),
        description: p.description.trim() || null,
        tech_stack: p.tech_stack.split(',').map((t) => t.trim()).filter(Boolean),
      }));

    const allMonthsKnown = experience.every((e) => typeof e.months === 'number');
    const totalMonths = allMonthsKnown
      ? experience.reduce((sum, e) => sum + (e.months ?? 0), 0)
      : undefined;

    setSaving(true);
    setError(null);
    try {
      const updated = await resumeService.reviewAndCorrect(resume.id, {
        skills,
        education,
        projects,
        experience: { entries: experience, total_experience_months: totalMonths },
      });
      setEditing(false);
      onSaved(updated);
    } catch (err) {
      setError(getErrorMessage(err));
    } finally {
      setSaving(false);
    }
  };

  const editButton = editing ? (
    <div className="flex items-center gap-2">
      <Button size="sm" variant="outline" onClick={() => setEditing(false)} disabled={saving} leftIcon={<X className="w-3.5 h-3.5" />}>
        Cancel
      </Button>
      <Button size="sm" variant="primary" onClick={handleSave} isLoading={saving} leftIcon={<Save className="w-3.5 h-3.5" />}>
        Save changes
      </Button>
    </div>
  ) : (
    <Button size="sm" variant="outline" onClick={startEditing} leftIcon={<Edit3 className="w-3.5 h-3.5" />}>
      Edit sections
    </Button>
  );

  const duration = formatDuration(sections.totalMonths);

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between gap-3">
        <p className="text-xs text-slate-400">
          {editing
            ? 'Editing parsed sections. Saving marks this resume as verified by you.'
            : 'Parsed from your resume. Fix anything the parser got wrong.'}
        </p>
        {editButton}
      </div>

      {error && (
        <Alert type="error" onClose={() => setError(null)}>
          {error}
        </Alert>
      )}

      {/* Experience */}
      <Card>
        <CardHeader
          title={
            <div className="flex items-center gap-2">
              <Briefcase className="w-4 h-4 text-cyan-400" />
              <span>Work Experience</span>
              {duration && <Badge size="sm" variant="cyan">Total {duration}</Badge>}
            </div>
          }
          subtitle="Roles, companies and date ranges"
        />
        {editing ? (
          <div className="space-y-3">
            {expDraft.map((e, i) => (
              <EntryShell key={i} label={`experience ${i + 1}`} onRemove={() => setExpDraft(expDraft.filter((_, j) => j !== i))}>
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
                  <Field id={`exp-title-${i}`} label="Job title" value={e.title} onChange={(v) => setExpDraft(patch(expDraft, i, { title: v }))} />
                  <Field id={`exp-company-${i}`} label="Company" value={e.company} onChange={(v) => setExpDraft(patch(expDraft, i, { company: v }))} />
                  <Field id={`exp-start-${i}`} label="Start (YYYY-MM)" placeholder="2021-03" value={e.start} onChange={(v) => setExpDraft(patch(expDraft, i, { start: v }))} />
                  {e.is_current ? (
                    <div className="flex items-end pb-1.5 text-xs text-slate-400">End: Present</div>
                  ) : (
                    <Field id={`exp-end-${i}`} label="End (YYYY-MM)" placeholder="2023-08" value={e.end} onChange={(v) => setExpDraft(patch(expDraft, i, { end: v }))} />
                  )}
                </div>
                <label className="flex items-center gap-2 text-xs text-slate-300">
                  <input
                    type="checkbox"
                    checked={e.is_current}
                    onChange={(ev) => setExpDraft(patch(expDraft, i, { is_current: ev.target.checked }))}
                  />
                  I currently work here
                </label>
                <TextArea id={`exp-desc-${i}`} label="Highlights (one per line)" value={e.description} onChange={(v) => setExpDraft(patch(expDraft, i, { description: v }))} />
              </EntryShell>
            ))}
            <Button type="button" size="sm" variant="secondary" onClick={() => setExpDraft([...expDraft, emptyExperience()])} leftIcon={<Plus className="w-3.5 h-3.5" />}>
              Add experience
            </Button>
          </div>
        ) : sections.experience.length === 0 ? (
          <p className="text-xs text-slate-500 italic">No work experience was parsed. Use "Edit sections" to add it.</p>
        ) : (
          <div className="space-y-3">
            {sections.experience.map((e, i) => {
              const range = formatDateRange(e);
              const span = formatDuration(e.months);
              return (
                <div key={i} className="p-3 rounded-lg border border-slate-800 bg-slate-950/40">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <h5 className="text-xs font-semibold text-slate-200">
                      {e.title || 'Role'}{e.company ? ` at ${e.company}` : ''}
                    </h5>
                    {(range || span) && (
                      <span className="text-[11px] text-slate-400">
                        {range}{range && span ? ' · ' : ''}{span}
                      </span>
                    )}
                  </div>
                  {e.description && e.description.length > 0 && (
                    <ul className="list-disc pl-4 mt-1.5 space-y-0.5 text-xs text-slate-400">
                      {e.description.map((d, j) => (
                        <li key={j}>{d}</li>
                      ))}
                    </ul>
                  )}
                </div>
              );
            })}
          </div>
        )}
      </Card>

      {/* Education */}
      <Card>
        <CardHeader
          title={
            <div className="flex items-center gap-2">
              <GraduationCap className="w-4 h-4 text-emerald-400" />
              <span>Education</span>
            </div>
          }
          subtitle="Degrees, institutions and years"
        />
        {editing ? (
          <div className="space-y-3">
            {eduDraft.map((e, i) => (
              <EntryShell key={i} label={`education ${i + 1}`} onRemove={() => setEduDraft(eduDraft.filter((_, j) => j !== i))}>
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
                  <Field id={`edu-degree-${i}`} label="Degree" value={e.degree} onChange={(v) => setEduDraft(patch(eduDraft, i, { degree: v }))} />
                  <Field id={`edu-field-${i}`} label="Field of study" value={e.field} onChange={(v) => setEduDraft(patch(eduDraft, i, { field: v }))} />
                  <Field id={`edu-inst-${i}`} label="Institution" value={e.institution} onChange={(v) => setEduDraft(patch(eduDraft, i, { institution: v }))} className="sm:col-span-2" />
                  <Field id={`edu-start-${i}`} label="Start year" placeholder="2018" value={e.start_year} onChange={(v) => setEduDraft(patch(eduDraft, i, { start_year: v }))} />
                  <Field id={`edu-end-${i}`} label="End year" placeholder="2022" value={e.end_year} onChange={(v) => setEduDraft(patch(eduDraft, i, { end_year: v }))} />
                  <Field id={`edu-grade-${i}`} label="Grade / CGPA" value={e.grade} onChange={(v) => setEduDraft(patch(eduDraft, i, { grade: v }))} />
                </div>
              </EntryShell>
            ))}
            <Button type="button" size="sm" variant="secondary" onClick={() => setEduDraft([...eduDraft, emptyEducation()])} leftIcon={<Plus className="w-3.5 h-3.5" />}>
              Add education
            </Button>
          </div>
        ) : sections.education.length === 0 ? (
          <p className="text-xs text-slate-500 italic">No education was parsed. Use "Edit sections" to add it.</p>
        ) : (
          <div className="divide-y divide-slate-800/60">
            {sections.education.map((e, i) => {
              const years = [e.start_year, e.end_year].filter(Boolean).join(' - ');
              return (
                <div key={i} className="py-2.5 first:pt-0 last:pb-0">
                  <div className="flex items-center justify-between gap-2">
                    <h5 className="text-xs font-semibold text-slate-200">
                      {e.degree || 'Degree'}{e.field ? `, ${e.field}` : ''}
                    </h5>
                    {years && <Badge size="sm" variant="neutral">{years}</Badge>}
                  </div>
                  {e.institution && <p className="text-xs text-slate-400 mt-0.5">{e.institution}</p>}
                  {e.grade && <p className="text-[11px] text-emerald-400 mt-1">Grade: {e.grade}</p>}
                </div>
              );
            })}
          </div>
        )}
      </Card>

      {/* Projects */}
      <Card>
        <CardHeader
          title={
            <div className="flex items-center gap-2">
              <FolderGit2 className="w-4 h-4 text-amber-400" />
              <span>Projects</span>
            </div>
          }
          subtitle="Project descriptions and tech stacks"
        />
        {editing ? (
          <div className="space-y-3">
            {projDraft.map((p, i) => (
              <EntryShell key={i} label={`project ${i + 1}`} onRemove={() => setProjDraft(projDraft.filter((_, j) => j !== i))}>
                <Field id={`proj-title-${i}`} label="Project title" value={p.title} onChange={(v) => setProjDraft(patch(projDraft, i, { title: v }))} />
                <TextArea id={`proj-desc-${i}`} label="Description" value={p.description} onChange={(v) => setProjDraft(patch(projDraft, i, { description: v }))} />
                <Field id={`proj-tech-${i}`} label="Tech stack (comma separated)" placeholder="React, FastAPI, PostgreSQL" value={p.tech_stack} onChange={(v) => setProjDraft(patch(projDraft, i, { tech_stack: v }))} />
              </EntryShell>
            ))}
            <Button type="button" size="sm" variant="secondary" onClick={() => setProjDraft([...projDraft, emptyProject()])} leftIcon={<Plus className="w-3.5 h-3.5" />}>
              Add project
            </Button>
          </div>
        ) : sections.projects.length === 0 ? (
          <p className="text-xs text-slate-500 italic">No projects were parsed. Use "Edit sections" to add them.</p>
        ) : (
          <div className="space-y-3">
            {sections.projects.map((p, i) => (
              <div key={i} className="p-3 rounded-lg border border-slate-800 bg-slate-950/40">
                <h5 className="text-xs font-semibold text-slate-200">{p.title || 'Untitled project'}</h5>
                {p.description && <p className="text-xs text-slate-400 mt-1">{p.description}</p>}
                {p.tech_stack && p.tech_stack.length > 0 && (
                  <div className="flex flex-wrap gap-1.5 mt-2">
                    {p.tech_stack.map((t) => (
                      <Badge key={t} size="sm" variant="purple">{t}</Badge>
                    ))}
                  </div>
                )}
              </div>
            ))}
          </div>
        )}
      </Card>

      {/* Certifications (read-only: the correction endpoint has no field for them) */}
      <Card>
        <CardHeader
          title={
            <div className="flex items-center gap-2">
              <Award className="w-4 h-4 text-indigo-400" />
              <span>Certifications</span>
            </div>
          }
          subtitle="Read-only; re-upload your resume to change these"
        />
        {sections.certifications.length === 0 ? (
          <p className="text-xs text-slate-500 italic">No certifications were found.</p>
        ) : (
          <ul className="space-y-1.5 text-xs text-slate-300">
            {sections.certifications.map((c, i) => (
              <li key={i} className="flex flex-wrap items-center gap-2">
                <span className="font-medium text-slate-200">{c.name}</span>
                {c.issuer && <span className="text-slate-400">{c.issuer}</span>}
                {c.year && <Badge size="sm" variant="neutral">{c.year}</Badge>}
              </li>
            ))}
          </ul>
        )}
      </Card>
    </div>
  );
};
