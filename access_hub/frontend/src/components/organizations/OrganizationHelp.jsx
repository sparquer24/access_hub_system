/**
 * Help panel for an organization's page: tips for the section you're on, a
 * quick-start checklist, and every section with a one-line explanation. Links
 * jump straight to the section. Slides in from the right on every screen size.
 */
import React, { useEffect } from 'react';
import { createPortal } from 'react-dom';
import PropTypes from 'prop-types';
import { ArrowRight, BookOpen, Lightbulb, Mail, X } from 'lucide-react';

// What you can do in each section, in plain words
const SECTION_TIPS = {
  info: [
    'See today at a glance: who is in, alerts to review and recent activity.',
    'Use the tiles to jump straight into a section.',
  ],
  onsite: [
    'Lists everyone the cameras saw come in and not yet leave.',
    'It updates on its own; you don’t need to refresh.',
  ],
  access: [
    'Every entry, exit and camera sighting, with the photo.',
    'Filter by person type or date to find a moment quickly.',
    'The Unauthorized tab shows people who were not allowed in an area.',
  ],
  alerts: [
    'Select one or more alerts to review in bulk or identify the same person together.',
    'Assign unknown faces as a new Visitor or Employee, or link them to an existing person to enroll their face photo.',
    'Check in newly assigned visitors immediately so cameras stop sending repeat unknown alerts.',
  ],
  employees: [
    'Add an employee with a clear front-facing photo so cameras can recognise them.',
    '“Face not registered” means the photo couldn’t be used: try again with a sharper one.',
    'Shifts, departments, attendance records and the calendar are in the tabs at the top.',
  ],
  visitors: [
    'Inside Now: visitors on site right now, with Check Out.',
    'Visitors List: everyone who has visited; edit details or add face photos.',
    'Check In a Visitor for walk-ins; Expected Visitors to invite guests with a pass in advance.',
  ],
  lpr: [
    'Every vehicle read at the gates, with the number plate photo.',
    'Add plates to the block list to get an alert, or to the allow list for VIP access.',
    'Use Manual Entry when a plate isn’t read automatically.',
  ],
  events: [
    'Create an event, choose who can register (individuals, groups, companies) and the places for each.',
    'Publish to get the registration link; unlisted events are only reachable by that link.',
    'Open check-in on the day to scan passes and tick who has arrived.',
  ],
  cameras: [
    'Add a camera with its stream address and the place it watches.',
    '“Entry” and “Exit” cameras record attendance; others are for monitoring.',
    'A camera showing offline usually means its stream address or network is wrong.',
  ],
  locations: [
    'Add your buildings, gates and floors first: cameras and visits are linked to them.',
    'Use clear names (e.g. “Main Gate · Ground Floor”) so alerts say exactly where.',
  ],
  accounts: [
    'Create the logins for this organization: its admin, managers, gate staff and others.',
    'Leave the password to us to get a temporary one, shown once for you to pass on.',
    'Manage changes the username, email or role, sets a new password, or blocks sign-in.',
  ],
};

const QUICK_START = [
  { label: 'Create the admin login', tab: 'accounts' },
  { label: 'Add your sites and areas', tab: 'locations' },
  { label: 'Connect your cameras', tab: 'cameras' },
  { label: 'Add employees with a photo', tab: 'employees' },
  { label: 'Choose modules in Edit → Plan & modules', action: 'edit' },
];

const OrganizationHelp = ({ open, onClose, activeTab, tabs, navMeta, onNavigate, onEdit }) => {
  useEffect(() => {
    if (!open) return undefined;
    const onKey = (e) => { if (e.key === 'Escape') onClose(); };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [open, onClose]);

  if (!open) return null;

  const current = navMeta[activeTab];
  const tips = SECTION_TIPS[activeTab] || [];
  const tabIds = new Set(tabs.map((t) => t.id));
  const go = (tab) => { onNavigate(tab); onClose(); };

  return createPortal(
    <div className="fixed inset-0 z-[1000]" role="dialog" aria-modal="true" aria-labelledby="org-help-title">
      <div className="absolute inset-0 bg-black/40 animate-fadeIn" onClick={onClose} />
      <aside className="absolute right-0 top-0 bottom-0 flex w-full max-w-md flex-col bg-surface shadow-2xl animate-slideIn">
        <div className="flex items-center justify-between gap-3 border-b border-line px-5 py-4">
          <div className="flex items-center gap-2.5">
            <span className="flex h-9 w-9 items-center justify-center rounded-xl bg-brand-50 text-brand-600">
              <BookOpen className="h-[1.2857rem] w-[1.2857rem]" aria-hidden="true" />
            </span>
            <h2 id="org-help-title" className="font-display text-lg font-bold text-fg">Help</h2>
          </div>
          <button type="button" onClick={onClose} aria-label="Close help"
            className="flex h-9 w-9 items-center justify-center rounded-xl text-fg-muted hover:bg-surface-muted">
            <X className="h-5 w-5" />
          </button>
        </div>

        <div className="flex-1 space-y-5 overflow-y-auto px-5 py-5">
          {/* This section */}
          {current && (
            <section className="rounded-2xl border border-brand-200 bg-brand-50/60 p-4">
              <p className="ah-eyebrow"><Lightbulb className="h-3.5 w-3.5" aria-hidden="true" /> You are in</p>
              <h3 className="mt-1 flex items-center gap-2 font-semibold text-fg">
                <current.icon className="h-5 w-5 text-brand-600" aria-hidden="true" /> {current.label}
              </h3>
              <p className="mt-0.5 text-sm text-fg-muted">{current.hint}</p>
              {tips.length > 0 && (
                <ul className="mt-3 space-y-2 text-sm text-fg">
                  {tips.map((tip) => (
                    <li key={tip} className="flex gap-2">
                      <span className="mt-2 h-1.5 w-1.5 shrink-0 rounded-full bg-brand-500" aria-hidden="true" />
                      <span>{tip}</span>
                    </li>
                  ))}
                </ul>
              )}
            </section>
          )}

          {/* Quick start */}
          <section>
            <h3 className="ah-field-label">Getting started</h3>
            <ol className="space-y-1.5">
              {QUICK_START.filter((step) => step.action === 'edit' ? !!onEdit : tabIds.has(step.tab)).map((step, i) => (
                <li key={step.label}>
                  <button type="button"
                    onClick={() => (step.action === 'edit' ? (onClose(), onEdit()) : go(step.tab))}
                    className="group flex w-full items-center gap-3 rounded-xl border border-line px-3 py-2.5 text-left text-sm text-fg hover:border-brand-200 hover:bg-brand-50/50">
                    <span className="flex h-6 w-6 shrink-0 items-center justify-center rounded-full bg-brand-600 text-xs font-bold text-white">{i + 1}</span>
                    <span className="flex-1">{step.label}</span>
                    <ArrowRight className="h-4 w-4 text-fg-subtle transition-transform group-hover:translate-x-0.5 group-hover:text-brand-600" aria-hidden="true" />
                  </button>
                </li>
              ))}
            </ol>
          </section>

          {/* All sections */}
          <section>
            <h3 className="ah-field-label">All sections</h3>
            <ul className="divide-y divide-line rounded-xl border border-line">
              {tabs.map((tab) => {
                const meta = navMeta[tab.id];
                if (!meta) return null;
                const active = tab.id === activeTab;
                return (
                  <li key={tab.id}>
                    <button type="button" onClick={() => go(tab.id)}
                      className={`flex w-full items-start gap-3 px-3 py-3 text-left hover:bg-surface-muted ${active ? 'bg-brand-50/50' : ''}`}>
                      <meta.icon className={`mt-0.5 h-5 w-5 shrink-0 ${active ? 'text-brand-600' : 'text-fg-subtle'}`} aria-hidden="true" />
                      <span className="min-w-0 flex-1">
                        <span className={`block text-sm font-semibold ${active ? 'text-brand-700' : 'text-fg'}`}>{meta.label}</span>
                        <span className="block text-xs text-fg-muted">{meta.hint}</span>
                      </span>
                      {active && <span className="shrink-0 text-[0.7857rem] font-semibold text-brand-600">Here</span>}
                    </button>
                  </li>
                );
              })}
            </ul>
          </section>

          <section className="rounded-2xl border border-line bg-surface-muted p-4">
            <h3 className="flex items-center gap-2 font-semibold text-fg"><Mail className="h-4 w-4 text-brand-600" aria-hidden="true" /> Still stuck?</h3>
            <p className="mt-1 text-sm text-fg-muted">
              Ask your organisation administrator, or contact AccessHub support from the{' '}
              <a href="/#contact" className="font-semibold text-brand-700 hover:underline">contact page</a>.
            </p>
          </section>
        </div>

        <p className="hidden border-t border-line px-5 py-3 text-center text-xs text-fg-subtle sm:block">Press Esc to close</p>
      </aside>
    </div>,
    document.body,
  );
};

OrganizationHelp.propTypes = {
  open: PropTypes.bool.isRequired,
  onClose: PropTypes.func.isRequired,
  activeTab: PropTypes.string,
  tabs: PropTypes.array.isRequired,
  navMeta: PropTypes.object.isRequired,
  onNavigate: PropTypes.func.isRequired,
  onEdit: PropTypes.func,
};

export default OrganizationHelp;
