import React, { useId } from 'react';

/**
 * AccessHub brand mark — a portal arch with a "passing through" dot on the
 * pink → purple brand gradient. Single source for the logo in the header, auth screens,
 * landing page and loaders (public/logo.svg mirrors it for the favicon).
 */
export const BrandMark = ({ className = 'w-9 h-9', title = 'AccessHub' }) => {
  const gradientId = `ah-mark-${useId()}`;
  return (
    <svg viewBox="0 0 32 32" fill="none" className={className} role="img" aria-label={title}>
      <defs>
        <linearGradient id={gradientId} x1="0" y1="0" x2="32" y2="32" gradientUnits="userSpaceOnUse">
          <stop stopColor="#DB2777" />
          <stop offset="1" stopColor="#9333EA" />
        </linearGradient>
      </defs>
      <rect width="32" height="32" rx="9" fill={`url(#${gradientId})`} />
      <path d="M6.5 24V15.5a9.5 9.5 0 0 1 19 0V24" stroke="#fff" strokeOpacity="0.42" strokeWidth="1.6" strokeLinecap="round" />
      <path d="M10.5 24v-8.5a5.5 5.5 0 0 1 11 0V24" stroke="#fff" strokeWidth="2.6" strokeLinecap="round" />
      <circle cx="16" cy="17.5" r="2.3" fill="#fff" />
    </svg>
  );
};

/**
 * Mark + wordmark lockup. `tone="light"` is for dark backgrounds.
 */
const BrandLogo = ({ size = 'md', tone = 'default', showTagline = false, className = '' }) => {
  const markSize = { sm: 'w-7 h-7', md: 'w-9 h-9', lg: 'w-11 h-11' }[size] || 'w-9 h-9';
  const textSize = { sm: 'text-base', md: 'text-lg', lg: 'text-2xl' }[size] || 'text-lg';
  const wordColor = tone === 'light' ? 'text-white' : 'text-fg';
  const tagColor = tone === 'light' ? 'text-white/60' : 'text-fg-subtle';

  return (
    <span className={`inline-flex items-center gap-2.5 ${className}`}>
      <BrandMark className={`${markSize} shrink-0`} />
      <span className="flex flex-col leading-none">
        <span className={`font-display font-bold tracking-tight ${textSize} ${wordColor}`}>
          Access<span className="text-aurora">Hub</span>
        </span>
        {showTagline && (
          <span className={`mt-1 text-[0.7857rem] font-semibold uppercase tracking-[0.18em] ${tagColor}`}>
            Intelligent access
          </span>
        )}
      </span>
    </span>
  );
};

export default BrandLogo;
