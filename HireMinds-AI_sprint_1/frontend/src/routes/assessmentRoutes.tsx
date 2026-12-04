// Lane L (Lekhit): assessments, coding tests, practice and official interviews.
import type { AppRoute } from './types';
import { CandidateAssessmentsPage } from '../pages/candidate/CandidateAssessmentsPage';
import { AssessmentRunnerPage } from '../pages/candidate/AssessmentRunnerPage';
import { MockInterviewListPage } from '../pages/candidate/MockInterviewListPage';
import { MockInterviewRunnerPage } from '../pages/candidate/MockInterviewRunnerPage';
import { AssessmentManagementPage } from '../pages/recruiter/AssessmentManagementPage';
import { AssessmentDetailPage } from '../pages/recruiter/AssessmentDetailPage';
import { OfficialInterviewPage } from '../pages/candidate/OfficialInterviewPage';
import { InterviewResultsPage } from '../pages/recruiter/InterviewResultsPage';

const candidate: AppRoute['roles'] = ['candidate', 'admin'];
const recruiter: AppRoute['roles'] = ['recruiter', 'admin'];

export const assessmentRoutes: AppRoute[] = [
  { path: '/candidate/assessments', roles: candidate, element: <CandidateAssessmentsPage /> },
  { path: '/candidate/assessments/:assessmentId', roles: candidate, element: <AssessmentRunnerPage /> },
  { path: '/candidate/interviews', roles: candidate, element: <MockInterviewListPage /> },
  { path: '/candidate/interviews/:sessionId', roles: candidate, element: <MockInterviewRunnerPage /> },
  { path: '/candidate/applications/:applicationId/interview', roles: candidate, element: <OfficialInterviewPage /> },
  { path: '/recruiter/interviews/:sessionId/results', roles: recruiter, element: <InterviewResultsPage /> },
  { path: '/recruiter/assessments', roles: recruiter, element: <AssessmentManagementPage /> },
  { path: '/recruiter/assessments/:assessmentId', roles: recruiter, element: <AssessmentDetailPage /> },
];
