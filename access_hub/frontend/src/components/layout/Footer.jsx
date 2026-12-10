import React from 'react';
import { useLocation } from 'react-router-dom';
import { isChromelessRoute } from './chromelessRoutes';

const Footer = () => {
  const location = useLocation();

  if (isChromelessRoute(location.pathname)) {
    return null;
  }

  return (
    <footer className="border-t border-line bg-surface">
      <div className="flex items-center justify-center px-4 sm:px-6 lg:px-8 h-8 text-xs text-fg-subtle">
        <p>© {new Date().getFullYear()} AccessHub. All rights reserved.</p>
      </div>
    </footer>
  );
};

export default Footer;
