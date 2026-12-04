import { api } from './api';
import type {
  RecommendedJob,
  RecommendedJobsResult,
  ResumeCorrection,
  ResumeDetail,
  ResumeSuggestion,
  SuggestionsResult,
} from '../types/resume';

const cacheState = (value: unknown): 'HIT' | 'MISS' | null => {
  const v = typeof value === 'string' ? value.toUpperCase() : '';
  return v === 'HIT' || v === 'MISS' ? v : null;
};

export const resumeService = {
  async upload(file: File): Promise<ResumeDetail> {
    const formData = new FormData();
    formData.append('file', file);
    const res = await api.post<ResumeDetail>('/resumes/upload', formData, {
      headers: { 'Content-Type': 'multipart/form-data' },
    });
    return res.data;
  },

  async getMyResumes(): Promise<ResumeDetail[]> {
    const res = await api.get<ResumeDetail[] | { items?: ResumeDetail[] }>('/resumes/my-resumes');
    if (Array.isArray(res.data)) return res.data;
    return Array.isArray(res.data?.items) ? res.data.items : [];
  },

  async getResume(resumeId: number): Promise<ResumeDetail> {
    const res = await api.get<ResumeDetail>(`/resumes/${resumeId}`);
    return res.data;
  },

  async reviewAndCorrect(resumeId: number, correctedData: ResumeCorrection): Promise<ResumeDetail> {
    const res = await api.put<ResumeDetail>(`/resumes/${resumeId}/correct`, correctedData);
    return res.data;
  },

  async deleteResume(resumeId: number): Promise<{ message: string }> {
    const res = await api.delete<{ message: string }>(`/resumes/${resumeId}`);
    return res.data;
  },

  async getSuggestions(
    resumeId: number,
    opts: { jobId?: number; refresh?: boolean } = {}
  ): Promise<SuggestionsResult> {
    const res = await api.get<ResumeSuggestion[]>(`/resumes/${resumeId}/suggestions`, {
      params: { job_id: opts.jobId, refresh: opts.refresh || undefined },
    });
    return {
      suggestions: Array.isArray(res.data) ? res.data : [],
      cache: cacheState(res.headers?.['x-cache']),
    };
  },

  async getRecommendedJobs(
    resumeId: number,
    opts: { limit?: number; refresh?: boolean } = {}
  ): Promise<RecommendedJobsResult> {
    const res = await api.get<RecommendedJob[]>(`/resumes/${resumeId}/recommended-jobs`, {
      params: { limit: opts.limit, refresh: opts.refresh || undefined },
    });
    return {
      jobs: Array.isArray(res.data) ? res.data : [],
      cache: cacheState(res.headers?.['x-cache']),
    };
  },
};
