import { pipelineNav } from './pipelineNav';
import { resumeNav } from './resumeNav';
import { assessmentNav } from './assessmentNav';
import type { NavItem, NavRole } from './types';

const allNav: NavItem[] = [...pipelineNav, ...resumeNav, ...assessmentNav];

export function getNavItems(role: NavRole): NavItem[] {
  return allNav.filter((item) => item.role === role).sort((a, b) => a.order - b.order);
}
