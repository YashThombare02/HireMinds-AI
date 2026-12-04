import React, { useCallback, useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { AlertTriangle, Plus, SlidersHorizontal, X } from 'lucide-react';
import { Card, CardHeader } from '../ui/Card';
import { Button } from '../ui/Button';
import { Badge } from '../ui/Badge';
import { Alert } from '../ui/Alert';
import { LoadingSpinner } from '../ui/LoadingSpinner';
import { EmptyState } from '../ui/EmptyState';
import { jobService } from '../../services/jobService';
import { getErrorMessage } from '../../services/api';
import type { PaginatedApplications, PipelineApplication, PipelineStatus } from '../../types/pipeline';
import { PipelineStatusBadge } from './StatusBadge';
import { OverrideModal } from './OverrideModal';
import { STATUS_LABELS } from './stages';
import { parseServerDate } from '../../utils/datetime';

const PAGE_SIZE = 10;
const STATUS_OPTIONS = Object.keys(STATUS_LABELS) as PipelineStatus[];

interface SkillChipInputProps {
  id: string;
  label: string;
  helper: string;
  chips: string[];
  suggestions: string[];
  onChange: (next: string[]) => void;
  tone: 'indigo' | 'slate';
}

const SkillChipInput: React.FC<SkillChipInputProps> = ({ id, label, helper, chips, suggestions, onChange, tone }) => {
  const [draft, setDraft] = useState('');
  const add = (raw: string) => {
    const v = raw.trim();
    if (v && !chips.some((c) => c.toLowerCase() === v.toLowerCase())) onChange([...chips, v]);
    setDraft('');
  };
  const chipClass =
    tone === 'indigo'
      ? 'bg-indigo-500/15 text-indigo-700 border-indigo-500/30'
      : 'bg-slate-100 text-slate-700 border-slate-300';
  const unused = suggestions.filter((s) => !chips.some((c) => c.toLowerCase() === s.toLowerCase())).slice(0, 8);

  return (
    <div>
      <label htmlFor={id} className="block text-xs font-medium text-slate-700 mb-1">
        {label}
      </label>
      <div className="flex gap-2">
        <input
          id={id}
          type="text"
          value={draft}
          onChange={(e) => setDraft(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === 'Enter') {
              e.preventDefault();
              add(draft);
            }
          }}
          placeholder="Type a skill, press Enter"
          className="w-full bg-slate-50 border border-slate-200 rounded-lg px-3 py-1.5 text-xs text-slate-800 focus:outline-none focus:border-indigo-500"
        />
        <Button type="button" size="sm" variant="secondary" onClick={() => add(draft)} aria-label={`Add to ${label}`}>
          <Plus className="w-3.5 h-3.5" />
        </Button>
      </div>
      <p className="text-[11px] text-slate-500 mt-1">{helper}</p>
      {chips.length > 0 && (
        <ul className="flex flex-wrap gap-1.5 mt-2" aria-label={`${label} selected`}>
          {chips.map((c) => (
            <li
              key={c}
              className={`inline-flex items-center gap-1 px-2 py-0.5 rounded-md text-[11px] font-medium border ${chipClass}`}
            >
              {c}
              <button
                type="button"
                onClick={() => onChange(chips.filter((x) => x !== c))}
                aria-label={`Remove ${c}`}
                className="hover:text-rose-700 cursor-pointer"
              >
                <X className="w-3 h-3" />
              </button>
            </li>
          ))}
        </ul>
      )}
      {unused.length > 0 && (
        <div className="flex flex-wrap gap-1 mt-2">
          {unused.map((s) => (
            <button
              key={s}
              type="button"
              onClick={() => add(s)}
              className="text-[10px] px-1.5 py-0.5 rounded border border-dashed border-slate-300 text-slate-600 hover:text-slate-950 hover:border-slate-500 cursor-pointer"
            >
              + {s}
            </button>
          ))}
        </div>
      )}
    </div>
  );
};

interface ApplicantsPanelProps {
  jobId: number;
  requiredSkills: string[];
  preferredSkills: string[];
}

export const ApplicantsPanel: React.FC<ApplicantsPanelProps> = ({ jobId, requiredSkills, preferredSkills }) => {
  const [status, setStatus] = useState<PipelineStatus | ''>('');
  const [mustHave, setMustHave] = useState<string[]>([]);
  const [niceToHave, setNiceToHave] = useState<string[]>([]);
  const [page, setPage] = useState(1);

  const [data, setData] = useState<PaginatedApplications | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [active, setActive] = useState<PipelineApplication | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      setData(await jobService.listApplicants(jobId, { status, mustHave, niceToHave, page, pageSize: PAGE_SIZE }));
    } catch (err) {
      setError(getErrorMessage(err));
    } finally {
      setLoading(false);
    }
  }, [jobId, status, mustHave, niceToHave, page]);

  useEffect(() => {
    load();
  }, [load]);

  // Any filter change goes back to page 1.
  const withReset = <T,>(setter: (v: T) => void) => (v: T) => {
    setPage(1);
    setter(v);
  };

  const filtersActive = status !== '' || mustHave.length > 0 || niceToHave.length > 0;
  const items = data?.items ?? [];

  return (
    <Card>
      <CardHeader
        title="Applicants & Pipeline"
        subtitle="Filter by skill and stage, spot applicants that need a look, and override the pipeline with a recorded reason"
      />

      <div className="grid grid-cols-1 md:grid-cols-3 gap-4 p-4 mb-4 rounded-xl bg-slate-50/50 border border-slate-200">
        <SkillChipInput
          id="filter-must-have"
          label="Must have (all)"
          helper="Applicants must have every skill listed here."
          chips={mustHave}
          suggestions={requiredSkills}
          onChange={withReset(setMustHave)}
          tone="indigo"
        />
        <SkillChipInput
          id="filter-nice-to-have"
          label="Nice to have (any)"
          helper="Applicants need at least one; the best matches come first."
          chips={niceToHave}
          suggestions={preferredSkills}
          onChange={withReset(setNiceToHave)}
          tone="slate"
        />
        <div>
          <label htmlFor="filter-status" className="block text-xs font-medium text-slate-700 mb-1">
            Status
          </label>
          <select
            id="filter-status"
            value={status}
            onChange={(e) => withReset(setStatus)(e.target.value as PipelineStatus | '')}
            className="w-full bg-slate-50 border border-slate-200 rounded-lg px-3 py-1.5 text-xs text-slate-800 focus:outline-none focus:border-indigo-500"
          >
            <option value="">All statuses</option>
            {STATUS_OPTIONS.map((s) => (
              <option key={s} value={s}>
                {STATUS_LABELS[s]}
              </option>
            ))}
          </select>
          {filtersActive && (
            <button
              type="button"
              onClick={() => {
                setPage(1);
                setStatus('');
                setMustHave([]);
                setNiceToHave([]);
              }}
              className="mt-3 text-[11px] text-indigo-700 hover:text-indigo-700 cursor-pointer"
            >
              Clear all filters
            </button>
          )}
        </div>
      </div>

      {notice && (
        <Alert variant="success" className="mb-4" onClose={() => setNotice(null)}>
          {notice}
        </Alert>
      )}
      {error && (
        <Alert variant="danger" className="mb-4" onClose={() => setError(null)}>
          {error}
        </Alert>
      )}

      {loading ? (
        <LoadingSpinner label="Loading applicants..." className="py-8" />
      ) : items.length === 0 ? (
        <EmptyState
          icon={SlidersHorizontal}
          title={filtersActive ? 'No applicants match these filters' : 'No applications yet'}
          description={
            filtersActive
              ? 'Loosen the skill or status filters to see more applicants.'
              : 'Applicants will appear here once candidates apply.'
          }
        />
      ) : (
        <>
          <div className="overflow-x-auto">
            <table className="w-full text-left border-collapse">
              <thead>
                <tr className="border-b border-slate-200 text-[11px] font-semibold text-slate-600 uppercase tracking-wider">
                  <th className="py-3 px-3">Candidate</th>
                  <th className="py-3 px-3">Status</th>
                  <th className="py-3 px-3">Screening</th>
                  <th className="py-3 px-3">Skills</th>
                  <th className="py-3 px-3 text-right">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-200/60 text-xs">
                {items.map((a) => (
                  <tr key={a.id} className="hover:bg-slate-100/40 transition-colors align-top">
                    <td className="py-3 px-3">
                      <div className="font-semibold text-slate-900">
                        {a.candidate_name || `Candidate #${a.candidate_id}`}
                      </div>
                      <div className="text-[11px] text-slate-600">{a.candidate_email}</div>
                      <div className="text-[10px] text-slate-500 mt-0.5">
                        Applied {parseServerDate(a.created_at).toLocaleDateString()}
                      </div>
                    </td>
                    <td className="py-3 px-3">
                      <div className="flex flex-col items-start gap-1">
                        <PipelineStatusBadge status={a.status} />
                        {a.pipeline_flag && (
                          <Badge variant="warning" size="sm" icon={<AlertTriangle className="w-3 h-3" />}>
                            Needs a look
                          </Badge>
                        )}
                      </div>
                      {a.pipeline_flag && (
                        <p className="text-[10px] text-amber-700/80 mt-1 max-w-[220px]">{a.pipeline_flag}</p>
                      )}
                    </td>
                    <td className="py-3 px-3 text-slate-700">
                      {a.screening_score != null ? `${Math.round(a.screening_score)}/100` : '-'}
                      {a.stage_failed && (
                        <div className="text-[10px] text-slate-500 mt-0.5">Stopped at {a.stage_failed}</div>
                      )}
                    </td>
                    <td className="py-3 px-3">
                      <div className="flex flex-wrap gap-1 max-w-[260px]">
                        {(a.skill_match?.matched_must_have ?? []).map((s) => (
                          <Badge key={`m-${s}`} variant="success" size="sm">
                            {s}
                          </Badge>
                        ))}
                        {(a.skill_match?.matched_nice_to_have ?? []).map((s) => (
                          <Badge key={`n-${s}`} variant="primary" size="sm">
                            {s}
                          </Badge>
                        ))}
                        {(a.skill_match?.missing_must_have ?? []).map((s) => (
                          <Badge key={`x-${s}`} variant="danger" size="sm">
                            missing {s}
                          </Badge>
                        ))}
                        {!a.skill_match && <span className="text-slate-500">Add a skill filter to compare</span>}
                      </div>
                    </td>
                    <td className="py-3 px-3 text-right">
                      <div className="flex items-center justify-end gap-1.5">
                        <Link
                          to={`/recruiter/reports/jobs/${a.job_id}/candidates/${a.candidate_id}`}
                          className="text-indigo-700 hover:text-indigo-700 font-medium"
                        >
                          Dossier
                        </Link>
                        {a.interview_session_id && (
                          <Link
                            to={`/recruiter/interviews/${a.interview_session_id}/results`}
                            className="text-indigo-700 hover:text-indigo-700 font-medium"
                          >
                            Interview
                          </Link>
                        )}
                        <Button size="sm" variant="secondary" onClick={() => setActive(a)}>
                          Manage
                        </Button>
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          {data && data.total_pages > 1 && (
            <div className="flex items-center justify-between mt-4 text-xs text-slate-600">
              <span>
                Page {data.page} of {data.total_pages} ({data.total} applicants)
              </span>
              <div className="flex gap-2">
                <Button size="sm" variant="secondary" disabled={page <= 1} onClick={() => setPage(page - 1)}>
                  Previous
                </Button>
                <Button
                  size="sm"
                  variant="secondary"
                  disabled={page >= data.total_pages}
                  onClick={() => setPage(page + 1)}
                >
                  Next
                </Button>
              </div>
            </div>
          )}
        </>
      )}

      <OverrideModal
        application={active}
        onClose={() => setActive(null)}
        onChanged={(message) => {
          setNotice(message);
          load();
        }}
      />
    </Card>
  );
};
