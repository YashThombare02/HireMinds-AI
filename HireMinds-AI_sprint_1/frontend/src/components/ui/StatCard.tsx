import React from 'react';
import { ArrowUpRight } from 'lucide-react';

export interface StatCardProps {
  title: string;
  value: string | number;
  subtitle?: string;
  icon?: React.ReactNode | React.ElementType;
  description?: string;
  trend?: {
    value: string;
    isPositive: boolean;
  };
  onClick?: () => void;
  className?: string;
}

export const StatCard: React.FC<StatCardProps> = ({
  title,
  value,
  subtitle,
  icon,
  description,
  trend,
  onClick,
  className = '',
}) => {
  const renderIcon = () => {
    if (!icon) return null;
    if (React.isValidElement(icon)) return icon;
    if (
      typeof icon === 'function' ||
      (typeof icon === 'object' && icon !== null && ('render' in icon || '$$typeof' in icon))
    ) {
      const IconComp = icon as React.ElementType;
      return <IconComp className="w-5 h-5" />;
    }
    return null;
  };

  const content = (
    <>
      <div className="metric-top">
        <span className="metric-icon" aria-hidden="true">{renderIcon()}</span>
        {onClick && <ArrowUpRight className="metric-arrow" size={18} aria-hidden="true" />}
      </div>
      <p className="metric-label">{title}</p>
      <p className="metric-number">{value}</p>
      {(subtitle || description) && <p className="metric-detail">{subtitle || description}</p>}
      {trend && (
        <p className={`metric-detail ${trend.isPositive ? 'text-emerald-700' : 'text-rose-700'}`}>
          {trend.value}
        </p>
      )}
    </>
  );

  return onClick ? (
    <button type="button" onClick={onClick} className={`metric-tile metric-action ${className}`}>
      {content}
    </button>
  ) : (
    <article className={`metric-tile ${className}`}>{content}</article>
  );
};
