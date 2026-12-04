import type { ReactElement } from 'react';
import type { UserRole } from '../types';

/**
 * One role-protected route. Each lane keeps its own list in its own file
 * (pipelineRoutes, resumeRoutes, assessmentRoutes) so three people can add
 * routes in parallel without editing the same lines of App.tsx.
 */
export interface AppRoute {
  path: string;
  roles: UserRole[];
  element: ReactElement;
}
