import React, { useState, useEffect, useCallback, useMemo, useRef } from 'react';
import { useNavigate, useParams, useLocation } from 'react-router-dom';
import { message, Modal } from 'antd';
import {
  AlertCircle,
  ArrowLeft,
  Building,
  Building2,
  Check,
  ChevronLeft,
  ChevronRight,
  Clock,
  GraduationCap,
  Home,
  KeyRound,
  Layers,
  Mail,
} from 'lucide-react';
import { organizationsService, ORGANIZATION_TYPES } from '../../services/organizationsService';
import FeatureConfiguration, {
  MODULES,
  applyPlan,
  countModules,
  detectPlanFromFeatures,
  getPlan,
  planForModuleCount,
} from './FeatureConfiguration';
import { getTimezoneOptionsWith, getBrowserTimezone } from '../../utils/timezones';
import { CredentialsView } from './tabs/OrganizationAccounts';
import { useHelpPage } from '../help/HelpContext';

const STEPS = [
  {
    id: 'basic',
    title: 'Basics',
    hint: 'Name, code and type',
    heading: 'Basic information',
    description: 'How this organization is named and identified.',
    icon: Building2,
    fields: ['name', 'code', 'organization_type'],
  },
  {
    id: 'contact',
    title: 'Contact',
    hint: 'Email, phone and address',
    heading: 'Contact details',
    description: 'Where people can reach this organization. All optional.',
    icon: Mail,
    fields: ['contact_email', 'contact_phone', 'website', 'address'],
  },
  {
    id: 'hours',
    title: 'Working hours',
    hint: 'Time zone and open days',
    heading: 'Working hours',
    description: 'Used for attendance, schedules and reports.',
    icon: Clock,
    fields: ['timezone', 'working_hours'],
  },
  {
    id: 'plan',
    title: 'Plan & modules',
    hint: 'What it can use',
    heading: 'Plan & modules',
    description: 'Pick a plan and turn on the modules this organization needs.',
    icon: Layers,
    fields: ['subscription_plan', 'enabled_features'],
  },
  {
    // Every organization needs someone who can sign in to run it. Create: required.
    // Edit: change an existing admin's login, or add one if there is none.
    id: 'admin',
    title: 'Admin login',
    hint: 'Who runs it',
    heading: 'Organization admin login',
    description: 'The username and password its administrator signs in with. Other logins are under Sign-in Accounts.',
    icon: KeyRound,
    fields: ['admin_username', 'admin_email', 'admin_password'],
  },
];

const ORG_TYPES = [
  { value: ORGANIZATION_TYPES.OFFICE, label: 'Office', icon: Building2 },
  { value: ORGANIZATION_TYPES.SCHOOL, label: 'School', icon: GraduationCap },
  { value: ORGANIZATION_TYPES.APARTMENT, label: 'Apartment', icon: Building },
  { value: ORGANIZATION_TYPES.HOME, label: 'Home', icon: Home },
];

const DAYS = [
  { value: 1, short: 'Mon' },
  { value: 2, short: 'Tue' },
  { value: 3, short: 'Wed' },
  { value: 4, short: 'Thu' },
  { value: 5, short: 'Fri' },
  { value: 6, short: 'Sat' },
  { value: 0, short: 'Sun' },
];

const DAY_PRESETS = [
  { label: 'Mon–Fri', days: [1, 2, 3, 4, 5] },
  { label: 'Mon–Sat', days: [1, 2, 3, 4, 5, 6] },
  { label: 'Every day', days: [0, 1, 2, 3, 4, 5, 6] },
];

const DEFAULT_FEATURES = {
  visitor_management: false,
  employee_attendance: true,
  advanced_analytics: true,
  camera_integration: true,
  multi_location: true,
  security_alerts: true,
  access_control: false,
  lpr_integration: false,
  event_management: false,
  video_search: false,
};

// Fields without their own input, whose server errors show at the top of the step
const UNRENDERED_FIELDS = ['organization_type', 'working_hours', 'subscription_plan', 'enabled_features'];

const USERNAME_RE = /^[a-z0-9._-]{3,64}$/;

// e.g. code "ACME-HQ" -> "acme.hq.admin"
const suggestAdminUsername = (code) => {
  const base = (code || '').toLowerCase().replace(/[^a-z0-9]+/g, '.').replace(/^\.+|\.+$/g, '').slice(0, 58);
  return base ? `${base}.admin` : '';
};

const EMAIL_RE = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;

const sameDays = (a = [], b = []) => a.length === b.length && b.every((d) => a.includes(d));

const daysLabel = (days = []) => {
  if (days.length === 0) return 'No days';
  const preset = DAY_PRESETS.find((p) => sameDays(days, p.days));
  if (preset) return preset.label;
  return DAYS.filter((d) => days.includes(d.value)).map((d) => d.short).join(', ');
};

const toMinutes = (hhmm) => {
  const [h, m] = String(hhmm || '').split(':').map(Number);
  return Number.isFinite(h) && Number.isFinite(m) ? h * 60 + m : null;
};

const hoursSummary = ({ start, end, days = [] }) => {
  const s = toMinutes(start);
  const e = toMinutes(end);
  if (s === null || e === null) return null;
  const span = (e - s + 1440) % 1440 || 1440;
  const hours = Math.round((span / 60) * 10) / 10;
  const overnight = e <= s && span !== 1440;
  return `Open ${hours} hour${hours === 1 ? '' : 's'} a day${overnight ? ' (overnight)' : ''}, ${days.length} day${days.length === 1 ? '' : 's'} a week`;
};

const suggestCode = (name) => (name.toUpperCase().match(/[A-Z0-9]+/g) || []).join('-').slice(0, 20).replace(/-+$/, '');

const normalizeWebsite = (value) => {
  const v = (value || '').trim();
  if (!v) return '';
  return /^https?:\/\//i.test(v) ? v : `https://${v}`;
};

const validate = (data, isEditMode) => {
  const errors = {};
  const name = data.name.trim();
  const code = data.code.trim();

  if (!name) errors.name = 'Enter the organization name';
  else if (name.length < 2) errors.name = 'Use at least 2 characters';

  if (!code) errors.code = 'Enter a short code';
  else if (code.length < 2) errors.code = 'Use at least 2 characters';

  if (data.contact_email.trim() && !EMAIL_RE.test(data.contact_email.trim())) {
    errors.contact_email = 'This doesn’t look like an email address';
  }
  if (data.contact_phone.trim() && /[^\d\s+()\-.]/.test(data.contact_phone.trim())) {
    errors.contact_phone = 'Use digits, spaces, +, - or ( ) only';
  }
  const website = normalizeWebsite(data.website);
  if (website) {
    try {
      const url = new URL(website);
      if (!url.hostname.includes('.')) errors.website = 'Enter a full address, like example.com';
    } catch {
      errors.website = 'Enter a full address, like example.com';
    }
  }
  const adminTyped = Boolean((data.admin_username || '').trim() || (data.admin_email || '').trim());
  if (!isEditMode || data.admin_target !== 'new' || adminTyped) {
    const username = (data.admin_username || '').trim().toLowerCase();
    if (!username) errors.admin_username = 'Enter a username for the admin';
    else if (!USERNAME_RE.test(username)) errors.admin_username = '3–64 characters: letters, digits, dot, dash or underscore';
    const adminEmail = (data.admin_email || '').trim();
    if (!adminEmail) errors.admin_email = 'Enter the admin’s email';
    else if (!EMAIL_RE.test(adminEmail)) errors.admin_email = 'This doesn’t look like an email address';
    if (data.admin_password_mode === 'set' && (data.admin_password || '').length < 8) {
      errors.admin_password = 'Use at least 8 characters';
    }
  }
  return errors;
};

const stepOfField = (field, steps) => {
  const index = steps.findIndex((s) => s.fields.includes(field));
  return index === -1 ? 0 : index;
};

const OrganizationForm = () => {
  const navigate = useNavigate();
  const location = useLocation();
  const { id: orgId } = useParams();
  const isEditMode = Boolean(orgId);
  const steps = useMemo(() => STEPS.filter((st) => !st.createOnly || !isEditMode), [isEditMode]);

  const [loading, setLoading] = useState(false);
  const [initialLoading, setInitialLoading] = useState(isEditMode);
  const [step, setStep] = useState(0);
  useHelpPage({ topic: 'sa.orgForm', section: steps[step]?.id });
  const [furthestStep, setFurthestStep] = useState(isEditMode ? steps.length - 1 : 0);
  const [touched, setTouched] = useState({});
  const [serverErrors, setServerErrors] = useState({});
  const [codeEdited, setCodeEdited] = useState(isEditMode);
  const [saved, setSaved] = useState({ name: '', code: '' });
  const [createdAdmin, setCreatedAdmin] = useState(null); // { orgId, username, password }, shown once
  const [adminAccounts, setAdminAccounts] = useState([]); // edit: the organization's org_admin logins
  const [adminLoadFailed, setAdminLoadFailed] = useState(false);
  const scrollRef = useRef(null);
  const railRef = useRef(null);
  const formRef = useRef(null);

  const [formData, setFormData] = useState({
    name: '',
    code: '',
    address: '',
    contact_email: '',
    contact_phone: '',
    website: '',
    organization_type: ORGANIZATION_TYPES.OFFICE,
    timezone: getBrowserTimezone(),
    working_hours: { start: '09:00', end: '18:00', days: [1, 2, 3, 4, 5] },
    settings: {},
    enabled_features: { ...DEFAULT_FEATURES },
    subscription_plan: 'free',
    admin_target: 'new', // 'new' or the id of an existing admin login (edit)
    admin_username: '',
    admin_email: '',
    admin_password_mode: 'generate',
    admin_password: '',
  });

  const getNavigationPaths = useCallback(() => {
    if (location.pathname.includes('/admin-panel/')) {
      return { listPath: '/admin-panel/dashboard', detailPath: (id) => `/admin-panel/organizations/${id}` };
    }
    return { listPath: '/super-admin/organizations', detailPath: (id) => `/super-admin/organizations/${id}` };
  }, [location.pathname]);

  useEffect(() => {
    if (!isEditMode || !orgId) return;
    const fetchOrganization = async () => {
      try {
        setInitialLoading(true);
        const response = await organizationsService.getById(orgId);
        if (response.success) {
          const org = response.data;
          const features = { ...DEFAULT_FEATURES, ...(org.enabled_features || {}) };
          let admins = [];
          try {
            const accounts = await organizationsService.listAccounts(orgId);
            admins = (accounts.data?.items || []).filter((a) => a.role === 'org_admin');
          } catch (err) {
            console.error('Error loading admin logins:', err);
            setAdminLoadFailed(true);
          }
          setAdminAccounts(admins);
          const firstAdmin = admins[0];
          setSaved({ name: org.name || '', code: org.code || '' });
          setFormData({
            name: org.name || '',
            code: org.code || '',
            address: org.address || '',
            contact_email: org.contact_email || '',
            contact_phone: org.contact_phone || '',
            website: org.website || '',
            organization_type: org.organization_type || ORGANIZATION_TYPES.OFFICE,
            timezone: org.timezone || 'Asia/Kolkata',
            working_hours: { start: '09:00', end: '18:00', days: [1, 2, 3, 4, 5], ...(org.working_hours || {}) },
            settings: org.settings || {},
            enabled_features: features,
            subscription_plan: org.subscription_plan || detectPlanFromFeatures(features),
            admin_target: firstAdmin ? firstAdmin.id : 'new',
            admin_username: firstAdmin ? firstAdmin.username : '',
            admin_email: firstAdmin ? firstAdmin.email : '',
            admin_password_mode: firstAdmin ? 'keep' : 'generate',
            admin_password: '',
          });
        }
      } catch (error) {
        console.error('Error fetching organization:', error);
        message.error('Failed to load organization data');
        navigate(getNavigationPaths().listPath);
      } finally {
        setInitialLoading(false);
      }
    };
    fetchOrganization();
  }, [isEditMode, orgId, navigate, getNavigationPaths]);

  // On a step change: bring the active step into the (horizontally scrolling, on
  // small screens) step bar, and scroll back up if the form's top is out of view.
  useEffect(() => {
    const rail = railRef.current;
    const active = rail?.querySelector('[aria-current="step"]');
    if (rail && active && rail.scrollWidth > rail.clientWidth) {
      rail.scrollTo({ left: active.offsetLeft - 8, behavior: 'smooth' });
    }
    const container = scrollRef.current;
    const form = formRef.current;
    if (container && form && form.getBoundingClientRect().top < container.getBoundingClientRect().top) {
      form.scrollIntoView({ behavior: 'smooth', block: 'start' });
    }
  }, [step]);

  const liveErrors = useMemo(() => validate(formData, isEditMode), [formData, isEditMode]);
  const errorFor = (field) => serverErrors[field] || (touched[field] ? liveErrors[field] : undefined);
  const stepHasErrors = (index) => steps[index].fields.some((f) => errorFor(f));

  const setField = (field, value) => {
    setFormData((prev) => ({ ...prev, [field]: value }));
    if (serverErrors[field]) setServerErrors((prev) => ({ ...prev, [field]: undefined }));
  };

  const handleNameChange = (value) => {
    setFormData((prev) => ({ ...prev, name: value, code: codeEdited ? prev.code : suggestCode(value) }));
    setServerErrors((prev) => ({ ...prev, name: undefined, ...(codeEdited ? {} : { code: undefined }) }));
  };

  const touch = (field) => setTouched((prev) => ({ ...prev, [field]: true }));

  const setWorkingHours = (patch) => setFormData((prev) => ({ ...prev, working_hours: { ...prev.working_hours, ...patch } }));

  const toggleDay = (day) => {
    const days = formData.working_hours?.days || [];
    setWorkingHours({ days: (days.includes(day) ? days.filter((d) => d !== day) : [...days, day]).sort((a, b) => a - b) });
  };

  const selectAdminTarget = (target) => {
    const account = adminAccounts.find((a) => a.id === target);
    setFormData((prev) => ({
      ...prev,
      admin_target: target,
      admin_username: account ? account.username : '',
      admin_email: account ? account.email : '',
      admin_password_mode: account ? 'keep' : 'generate',
      admin_password: '',
    }));
    setServerErrors((prev) => ({ ...prev, admin_username: undefined, admin_email: undefined, admin_password: undefined, admin_id: undefined }));
  };

  /** The admin part of the request, or null when nothing about the admin changes. */
  const buildAdminPayload = () => {
    const username = formData.admin_username.trim().toLowerCase();
    const email = formData.admin_email.trim();
    const mode = formData.admin_password_mode;
    const password = mode === 'set' ? { password: formData.admin_password } : {};
    const existing = adminAccounts.find((a) => a.id === formData.admin_target);
    if (existing) {
      const changed = username !== existing.username || email !== existing.email || mode !== 'keep';
      if (!changed) return null;
      return { id: existing.id, username, email, ...password, ...(mode === 'generate' ? { generate_password: true } : {}) };
    }
    if (isEditMode && !username && !email) return null; // no admin yet, and none added
    return { username, email, ...password };
  };

  const handlePlanChange = (planId) => {
    const { features, turnedOff } = applyPlan(formData.enabled_features, planId);
    setFormData((prev) => ({ ...prev, subscription_plan: planId, enabled_features: features }));
    if (turnedOff.length) {
      const { name, moduleLimit } = getPlan(planId);
      message.info(`${name} allows ${moduleLimit} module${moduleLimit === 1 ? '' : 's'} — turned off ${turnedOff.join(', ')}`);
    }
  };

  const handleModuleToggle = (key) => {
    const features = { ...formData.enabled_features, [key]: !formData.enabled_features[key] };
    const planId = planForModuleCount(countModules(features), formData.subscription_plan);
    setFormData((prev) => ({ ...prev, enabled_features: features, subscription_plan: planId }));
    if (planId !== formData.subscription_plan) {
      message.info(`Plan changed to ${getPlan(planId).name} to fit ${countModules(features)} modules`);
    }
  };

  /** Marks every field in steps [from, to) as touched; returns the first step with an error, or -1. */
  const checkSteps = (from, to) => {
    const fields = steps.slice(from, to).flatMap((s) => s.fields);
    setTouched((prev) => fields.reduce((acc, f) => ({ ...acc, [f]: true }), prev));
    for (let i = from; i < to; i += 1) {
      if (steps[i].fields.some((f) => liveErrors[f] || serverErrors[f])) return i;
    }
    return -1;
  };

  const goToStep = (target) => {
    if (target > step) {
      const bad = checkSteps(0, target);
      if (bad !== -1) {
        setStep(bad);
        return;
      }
    }
    if (!isEditMode && steps[target]?.id === 'admin') {
      setFormData((prev) => ({
        ...prev,
        admin_username: prev.admin_username || suggestAdminUsername(prev.code),
        admin_email: prev.admin_email || (prev.contact_email || '').trim(),
      }));
    }
    setStep(target);
    setFurthestStep((prev) => Math.max(prev, target));
  };

  const buildPayload = () => {
    const blankToNull = (v) => {
      const t = (v || '').trim();
      return t === '' ? null : t;
    };
    const {
      admin_target: adminTarget, admin_username: adminUsername, admin_email: adminEmail,
      admin_password_mode: adminPasswordMode, admin_password: adminPassword,
      ...orgData
    } = formData;
    const admin = buildAdminPayload();
    return {
      ...orgData,
      ...(admin ? { admin } : {}),
      name: formData.name.trim(),
      code: formData.code.trim(),
      address: blankToNull(formData.address),
      contact_email: blankToNull(formData.contact_email),
      contact_phone: blankToNull(formData.contact_phone),
      website: blankToNull(normalizeWebsite(formData.website)),
    };
  };

  const applyServerErrors = (error) => {
    const data = error.response?.data || {};
    const fieldErrors = {};
    if (data.errors && typeof data.errors === 'object') {
      Object.entries(data.errors).forEach(([field, msgs]) => {
        fieldErrors[field] = Array.isArray(msgs) ? msgs.join(' ') : String(msgs);
      });
    }
    const msg = data.message || data.error || '';
    // Create reports "Organization with code 'X' already exists" (or name); edit only
    // checks names, so a duplicate code surfaces as the database's generic conflict.
    const codeTaken = /with code '/i.test(msg)
      || (isEditMode && msg === 'This record already exists' && formData.code.trim() !== saved.code);
    if (!fieldErrors.code && codeTaken) fieldErrors.code = 'Another organization already uses this code';
    if (!fieldErrors.name && /with name '/i.test(msg)) fieldErrors.name = 'Another organization already has this name';

    const known = Object.keys(fieldErrors).filter((f) => steps.some((s) => s.fields.includes(f)));
    if (known.length) {
      setServerErrors((prev) => ({ ...prev, ...fieldErrors }));
      setStep(Math.min(...known.map((f) => stepOfField(f, steps))));
      return 'Please fix the highlighted fields';
    }
    return msg && msg !== 'Validation failed' ? msg : null;
  };

  const handleSubmit = async (e) => {
    e?.preventDefault();
    if (!isEditMode && step < steps.length - 1) {
      goToStep(step + 1);
      return;
    }
    const bad = checkSteps(0, steps.length);
    if (bad !== -1) {
      setStep(bad);
      message.error('Please fix the highlighted fields');
      return;
    }

    try {
      setLoading(true);
      const { listPath, detailPath } = getNavigationPaths();
      if (isEditMode) {
        const response = await organizationsService.update(orgId, buildPayload());
        if (response.success) {
          const admin = response.data?.admin_account;
          if (admin?.temporary_password) {
            message.success('Organization and admin login saved');
            setCreatedAdmin({ orgId, username: admin.username, password: admin.temporary_password });
          } else {
            message.success('Organization updated');
            navigate(detailPath(orgId));
          }
        }
      } else {
        const response = await organizationsService.create(buildPayload());
        if (response.success) {
          const newOrgId = response.data?.id;
          const admin = response.data?.admin_account;
          if (admin?.temporary_password) {
            message.success('Organization and admin login created');
            setCreatedAdmin({ orgId: newOrgId, username: admin.username, password: admin.temporary_password });
          } else {
            message.success('Organization created');
            navigate(newOrgId ? detailPath(newOrgId) : listPath);
          }
        }
      }
    } catch (error) {
      console.error(`Error ${isEditMode ? 'updating' : 'creating'} organization:`, error);
      message.error(applyServerErrors(error) || `Failed to ${isEditMode ? 'update' : 'create'} organization`);
    } finally {
      setLoading(false);
    }
  };

  const handleCancel = () => {
    const { listPath, detailPath } = getNavigationPaths();
    navigate(isEditMode ? detailPath(orgId) : listPath);
  };

  const renderField = ({ field, label, required, help, className = '', children }) => {
    const error = errorFor(field);
    return (
      <div className={className}>
        <label htmlFor={field} className="ah-label">
          {label}
          {required && <span className="ml-0.5 text-red-500" aria-hidden="true">*</span>}
          {!required && <span className="ml-1.5 text-xs font-normal text-fg-subtle">Optional</span>}
        </label>
        {React.cloneElement(children, {
          id: field,
          name: field,
          'aria-invalid': error ? 'true' : 'false',
          'aria-describedby': error ? `${field}-error` : help ? `${field}-help` : undefined,
        })}
        {error ? (
          <p id={`${field}-error`} className="ah-error flex items-center gap-1" role="alert">
            <AlertCircle className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
            {error}
          </p>
        ) : (
          help && <p id={`${field}-help`} className="ah-help">{help}</p>
        )}
      </div>
    );
  };

  if (initialLoading) {
    return (
      <div className="flex-1 min-h-0 overflow-y-auto bg-canvas">
        <div className="mx-auto max-w-6xl px-4 lg:px-8 py-8">
          <div className="ah-skeleton h-5 w-40 mb-4" />
          <div className="ah-skeleton h-8 w-72 mb-8" />
          <div className="grid gap-6 lg:grid-cols-[260px_minmax(0,1fr)]">
            <div className="ah-skeleton h-72 hidden lg:block" />
            <div className="ah-skeleton h-[28rem]" />
          </div>
        </div>
      </div>
    );
  }

  const current = steps[step];
  const isLast = step === steps.length - 1;
  const typeOptions = ORG_TYPES.some((t) => t.value === formData.organization_type)
    ? ORG_TYPES
    : [...ORG_TYPES, {
      value: formData.organization_type,
      label: formData.organization_type.charAt(0).toUpperCase() + formData.organization_type.slice(1),
      icon: Building2,
    }];
  const plan = getPlan(formData.subscription_plan);
  const activeModules = Object.keys(MODULES).filter((k) => formData.enabled_features[k]);
  const hoursText = hoursSummary(formData.working_hours);

  // Edit, no admin chosen: adding one is optional unless something is typed
  const adminRequired = !isEditMode || formData.admin_target !== 'new'
    || Boolean(formData.admin_username.trim() || formData.admin_email.trim());

  const summary = [
    { label: 'Name', value: formData.name.trim() },
    { label: 'Code', value: formData.code.trim() },
    { label: 'Type', value: typeOptions.find((t) => t.value === formData.organization_type)?.label },
    {
      label: 'Hours',
      value: `${formData.working_hours.start}–${formData.working_hours.end} · ${daysLabel(formData.working_hours.days)}`,
    },
    {
      label: 'Plan',
      value: `${plan.name} · ${activeModules.length} module${activeModules.length === 1 ? '' : 's'}`,
    },
    { label: 'Admin', value: formData.admin_username.trim().toLowerCase() },
  ];

  return (
    <div ref={scrollRef} className="flex-1 min-h-0 overflow-y-auto bg-canvas">
      <div className="mx-auto max-w-6xl px-4 lg:px-8 pt-6 pb-12">
        {/* Page header */}
        <button
          type="button"
          onClick={handleCancel}
          className="inline-flex items-center gap-1.5 text-sm font-medium text-fg-muted hover:text-brand-700 transition-colors"
        >
          <ArrowLeft className="h-4 w-4" aria-hidden="true" />
          {isEditMode ? 'Back to organization' : 'Organizations'}
        </button>
        <div className="mt-2 mb-6">
          <h1 className="font-display text-2xl font-bold text-fg">
            {isEditMode ? `Edit ${saved.name || 'organization'}` : 'New organization'}
          </h1>
          <p className="mt-1 text-fg-muted">
            {isEditMode
              ? 'Jump to any section, then save your changes.'
              : 'Five short steps. The name, code and admin login are required — you can change everything else later.'}
          </p>
        </div>

        <div className="grid grid-cols-1 items-start gap-6 lg:grid-cols-[260px_minmax(0,1fr)]">
          {/* Step rail */}
          <aside className="min-w-0 space-y-4 lg:sticky lg:top-6">
            <nav aria-label="Form steps">
              <ol ref={railRef} className="ah-card relative flex gap-1 overflow-x-auto p-2 no-scrollbar lg:flex-col">
                {steps.map((s, index) => {
                  const active = index === step;
                  const hasError = stepHasErrors(index);
                  const done = index !== step && index <= furthestStep && !hasError && (isEditMode || index < furthestStep);
                  return (
                    <li key={s.id} className="shrink-0 lg:shrink">
                      <button
                        type="button"
                        onClick={() => goToStep(index)}
                        aria-current={active ? 'step' : undefined}
                        className={`flex w-full items-center gap-3 rounded-xl px-3 py-2.5 text-left transition-colors ${
                          active ? 'bg-brand-50' : 'hover:bg-surface-muted'
                        }`}
                      >
                        <span
                          className={`flex h-8 w-8 shrink-0 items-center justify-center rounded-full text-sm font-bold ${
                            hasError
                              ? 'bg-red-100 text-red-600'
                              : active
                                ? 'bg-brand-600 text-white'
                                : done
                                  ? 'bg-green-100 text-green-700'
                                  : 'bg-surface-muted text-fg-subtle'
                          }`}
                        >
                          {hasError ? <AlertCircle className="h-4 w-4" /> : done ? <Check className="h-4 w-4" strokeWidth={3} /> : index + 1}
                        </span>
                        <span className="min-w-0">
                          <span className={`block whitespace-nowrap text-sm font-semibold ${active ? 'text-brand-700' : 'text-fg'}`}>
                            {s.title}
                          </span>
                          <span className="hidden text-xs text-fg-subtle lg:block">{s.hint}</span>
                        </span>
                      </button>
                    </li>
                  );
                })}
              </ol>
            </nav>

            <div className="ah-card hidden p-4 lg:block">
              <p className="ah-field-label">Summary</p>
              <dl className="space-y-2.5">
                {summary.map((row) => (
                  <div key={row.label} className="flex items-baseline justify-between gap-3 text-sm">
                    <dt className="shrink-0 text-fg-subtle">{row.label}</dt>
                    <dd className={`truncate text-right font-medium ${row.value ? 'text-fg' : 'text-fg-subtle'}`} title={row.value || ''}>
                      {row.value || '—'}
                    </dd>
                  </div>
                ))}
              </dl>
            </div>
          </aside>

          {/* Step content */}
          <form ref={formRef} onSubmit={handleSubmit} noValidate className="ah-card min-w-0 scroll-mt-4" aria-labelledby={`step-${current.id}`}>
            <header className="flex items-start gap-4 border-b border-line px-6 py-5 lg:px-8">
              <span className="flex h-11 w-11 shrink-0 items-center justify-center rounded-xl bg-brand-50 text-brand-600">
                <current.icon className="h-5 w-5" aria-hidden="true" />
              </span>
              <div className="min-w-0 flex-1">
                <h2 id={`step-${current.id}`} className="font-display text-lg font-bold text-fg">{current.heading}</h2>
                <p className="mt-0.5 text-sm text-fg-muted">{current.description}</p>
              </div>
              <span className="hidden shrink-0 text-xs font-medium text-fg-subtle sm:block">
                Step {step + 1} of {steps.length}
              </span>
            </header>

            <div key={current.id} className="animate-fadeIn px-6 py-6 lg:px-8 lg:py-7">
              {current.fields.filter((f) => UNRENDERED_FIELDS.includes(f) && serverErrors[f]).map((f) => (
                <p key={f} className="mb-5 flex items-start gap-2 rounded-xl border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-700" role="alert">
                  <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
                  {serverErrors[f]}
                </p>
              ))}
              {step === 0 && (
                <div className="space-y-6">
                  <div className="grid grid-cols-1 gap-5 md:grid-cols-2">
                    {renderField({
                      field: 'name',
                      label: 'Organization name',
                      required: true,
                      help: 'Shown everywhere in AccessHub.',
                      children: (
                        <input
                          type="text"
                          className="ah-input"
                          value={formData.name}
                          onChange={(e) => handleNameChange(e.target.value)}
                          onBlur={() => touch('name')}
                          placeholder="e.g. Acme Corporation"
                          maxLength={255}
                          autoFocus={!isEditMode}
                        />
                      ),
                    })}
                    {renderField({
                      field: 'code',
                      label: 'Organization code',
                      required: true,
                      help: codeEdited ? 'A short unique ID, like ACME or HQ-BLR.' : 'Filled in from the name. Change it if you like.',
                      children: (
                        <input
                          type="text"
                          className="ah-input"
                          value={formData.code}
                          onChange={(e) => {
                            setCodeEdited(true);
                            setField('code', e.target.value);
                          }}
                          onBlur={() => touch('code')}
                          placeholder="e.g. ACME"
                          maxLength={50}
                        />
                      ),
                    })}
                  </div>

                  <fieldset>
                    <legend className="ah-label">Organization type</legend>
                    <div role="radiogroup" className="grid grid-cols-2 gap-3 sm:grid-cols-4">
                      {typeOptions.map((t) => {
                        const selected = formData.organization_type === t.value;
                        return (
                          <button
                            key={t.value}
                            type="button"
                            role="radio"
                            aria-checked={selected}
                            onClick={() => setField('organization_type', t.value)}
                            className={`flex flex-col items-center gap-2 rounded-xl border px-3 py-4 text-sm font-semibold transition-all duration-150 focus:outline-none focus-visible:ring-4 focus-visible:ring-brand-500/25 ${
                              selected
                                ? 'border-brand-500 bg-brand-50 text-brand-700 ring-4 ring-brand-500/10'
                                : 'border-line bg-surface text-fg-muted hover:border-line-strong hover:bg-surface-muted'
                            }`}
                          >
                            <t.icon className={`h-6 w-6 ${selected ? 'text-brand-600' : 'text-fg-subtle'}`} aria-hidden="true" />
                            {t.label}
                          </button>
                        );
                      })}
                    </div>
                    <p className="ah-help">Helps us suggest sensible defaults.</p>
                  </fieldset>
                </div>
              )}

              {step === 1 && (
                <div className="grid grid-cols-1 gap-5 md:grid-cols-2">
                  {renderField({
                    field: 'contact_email',
                    label: 'Contact email',
                    help: 'Used for notifications and visitor emails.',
                    children: (
                      <input
                        type="email"
                        className="ah-input"
                        value={formData.contact_email}
                        onChange={(e) => setField('contact_email', e.target.value)}
                        onBlur={() => touch('contact_email')}
                        placeholder="contact@organization.com"
                        maxLength={120}
                        autoComplete="email"
                      />
                    ),
                  })}
                  {renderField({
                    field: 'contact_phone',
                    label: 'Contact phone',
                    children: (
                      <input
                        type="tel"
                        className="ah-input"
                        value={formData.contact_phone}
                        onChange={(e) => setField('contact_phone', e.target.value)}
                        onBlur={() => touch('contact_phone')}
                        placeholder="+91 98765 43210"
                        maxLength={32}
                        autoComplete="tel"
                      />
                    ),
                  })}
                  {renderField({
                    field: 'website',
                    label: 'Website',
                    className: 'md:col-span-2',
                    children: (
                      <input
                        type="text"
                        inputMode="url"
                        className="ah-input"
                        value={formData.website}
                        onChange={(e) => setField('website', e.target.value)}
                        onBlur={() => touch('website')}
                        placeholder="example.com"
                        maxLength={247}
                      />
                    ),
                  })}
                  {renderField({
                    field: 'address',
                    label: 'Address',
                    className: 'md:col-span-2',
                    children: (
                      <textarea
                        className="ah-input h-auto min-h-[6rem] resize-y py-2.5"
                        rows={3}
                        value={formData.address}
                        onChange={(e) => setField('address', e.target.value)}
                        placeholder="Street, city, state and PIN code"
                      />
                    ),
                  })}
                </div>
              )}

              {step === 2 && (
                <div className="space-y-6">
                  <div className="grid grid-cols-1 gap-5 md:grid-cols-3">
                    {renderField({
                      field: 'timezone',
                      label: 'Time zone',
                      required: true,
                      className: 'md:col-span-3',
                      children: (
                        <select className="ah-input" value={formData.timezone} onChange={(e) => setField('timezone', e.target.value)}>
                          {getTimezoneOptionsWith(formData.timezone).map((tz) => (
                            <option key={tz.value} value={tz.value}>{tz.label}</option>
                          ))}
                        </select>
                      ),
                    })}
                    <div>
                      <label htmlFor="start_time" className="ah-label">Opens at</label>
                      <input
                        id="start_time"
                        type="time"
                        className="ah-input"
                        value={formData.working_hours.start}
                        onChange={(e) => setWorkingHours({ start: e.target.value })}
                      />
                    </div>
                    <div>
                      <label htmlFor="end_time" className="ah-label">Closes at</label>
                      <input
                        id="end_time"
                        type="time"
                        className="ah-input"
                        value={formData.working_hours.end}
                        onChange={(e) => setWorkingHours({ end: e.target.value })}
                      />
                    </div>
                  </div>

                  <div role="group" aria-labelledby="open-days-label">
                    <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
                      <span id="open-days-label" className="ah-label mb-0">Open days</span>
                      <div className="flex gap-1">
                        {DAY_PRESETS.map((p) => (
                          <button
                            key={p.label}
                            type="button"
                            onClick={() => setWorkingHours({ days: [...p.days] })}
                            className={`rounded-lg px-2.5 py-1 text-xs font-semibold transition-colors ${
                              sameDays(formData.working_hours.days, p.days)
                                ? 'bg-brand-50 text-brand-700'
                                : 'text-fg-muted hover:bg-surface-muted hover:text-fg'
                            }`}
                          >
                            {p.label}
                          </button>
                        ))}
                      </div>
                    </div>
                    <div className="grid grid-cols-4 gap-2 sm:grid-cols-7">
                      {DAYS.map((d) => {
                        const on = formData.working_hours?.days?.includes(d.value);
                        return (
                          <button
                            key={d.value}
                            type="button"
                            aria-pressed={on}
                            onClick={() => toggleDay(d.value)}
                            className={`h-11 rounded-xl border text-sm font-semibold transition-all duration-150 focus:outline-none focus-visible:ring-4 focus-visible:ring-brand-500/25 ${
                              on
                                ? 'border-brand-600 bg-brand-600 text-white'
                                : 'border-line bg-surface text-fg-muted hover:border-line-strong hover:bg-surface-muted'
                            }`}
                          >
                            {d.short}
                          </button>
                        );
                      })}
                    </div>
                  </div>

                  <p className="ah-callout flex items-center gap-2 text-sm">
                    <Clock className="h-4 w-4 shrink-0 text-brand-600" aria-hidden="true" />
                    {formData.working_hours.days?.length ? hoursText : 'No open days selected — pick at least one day.'}
                  </p>
                </div>
              )}

              {step === 3 && (
                <FeatureConfiguration
                  subscriptionPlan={formData.subscription_plan}
                  enabledFeatures={formData.enabled_features}
                  onPlanChange={handlePlanChange}
                  onModuleToggle={handleModuleToggle}
                />
              )}

              {current.id === 'admin' && (
                <div className="space-y-6">
                  {isEditMode && adminLoadFailed && (
                    <p className="flex items-start gap-2 rounded-xl border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-700" role="alert">
                      <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
                      Couldn’t load this organization’s admin logins. Leave this step empty to save the other changes, or manage logins under Sign-in Accounts.
                    </p>
                  )}
                  {isEditMode && !adminLoadFailed && adminAccounts.length === 0 && (
                    <p className="flex items-start gap-2 rounded-xl border border-amber-200 bg-amber-50 px-4 py-3 text-sm text-amber-800" role="status">
                      <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
                      This organization has no admin login yet, so nobody can sign in to run it. Fill in the details below to add one.
                    </p>
                  )}
                  {isEditMode && adminAccounts.length > 0 && (
                    <div className="max-w-md">
                      <label htmlFor="admin_target" className="ah-label">Admin login</label>
                      <select id="admin_target" className="ah-input" value={formData.admin_target} onChange={(e) => selectAdminTarget(e.target.value)}>
                        {adminAccounts.map((a) => (
                          <option key={a.id} value={a.id}>
                            {a.employee?.full_name ? `${a.employee.full_name} (${a.username})` : a.username}{a.login_enabled ? '' : ' · blocked'}
                          </option>
                        ))}
                        <option value="new">+ Add another admin login</option>
                      </select>
                      <p className="ah-help">
                        {formData.admin_target === 'new'
                          ? 'A new login with the Organization admin role. Leave the fields empty to skip.'
                          : 'Change this admin’s username, email or password. Leave as they are to keep them.'}
                      </p>
                    </div>
                  )}
                  <div className="grid grid-cols-1 gap-5 md:grid-cols-2">
                    {renderField({
                      field: 'admin_username',
                      label: 'Admin username',
                      required: adminRequired,
                      help: 'Letters, digits, dot, dash or underscore. They can also sign in with the email.',
                      children: (
                        <input
                          type="text"
                          className="ah-input font-mono"
                          value={formData.admin_username}
                          onChange={(e) => setField('admin_username', e.target.value)}
                          onBlur={() => touch('admin_username')}
                          placeholder="acme.admin"
                          maxLength={64}
                          autoComplete="off"
                        />
                      ),
                    })}
                    {renderField({
                      field: 'admin_email',
                      label: 'Admin email',
                      required: adminRequired,
                      children: (
                        <input
                          type="email"
                          className="ah-input"
                          value={formData.admin_email}
                          onChange={(e) => setField('admin_email', e.target.value)}
                          onBlur={() => touch('admin_email')}
                          placeholder="admin@organization.com"
                          maxLength={120}
                          autoComplete="off"
                        />
                      ),
                    })}
                  </div>
                  <fieldset>
                    <legend className="ah-label">Password</legend>
                    <div className="ah-segmented" role="radiogroup" aria-label="Admin password">
                      {[
                        ...(formData.admin_target !== 'new' ? [{ value: 'keep', label: 'Keep current password' }] : []),
                        { value: 'generate', label: 'Create a temporary password' },
                        { value: 'set', label: formData.admin_target !== 'new' ? 'Set a new password' : 'Set a password now' },
                      ].map((o) => (
                        <button
                          key={o.value}
                          type="button"
                          role="radio"
                          aria-checked={formData.admin_password_mode === o.value}
                          className={`ah-segment ${formData.admin_password_mode === o.value ? 'ah-segment-active' : 'ah-segment-idle'}`}
                          onClick={() => { setField('admin_password_mode', o.value); setField('admin_password', ''); }}
                        >
                          {o.label}
                        </button>
                      ))}
                    </div>
                    {formData.admin_password_mode === 'keep' ? (
                      <p className="ah-help">The admin keeps signing in with their current password.</p>
                    ) : formData.admin_password_mode === 'set' ? (
                      <div className="mt-3 max-w-sm">
                        {renderField({
                          field: 'admin_password',
                          label: 'Admin password',
                          required: true,
                          children: (
                            <input
                              type="password"
                              className="ah-input"
                              value={formData.admin_password}
                              onChange={(e) => setField('admin_password', e.target.value)}
                              onBlur={() => touch('admin_password')}
                              placeholder="At least 8 characters"
                              autoComplete="new-password"
                            />
                          ),
                        })}
                      </div>
                    ) : (
                      <p className="ah-help">A 12-character password is shown once after saving, for you to pass on.</p>
                    )}
                  </fieldset>
                  <p className="ah-callout flex items-center gap-2 text-sm">
                    <KeyRound className="h-4 w-4 shrink-0 text-brand-600" aria-hidden="true" />
                    This login gets the Organization admin role: full access to this organization only.
                  </p>
                </div>
              )}
            </div>

            {/* Actions */}
            <footer className="ah-glass sticky bottom-0 flex items-center justify-between gap-3 rounded-b-2xl border-t border-line px-6 py-4 lg:px-8">
              {step > 0 ? (
                <button type="button" onClick={() => setStep(step - 1)} className="ah-btn ah-btn-md ah-btn-ghost">
                  <ChevronLeft className="h-4 w-4" aria-hidden="true" />
                  Back
                </button>
              ) : (
                <button type="button" onClick={handleCancel} disabled={loading} className="ah-btn ah-btn-md ah-btn-ghost">
                  Cancel
                </button>
              )}

              <div className="flex items-center gap-2">
                {isEditMode && !isLast && (
                  <button key="next-secondary" type="button" onClick={() => goToStep(step + 1)} className="ah-btn ah-btn-md ah-btn-secondary">
                    Next
                    <ChevronRight className="h-4 w-4" aria-hidden="true" />
                  </button>
                )}
                {!isEditMode && !isLast ? (
                  <button key="continue" type="button" onClick={() => goToStep(step + 1)} className="ah-btn ah-btn-md ah-btn-primary px-5">
                    Continue
                    <ChevronRight className="h-4 w-4" aria-hidden="true" />
                  </button>
                ) : (
                  <button key="submit" type="submit" disabled={loading} className="ah-btn ah-btn-md ah-btn-primary px-5">
                    {loading ? (
                      <span className="h-4 w-4 animate-spin rounded-full border-2 border-white/40 border-t-white" aria-hidden="true" />
                    ) : (
                      <Check className="h-4 w-4" aria-hidden="true" />
                    )}
                    {loading
                      ? (isEditMode ? 'Saving…' : 'Creating…')
                      : (isEditMode ? 'Save changes' : 'Create organization')}
                  </button>
                )}
              </div>
            </footer>
          </form>
        </div>
      </div>

      <Modal
        open={Boolean(createdAdmin)}
        closable={false}
        maskClosable={false}
        keyboard={false}
        footer={null}
        title={<span className="inline-flex items-center gap-2"><KeyRound className="w-4 h-4 text-brand-600" /> Admin login for {formData.name.trim()}</span>}
      >
        {createdAdmin && (
          <CredentialsView
            username={createdAdmin.username}
            password={createdAdmin.password}
            name="the organization's admin"
            onDone={() => {
              const { listPath, detailPath } = getNavigationPaths();
              navigate(createdAdmin.orgId ? detailPath(createdAdmin.orgId) : listPath);
            }}
          />
        )}
      </Modal>
    </div>
  );
};

export default OrganizationForm;
