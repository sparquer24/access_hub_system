import React from 'react';
import { useLocation } from 'react-router-dom';
import Header from './Header';
import Footer from './Footer';

// Background and text color come from the semantic canvas/fg tokens, which
// flip with the `.dark` class — no per-theme branching needed here.
const Layout = ({ children }) => {
  const location = useLocation();
  const isKiosk = location.pathname.startsWith('/kiosk');

  if (isKiosk || location.pathname === '/onboard') {
    return <main className="min-h-screen flex flex-col">{children}</main>;
  }

  return (
    <div className="flex-1 min-h-0 flex flex-col bg-canvas text-fg">
      <Header />
      <main className="relative flex-1 flex flex-col">
        {children}
      </main>
      <Footer />
    </div>
  );
};

export default Layout;
