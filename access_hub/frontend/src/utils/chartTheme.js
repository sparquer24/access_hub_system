// Shared Recharts styling so every chart speaks the same palette
// (mirrors the tokens in tailwind.config.js).

export const CHART_COLORS = {
  pink: '#DB2777',
  pinkLight: '#F472B6',
  purple: '#9333EA',
  navy: '#191970',
  navySoft: '#45458D',
  muted: '#7777B8',
  grid: '#DDE3FF',
  success: '#16A34A',
  warning: '#D97706',
  danger: '#DC2626',
};

// Ordered series palette for multi-series and categorical charts
export const CHART_SERIES = ['#DB2777', '#9333EA', '#191970', '#F472B6', '#7777B8', '#C084FC'];

// Calm categorical scale: navy → lavender. Use for "parts of a whole" so
// pink stays reserved for the one value that needs attention.
export const NAVY_SCALE = ['#191970', '#45458D', '#7777B8', '#9C9FD6', '#C3C8F0'];

// Good / watch / problem without introducing green-amber-red into charts
export const STATUS_SCALE = { good: '#191970', watch: '#9C9FD6', problem: '#DB2777' };

export const chartTooltipStyle = {
  borderRadius: 12,
  border: `1px solid ${CHART_COLORS.grid}`,
  boxShadow: '0 12px 32px -12px rgba(25, 25, 112, 0.25)',
  padding: '8px 12px',
  fontSize: 9,
  color: CHART_COLORS.navy,
};
