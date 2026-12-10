import React, { useEffect, useId } from 'react';
import { AlertTriangle, HelpCircle } from 'lucide-react';
import Button from './Button';

/**
 * Shared confirmation dialog (delete/leave/discard prompts).
 * Closes on Escape and backdrop click; focus lands on the confirm action.
 */
const ConfirmModal = ({
  open,
  title = 'Are you sure?',
  description,
  confirmLabel = 'Confirm',
  cancelLabel = 'Cancel',
  danger = false,
  loading = false,
  onConfirm,
  onCancel,
}) => {
  const titleId = useId();

  useEffect(() => {
    if (!open) return undefined;
    const onKey = (e) => { if (e.key === 'Escape') onCancel?.(); };
    document.addEventListener('keydown', onKey);
    return () => document.removeEventListener('keydown', onKey);
  }, [open, onCancel]);

  if (!open) return null;

  const Icon = danger ? AlertTriangle : HelpCircle;

  return (
    <div className="fixed inset-0 z-[1000] flex items-end sm:items-center justify-center p-4" role="dialog" aria-modal="true" aria-labelledby={titleId}>
      <div className="absolute inset-0 bg-ink-950/50 animate-fadeIn" onClick={onCancel} />
      <div className="relative w-full max-w-sm bg-surface border border-line rounded-2xl shadow-2xl p-6 animate-scale-in">
        <div className={`w-11 h-11 rounded-xl flex items-center justify-center mb-4 ${danger ? 'bg-red-50 text-red-600' : 'bg-brand-50 text-brand-600'}`}>
          <Icon className="w-5 h-5" />
        </div>
        <h3 id={titleId} className="text-lg font-semibold text-fg mb-1.5">{title}</h3>
        {description && <p className="text-sm text-fg-muted leading-relaxed">{description}</p>}
        <div className="flex flex-col-reverse sm:flex-row sm:justify-end gap-2.5 mt-6">
          <Button variant="secondary" size="md" onClick={onCancel}>{cancelLabel}</Button>
          <Button variant={danger ? 'danger' : 'primary'} size="md" onClick={onConfirm} loading={loading} autoFocus>
            {confirmLabel}
          </Button>
        </div>
      </div>
    </div>
  );
};

export default ConfirmModal;
