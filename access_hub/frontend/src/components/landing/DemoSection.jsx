/**
 * "How it works" section for the landing page — an interactive tab set
 * previewing the dashboard, visitor flow and analytics.
 */
import React, { useState } from 'react';
import { Link } from 'react-router-dom';
import { LayoutGrid, UserPlus, BarChart3, ArrowRight, Check } from 'lucide-react';
import Reveal from './Reveal';

const DEMOS = {
  dashboard: {
    tab: 'Dashboard',
    icon: LayoutGrid,
    title: 'One real-time view of every site',
    description: 'Monitor people, visitors, vehicles and cameras across all your locations from a single, calm dashboard.',
    stats: [
      { label: 'Active employees', value: '156' },
      { label: 'Visitors today', value: '43' },
      { label: 'Camera alerts', value: '2' },
      { label: 'Locations', value: '3' },
    ],
  },
  visitor: {
    tab: 'Visitor flow',
    icon: UserPlus,
    title: 'Check-in that takes seconds, not forms',
    description: 'Photo registration, printed badges and camera-verified entry and exit — every visit logged automatically.',
    steps: [
      'Reception registers the visitor with a photo',
      'A visitor badge is printed',
      'Cameras recognize the visitor at entry and exit',
      'Alerts are raised for unauthorized entries or overstays',
    ],
  },
  analytics: {
    tab: 'Reports',
    icon: BarChart3,
    title: 'Attendance reports, ready when you need them',
    description: 'Daily and monthly attendance, late arrivals, leaves and visitor history — for HR, managers and admins.',
    charts: [
      { label: 'Daily attendance', value: 'Present · Late · Absent' },
      { label: 'Monthly summary', value: 'Per employee' },
      { label: 'Leaves', value: 'Requests & approvals' },
      { label: 'Visitors', value: 'Entry & exit history' },
    ],
  },
};

const DemoSection = () => {
  const [activeDemo, setActiveDemo] = useState('dashboard');
  const current = DEMOS[activeDemo];
  const keys = Object.keys(DEMOS);

  const onTabKeyDown = (e) => {
    const i = keys.indexOf(activeDemo);
    if (e.key === 'ArrowRight') setActiveDemo(keys[(i + 1) % keys.length]);
    if (e.key === 'ArrowLeft') setActiveDemo(keys[(i - 1 + keys.length) % keys.length]);
  };

  return (
    <section id="how-it-works" className="relative py-24 sm:py-28 scroll-mt-16">
      <div className="max-w-6xl mx-auto px-4 sm:px-6 lg:px-8">
        <Reveal className="text-center max-w-2xl mx-auto mb-12">
          <p className="ah-eyebrow mb-3">Product tour</p>
          <h2 className="font-display text-3xl sm:text-4xl font-bold tracking-tight text-ink-900">
            See AccessHub in action
          </h2>
          <p className="mt-4 text-lg text-ink-600">
            From the front desk to the boardroom — one platform for every entry point.
          </p>
        </Reveal>

        <Reveal className="flex justify-center mb-10">
          <div role="tablist" aria-label="Product previews" onKeyDown={onTabKeyDown} className="inline-flex p-1 rounded-2xl bg-white border border-ink-200 shadow-sm overflow-x-auto max-w-full no-scrollbar">
            {keys.map((key) => {
              const { tab, icon: Icon } = DEMOS[key];
              const active = key === activeDemo;
              return (
                <button
                  key={key}
                  role="tab"
                  id={`demo-tab-${key}`}
                  aria-selected={active}
                  aria-controls="demo-panel"
                  tabIndex={active ? 0 : -1}
                  onClick={() => setActiveDemo(key)}
                  className={`inline-flex items-center gap-2 h-10 px-4 sm:px-5 rounded-xl text-sm font-semibold whitespace-nowrap transition-all duration-200 ${
                    active ? 'bg-ink-900 text-white shadow-md' : 'text-ink-600 hover:text-ink-900'
                  }`}
                >
                  <Icon className="w-4 h-4" /> {tab}
                </button>
              );
            })}
          </div>
        </Reveal>

        <div
          id="demo-panel"
          role="tabpanel"
          aria-labelledby={`demo-tab-${activeDemo}`}
          className="grid lg:grid-cols-2 gap-6 lg:gap-10 items-stretch"
        >
          <div key={`${activeDemo}-copy`} className="flex flex-col justify-center animate-fadeIn">
            <h3 className="font-display text-2xl sm:text-3xl font-bold tracking-tight text-ink-900">{current.title}</h3>
            <p className="mt-4 text-base sm:text-lg text-ink-600 leading-relaxed">{current.description}</p>
            <Link to="/login" className="ah-btn ah-btn-md ah-btn-primary mt-8 self-start group">
              Get started <ArrowRight className="w-4 h-4 transition-transform group-hover:translate-x-0.5" />
            </Link>
          </div>

          <div key={`${activeDemo}-panel`} className="rounded-2xl bg-white border border-ink-200 shadow-lg p-6 sm:p-8 animate-scale-in">
            {current.stats && (
              <>
                <div className="grid grid-cols-2 gap-3">
                  {current.stats.map((stat) => (
                    <div key={stat.label} className="rounded-2xl bg-ink-50 border border-ink-100 p-5">
                      <div className="font-display text-3xl font-bold text-ink-900 tabular">{stat.value}</div>
                      <div className="mt-1 text-sm text-ink-500">{stat.label}</div>
                    </div>
                  ))}
                </div>
                <p className="mt-4 text-xs text-ink-500">Sample data for illustration.</p>
              </>
            )}

            {current.steps && (
              <ol className="relative space-y-5">
                <span className="absolute left-[1.0714rem] top-3 bottom-3 w-px bg-ink-200" aria-hidden="true" />
                {current.steps.map((step, index) => (
                  <li key={step} className="relative flex items-center gap-4">
                    <span className={`relative z-10 w-8 h-8 rounded-full flex items-center justify-center text-sm font-bold ${
                      index === current.steps.length - 1 ? 'bg-aurora text-white' : 'bg-white border border-ink-200 text-ink-700'
                    }`}>
                      {index === current.steps.length - 1 ? <Check className="w-4 h-4" /> : index + 1}
                    </span>
                    <span className="text-ink-700 font-medium">{step}</span>
                  </li>
                ))}
              </ol>
            )}

            {current.charts && (
              <dl className="divide-y divide-ink-100">
                {current.charts.map((chart) => (
                  <div key={chart.label} className="flex justify-between items-center gap-4 py-4 first:pt-0 last:pb-0">
                    <dt className="text-ink-600">{chart.label}</dt>
                    <dd className="font-display text-base sm:text-lg font-bold text-ink-900 text-right">{chart.value}</dd>
                  </div>
                ))}
              </dl>
            )}
          </div>
        </div>
      </div>
    </section>
  );
};

export default DemoSection;
