import React from 'react';
import {
  LayoutGrid, Users, ScanFace, Car, CalendarDays, Settings,
  ShieldCheck, UserCheck, Clock, TrendingUp,
} from 'lucide-react';
import { BrandMark } from '../brand/BrandMark';

// Illustrative product UI for the hero — static sample content, not live data.
const KPIS = [
  { label: 'Present today', value: '86%', delta: '+4.2%', icon: UserCheck, tone: 'text-brand-600 bg-brand-50' },
  { label: 'Visitors today', value: '24', delta: '3 on site', icon: Users, tone: 'text-iris-600 bg-iris-50' },
  { label: 'Avg. check-in', value: '1.8s', delta: 'face match', icon: Clock, tone: 'text-brand-600 bg-brand-50' },
];

const FEED = [
  { name: 'Priya S.', meta: 'Main entrance · Face match', status: 'Verified', tone: 'bg-green-50 text-green-700', initials: 'PS' },
  { name: 'KA-01 •• 4821', meta: 'Gate 2 · Allow list', status: 'Allowed', tone: 'bg-brand-50 text-brand-700', initials: 'LP' },
  { name: 'Rahul M. (Visitor)', meta: 'Reception · Badge printed', status: 'Checked in', tone: 'bg-iris-50 text-iris-700', initials: 'RM' },
  { name: 'Unknown face', meta: 'Loading dock · Camera 4', status: 'Flagged', tone: 'bg-brand-50 text-brand-700', initials: '?' },
];

const BARS = [62, 74, 70, 88, 81, 46, 30];
const DAYS = ['M', 'T', 'W', 'T', 'F', 'S', 'S'];

const NAV = [LayoutGrid, Users, ScanFace, Car, CalendarDays, Settings];

const ProductPreview = () => (
  <div className="relative select-none" aria-hidden="true">
    {/* Glow */}
    <div className="absolute -inset-x-10 -top-10 -bottom-6 bg-aurora opacity-[0.10] blur-[5rem] rounded-[3.4286rem]" />

    <div className="relative rounded-[1.5714rem] border border-ink-200 bg-white p-2 shadow-2xl">
      <div className="rounded-2xl border border-ink-200/80 bg-white overflow-hidden">
        {/* Window bar */}
        <div className="flex items-center gap-3 px-4 h-10 border-b border-ink-100 bg-ink-50/70">
          <div className="flex gap-1.5">
            <span className="w-2.5 h-2.5 rounded-full bg-ink-200" />
            <span className="w-2.5 h-2.5 rounded-full bg-ink-200" />
            <span className="w-2.5 h-2.5 rounded-full bg-ink-200" />
          </div>
          <div className="mx-auto flex items-center gap-2 h-6 px-3 rounded-md bg-white border border-ink-100 text-[0.7857rem] text-ink-500">
            <ShieldCheck className="w-3 h-3 text-green-600" /> AccessHub · Overview
          </div>
        </div>

        <div className="flex">
          {/* Rail */}
          <div className="hidden sm:flex flex-col items-center gap-2 w-14 py-4 border-r border-ink-100 bg-ink-50/40">
            <BrandMark className="w-7 h-7 mb-3" />
            {NAV.map((Icon, i) => (
              <span key={i} className={`w-9 h-9 rounded-lg flex items-center justify-center ${i === 0 ? 'bg-brand-50 text-brand-600' : 'text-ink-500'}`}>
                <Icon className="w-4 h-4" />
              </span>
            ))}
          </div>

          {/* Content */}
          <div className="flex-1 min-w-0 p-4 sm:p-5 bg-[#FAFAFE]">
            <div className="flex items-center justify-between mb-4">
              <div>
                <p className="text-[0.9286rem] font-semibold text-ink-900">Good morning, Admin</p>
                <p className="text-[0.7857rem] text-ink-500">Head office · All locations</p>
              </div>
              <span className="hidden sm:inline-flex items-center gap-1.5 h-7 px-2.5 rounded-lg bg-green-50 text-green-700 text-[0.7857rem] font-semibold">
                <span className="w-1.5 h-1.5 rounded-full bg-green-500 animate-pulse" /> 12 cameras online
              </span>
            </div>

            <div className="grid grid-cols-3 gap-2.5 mb-3">
              {KPIS.map(({ label, value, delta, icon: Icon, tone }) => (
                <div key={label} className="rounded-xl border border-ink-100 bg-white p-3">
                  <span className={`inline-flex w-7 h-7 rounded-lg items-center justify-center mb-2 ${tone}`}>
                    <Icon className="w-3.5 h-3.5" />
                  </span>
                  <p className="text-[0.7143rem] sm:text-[0.7857rem] text-ink-500 truncate">{label}</p>
                  <p className="font-display text-base sm:text-xl font-bold text-ink-900 leading-tight">{value}</p>
                  <p className="hidden sm:block text-[0.7143rem] text-ink-500">{delta}</p>
                </div>
              ))}
            </div>

            <div className="grid grid-cols-1 md:grid-cols-5 gap-2.5">
              <div className="md:col-span-3 rounded-xl border border-ink-100 bg-white p-3">
                <div className="flex items-center justify-between mb-2">
                  <p className="text-[0.8571rem] font-semibold text-ink-900">Live access feed</p>
                  <span className="text-[0.7143rem] text-ink-500">just now</span>
                </div>
                <ul className="space-y-1.5">
                  {FEED.map((row, i) => (
                    <li
                      key={row.name}
                      className="flex items-center gap-2.5 rounded-lg px-2 py-1.5 hover:bg-ink-50 animate-feed-in"
                      style={{ animationDelay: `${600 + i * 180}ms` }}
                    >
                      <span className="w-7 h-7 shrink-0 rounded-full bg-brand-50 text-[0.7143rem] font-bold text-brand-700 flex items-center justify-center">
                        {row.initials}
                      </span>
                      <span className="flex-1 min-w-0">
                        <span className="block text-[0.8571rem] font-medium text-ink-900 truncate">{row.name}</span>
                        <span className="block text-[0.7143rem] text-ink-500 truncate">{row.meta}</span>
                      </span>
                      <span className={`shrink-0 text-[0.7143rem] font-semibold px-2 py-0.5 rounded-full ${row.tone}`}>{row.status}</span>
                    </li>
                  ))}
                </ul>
              </div>

              <div className="hidden md:block md:col-span-2 rounded-xl border border-ink-100 bg-white p-3">
                <div className="flex items-center justify-between mb-3">
                  <p className="text-[0.8571rem] font-semibold text-ink-900">Attendance</p>
                  <span className="inline-flex items-center gap-1 text-[0.7143rem] font-semibold text-green-600">
                    <TrendingUp className="w-3 h-3" /> this week
                  </span>
                </div>
                <div className="flex items-end justify-between gap-1.5 h-28">
                  {BARS.map((h, i) => (
                    <div key={i} className="flex-1 h-full flex flex-col items-center gap-1.5">
                      <div className="w-full flex-1 rounded-md bg-ink-100 overflow-hidden flex items-end">
                        <div
                          className={`w-full rounded-md ${i === 3 ? 'bg-aurora' : 'bg-brand-200'}`}
                          style={{ height: `${h}%` }}
                        />
                      </div>
                      <span className="text-[0.6429rem] text-ink-500">{DAYS[i]}</span>
                    </div>
                  ))}
                </div>
              </div>
            </div>
          </div>
        </div>
      </div>
    </div>

    {/* Floating chips */}
    <div className="hidden sm:flex absolute -left-6 top-24 items-center gap-2.5 rounded-2xl bg-white border border-ink-200 shadow-xl pl-2 pr-4 py-2">
      <span className="w-8 h-8 rounded-xl bg-green-50 text-green-600 flex items-center justify-center">
        <ScanFace className="w-4 h-4" />
      </span>
      <span>
        <span className="block text-[0.8571rem] font-semibold text-ink-900">Identity verified</span>
        <span className="block text-[0.7143rem] text-ink-500">Main entrance</span>
      </span>
    </div>
    <div className="hidden sm:flex absolute -right-5 bottom-16 items-center gap-2.5 rounded-2xl bg-white border border-ink-200 shadow-xl pl-2 pr-4 py-2">
      <span className="w-8 h-8 rounded-xl bg-brand-50 text-brand-600 flex items-center justify-center">
        <Car className="w-4 h-4" />
      </span>
      <span>
        <span className="block text-[0.8571rem] font-semibold text-ink-900">Vehicle checked</span>
        <span className="block text-[0.7143rem] text-ink-500">Gate 2 · Allowed</span>
      </span>
    </div>
  </div>
);

export default ProductPreview;
