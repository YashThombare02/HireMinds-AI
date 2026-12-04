import { api } from './api';
import { AtsCandidateRanking, MatchResult } from '../types';
import type { AtsExplanationDetailed, AtsScoreRaw } from '../types/resume';

const evidenceText = (ev: Record<string, unknown> | string): string => {
  if (typeof ev === 'string') return ev;
  for (const key of ['text', 'sentence', 'quote', 'evidence', 'skill', 'title', 'degree']) {
    const v = ev[key];
    if (typeof v === 'string' && v.trim()) return v;
  }
  return JSON.stringify(ev);
};

/**
 * The backend nests the explanation under `breakdown` (component list plus the
 * V5 requirement_matches / section_comparison keys); the pages read a flat
 * shape. Flatten here, and pass an already-flat payload through untouched.
 */
const toExplanation = (raw: AtsScoreRaw): AtsExplanationDetailed => {
  const b = raw.breakdown;
  if (!b) return raw as unknown as AtsExplanationDetailed;
  const rationales: Record<string, string> = {};
  const evidence: Record<string, string[]> = {};
  const missing: Record<string, string> = {};
  for (const c of b.components ?? []) {
    rationales[c.key] = c.rationale;
    evidence[c.key] = (c.evidence ?? []).map(evidenceText);
    if (c.missing_information?.length) missing[c.key] = c.missing_information.join('; ');
  }
  return {
    ats_score: raw.ats_score ?? 0,
    confidence: raw.confidence,
    component_scores: b.component_scores ?? {},
    effective_weights: b.effective_weights ?? {},
    rationales,
    evidence,
    missing_information: missing,
    disclaimer: b.disclaimer ?? '',
    limitations: b.limitations,
    requirement_matches: b.requirement_matches ?? null,
    section_comparison: b.section_comparison ?? [],
  };
};

export const matchingService = {
  // Matching Engine
  async computeMatch(resumeId: number, jobId: number): Promise<MatchResult> {
    const res = await api.post<MatchResult>(`/matching/compute/${resumeId}/${jobId}`);
    return res.data;
  },

  async getCachedMatch(resumeId: number, jobId: number): Promise<MatchResult> {
    const res = await api.get<MatchResult>(`/matching/${resumeId}/${jobId}`);
    return res.data;
  },

  // ATS Scoring
  async computeAts(resumeId: number, jobId: number): Promise<AtsExplanationDetailed> {
    const res = await api.post<AtsScoreRaw>(`/ats/compute/${resumeId}/${jobId}`);
    return toExplanation(res.data);
  },

  async getAtsScore(resumeId: number, jobId: number): Promise<AtsExplanationDetailed> {
    const res = await api.get<AtsScoreRaw>(`/ats/${resumeId}/${jobId}`);
    return toExplanation(res.data);
  },

  async getAtsWeights(): Promise<{
    weights: Record<string, number>;
    formula: string;
    missing_data_policy: string;
    limitations: string[];
    disclaimer: string;
  }> {
    const res = await api.get('/ats/weights');
    return res.data;
  },

  async getJobRankings(jobId: number): Promise<{
    job_id: number;
    total_candidates: number;
    rankings: AtsCandidateRanking[];
  }> {
    const res = await api.get(`/ats/rankings/${jobId}`);
    return res.data;
  },
};
