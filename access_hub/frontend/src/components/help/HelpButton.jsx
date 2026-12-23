/**
 * Help buttons. HelpButton sits in a page header and opens help about the
 * page you are on; HelpLink goes inside dialogs and drawers, whose mask
 * covers the header.
 */
import React from 'react';
import PropTypes from 'prop-types';
import { HelpCircle } from 'lucide-react';
import { useHelp, useHelpIsOpen } from './HelpContext';

const TONES = {
  // App and public headers
  default: 'text-fg-muted hover:text-fg hover:bg-ink-100 dark:hover:bg-white/5',
  // Dark headers (kiosk)
  light: 'text-slate-300 hover:text-white hover:bg-white/10',
};

export const HelpButton = ({ tone = 'default', showLabel = true, className = '' }) => {
  const { toggleHelp } = useHelp();
  const open = useHelpIsOpen();
  return (
    <button
      type="button"
      onClick={toggleHelp}
      aria-expanded={open}
      aria-haspopup="dialog"
      aria-label="Help for this page"
      title="Help for this page (F1)"
      className={`inline-flex h-9 shrink-0 items-center justify-center gap-1.5 rounded-xl px-2 text-sm font-medium transition-colors ${showLabel ? 'sm:px-2.5' : 'w-9'} ${TONES[tone] || TONES.default} ${className}`}
    >
      <HelpCircle className="h-[1.2857rem] w-[1.2857rem]" aria-hidden="true" />
      {showLabel && <span className="hidden md:inline">Help</span>}
    </button>
  );
};

HelpButton.propTypes = {
  tone: PropTypes.oneOf(['default', 'light']),
  showLabel: PropTypes.bool,
  className: PropTypes.string,
};

/** Small "Help" link for a dialog or drawer title. */
export const HelpLink = ({ label = 'Help', className = '' }) => {
  const { openHelp } = useHelp();
  return (
    <button
      type="button"
      onClick={(e) => { e.stopPropagation(); openHelp(); }}
      className={`inline-flex items-center gap-1 rounded-lg px-1.5 py-0.5 text-xs font-semibold text-brand-700 hover:bg-brand-50 ${className}`}
      title="What can I do here? (F1)"
    >
      <HelpCircle className="h-3.5 w-3.5" aria-hidden="true" />
      {label}
    </button>
  );
};

HelpLink.propTypes = { label: PropTypes.string, className: PropTypes.string };

export default HelpButton;
