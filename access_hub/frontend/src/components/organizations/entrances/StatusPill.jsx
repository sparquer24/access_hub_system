import React from 'react';

const TONES = {
  green: 'bg-green-100 text-green-800 ring-green-200',
  amber: 'bg-amber-100 text-amber-800 ring-amber-200',
  sky: 'bg-sky-100 text-sky-800 ring-sky-200',
  red: 'bg-red-100 text-red-800 ring-red-200',
  ink: 'bg-ink-100 text-ink-700 ring-ink-200',
};

/** Small status badge; meta maps status -> {label, tone}. */
const StatusPill = ({ status, meta, children }) => {
  const item = meta?.[status] || { label: status || '-', tone: 'ink' };
  return (
    <span className={`inline-flex items-center rounded-full px-2 py-0.5 text-xs font-medium ring-1 ring-inset ${TONES[item.tone] || TONES.ink}`}>
      {children || item.label}
    </span>
  );
};

export default StatusPill;
