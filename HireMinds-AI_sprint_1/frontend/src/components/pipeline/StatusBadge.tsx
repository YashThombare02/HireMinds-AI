import React from 'react';
import { Badge } from '../ui/Badge';
import type { PipelineStatus } from '../../types/pipeline';
import { statusLabel } from './stages';

type Variant = React.ComponentProps<typeof Badge>['variant'];

const VARIANTS: Record<PipelineStatus, Variant> = {
  applied: 'neutral',
  under_review: 'primary',
  shortlisted: 'success',
  assessment_pending: 'cyan',
  interview_pending: 'purple',
  interview_scheduled: 'purple',
  recommended: 'success',
  not_progressed: 'warning',
  accepted: 'success',
  rejected: 'danger',
};

export const PipelineStatusBadge: React.FC<{ status: string; size?: 'sm' | 'md' }> = ({ status, size }) => (
  <Badge variant={VARIANTS[status as PipelineStatus] ?? 'neutral'} size={size}>
    {statusLabel(status)}
  </Badge>
);
