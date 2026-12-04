import React, { useCallback, useEffect, useState } from 'react';
import { CheckCircle2, Lightbulb, RefreshCw } from 'lucide-react';
import { Card, CardHeader } from '../ui/Card';
import { Badge } from '../ui/Badge';
import { Alert } from '../ui/Alert';
import { Button } from '../ui/Button';
import { LoadingSpinner } from '../ui/LoadingSpinner';
import { resumeService } from '../../services/resumeService';
import { getErrorMessage } from '../../services/api';
import type { ResumeSuggestion } from '../../types/resume';

const SEVERITIES = [
  { key: 'high', label: 'High priority', variant: 'danger' },
  { key: 'medium', label: 'Medium priority', variant: 'warning' },
  { key: 'low', label: 'Low priority', variant: 'neutral' },
] as const;

/** Evidence varies per rule: render strings and string lists readably, the rest as JSON. */
const renderEvidence = (evidence: unknown): React.ReactNode => {
  if (evidence === null || evidence === undefined || evidence === '') return null;
  if (typeof evidence === 'string' || typeof evidence === 'number') {
    return <span>{String(evidence)}</span>;
  }
  if (Array.isArray(evidence) && evidence.every((e) => typeof e === 'string' || typeof e === 'number')) {
    return (
      <ul className="list-disc pl-4 space-y-0.5">
        {evidence.map((e, i) => (
          <li key={i}>{String(e)}</li>
        ))}
      </ul>
    );
  }
  return <code className="whitespace-pre-wrap break-words">{JSON.stringify(evidence, null, 1)}</code>;
};

interface Props {
  resumeId: number;
  /** Changing this (e.g. after a save) refetches the suggestions. */
  refreshKey?: number;
}

export const SuggestionsPanel: React.FC<Props> = ({ resumeId, refreshKey = 0 }) => {
  const [suggestions, setSuggestions] = useState<ResumeSuggestion[]>([]);
  const [cache, setCache] = useState<'HIT' | 'MISS' | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(
    async (refresh: boolean) => {
      setLoading(true);
      setError(null);
      try {
        const result = await resumeService.getSuggestions(resumeId, { refresh });
        setSuggestions(result.suggestions);
        setCache(result.cache);
      } catch (err) {
        setError(getErrorMessage(err));
      } finally {
        setLoading(false);
      }
    },
    [resumeId]
  );

  useEffect(() => {
    load(false);
  }, [load, refreshKey]);

  const known = new Set<string>(SEVERITIES.map((s) => s.key));
  const groups = [
    ...SEVERITIES.map((s) => ({ ...s, items: suggestions.filter((x) => x.severity === s.key) })),
    {
      key: 'other',
      label: 'Other',
      variant: 'neutral' as const,
      items: suggestions.filter((x) => !known.has(x.severity)),
    },
  ].filter((g) => g.items.length > 0);

  return (
    <Card>
      <CardHeader
        title={
          <div className="flex items-center gap-2">
            <Lightbulb className="w-4 h-4 text-amber-400" />
            <span>Resume Suggestions</span>
            {!loading && !error && (
              <span className="text-xs text-slate-500 font-normal">({suggestions.length})</span>
            )}
          </div>
        }
        subtitle={cache ? `Rule-based advice (${cache === 'HIT' ? 'cached' : 'freshly computed'})` : 'Rule-based advice'}
        action={
          <Button
            size="sm"
            variant="ghost"
            onClick={() => load(true)}
            disabled={loading}
            aria-label="Recompute suggestions"
            leftIcon={<RefreshCw className="w-3.5 h-3.5" />}
          >
            Refresh
          </Button>
        }
      />

      {loading ? (
        <div className="py-6">
          <LoadingSpinner size="sm" label="Checking your resume..." />
        </div>
      ) : error ? (
        <Alert type="error">
          <div className="flex items-center justify-between gap-3">
            <span>{error}</span>
            <Button size="sm" variant="outline" onClick={() => load(false)}>
              Retry
            </Button>
          </div>
        </Alert>
      ) : suggestions.length === 0 ? (
        <div className="flex items-center gap-2 text-xs text-emerald-400">
          <CheckCircle2 className="w-4 h-4 shrink-0" />
          <span>No suggestions right now. Your resume looks solid.</span>
        </div>
      ) : (
        <div className="space-y-5">
          {groups.map((group) => (
            <section key={group.key} aria-label={group.label}>
              <div className="flex items-center gap-2 mb-2">
                <Badge size="sm" variant={group.variant}>
                  {group.label}
                </Badge>
                <span className="text-[11px] text-slate-500">{group.items.length}</span>
              </div>
              <ul className="space-y-2.5">
                {group.items.map((s) => {
                  const evidence = renderEvidence(s.evidence);
                  return (
                    <li key={s.id} className="p-3 rounded-lg border border-slate-800 bg-slate-950/40">
                      <div className="flex items-start justify-between gap-2">
                        <h5 className="text-xs font-semibold text-slate-200">{s.title}</h5>
                        <Badge size="sm" variant="primary">
                          {s.category}
                        </Badge>
                      </div>
                      <p className="text-xs text-slate-400 mt-1 leading-relaxed">{s.detail}</p>
                      {evidence && (
                        <div className="mt-2 text-[11px] text-slate-400 bg-slate-900/90 p-2 rounded border border-slate-800/60">
                          <span className="font-semibold text-slate-300">Evidence: </span>
                          {evidence}
                        </div>
                      )}
                    </li>
                  );
                })}
              </ul>
            </section>
          ))}
        </div>
      )}
    </Card>
  );
};
