import React, { useEffect } from 'react';
import { X, CheckCircle2, AlertTriangle, AlertCircle, Info } from 'lucide-react';

const TONES = {
  success: { Icon: CheckCircle2, icon: 'text-green-600 bg-green-50', bar: 'bg-green-500' },
  error: { Icon: AlertCircle, icon: 'text-red-600 bg-red-50', bar: 'bg-red-500' },
  warning: { Icon: AlertTriangle, icon: 'text-amber-600 bg-amber-50', bar: 'bg-amber-500' },
  info: { Icon: Info, icon: 'text-brand-600 bg-brand-50', bar: 'bg-brand-500' },
};

const Toast = ({ id, message, type, duration, action, removeToast }) => {
  useEffect(() => {
    const timer = setTimeout(() => removeToast(id), duration);
    return () => clearTimeout(timer);
  }, [id, duration, removeToast]);

  const tone = TONES[type] || TONES.info;
  const { Icon } = tone;

  return (
    <div
      className="relative flex items-start gap-3 w-full sm:w-[22rem] p-3.5 pr-10 rounded-2xl bg-surface border border-line shadow-xl overflow-hidden animate-slide-in-right"
      role={type === 'error' ? 'alert' : 'status'}
    >
      <span className={`absolute left-0 inset-y-0 w-1 ${tone.bar}`} aria-hidden="true" />
      <span className={`shrink-0 w-8 h-8 rounded-xl flex items-center justify-center ${tone.icon}`}>
        <Icon className="w-[1.2857rem] h-[1.2857rem]" />
      </span>
      <div className="min-w-0 pt-1.5">
        <p className="text-sm font-medium text-fg leading-snug">{message}</p>
        {action?.label && (
          <button
            type="button"
            className="mt-2 ah-btn ah-btn-sm ah-btn-primary"
            onClick={() => {
              removeToast(id);
              action.onClick?.();
            }}
          >
            {action.label}
          </button>
        )}
      </div>
      <button
        type="button"
        className="absolute top-2.5 right-2.5 w-7 h-7 inline-flex items-center justify-center rounded-lg text-fg-subtle hover:text-fg hover:bg-ink-100 transition-colors"
        aria-label="Dismiss notification"
        onClick={() => removeToast(id)}
      >
        <X className="w-4 h-4" />
      </button>
    </div>
  );
};

const ToastContainer = ({ toasts, removeToast }) => (
  <div className="fixed top-4 inset-x-4 sm:inset-x-auto sm:right-5 sm:top-5 z-[1100] flex flex-col items-end gap-2.5 pointer-events-none" aria-live="polite">
    {toasts.map((toast) => (
      <div key={toast.id} className="pointer-events-auto w-full sm:w-auto">
        <Toast {...toast} removeToast={removeToast} />
      </div>
    ))}
  </div>
);

export default ToastContainer;
