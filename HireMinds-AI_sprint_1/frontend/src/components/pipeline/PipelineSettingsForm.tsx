import React from 'react';
import { Input } from '../ui/Input';

export interface PipelineSettingsValues {
  pipeline_enabled: boolean;
  // Strings so the user can clear and retype a number; parsed on submit.
  shortlist_threshold: string;
  interview_pass_score: string;
}

export const DEFAULT_PIPELINE_VALUES: PipelineSettingsValues = {
  pipeline_enabled: true,
  shortlist_threshold: '60',
  interview_pass_score: '60',
};

export type PipelineSettingsErrors = Partial<Record<'shortlist_threshold' | 'interview_pass_score', string>>;

const checkRange = (raw: string, label: string): string | undefined => {
  if (raw.trim() === '') return `${label} is required.`;
  const n = Number(raw);
  if (!Number.isFinite(n)) return `${label} must be a number.`;
  if (n < 0 || n > 100) return `${label} must be between 0 and 100.`;
  return undefined;
};

export function validatePipelineSettings(v: PipelineSettingsValues): PipelineSettingsErrors {
  const errors: PipelineSettingsErrors = {};
  const a = checkRange(v.shortlist_threshold, 'Shortlist threshold');
  const b = checkRange(v.interview_pass_score, 'Interview pass score');
  if (a) errors.shortlist_threshold = a;
  if (b) errors.interview_pass_score = b;
  return errors;
}

interface Props {
  values: PipelineSettingsValues;
  errors: PipelineSettingsErrors;
  onChange: (next: PipelineSettingsValues) => void;
}

export const PipelineSettingsForm: React.FC<Props> = ({ values, errors, onChange }) => (
  <div className="space-y-4">
    <label className="flex items-start gap-2 cursor-pointer">
      <input
        type="checkbox"
        role="switch"
        checked={values.pipeline_enabled}
        onChange={(e) => onChange({ ...values, pipeline_enabled: e.target.checked })}
        className="mt-0.5 rounded bg-slate-950 border-slate-800 text-indigo-600 focus:ring-indigo-500 w-4 h-4"
      />
      <span>
        <span className="block text-xs text-slate-200 font-medium">Automated hiring pipeline</span>
        <span className="block text-[11px] text-slate-500">
          On: applicants are screened, tested and interviewed automatically. Off: you move candidates between
          stages by hand.
        </span>
      </span>
    </label>

    <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
      <Input
        id="shortlist_threshold"
        label="Shortlist threshold (0-100)"
        type="number"
        min={0}
        max={100}
        step={1}
        inputMode="decimal"
        value={values.shortlist_threshold}
        onChange={(e) => onChange({ ...values, shortlist_threshold: e.target.value })}
        error={errors.shortlist_threshold}
        helperText="Minimum ATS score an applicant needs to be shortlisted automatically."
        aria-invalid={Boolean(errors.shortlist_threshold)}
      />
      <Input
        id="interview_pass_score"
        label="Interview pass score (0-100)"
        type="number"
        min={0}
        max={100}
        step={1}
        inputMode="decimal"
        value={values.interview_pass_score}
        onChange={(e) => onChange({ ...values, interview_pass_score: e.target.value })}
        error={errors.interview_pass_score}
        helperText="Minimum official-interview score for a candidate to be recommended to you."
        aria-invalid={Boolean(errors.interview_pass_score)}
      />
    </div>
  </div>
);
