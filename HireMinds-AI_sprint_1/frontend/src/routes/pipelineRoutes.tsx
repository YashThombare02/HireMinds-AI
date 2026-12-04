// Lane Y (Yash): jobs, applications, dashboards, reports.
import type { AppRoute } from './types';
import { CandidateDashboard } from '../pages/candidate/CandidateDashboard';
import { JobBrowsePage } from '../pages/candidate/JobBrowsePage';
import { MyApplicationsPage } from '../pages/candidate/MyApplicationsPage';
import { JobDetailPage } from '../pages/candidate/JobDetailPage';
import { CandidateReportPage } from '../pages/candidate/CandidateReportPage';
import { RecruiterDashboard } from '../pages/recruiter/RecruiterDashboard';
import { JobListPage } from '../pages/recruiter/JobListPage';
import { NotificationSettingsPage } from '../pages/common/NotificationSettingsPage';
import { JobCreateEditPage } from '../pages/recruiter/JobCreateEditPage';
import { ApplicantRankingPage } from '../pages/recruiter/ApplicantRankingPage';
import { RecruiterCandidateReportPage } from '../pages/recruiter/RecruiterCandidateReportPage';

const candidate: AppRoute['roles'] = ['candidate', 'admin'];
const candidateOrRecruiter: AppRoute['roles'] = ['candidate', 'recruiter', 'admin'];
const recruiter: AppRoute['roles'] = ['recruiter', 'admin'];

export const pipelineRoutes: AppRoute[] = [
  { path: '/candidate/dashboard', roles: candidate, element: <CandidateDashboard /> },
  { path: '/settings/notifications', roles: candidateOrRecruiter, element: <NotificationSettingsPage /> },
  { path: '/candidate/applications', roles: candidate, element: <MyApplicationsPage /> },
  { path: '/candidate/jobs', roles: candidateOrRecruiter, element: <JobBrowsePage /> },
  { path: '/candidate/jobs/:jobId', roles: candidateOrRecruiter, element: <JobDetailPage /> },
  { path: '/candidate/reports/:jobId/:resumeId', roles: candidate, element: <CandidateReportPage /> },
  { path: '/recruiter/dashboard', roles: recruiter, element: <RecruiterDashboard /> },
  { path: '/recruiter/jobs', roles: recruiter, element: <JobListPage /> },
  { path: '/recruiter/jobs/new', roles: recruiter, element: <JobCreateEditPage /> },
  { path: '/recruiter/jobs/create', roles: recruiter, element: <JobCreateEditPage /> },
  { path: '/recruiter/jobs/:jobId/edit', roles: recruiter, element: <JobCreateEditPage /> },
  { path: '/recruiter/jobs/:jobId/applicants', roles: recruiter, element: <ApplicantRankingPage /> },
  {
    path: '/recruiter/reports/jobs/:jobId/candidates/:candidateId',
    roles: recruiter,
    element: <RecruiterCandidateReportPage />,
  },
];
