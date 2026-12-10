import React from 'react';
import { ArrowUpRight } from 'lucide-react';
import renderIcon from '../../ui/renderIcon';

// Icon tile tints. Legacy color names map onto the Aurora palette so callers
// passing "indigo" / "teal" / "purple" keep working.
const TONES = {
  brand: 'bg-brand-50 text-brand-600 ring-brand-100',
  iris: 'bg-iris-50 text-iris-600 ring-iris-100',
  accent: 'bg-brand-50 text-brand-600 ring-brand-100',
  blue: 'bg-ink-50 text-ink-600 ring-ink-100',
  green: 'bg-green-50 text-green-600 ring-green-100',
  orange: 'bg-orange-50 text-orange-600 ring-orange-100',
  red: 'bg-red-50 text-red-600 ring-red-100',
};
const ALIASES = { indigo: 'brand', teal: 'brand', purple: 'iris', pink: 'accent', yellow: 'amber' };

/**
 * KPI card: icon tile, label, large tabular value, optional subtitle.
 *
 * @param {string|React.ReactNode} title
 * @param {string|number} value
 * @param {React.Component|React.ReactNode} icon - lucide icon component (or element/text)
 * @param {React.Component|React.ReactNode} secondaryIcon - replaces the corner arrow
 * @param {string} color - brand | iris | accent | blue | green | orange | red (+ legacy names)
 * @param {string|React.ReactNode} subtitle
 * @param {function} onClick
 * @param {boolean} loading - shows a skeleton in place of the value
 */
const StatCard = ({
  title,
  value,
  icon: IconComponent,
  secondaryIcon: SecondaryIconComponent,
  color = 'brand',
  subtitle,
  onClick,
  loading = false,
}) => {
  const tone = TONES[ALIASES[color] || color] || TONES.brand;
  const interactive = Boolean(onClick);

  return (
    <div
      onClick={onClick}
      onKeyDown={interactive ? (e) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); onClick(e); } } : undefined}
      role={interactive ? 'button' : undefined}
      tabIndex={interactive ? 0 : undefined}
      className={`group relative ah-card p-5 sm:p-6 overflow-hidden ${interactive ? 'cursor-pointer ah-card-hover' : ''}`}
    >
      <div className="flex items-start justify-between mb-5">
        <span className={`w-11 h-11 rounded-xl ring-1 ring-inset flex items-center justify-center ${tone}`}>
          {IconComponent ? renderIcon(IconComponent, { size: 16.5, strokeWidth: 1.75 }) : <span className="w-2 h-2 rounded-full bg-current" />}
        </span>
        {(interactive || SecondaryIconComponent) && (
          <span className="text-fg-subtle transition-all duration-200 group-hover:text-brand-600 group-hover:translate-x-0.5 group-hover:-translate-y-0.5">
            {renderIcon(SecondaryIconComponent || ArrowUpRight, { size: 13.5 })}
          </span>
        )}
      </div>

      <p className="text-sm font-medium text-fg-muted mb-1.5">{title}</p>

      <div className="font-display text-3xl sm:text-4xl font-bold tracking-tight text-fg tabular mb-1">
        {loading ? <div className="ah-skeleton h-9 w-24 rounded-lg" /> : value}
      </div>

      {subtitle && <div className="text-sm text-fg-subtle">{subtitle}</div>}
    </div>
  );
};

export default StatCard;
