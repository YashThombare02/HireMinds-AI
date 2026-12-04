import { api } from './api';
import { ApplicationStatus, Job, JobApplication } from '../types';
import type {
  ApplicantFilters,
  ApplicationTimeline,
  DecisionRequest,
  JobWithPipeline,
  OverrideRequest,
  PaginatedApplications,
  PipelineApplication,
  RescreenPreview,
} from '../types/pipeline';

export const jobService = {
  async getJobs(params?: { search?: string; location?: string; job_type?: string }): Promise<Job[]> {
    const res = await api.get<any>('/jobs', { params });
    if (res.data && Array.isArray(res.data.items)) {
      return res.data.items;
    }
    return Array.isArray(res.data) ? res.data : [];
  },

  async getMyJobs(): Promise<Job[]> {
    const res = await api.get<any>('/jobs/my-postings');
    if (res.data && Array.isArray(res.data.items)) {
      return res.data.items;
    }
    return Array.isArray(res.data) ? res.data : [];
  },

  async getJob(jobId: number): Promise<Job> {
    const res = await api.get<Job>(`/jobs/${jobId}`);
    return res.data;
  },

  async createJob(jobData: Partial<JobWithPipeline>): Promise<Job> {
    const res = await api.post<Job>('/jobs', jobData);
    return res.data;
  },

  async updateJob(jobId: number, jobData: Partial<JobWithPipeline>): Promise<Job> {
    const res = await api.put<Job>(`/jobs/${jobId}`, jobData);
    return res.data;
  },

  async deleteJob(jobId: number): Promise<{ message: string }> {
    const res = await api.delete<{ message: string }>(`/jobs/${jobId}`);
    return res.data;
  },

  async applyToJob(jobId: number, resumeId: number, coverLetter?: string): Promise<JobApplication> {
    const res = await api.post<JobApplication>(`/jobs/${jobId}/apply`, {
      resume_id: resumeId,
      cover_letter: coverLetter,
    });
    return res.data;
  },

  async getMyApplications(): Promise<JobApplication[]> {
    const res = await api.get<any>('/jobs/applications/my-applications');
    if (res.data && Array.isArray(res.data.items)) {
      return res.data.items;
    }
    return Array.isArray(res.data) ? res.data : [];
  },

  async getJobApplications(jobId: number): Promise<JobApplication[]> {
    const res = await api.get<any>(`/jobs/${jobId}/applications`);
    if (res.data && Array.isArray(res.data.items)) {
      return res.data.items;
    }
    return Array.isArray(res.data) ? res.data : [];
  },

  async updateApplicationStatus(applicationId: number, newStatus: ApplicationStatus, notes?: string): Promise<JobApplication> {
    const res = await api.patch<JobApplication>(`/jobs/applications/${applicationId}/status`, {
      status: newStatus,
      recruiter_notes: notes,
    });
    return res.data;
  },

  // ---- Hiring pipeline (lane Y) -------------------------------------------

  async getMyApplicationsPage(page = 1, pageSize = 20): Promise<PaginatedApplications> {
    const res = await api.get<PaginatedApplications>('/jobs/applications/my-applications', {
      params: { page, page_size: pageSize },
    });
    return res.data;
  },

  async getApplicationTimeline(applicationId: number): Promise<ApplicationTimeline> {
    const res = await api.get<ApplicationTimeline>(`/jobs/applications/${applicationId}/timeline`);
    return res.data;
  },

  async listApplicants(jobId: number, filters: ApplicantFilters): Promise<PaginatedApplications> {
    // FastAPI reads repeated keys (must_have=a&must_have=b); axios would send must_have[]=a.
    const params = new URLSearchParams();
    if (filters.status) params.set('status_filter', filters.status);
    filters.mustHave.forEach((s) => params.append('must_have', s));
    filters.niceToHave.forEach((s) => params.append('nice_to_have', s));
    params.set('page', String(filters.page));
    params.set('page_size', String(filters.pageSize));
    const res = await api.get<PaginatedApplications>(`/jobs/${jobId}/applications`, { params });
    return res.data;
  },

  async overrideApplication(applicationId: number, body: OverrideRequest): Promise<PipelineApplication> {
    const res = await api.post<PipelineApplication>(`/jobs/applications/${applicationId}/override`, body);
    return res.data;
  },

  async decideApplication(applicationId: number, body: DecisionRequest): Promise<PipelineApplication> {
    const res = await api.post<PipelineApplication>(`/jobs/applications/${applicationId}/decision`, body);
    return res.data;
  },

  async rescreenPreview(applicationId: number): Promise<RescreenPreview> {
    const res = await api.get<RescreenPreview>(`/jobs/applications/${applicationId}/rescreen-preview`);
    return res.data;
  },

  async rescreen(applicationId: number, reason?: string): Promise<PipelineApplication> {
    const res = await api.post<PipelineApplication>(`/jobs/applications/${applicationId}/rescreen`, {
      reason: reason || undefined,
    });
    return res.data;
  },
};
