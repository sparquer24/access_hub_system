import React from 'react';

/** Shimmering placeholder block. Size it with className (e.g. "h-4 w-32"). */
const Skeleton = ({ className = 'h-4 w-full', rounded = 'rounded-lg' }) => (
  <div className={`ah-skeleton ${rounded} ${className}`} aria-hidden="true" />
);

export default Skeleton;
