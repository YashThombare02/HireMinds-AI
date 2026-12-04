// Lane L (Lekhit)
import { Layers, Sparkles } from 'lucide-react';
import type { NavItem } from './types';

export const assessmentNav: NavItem[] = [
  { role: 'candidate', to: '/candidate/interviews', label: 'Mock Interviews', icon: Sparkles, order: 40 },
  { role: 'candidate', to: '/candidate/assessments', label: 'Assessments', icon: Layers, order: 50 },
  { role: 'recruiter', to: '/recruiter/assessments', label: 'Assessments', icon: Layers, order: 30 },
];
