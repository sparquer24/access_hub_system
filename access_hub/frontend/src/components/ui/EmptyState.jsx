import React from 'react';
import { Inbox } from 'lucide-react';

/**
 * Shared "nothing here yet" placeholder for lists and tables.
 */
const EmptyState = ({ icon: Icon = Inbox, title = 'Nothing here yet', description, action, className = '' }) => (
  <div className={`flex flex-col items-center justify-center text-center py-14 px-6 ${className}`}>
    <div className="relative mb-5">
      <div className="absolute inset-0 rounded-2xl bg-aurora opacity-20 blur-xl" aria-hidden="true" />
      <div className="relative w-14 h-14 rounded-2xl bg-surface border border-line shadow-sm flex items-center justify-center">
        <Icon className="w-6 h-6 text-brand-600" strokeWidth={1.75} />
      </div>
    </div>
    <h3 className="text-base font-semibold text-fg mb-1">{title}</h3>
    {description && <p className="text-sm text-fg-muted max-w-sm mb-5">{description}</p>}
    {action}
  </div>
);

export default EmptyState;
