import React from 'react';
import { Link } from 'react-router-dom';
import { ScanFace, Car, Building2, ShieldCheck, ArrowLeft } from 'lucide-react';
import BrandLogo from '../brand/BrandMark';
import HelpButton from '../help/HelpButton';

const CAPABILITIES = [
  { icon: ScanFace, label: 'Hands-free attendance on your cameras' },
  { icon: Car, label: 'License plate recognition & alerts' },
  { icon: Building2, label: 'Multi-organization, multi-site' },
  { icon: ShieldCheck, label: 'Role-based access for every team' },
];

// Illustrative access events for the brand panel (not live data)
const FEED = [
  { who: 'Employee check-in', where: 'Main entrance', status: 'Verified', tone: 'bg-green-400' },
  { who: 'Visitor registered', where: 'Reception · Badge printed', status: 'On site', tone: 'bg-brand-300' },
  { who: 'Vehicle KA-01 •• 4821', where: 'Gate 2', status: 'Allowed', tone: 'bg-iris-300' },
];

/**
 * Shared split-screen frame for every authentication screen, so moving
 * between sign-in and recovery keeps the same brand panel and only the
 * form transitions.
 */
const AuthShell = ({ children }) => (
  <div className="relative flex min-h-screen w-full bg-canvas overflow-y-auto">
    {/* Brand panel */}
    <aside className="ah-band relative hidden lg:flex w-[46%] xl:w-[44%] flex-col justify-between p-10 xl:p-14 overflow-hidden">
      <div className="absolute inset-0 bg-dot-grid bg-dot opacity-[0.35] [mask-image:radial-gradient(ellipse_at_top_left,black_20%,transparent_70%)]" aria-hidden="true" />
      <div className="absolute -right-24 top-1/3 w-[28rem] h-[28rem] rounded-full bg-brand-600/20 blur-[7.8571rem]" aria-hidden="true" />

      <Link to="/" className="relative self-start rounded-xl" aria-label="AccessHub home">
        <BrandLogo size="md" tone="light" />
      </Link>

      <div className="relative max-w-md">
        <p className="text-xs font-semibold uppercase tracking-[0.18em] text-white/50 mb-4">Attendance · Visitors · Vehicles</p>
        <h2 className="font-display text-4xl xl:text-[3.1429rem] font-bold leading-[1.08] tracking-tight text-white">
          People and vehicles,<br />
          <span className="bg-gradient-to-r from-brand-300 to-iris-300 bg-clip-text text-transparent">
            accounted for.
          </span>
        </h2>
        <ul className="mt-8 space-y-3">
          {CAPABILITIES.map(({ icon: Icon, label }) => (
            <li key={label} className="flex items-center gap-3 text-sm text-white/80">
              <span className="w-8 h-8 rounded-lg bg-white/10 ring-1 ring-white/10 flex items-center justify-center">
                <Icon className="w-4 h-4 text-white" />
              </span>
              {label}
            </li>
          ))}
        </ul>
      </div>

      {/* Illustrative live-feed card */}
      <div className="relative max-w-md rounded-2xl bg-white/[0.06] ring-1 ring-white/10 p-4" aria-hidden="true">
        <div className="flex items-center justify-between mb-3">
          <span className="text-xs font-semibold text-white/80">Access activity</span>
          <span className="flex items-center gap-1.5 text-xs text-white/50">
            <span className="w-1.5 h-1.5 rounded-full bg-green-400 animate-pulse" /> Live
          </span>
        </div>
        <ul className="space-y-2">
          {FEED.map((row, i) => (
            <li
              key={row.who}
              className="flex items-center gap-3 rounded-xl bg-white/[0.05] px-3 py-2.5 animate-feed-in"
              style={{ animationDelay: `${300 + i * 160}ms` }}
            >
              <span className={`w-2 h-2 rounded-full ${row.tone}`} />
              <span className="flex-1 min-w-0">
                <span className="block text-[0.9286rem] font-medium text-white truncate">{row.who}</span>
                <span className="block text-xs text-white/50">{row.where}</span>
              </span>
              <span className="text-xs font-semibold text-white/70">{row.status}</span>
            </li>
          ))}
        </ul>
      </div>
    </aside>

    {/* Form panel */}
    <main className="relative flex flex-1 flex-col">
      <div className="absolute inset-0 ah-atmosphere pointer-events-none lg:opacity-60" aria-hidden="true" />
      <div className="relative flex items-center justify-between px-6 sm:px-10 pt-6">
        <Link to="/" aria-label="AccessHub home" className="rounded-xl lg:invisible">
          <BrandLogo size="sm" />
        </Link>
        <div className="flex items-center gap-1">
          <HelpButton />
          <Link to="/" className="inline-flex items-center gap-1.5 h-9 px-3 rounded-xl text-sm font-medium text-fg-muted hover:text-fg hover:bg-surface-muted transition-colors">
            <ArrowLeft className="w-4 h-4" /> Back to home
          </Link>
        </div>
      </div>
      <div className="relative flex flex-1 items-center justify-center px-6 sm:px-10 py-10">
        <div className="w-full max-w-[28.5714rem]">{children}</div>
      </div>
      <p className="relative pb-6 text-center text-xs text-fg-subtle">
        © {new Date().getFullYear()} AccessHub
      </p>
    </main>
  </div>
);

export default AuthShell;
