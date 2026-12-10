import React from 'react';

const SIZES = { xs: 'w-3 h-3 border-[1.5px]', sm: 'w-4 h-4 border-2', md: 'w-6 h-6 border-2', lg: 'w-10 h-10 border-[3px]' };

/** Minimal ring spinner that inherits `currentColor`. */
const Spinner = ({ size = 'md', className = 'text-brand-600', label = 'Loading' }) => (
  <span
    role="status"
    aria-label={label}
    className={`inline-block rounded-full border-current border-r-transparent animate-spin ${SIZES[size] || SIZES.md} ${className}`}
  />
);

export default Spinner;
