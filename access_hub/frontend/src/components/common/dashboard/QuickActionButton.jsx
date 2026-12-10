import React from 'react';
import { ArrowRight } from 'lucide-react';
import renderIcon from '../../ui/renderIcon';

const TONES = {
  indigo: 'bg-brand-50 text-brand-600',
  teal: 'bg-brand-50 text-brand-600',
  purple: 'bg-iris-50 text-iris-600',
  blue: 'bg-ink-50 text-ink-600',
  green: 'bg-green-50 text-green-600',
  orange: 'bg-orange-50 text-orange-600',
  red: 'bg-red-50 text-red-600',
};

/** Quiet action row: tinted icon tile, label, arrow that nudges on hover. */
const QuickActionButton = ({ title, icon, color = 'indigo', onClick }) => (
  <button
    type="button"
    onClick={onClick}
    className="group w-full flex items-center gap-3 px-4 py-3 rounded-xl bg-surface border border-line text-left shadow-xs hover:border-brand-200 hover:shadow-md transition-all duration-200"
  >
    <span className={`shrink-0 w-9 h-9 rounded-lg flex items-center justify-center text-lg ${TONES[color] || TONES.indigo}`}>
      {renderIcon(icon, { className: 'w-[1.2857rem] h-[1.2857rem]' })}
    </span>
    <span className="flex-1 text-sm font-semibold text-fg">{title}</span>
    <ArrowRight className="w-4 h-4 text-fg-subtle transition-transform duration-200 group-hover:translate-x-0.5 group-hover:text-brand-600" />
  </button>
);

export default QuickActionButton;
