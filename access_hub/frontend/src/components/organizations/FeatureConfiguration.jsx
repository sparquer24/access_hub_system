/**
 * Plan & module picker for the organization form.
 *
 * Modules (attendance, visitors, access control, LPR) decide what an
 * organization can use; each works on its own or with any of the others.
 * The plan is a billing label that only caps how many modules can be on at
 * once. Reports, cameras, locations and security alerts come with every plan,
 * and Smart Video Search comes with Enterprise.
 */
import React from 'react';
import {
  AlertCircle,
  BarChart3,
  Building2,
  CalendarDays,
  Car,
  Check,
  ScanFace,
  Search,
  ShieldCheck,
  Sparkles,
  UserCheck,
  Users,
  Video,
} from 'lucide-react';

export const MODULE_KEYS = ['employee_attendance', 'visitor_management', 'access_control', 'lpr_integration', 'event_management'];
export const INCLUDED_KEYS = ['advanced_analytics', 'camera_integration', 'multi_location', 'security_alerts'];

export const PLANS = [
  { id: 'free', name: 'Free', moduleLimit: 1, modulesLabel: '1 module', limits: { staff: 5, cameras: 2, locations: 1 } },
  { id: 'starter', name: 'Starter', moduleLimit: 2, modulesLabel: '2 modules', limits: { staff: 50, cameras: 10, locations: 3 } },
  { id: 'professional', name: 'Professional', moduleLimit: MODULE_KEYS.length, modulesLabel: 'All modules', limits: { staff: 200, cameras: 50, locations: 10 } },
  { id: 'enterprise', name: 'Enterprise', moduleLimit: MODULE_KEYS.length, modulesLabel: 'All modules + Video Search', limits: null },
];

export const MODULES = {
  employee_attendance: {
    name: 'Employee Attendance',
    description: 'Check-ins, shifts, leaves and attendance reports',
    icon: Users,
  },
  visitor_management: {
    name: 'Visitor Management',
    description: 'Register visitors, issue passes, track entry and exit',
    icon: UserCheck,
  },
  access_control: {
    name: 'Access Control',
    description: 'Unknown-person alerts, live on-site roster and floor logs',
    icon: ScanFace,
  },
  lpr_integration: {
    name: 'Vehicle Recognition (LPR)',
    description: 'Number-plate reading for gates and parking',
    icon: Car,
  },
  event_management: {
    name: 'Event Management',
    description: 'Events, public registration, QR passes and check-in',
    icon: CalendarDays,
  },
};

const INCLUDED = {
  advanced_analytics: { name: 'Reports & analytics', icon: BarChart3 },
  camera_integration: { name: 'Camera integration', icon: Video },
  multi_location: { name: 'Multiple locations', icon: Building2 },
  security_alerts: { name: 'Security alerts', icon: ShieldCheck },
};

export const getPlan = (id) => PLANS.find((p) => p.id === id) || PLANS[0];

export const countModules = (features) => MODULE_KEYS.filter((k) => features?.[k]).length;

/** Plan for organizations saved without one, inferred from their features. */
export const detectPlanFromFeatures = (features) => {
  if (features?.video_search) return 'enterprise';
  const n = countModules(features);
  if (n > 2) return 'professional';
  if (n === 2) return 'starter';
  return 'free';
};

/** The current plan if it fits `count` modules, otherwise the smallest plan that does. */
export const planForModuleCount = (count, currentId) => {
  const current = getPlan(currentId);
  if (count <= current.moduleLimit) return current.id;
  return (PLANS.find((p) => p.moduleLimit >= count) || PLANS[PLANS.length - 1]).id;
};

/**
 * Features after switching to `planId`: included features on, video search on
 * only for Enterprise, and modules beyond the plan's limit turned off.
 * Returns the names of the modules that had to be turned off.
 */
export const applyPlan = (features, planId) => {
  const plan = getPlan(planId);
  const next = { ...features };
  INCLUDED_KEYS.forEach((k) => { next[k] = true; });
  next.video_search = plan.id === 'enterprise';
  MODULE_KEYS.forEach((k) => { next[k] = Boolean(next[k]); });
  const turnedOff = MODULE_KEYS.filter((k) => next[k]).slice(plan.moduleLimit);
  turnedOff.forEach((k) => { next[k] = false; });
  return { features: next, turnedOff: turnedOff.map((k) => MODULES[k].name) };
};

const limitsText = (plan) => {
  if (!plan.limits) return 'Unlimited staff, cameras and locations';
  const { staff, cameras, locations } = plan.limits;
  return `Up to ${staff} staff · ${cameras} cameras · ${locations} location${locations === 1 ? '' : 's'}`;
};

const Switch = ({ on }) => (
  <span
    aria-hidden="true"
    className={`relative inline-flex h-6 w-11 shrink-0 rounded-full transition-colors duration-200 ${on ? 'bg-brand-600' : 'bg-line-strong'}`}
  >
    <span
      className={`absolute top-0.5 left-0.5 h-5 w-5 rounded-full bg-[#fff] shadow transition-transform duration-200 ${on ? 'translate-x-5' : ''}`}
    />
  </span>
);

const FeatureConfiguration = ({ subscriptionPlan, enabledFeatures = {}, onPlanChange, onModuleToggle }) => {
  const plan = getPlan(subscriptionPlan);
  const used = countModules(enabledFeatures);
  const isEnterprise = plan.id === 'enterprise';
  const limitLabel = plan.moduleLimit >= MODULE_KEYS.length ? `${MODULE_KEYS.length}` : `${plan.moduleLimit}`;

  return (
    <div className="space-y-8">
      {/* Plan */}
      <section aria-labelledby="plan-heading">
        <div className="flex flex-wrap items-baseline justify-between gap-2 mb-3">
          <h3 id="plan-heading" className="text-[1.0714rem] font-semibold text-fg">Plan</h3>
          <p className="text-xs text-fg-subtle">The plan only limits how many modules can be on. Change it anytime.</p>
        </div>
        <div role="radiogroup" aria-labelledby="plan-heading" className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-4 gap-3">
          {PLANS.map((p) => {
            const selected = p.id === plan.id;
            return (
              <button
                key={p.id}
                type="button"
                role="radio"
                aria-checked={selected}
                onClick={() => onPlanChange(p.id)}
                className={`flex flex-col text-left rounded-xl border p-4 transition-all duration-150 focus:outline-none focus-visible:ring-4 focus-visible:ring-brand-500/25 ${
                  selected
                    ? 'border-brand-500 bg-brand-50 ring-4 ring-brand-500/10'
                    : 'border-line bg-surface hover:border-line-strong hover:bg-surface-muted'
                }`}
              >
                <span className="flex items-center justify-between gap-2">
                  <span className={`font-semibold ${selected ? 'text-brand-700' : 'text-fg'}`}>{p.name}</span>
                  <span
                    className={`flex h-5 w-5 items-center justify-center rounded-full border-2 ${
                      selected ? 'border-brand-600 bg-brand-600 text-white' : 'border-line-strong'
                    }`}
                  >
                    {selected && <Check className="h-3 w-3" strokeWidth={3} />}
                  </span>
                </span>
                <span className="mt-1 block text-sm font-medium text-fg-muted">{p.modulesLabel}</span>
                <span className="mt-2 block text-xs leading-relaxed text-fg-subtle">{limitsText(p)}</span>
              </button>
            );
          })}
        </div>
      </section>

      {/* Modules */}
      <section aria-labelledby="modules-heading">
        <div className="flex flex-wrap items-end justify-between gap-2 mb-3">
          <div>
            <h3 id="modules-heading" className="text-[1.0714rem] font-semibold text-fg">Modules</h3>
            <p className="text-xs text-fg-subtle mt-0.5">Each module works on its own. Turn on any combination.</p>
          </div>
          <span
            className={`ah-badge ${
              used > plan.moduleLimit
                ? 'bg-amber-50 text-amber-700 ring-amber-200'
                : 'bg-surface-muted text-fg-muted ring-line'
            }`}
          >
            {used} of {limitLabel} on {plan.name}
          </span>
        </div>

        <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
          {MODULE_KEYS.map((key) => {
            const mod = MODULES[key];
            const Icon = mod.icon;
            const on = Boolean(enabledFeatures[key]);
            const upgradeTo = !on && used >= plan.moduleLimit ? getPlan(planForModuleCount(used + 1, plan.id)).name : null;
            return (
              <button
                key={key}
                type="button"
                role="switch"
                aria-checked={on}
                onClick={() => onModuleToggle(key)}
                className={`flex items-start gap-3 rounded-xl border p-4 text-left transition-all duration-150 focus:outline-none focus-visible:ring-4 focus-visible:ring-brand-500/25 ${
                  on ? 'border-brand-500 bg-brand-50/60' : 'border-line bg-surface hover:border-line-strong hover:bg-surface-muted'
                }`}
              >
                <span
                  className={`flex h-10 w-10 shrink-0 items-center justify-center rounded-lg ${
                    on ? 'bg-brand-600 text-white' : 'bg-surface-muted text-fg-muted'
                  }`}
                >
                  <Icon className="h-5 w-5" aria-hidden="true" />
                </span>
                <span className="min-w-0 flex-1">
                  <span className="block font-semibold text-fg">{mod.name}</span>
                  <span className="mt-0.5 block text-sm leading-snug text-fg-muted">{mod.description}</span>
                  {upgradeTo && (
                    <span className="mt-2 inline-flex items-center gap-1 text-xs font-medium text-amber-700">
                      <Sparkles className="h-3.5 w-3.5" aria-hidden="true" />
                      Turning this on moves the plan to {upgradeTo}
                    </span>
                  )}
                </span>
                <Switch on={on} />
              </button>
            );
          })}
        </div>

        {used === 0 && (
          <p className="mt-3 flex items-start gap-2 rounded-xl border border-amber-200 bg-amber-50 px-4 py-3 text-sm text-amber-800" role="status">
            <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
            No modules are on, so this organization won&rsquo;t have anything to use yet.
          </p>
        )}
        {used > plan.moduleLimit && (
          <p className="mt-3 flex items-start gap-2 rounded-xl border border-amber-200 bg-amber-50 px-4 py-3 text-sm text-amber-800" role="status">
            <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
            {plan.name} allows {plan.moduleLimit} module{plan.moduleLimit === 1 ? '' : 's'}. Choose a bigger plan or turn some modules off.
          </p>
        )}
      </section>

      {/* Included */}
      <section aria-labelledby="included-heading">
        <h3 id="included-heading" className="text-[1.0714rem] font-semibold text-fg mb-3">Included with every plan</h3>
        <ul className="flex flex-wrap gap-2">
          {INCLUDED_KEYS.map((key) => {
            const Icon = INCLUDED[key].icon;
            return (
              <li key={key} className="inline-flex h-9 items-center gap-2 rounded-lg border border-line bg-surface-muted px-3 text-sm text-fg-muted">
                <Icon className="h-4 w-4 text-brand-600" aria-hidden="true" />
                {INCLUDED[key].name}
              </li>
            );
          })}
          <li
            className={`inline-flex h-9 items-center gap-2 rounded-lg border px-3 text-sm ${
              isEnterprise ? 'border-brand-200 bg-brand-50 text-brand-700' : 'border-dashed border-line-strong text-fg-subtle'
            }`}
          >
            <Search className={`h-4 w-4 ${isEnterprise ? 'text-brand-600' : ''}`} aria-hidden="true" />
            Smart video search
            {!isEnterprise && <span className="text-xs font-semibold uppercase tracking-wide">Enterprise</span>}
          </li>
        </ul>
      </section>
    </div>
  );
};

export default FeatureConfiguration;
