import React, { useState } from 'react';
import { CheckCircle2, CircleDashed, ListChecks, Quote, XCircle } from 'lucide-react';
import { Card, CardHeader } from '../ui/Card';
import { Badge } from '../ui/Badge';
import type { RequirementMatches, RequirementStatus, SectionComparison } from '../../types/resume';

const STATUS: Record<
  RequirementStatus,
  { label: string; variant: 'success' | 'warning' | 'danger'; icon: React.ReactNode }
> = {
  covered: { label: 'Met', variant: 'success', icon: <CheckCircle2 className="w-4 h-4 text-emerald-400" /> },
  partial: { label: 'Partly met', variant: 'warning', icon: <CircleDashed className="w-4 h-4 text-amber-400" /> },
  missing: { label: 'Missing', variant: 'danger', icon: <XCircle className="w-4 h-4 text-rose-400" /> },
};

const VERDICT_VARIANT: Record<string, 'success' | 'primary' | 'danger' | 'neutral'> = {
  strong: 'success',
  adequate: 'primary',
  weak: 'danger',
  unknown: 'neutral',
};

type Filter = 'all' | RequirementStatus;

interface Props {
  requirements?: RequirementMatches | null;
  sections?: SectionComparison[];
}

export const RequirementEvidence: React.FC<Props> = ({ requirements, sections }) => {
  const [filter, setFilter] = useState<Filter>('all');

  const items = requirements?.items ?? [];
  const summary = requirements?.summary;
  const visible = filter === 'all' ? items : items.filter((i) => i.status === filter);

  return (
    <Card>
      <CardHeader
        title={
          <div className="flex items-center gap-2">
            <ListChecks className="w-4 h-4 text-indigo-400" />
            <span>Requirement-Level Evidence</span>
          </div>
        }
        subtitle="Each job requirement, whether your resume meets it, and the sentence that shows it"
      />

      {sections && sections.length > 0 && (
        <div className="grid grid-cols-2 md:grid-cols-4 gap-2 mb-4">
          {sections.map((s) => (
            <div key={s.section} className="p-2.5 rounded-lg border border-slate-800 bg-slate-950/50">
              <div className="flex items-center justify-between gap-2">
                <span className="text-[11px] font-semibold text-slate-300 capitalize">{s.section}</span>
                <Badge size="sm" variant={VERDICT_VARIANT[s.status] ?? 'neutral'}>{s.status}</Badge>
              </div>
              <p className="text-[11px] text-slate-400 mt-1 leading-snug">{s.detail}</p>
            </div>
          ))}
        </div>
      )}

      {items.length === 0 ? (
        <p className="text-xs text-slate-500 italic">
          No requirement-level evidence is available for this resume and job yet. It appears after the next
          ATS computation, and only when the job lists skills or requirements.
        </p>
      ) : (
        <>
          <div className="flex flex-wrap items-center gap-2 mb-3" role="group" aria-label="Filter requirements">
            {(['all', 'covered', 'partial', 'missing'] as const).map((f) => {
              const count =
                f === 'all' ? items.length : summary ? summary[f] : items.filter((i) => i.status === f).length;
              return (
                <button
                  key={f}
                  type="button"
                  onClick={() => setFilter(f)}
                  aria-pressed={filter === f}
                  className={`text-[11px] px-2.5 py-1 rounded-md border cursor-pointer transition-colors ${
                    filter === f
                      ? 'bg-indigo-600 border-indigo-500 text-white'
                      : 'bg-slate-900 border-slate-700 text-slate-300 hover:border-slate-600'
                  }`}
                >
                  {f === 'all' ? 'All' : STATUS[f].label} ({count})
                </button>
              );
            })}
            {summary && summary.required_coverage_pct !== null && (
              <span className="ml-auto text-[11px] text-slate-400">
                Required-skill coverage:{' '}
                <strong className="text-slate-200">{Math.round(summary.required_coverage_pct)}%</strong>
              </span>
            )}
          </div>

          {visible.length === 0 ? (
            <p className="text-xs text-slate-500 italic">No requirements in this category.</p>
          ) : (
            <ul className="space-y-2.5">
              {visible.map((item, idx) => {
                const st = STATUS[item.status] ?? STATUS.missing;
                return (
                  <li key={`${item.requirement}-${idx}`} className="p-3 rounded-lg border border-slate-800 bg-slate-950/40">
                    <div className="flex items-start justify-between gap-3">
                      <div className="flex items-start gap-2 min-w-0">
                        <span className="mt-0.5 shrink-0">{st.icon}</span>
                        <p className="text-xs font-medium text-slate-200 break-words">{item.requirement}</p>
                      </div>
                      <div className="flex items-center gap-1.5 shrink-0">
                        <Badge size="sm" variant="neutral">{item.importance}</Badge>
                        <Badge size="sm" variant={st.variant}>{st.label}</Badge>
                      </div>
                    </div>
                    {item.related_skill && (
                      <p className="text-[11px] text-amber-300 mt-1.5">Related skill on resume: {item.related_skill}</p>
                    )}
                    {item.missing_skills && item.missing_skills.length > 0 && (
                      <p className="text-[11px] text-rose-300 mt-1.5">Missing: {item.missing_skills.join(', ')}</p>
                    )}
                    {item.evidence ? (
                      <div className="mt-2 text-[11px] text-slate-400 italic bg-slate-900/90 p-2 rounded border border-slate-800/60 flex gap-1.5">
                        <Quote className="w-3 h-3 text-indigo-400 shrink-0 mt-0.5" />
                        <span>"{item.evidence}"</span>
                      </div>
                    ) : (
                      <p className="text-[11px] text-slate-500 italic mt-2">No supporting sentence found in the resume.</p>
                    )}
                  </li>
                );
              })}
            </ul>
          )}
        </>
      )}
    </Card>
  );
};
