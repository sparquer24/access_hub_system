import React from 'react';

/**
 * Shared surface primitive. Uses semantic tokens, so it adapts to dark mode
 * without per-page `isDarkMode` ternaries.
 */
const Card = ({
  as: Component = 'div',
  padding = 'p-6',
  hoverable = false,
  glass = false,
  className = '',
  children,
  ...props
}) => {
  const classes = [
    glass ? 'ah-glass border border-line rounded-2xl shadow-sm' : 'ah-card',
    padding,
    hoverable ? 'ah-card-hover' : '',
    className,
  ].join(' ');

  return (
    <Component className={classes} {...props}>
      {children}
    </Component>
  );
};

export default Card;
