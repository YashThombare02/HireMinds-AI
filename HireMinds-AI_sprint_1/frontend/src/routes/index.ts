import { pipelineRoutes } from './pipelineRoutes';
import { resumeRoutes } from './resumeRoutes';
import { assessmentRoutes } from './assessmentRoutes';
import type { AppRoute } from './types';

// Each lane edits only its own file. Add a new lane's list here once.
export const protectedRoutes: AppRoute[] = [
  ...pipelineRoutes,
  ...resumeRoutes,
  ...assessmentRoutes,
];
