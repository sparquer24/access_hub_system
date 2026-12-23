/**
 * The richer parts of a help block:
 *   FlowChart  a process drawn as boxes and arrows, with yes/no branches
 *   CrudTable  how to add, find, change and remove what the page manages
 *   FormGuide  each field of a form: needed or not, what to type, an example
 *   ShowMe     closes help and points at the real button on the page
 */
import React from 'react';
import {
  ArrowDown, ChevronDown, Crosshair, Eye, FileText, GitBranch, Pencil, Plus, Trash2, Workflow,
} from 'lucide-react';
import { forRole, itemText } from './helpContent';

/* ── Show me ──────────────────────────────────────────────────────── */

const isShown = (el) => el.getClientRects().length > 0;

/**
 * A blocking dialog or drawer is open on top of the element. The help panel
 * and non-blocking popups (like the desktop-alerts prompt) don't count.
 */
const coveredByDialog = (el) => [...document.querySelectorAll('[aria-modal="true"], .ant-modal-wrap, .ant-drawer-open')]
  .some((d) => !d.closest('[data-help-panel]') && !d.contains(el) && isShown(d));

/** Whether "Show me" can point at it: on this screen, and not behind an open dialog. */
export const helpTargetExists = (id) => {
  if (!id || typeof document === 'undefined') return false;
  const el = document.querySelector(`[data-help-target="${id}"]`);
  return Boolean(el) && !coveredByDialog(el);
};

/** Scroll to the element marked data-help-target="id" and make it glow for a moment. */
export const spotlight = (id) => {
  const el = document.querySelector(`[data-help-target="${id}"]`);
  if (!el) return false;
  // Let the panel close first so focus and scrolling land on the page
  setTimeout(() => {
    el.scrollIntoView?.({ behavior: 'smooth', block: 'center' });
    el.classList.remove('ah-help-spotlight');
    // Restart the animation when the same thing is shown twice in a row
    void el.offsetWidth; // eslint-disable-line no-void
    el.classList.add('ah-help-spotlight');
    const focusable = el.matches('button, a, input, select, textarea, [tabindex]')
      ? el : el.querySelector('button, a, input, select, textarea, [tabindex]');
    focusable?.focus?.({ preventScroll: true });
    setTimeout(() => el.classList.remove('ah-help-spotlight'), 2600);
  }, 80);
  return true;
};

export const ShowMe = ({ target, onShow, label = 'Show me', className = '' }) => {
  if (!onShow || !helpTargetExists(target)) return null;
  return (
    <button type="button" onClick={() => onShow(target)}
      className={`inline-flex shrink-0 items-center gap-1 rounded-lg px-1.5 py-0.5 text-xs font-semibold text-brand-700 hover:bg-brand-50 hover:underline dark:hover:bg-brand-500/10 ${className}`}>
      <Crosshair className="h-3.5 w-3.5" aria-hidden="true" /> {label}
    </button>
  );
};

/* ── Accordion shell shared by flows and forms ────────────────────── */

const Fold = ({ icon: Icon, label, title, open, children }) => (
  <details open={open} className="group rounded-xl border border-line bg-surface">
    <summary className="flex cursor-pointer list-none items-center gap-2 px-3 py-2.5 text-sm font-semibold text-fg [&::-webkit-details-marker]:hidden">
      <Icon className="h-4 w-4 shrink-0 text-brand-600" aria-hidden="true" />
      <span className="flex-1">{label}: {title}</span>
      <ChevronDown className="h-4 w-4 text-fg-subtle transition-transform group-open:rotate-180" aria-hidden="true" />
    </summary>
    <div className="border-t border-line px-3 py-3">{children}</div>
  </details>
);

/* ── Flowchart ────────────────────────────────────────────────────── */

const TONES = {
  yes: 'border-emerald-200 bg-emerald-50 text-emerald-800 dark:border-emerald-500/30 dark:bg-emerald-500/10 dark:text-emerald-300',
  no: 'border-rose-200 bg-rose-50 text-rose-800 dark:border-rose-500/30 dark:bg-rose-500/10 dark:text-rose-300',
  neutral: 'border-line bg-surface-muted text-fg-muted',
};
const RAILS = { yes: 'border-emerald-300', no: 'border-rose-300', neutral: 'border-line' };

const asStep = (step) => (typeof step === 'string' ? { text: step } : step);

const Arrow = () => (
  <div className="flex justify-center py-0.5 text-fg-subtle" aria-hidden="true">
    <ArrowDown className="h-3.5 w-3.5" />
  </div>
);

const Who = ({ who }) => (who
  ? <span className="mb-0.5 block text-[0.7143rem] font-semibold uppercase tracking-wider text-brand-700">{who}</span>
  : null);

const FlowNode = ({ step, depth }) => {
  const s = asStep(step);
  if (s.branches) return <Decision step={s} depth={depth} />;
  if (s.kind === 'start' || s.kind === 'end') {
    const end = s.kind === 'end';
    return (
      <div className={`mx-auto max-w-full rounded-full border px-3 py-1.5 text-center text-xs font-semibold ${end
        ? 'border-emerald-200 bg-emerald-50 text-emerald-800 dark:border-emerald-500/30 dark:bg-emerald-500/10 dark:text-emerald-300'
        : 'border-brand-200 bg-brand-50 text-brand-800 dark:bg-brand-500/10 dark:text-brand-300'}`}>
        {s.who && <span className="mr-1 opacity-70">{s.who}:</span>}
        {s.text}
      </div>
    );
  }
  return (
    <div className="rounded-lg border border-line bg-surface px-2.5 py-1.5 text-center text-xs text-fg shadow-sm">
      <Who who={s.who} />
      {s.text}
    </div>
  );
};

const FlowSteps = ({ steps, depth }) => (
  <ol className="flex flex-col">
    {steps.map((step, i) => (
      <li key={`${itemText(asStep(step)) || 'q'}-${i}`}>
        {i > 0 && <Arrow />}
        <FlowNode step={step} depth={depth} />
      </li>
    ))}
  </ol>
);

/** A question box, then its answers: side by side at the top level, stacked when nested. */
const Decision = ({ step, depth }) => {
  const sideBySide = depth === 0 && step.branches.length <= 3;
  const cols = { 1: 'grid-cols-1', 2: 'grid-cols-2', 3: 'grid-cols-3' }[step.branches.length] || 'grid-cols-1';
  return (
    <div>
      <div className="mx-auto flex max-w-full items-center justify-center gap-1.5 rounded-lg border-2 border-amber-300 bg-amber-50 px-2.5 py-1.5 text-center text-xs font-semibold text-amber-900 dark:border-amber-500/40 dark:bg-amber-500/10 dark:text-amber-200">
        <GitBranch className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
        <span>{step.who && <span className="mr-1 font-normal opacity-80">{step.who}:</span>}{step.text}</span>
      </div>
      <Arrow />
      <ul className={sideBySide ? `grid ${cols} gap-2` : 'space-y-2'}>
        {step.branches.map((b) => {
          const tone = b.tone || 'neutral';
          return (
            <li key={b.label} aria-label={`If ${b.label}`}
              className={sideBySide ? 'min-w-0' : `border-l-2 pl-2.5 ${RAILS[tone]}`}>
              <span className={`mb-1 rounded-full border px-2 py-0.5 text-[0.7143rem] font-bold ${TONES[tone]} ${sideBySide ? 'mx-auto block w-fit' : 'inline-block'}`}>
                {b.label}
              </span>
              <FlowSteps steps={b.steps} depth={depth + 1} />
            </li>
          );
        })}
      </ul>
      {step.join && <Arrow />}
    </div>
  );
};

export const FlowChart = ({ flow, open = false }) => (
  <Fold icon={Workflow} label="Flowchart" title={flow.title} open={open}>
    {flow.summary && <p className="mb-2 text-xs text-fg-muted">{flow.summary}</p>}
    <figure aria-label={`Flowchart: ${flow.title}`}>
      <FlowSteps steps={flow.steps} depth={0} />
    </figure>
  </Fold>
);

/* ── CRUD table ───────────────────────────────────────────────────── */

const CRUD_ROWS = [
  { key: 'create', label: 'Add', word: 'create', icon: Plus, tone: 'text-emerald-600' },
  { key: 'read', label: 'Find & view', word: 'read', icon: Eye, tone: 'text-brand-600' },
  { key: 'update', label: 'Change', word: 'update', icon: Pencil, tone: 'text-amber-600' },
  { key: 'delete', label: 'Remove', word: 'delete', icon: Trash2, tone: 'text-rose-600' },
];

export const CrudTable = ({ crud, role, onShow }) => {
  const rows = CRUD_ROWS
    .map((r) => ({ ...r, items: forRole(crud?.[r.key], role) }))
    .filter((r) => r.items.length);
  if (!rows.length) return null;
  return (
    <div>
      <p className="mb-1.5 text-xs font-semibold uppercase tracking-wider text-fg-subtle">
        Add, view, change, remove <span className="font-normal normal-case tracking-normal">(create, read, update, delete)</span>
      </p>
      <dl className="divide-y divide-line overflow-hidden rounded-xl border border-line">
        {rows.map((r) => {
          const Icon = r.icon;
          return (
            <div key={r.key} className="flex gap-2.5 px-3 py-2">
              <dt className="flex w-[6.5rem] shrink-0 items-start gap-1.5 pt-px text-xs font-semibold text-fg">
                <Icon className={`h-3.5 w-3.5 shrink-0 ${r.tone}`} aria-hidden="true" />
                <span>{r.label}<span className="sr-only"> ({r.word})</span></span>
              </dt>
              <dd className="min-w-0 flex-1 space-y-1 text-xs text-fg-muted">
                {r.items.map((item) => (
                  <p key={itemText(item)} className="flex flex-wrap items-center gap-x-1">
                    <span>{itemText(item)}</span>
                    {typeof item !== 'string' && item.show && <ShowMe target={item.show} onShow={onShow} />}
                  </p>
                ))}
              </dd>
            </div>
          );
        })}
      </dl>
    </div>
  );
};

/* ── Form guide ───────────────────────────────────────────────────── */

const NEED = {
  true: { label: 'Required', cls: 'bg-rose-50 text-rose-700 dark:bg-rose-500/10 dark:text-rose-300' },
  new: { label: 'Required when adding', cls: 'bg-amber-50 text-amber-800 dark:bg-amber-500/10 dark:text-amber-300' },
  false: { label: 'Optional', cls: 'bg-surface-muted text-fg-subtle' },
};

const groupFields = (fields) => {
  const groups = [];
  fields.forEach((f) => {
    const last = groups[groups.length - 1];
    if (last && last.name === (f.group || null)) last.fields.push(f);
    else groups.push({ name: f.group || null, fields: [f] });
  });
  return groups;
};

export const FormGuide = ({ form, role, onShow, open = false }) => {
  const fields = forRole(form.fields, role);
  const tips = forRole(form.tips, role);
  return (
    <Fold icon={FileText} label="Form" title={form.title} open={open}>
      {(form.opener || form.show) && (
        <div className="mb-2.5 flex flex-wrap items-center gap-x-2 gap-y-1 text-xs text-fg-muted">
          {form.opener && <span>Opens with <span className="font-semibold text-fg">{form.opener}</span></span>}
          <ShowMe target={form.show} onShow={onShow} />
        </div>
      )}
      <div className="space-y-3">
        {groupFields(fields).map((g, gi) => (
          <div key={g.name || `g${gi}`}>
            {g.name && <p className="mb-1 text-[0.7143rem] font-bold uppercase tracking-wider text-fg-subtle">{g.name}</p>}
            <ul className="divide-y divide-line rounded-lg border border-line">
              {g.fields.map((f) => {
                const need = NEED[String(f.required)] || NEED.false;
                return (
                  <li key={f.label} className="px-2.5 py-2">
                    <div className="flex flex-wrap items-center gap-1.5">
                      <span className="text-xs font-semibold text-fg">{f.label}</span>
                      <span className={`rounded-full px-1.5 py-px text-[0.6429rem] font-bold uppercase tracking-wide ${need.cls}`}>{need.label}</span>
                    </div>
                    {f.help && <p className="mt-0.5 text-xs text-fg-muted">{f.help}</p>}
                    {f.options?.length > 0 && (
                      <div className="mt-1 flex flex-wrap gap-1" aria-label="Choices">
                        {f.options.map((o) => (
                          <span key={o} className="rounded-md border border-line bg-surface-muted px-1.5 py-px text-[0.7143rem] text-fg-muted">{o}</span>
                        ))}
                      </div>
                    )}
                    {f.example && (
                      <p className="mt-0.5 text-[0.7143rem] text-fg-subtle">
                        e.g. <span className="font-mono text-fg-muted">{f.example}</span>
                      </p>
                    )}
                  </li>
                );
              })}
            </ul>
          </div>
        ))}
      </div>
      {form.save && (
        <p className="mt-3 rounded-lg bg-emerald-50 px-2.5 py-2 text-xs text-emerald-900 dark:bg-emerald-500/10 dark:text-emerald-200">
          <span className="font-semibold">When you save: </span>{form.save}
        </p>
      )}
      {tips.length > 0 && (
        <ul className="mt-2 space-y-1 text-xs text-fg-muted">
          {tips.map((t) => <li key={itemText(t)}>• {itemText(t)}</li>)}
        </ul>
      )}
    </Fold>
  );
};
