// Lane Y (Yash)
import { LayoutDashboard, Briefcase, Search, ClipboardList, Bell } from 'lucide-react';
import type { NavItem } from './types';

export const pipelineNav: NavItem[] = [
  { role: 'candidate', to: '/candidate/dashboard', label: 'Dashboard', icon: LayoutDashboard, order: 10 },
  { role: 'candidate', to: '/candidate/applications', label: 'My Applications', icon: ClipboardList, order: 25 },
  { role: 'candidate', to: '/candidate/jobs', label: 'Browse Jobs', icon: Briefcase, order: 30 },
  { role: 'recruiter', to: '/recruiter/dashboard', label: 'Dashboard', icon: LayoutDashboard, order: 10 },
  { role: 'recruiter', to: '/recruiter/jobs', label: 'Job Postings', icon: Briefcase, order: 20 },
  { role: 'candidate', to: '/settings/notifications', label: 'Notifications', icon: Bell, order: 90, mobile: false },
  { role: 'recruiter', to: '/settings/notifications', label: 'Notifications', icon: Bell, order: 90, mobile: false },
  { role: 'recruiter', to: '/jobs', label: 'Explore Jobs', icon: Search, order: 40, mobile: false },
];
