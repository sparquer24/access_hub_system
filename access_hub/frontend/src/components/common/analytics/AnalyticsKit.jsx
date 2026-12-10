import React from 'react';
import { ResponsiveContainer } from 'recharts';
import { TrendingUp, TrendingDown } from 'lucide-react';
import { CHART_COLORS } from '../../../utils/chartTheme';

/**
 * Shared building blocks for analytics screens (Overview, Employee Analytics,
 * Organization Statistics) so every dashboard has the same anatomy.
 */

export const axisProps = { stroke: CHART_COLORS.muted, tickLine: false, axisLine: false, fontSize: 9 };

export const chartCursor = { fill: 'rgba(25, 25, 112, 0.04)' };

/** Card with a compact title row. */
export const Panel = ({ icon: Icon, title, aside, className = '', bodyClassName = 'p-4', children }) => (
  <section className={`ah-card overflow-hidden ${className}`}>
    <header className="flex items-center justify-between gap-3 px-4 py-3 border-b border-line">
      <h3 className="ah-section-title text-[1rem]">{Icon && <Icon />}{title}</h3>
      {aside && <div className="text-xs text-fg-subtle">{aside}</div>}
    </header>
    <div className={bodyClassName}>{children}</div>
  </section>
);

/** Chart frame: skeleton while loading, a one-line message when there's no data. */
export const ChartBox = ({ loading, hasData, emptyText = 'No data yet', height = 'h-56', children }) => {
  if (loading) return <div className={`ah-skeleton ${height} rounded-xl`} />;
  if (!hasData) {
    return (
      <div className="h-24 flex items-center justify-center rounded-xl border border-dashed border-line text-sm text-fg-subtle text-center px-4">
        {emptyText}
      </div>
    );
  }
  return (
    <div className={height}>
      <ResponsiveContainer width="100%" height="100%">{children}</ResponsiveContainer>
    </div>
  );
};

/** One cell of a summary strip. Wrap cells in <SummaryStrip>. */
export const SummaryCell = ({ icon: Icon, label, value, hint, trend }) => (
  <div className="bg-surface px-4 py-3.5 min-w-0">
    <div className="flex items-center gap-2 text-fg-subtle">
      {Icon && <Icon className="w-4 h-4 shrink-0" />}
      <span className="text-xs font-medium truncate">{label}</span>
    </div>
    <div className="mt-1.5 flex items-baseline gap-2">
      <span className="font-display text-2xl font-bold text-fg tabular leading-none">{value}</span>
      {typeof trend === 'number' && trend !== 0 && (
        <span className={`inline-flex items-center gap-0.5 text-xs font-semibold ${trend > 0 ? 'text-green-600' : 'text-red-600'}`}>
          {trend > 0 ? <TrendingUp className="w-3 h-3" /> : <TrendingDown className="w-3 h-3" />}
          {Math.abs(trend)}%
        </span>
      )}
    </div>
    {hint && <p className="mt-1 text-xs text-fg-subtle truncate">{hint}</p>}
  </div>
);

const STRIP_COLS = {
  2: 'sm:grid-cols-2',
  3: 'sm:grid-cols-3',
  4: 'sm:grid-cols-2 xl:grid-cols-4',
  5: 'sm:grid-cols-3 xl:grid-cols-5',
  6: 'sm:grid-cols-3 xl:grid-cols-6',
};

/** Hairline-divided row of SummaryCells. */
export const SummaryStrip = ({ cells, className = '' }) => (
  <div className={`grid grid-cols-2 ${STRIP_COLS[cells.length] || 'sm:grid-cols-3'} gap-px bg-line rounded-2xl border border-line overflow-hidden shadow-sm ${className}`}>
    {cells.map((cell) => <SummaryCell key={cell.label} {...cell} />)}
  </div>
);

/** Proportional bar with a legend underneath — for small part-of-whole breakdowns. */
export const SegmentBar = ({ segments, total, label }) => {
  const sum = total ?? segments.reduce((acc, s) => acc + s.value, 0);
  return (
    <div>
      <div className="flex h-2 rounded-full overflow-hidden bg-ink-100" role="img" aria-label={label}>
        {sum > 0 && segments.map((s) => s.value > 0 && (
          <span key={s.label} style={{ width: `${(s.value / sum) * 100}%`, backgroundColor: s.color }} />
        ))}
      </div>
      <ul className="mt-3 space-y-2">
        {segments.map((s) => (
          <li key={s.label} className="flex items-center justify-between gap-3 text-sm">
            <span className="flex items-center gap-2 text-fg-muted">
              <span className="w-2 h-2 rounded-full shrink-0" style={{ backgroundColor: s.color }} />
              {s.label}
            </span>
            <span className="font-semibold text-fg tabular">{s.value}</span>
          </li>
        ))}
      </ul>
    </div>
  );
};
