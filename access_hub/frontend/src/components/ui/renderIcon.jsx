import React from 'react';

/**
 * Renders an `icon` prop given in any of the forms callers use:
 * a component (lucide icon), a ready element, or plain text (legacy emoji).
 */
const renderIcon = (icon, props = {}) => {
  if (!icon) return null;
  if (React.isValidElement(icon)) return icon;
  if (typeof icon === 'string' || typeof icon === 'number') {
    return <span className="leading-none" aria-hidden="true">{icon}</span>;
  }
  return React.createElement(icon, props);
};

export default renderIcon;
