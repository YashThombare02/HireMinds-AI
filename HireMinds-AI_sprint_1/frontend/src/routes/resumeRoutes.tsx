// Lane V (Vaibhav): resumes, matching, ATS, suggestions, jobs for you.
import type { AppRoute } from './types';
import { ResumeManagementPage } from '../pages/candidate/ResumeManagementPage';
import { ResumeDetailPage } from '../pages/candidate/ResumeDetailPage';
import { MatchAtsDetailPage } from '../pages/candidate/MatchAtsDetailPage';

const candidate: AppRoute['roles'] = ['candidate', 'admin'];

export const resumeRoutes: AppRoute[] = [
  { path: '/candidate/resumes', roles: candidate, element: <ResumeManagementPage /> },
  { path: '/candidate/resumes/:resumeId', roles: candidate, element: <ResumeDetailPage /> },
  { path: '/candidate/jobs/:jobId/match', roles: candidate, element: <MatchAtsDetailPage /> },
];
