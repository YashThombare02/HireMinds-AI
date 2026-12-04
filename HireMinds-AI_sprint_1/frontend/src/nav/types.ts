import type { LucideIcon } from 'lucide-react';

export type NavRole = 'candidate' | 'recruiter';

/**
 * One top-bar link. `order` sorts links within a role (lower first) so lanes
 * can add links without editing each other's files. `mobile: false` keeps a
 * link out of the mobile drawer (the recruiter "Explore Jobs" link was always
 * desktop-only).
 */
export interface NavItem {
  role: NavRole;
  to: string;
  label: string;
  icon: LucideIcon;
  order: number;
  mobile?: boolean;
}
