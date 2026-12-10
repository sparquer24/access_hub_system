import React from 'react';

const TONES = {
  brand: 'bg-brand-50 text-brand-700 ring-brand-200',
  iris: 'bg-iris-50 text-iris-700 ring-iris-200',
  accent: 'bg-brand-50 text-brand-700 ring-brand-200',
  success: 'bg-green-50 text-green-700 ring-green-200',
  warning: 'bg-amber-50 text-amber-700 ring-amber-200',
  danger: 'bg-red-50 text-red-700 ring-red-200',
  info: 'bg-ink-50 text-ink-700 ring-ink-200',
  neutral: 'bg-ink-50 text-ink-700 ring-ink-200',
  solid: 'bg-brand-600 text-white ring-brand-600',
};

// Older tone names
const ALIASES = { teal: 'brand', green: 'success', red: 'danger', amber: 'warning', blue: 'info', slate: 'neutral' };

const DOTS = {
  brand: 'bg-brand-500', iris: 'bg-iris-500', accent: 'bg-brand-500', success: 'bg-green-500',
  warning: 'bg-amber-500', danger: 'bg-red-500', info: 'bg-ink-500', neutral: 'bg-ink-400', solid: 'bg-white',
};

const Badge = ({ tone = 'brand', dot = false, className = '', children, ...props }) => {
  const key = ALIASES[tone] || tone;
  return (
    <span className={`ah-badge ${TONES[key] || TONES.brand} ${className}`} {...props}>
      {dot && <span className={`w-1.5 h-1.5 rounded-full ${DOTS[key] || DOTS.brand}`} aria-hidden="true" />}
      {children}
    </span>
  );
};

export default Badge;
