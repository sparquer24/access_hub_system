import React, { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import {
  ArrowRight, Check, ScanFace, Video, UserPlus, BarChart3,
  Building2, Lock, BellRing, Car, ShieldCheck, Heart, GraduationCap,
  Factory, Menu, X, Plus, Quote, Store, Landmark, CalendarDays, Ticket,
} from 'lucide-react';
import { useAuth } from '../../contexts/AuthContext';
import BrandLogo from '../brand/BrandMark';
import HelpButton from '../help/HelpButton';
import ProductPreview from './ProductPreview';
import { getDashboardRoute } from '../../utils/dashboardRoute';
import DemoSection from './DemoSection';
import Reveal from './Reveal';
import PublicEventCard from '../events/PublicEventCard';
import { publicEventsService } from '../../services/eventsService';

// Fixed product facts: live counts need an authenticated endpoint, which anonymous
// visitors can't call.
const ProofPoint = ({ icon: Icon, value, label }) => (
  <div className="bg-white px-6 py-5 flex items-start gap-3.5">
    <span className="shrink-0 w-10 h-10 rounded-xl bg-brand-50 text-brand-600 flex items-center justify-center">
      <Icon className="w-5 h-5" />
    </span>
    <span className="min-w-0">
      <span className="block font-display text-lg sm:text-xl font-bold tracking-tight text-ink-900">{value}</span>
      <span className="block mt-0.5 text-sm text-ink-600 leading-snug">{label}</span>
    </span>
  </div>
);

// Live upcoming public events, with a way into the events page. The band
// shows even when there are no events yet, so the entry point is always there.
const UpcomingEvents = () => {
  const [events, setEvents] = useState(null);
  useEffect(() => {
    publicEventsService.list({ per_page: 3 }).then((res) => setEvents(res.data || [])).catch(() => setEvents([]));
  }, []);
  return (
    <section id="events" className="pt-24 sm:pt-28 scroll-mt-16" aria-labelledby="upcoming-events-heading">
      <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8">
        <div className="ah-band rounded-3xl px-5 py-8 sm:px-10 sm:py-10">
          <div className="flex flex-col gap-5 lg:flex-row lg:items-end lg:justify-between">
            <div className="max-w-2xl">
              <p className="text-xs font-semibold uppercase tracking-[0.14em] text-white/75">Events</p>
              <h2 id="upcoming-events-heading" className="mt-2 font-display text-2xl sm:text-4xl font-bold tracking-tight text-white">
                Going to an event? Register here.
              </h2>
              <p className="mt-3 text-white/80 text-base sm:text-lg">
                Find an upcoming event, register yourself, your group or your company, and get one QR pass for the entrance.
              </p>
            </div>
            <div className="flex flex-col sm:flex-row gap-3 shrink-0">
              <Link to="/events" className="ah-btn ah-btn-lg w-full sm:w-auto bg-white text-ink-900 hover:bg-white shadow-xl group">
                <Ticket className="w-4 h-4" /> Browse all events
                <ArrowRight className="w-4 h-4 transition-transform group-hover:translate-x-0.5" />
              </Link>
              <Link to="/login" className="ah-btn ah-btn-lg ah-btn-outline-light w-full sm:w-auto">
                Organise an event
              </Link>
            </div>
          </div>
          {events === null && (
            <div className="mt-8 grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
              {[1, 2, 3].map((i) => <div key={i} className="h-48 rounded-2xl bg-white/10 animate-pulse" />)}
            </div>
          )}
          {events?.length > 0 && (
            <div className="mt-8 grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
              {events.map((e) => <PublicEventCard key={e.slug} event={e} />)}
            </div>
          )}
          {events?.length === 0 && (
            <p className="mt-6 inline-flex items-center gap-2 rounded-xl bg-white/10 px-4 py-3 text-sm text-white/85">
              <CalendarDays className="w-4 h-4" /> No public events are open right now. Check back soon.
            </p>
          )}
        </div>
      </div>
    </section>
  );
};

const NAV_LINKS = [
  { label: 'Modules', href: '#modules' },
  { label: 'Platform', href: '#platform' },
  { label: "Who it's for", href: '#teams' },
  { label: 'Industries', href: '#industries' },
  { label: 'FAQ', href: '#faq' },
];

const PROOF_POINTS = [
  { icon: ScanFace, value: 'Hands-free attendance', label: 'Check-in and check-out recorded on camera' },
  { icon: UserPlus, value: 'Visitor control', label: 'Registration, badges and on-site tracking' },
  { icon: Car, value: 'Vehicle register', label: 'Every plate checked against block and allow lists' },
  { icon: Building2, value: 'Multi-site', label: 'Locations, departments and roles in one place' },
];

const TRUST_POINTS = [
  { icon: Video, label: 'Works with existing IP cameras' },
  { icon: Building2, label: 'One office or many sites' },
  { icon: Lock, label: 'Role-based access control' },
];

// The three modules, given equal weight. Each flow mirrors what the product
// does today — keep it that way when editing.
const MODULES = [
  {
    id: 'attendance',
    icon: ScanFace,
    name: 'Attendance',
    tagline: 'Hands-free, from your existing cameras',
    steps: [
      'Add employees with a photo, department and shift',
      'Cameras at the entry and exit gates recognize them',
      'Check-in, check-out, late and half-day are recorded automatically',
    ],
    extras: ['Leave requests & approvals', 'Attendance corrections', 'Daily & monthly reports'],
  },
  {
    id: 'visitors',
    icon: UserPlus,
    name: 'Visitors',
    tagline: 'Know who is on site, and where',
    steps: [
      'Reception registers the visitor with a photo',
      'A visitor badge is printed',
      'Cameras track entry and exit; alerts flag unauthorized areas and overstays',
    ],
    extras: ['Visit history', 'Live visitor alerts', 'Floor-level tracking'],
  },
  {
    id: 'vehicles',
    icon: Car,
    name: 'Vehicles (LPR)',
    tagline: 'A number-plate register for every gate',
    steps: [
      'Each vehicle is logged at the gate with driver and inspection details',
      'Plates are checked instantly against your block and allow lists',
      'Block-list hits raise a live alert; exits and overstays are tracked',
    ],
    extras: ['Printable gate passes', 'VIP allow list', 'Plate search & register'],
  },
  {
    id: 'events',
    icon: CalendarDays,
    name: 'Events',
    tagline: 'Registration and QR check-in',
    steps: [
      'Create an event with places for individuals, groups and companies',
      'Share the link; people register themselves or you add them',
      'Everyone gets one QR pass; the gate ticks off who has arrived',
    ],
    extras: ['Approval per registration type', 'Duplicate warnings', 'Excel export'],
    link: { to: '/events', label: 'Browse upcoming events' },
  },
];

// Same product, two very different buyers.
const AUDIENCES = [
  {
    icon: Store,
    eyebrow: 'Small & growing teams',
    title: 'Simple from the first day',
    description: 'One office, one shop floor or a single site — add your people, connect a camera and stop chasing registers.',
    points: [
      'Simple setup on a single location',
      'Employees see their own attendance and leaves',
      'Leave requests and approvals built in',
      'Daily and monthly reports without spreadsheets',
    ],
  },
  {
    icon: Landmark,
    eyebrow: 'Large organizations',
    title: 'Control across every site',
    description: 'Many locations, departments and shifts — with the oversight and accountability a large workforce needs.',
    points: [
      'Multiple organizations, sites and departments',
      'Separate workspaces for admins, managers and staff',
      'Admin edits to attendance records',
      'Audit trails, visitor control and a vehicle register per gate',
    ],
  },
];

// Bento grid: the first two features are featured (wide) cards
// Only list capabilities the product ships today.
const FEATURES = [
  {
    icon: ScanFace,
    title: 'Face recognition & attendance',
    description: 'Employees walk in and are recognized on camera — check-in, check-out and lateness are recorded automatically.',
    details: ['Automatic check-in & check-out', 'Late, half-day & absence tracking', 'Shift & department rules', 'Admin attendance corrections'],
    featured: true,
  },
  {
    icon: UserPlus,
    title: 'Visitor management',
    description: 'Register visitors with a photo, print badges and track every entry and exit — with alerts when something needs attention.',
    details: ['Photo registration', 'Badge printing', 'Entry & exit logs', 'Visitor alerts'],
    featured: true,
  },
  { icon: Video, title: 'Camera integration', description: 'Live views and automated recognition from the IP cameras you already have.' },
  { icon: Car, title: 'License plate recognition', description: 'Every vehicle logged at the gate is checked against your block and allow lists instantly, with live alerts and gate passes.' },
  { icon: BellRing, title: 'Alerts & anomalies', description: 'Instant in-app alerts for unauthorized entries and visitor overstays, with unusual events collected for review.' },
  { icon: BarChart3, title: 'Reports & analytics', description: 'Attendance dashboards, team reports and trends for HR and managers.' },
];
// 2 wide + 4 regular cards fill the 4-column grid exactly; multi-site is
// covered by the highlights band and the "Who it's for" section.

const USE_CASES = [
  {
    industry: 'Corporate offices',
    icon: Building2,
    description: 'Hands-free staff attendance and simple visitor registration for offices and campuses.',
    features: ['Automatic attendance', 'Visitor badges', 'Leave approvals', 'Multi-location reporting'],
  },
  {
    industry: 'Healthcare facilities',
    icon: Heart,
    description: 'Attendance across rotating shifts and controlled visitor entry for hospitals and clinics.',
    features: ['Shift-based attendance', 'Visitor entry & exit logs', 'Role-based access', 'Audit trails'],
  },
  {
    industry: 'Education',
    icon: GraduationCap,
    description: 'Staff attendance and visitor control for schools and universities.',
    features: ['Staff attendance', 'Visitor registration', 'Visitor alerts', 'Department reports'],
  },
  {
    industry: 'Manufacturing',
    icon: Factory,
    description: 'Shift attendance for large workforces and vehicle control at the gate.',
    features: ['Shift & late tracking', 'Gate vehicle recognition', 'Vehicle block lists', 'Multi-site reporting'],
  },
];

// Real customer quotes only, each approved by the customer. The section is
// hidden while this list is empty.
// { quote: '…', author: 'Full name', role: 'Job title', company: 'Company' }
const TESTIMONIALS = [];

const FAQ_ITEMS = [
  {
    question: 'How long does setup typically take?',
    answer: 'Most organizations complete setup within 1–2 weeks, including staff training and system configuration. We provide setup assistance and documentation.',
  },
  {
    question: 'What data privacy standards do you follow?',
    answer: 'Employee photos and face templates are kept separate for each organization, and access is controlled by role. Contact us for full details of how data is stored and protected.',
  },
  {
    question: 'What support options are available?',
    answer: 'We provide email support during business hours, comprehensive documentation, and video tutorials.',
  },
];

// Add the real support channels here (import Mail / Phone from lucide-react);
// the list is hidden while empty.
// { icon: Mail, label: 'Email', value: 'support@yourdomain.com', href: 'mailto:support@yourdomain.com' }
// { icon: Phone, label: 'Phone', value: '+91 …', href: 'tel:+91…' }
const CONTACT_CHANNELS = [];

const SectionHeading = ({ eyebrow, title, description, align = 'center' }) => (
  <Reveal className={`max-w-2xl mb-14 ${align === 'center' ? 'mx-auto text-center' : ''}`}>
    <p className="ah-eyebrow mb-3">{eyebrow}</p>
    <h2 className="font-display text-3xl sm:text-4xl font-bold tracking-tight text-ink-900">{title}</h2>
    {description && <p className="mt-4 text-lg text-ink-600 leading-relaxed">{description}</p>}
  </Reveal>
);

const fieldClass = 'ah-input';

const LandingPage = () => {
  const { isAuthenticated, user } = useAuth();
  const [navOpen, setNavOpen] = useState(false);
  const [scrolled, setScrolled] = useState(false);
  const [contactForm, setContactForm] = useState({ name: '', email: '', company: '', message: '' });
  const [formSubmitted, setFormSubmitted] = useState(false);

  const handleContactSubmit = async (e) => {
    e.preventDefault();
    // Here you would typically send the contact form to your backend
    console.log('Contact form submitted:', contactForm);
    setFormSubmitted(true);
    setTimeout(() => {
      setFormSubmitted(false);
      setContactForm({ name: '', email: '', company: '', message: '' });
    }, 3000);
  };

  const updateContactForm = (field, value) => {
    setContactForm((prev) => ({ ...prev, [field]: value }));
  };

  // Signed-in visitors go straight to their role's workspace
  const primaryCta = isAuthenticated
    ? { to: getDashboardRoute(user), label: 'Open dashboard' }
    : { to: '/login', label: 'Get started' };

  return (
    <div
      className="h-screen overflow-y-auto scroll-smooth bg-canvas text-fg"
      onScroll={(e) => setScrolled(e.currentTarget.scrollTop > 8)}
    >
      {/* ── Navigation ─────────────────────────────────────────────── */}
      <header className={`sticky top-0 z-50 transition-all duration-300 ${scrolled || navOpen ? 'ah-glass border-b border-ink-200/70 shadow-sm' : 'border-b border-transparent'}`}>
        <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 h-16 flex items-center justify-between gap-6">
          <Link to="/" aria-label="AccessHub home" className="rounded-xl shrink-0">
            <BrandLogo size="md" />
          </Link>

          <nav className="hidden lg:flex items-center gap-1" aria-label="Primary">
            {NAV_LINKS.map((link) => (
              <a key={link.href} href={link.href} className="px-3.5 h-9 inline-flex items-center rounded-lg text-sm font-medium text-ink-600 hover:text-ink-900 hover:bg-ink-100/70 transition-colors">
                {link.label}
              </a>
            ))}
            <Link to="/events" className="px-3.5 h-9 inline-flex items-center gap-1.5 rounded-lg text-sm font-semibold text-brand-700 hover:bg-brand-50 transition-colors">
              <CalendarDays className="w-4 h-4" /> Events
            </Link>
          </nav>

          <div className="flex items-center gap-2">
            <HelpButton />
            {!isAuthenticated && (
              <Link to="/login" className="hidden sm:inline-flex ah-btn ah-btn-ghost ah-btn-sm">Sign in</Link>
            )}
            <Link to={primaryCta.to} className="ah-btn ah-btn-primary ah-btn-sm">
              {primaryCta.label}
            </Link>
            <button
              type="button"
              className="lg:hidden inline-flex items-center justify-center w-9 h-9 rounded-xl text-ink-600 hover:bg-ink-100"
              onClick={() => setNavOpen((v) => !v)}
              aria-label="Toggle navigation"
              aria-expanded={navOpen}
            >
              {navOpen ? <X className="w-5 h-5" /> : <Menu className="w-5 h-5" />}
            </button>
          </div>
        </div>

        {navOpen && (
          <nav className="lg:hidden border-t border-ink-200/70 px-4 py-3 space-y-1 animate-fadeIn" aria-label="Mobile">
            {NAV_LINKS.map((link) => (
              <a key={link.href} href={link.href} onClick={() => setNavOpen(false)} className="flex items-center h-10 px-3 rounded-xl text-sm font-medium text-ink-700 hover:bg-ink-100">
                {link.label}
              </a>
            ))}
            <Link to="/events" className="flex items-center gap-2 h-10 px-3 rounded-xl text-sm font-semibold text-brand-700 hover:bg-brand-50">
              <CalendarDays className="w-4 h-4" /> Events
            </Link>
            {!isAuthenticated && (
              <Link to="/login" className="flex items-center h-10 px-3 rounded-xl text-sm font-medium text-ink-700 hover:bg-ink-100">Sign in</Link>
            )}
          </nav>
        )}
      </header>

      {/* ── Hero ──────────────────────────────────────────────────── */}
      <section className="relative -mt-16 pt-16 overflow-hidden">
        <div className="absolute inset-0 pointer-events-none" aria-hidden="true">
          <div className="absolute inset-0 bg-dot-grid bg-dot [mask-image:radial-gradient(ellipse_70%_60%_at_50%_0%,black_30%,transparent_75%)]" />
          <div className="absolute -top-40 right-[-10%] w-[42rem] h-[42rem] rounded-full bg-brand-500/[0.08] blur-[8.5714rem]" />
          <div className="absolute top-40 left-[-15%] w-[38rem] h-[38rem] rounded-full bg-iris-500/[0.07] blur-[8.5714rem]" />
        </div>

        <div className="relative max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 pt-16 sm:pt-24 pb-20">
          <div className="max-w-3xl mx-auto text-center">
            <div className="animate-fadeInUp inline-flex items-center gap-2 h-8 pl-1.5 pr-3.5 rounded-full bg-white border border-ink-200 shadow-sm text-xs font-semibold text-ink-700">
              <span className="inline-flex items-center h-5 px-2 rounded-full bg-aurora text-white text-[0.7857rem] uppercase tracking-wider">AI</span>
              Attendance · Visitors · Vehicles · Events
            </div>

            <h1 className="animate-fadeInUp [animation-delay:80ms] mt-7 font-display text-[2.8571rem] leading-[1.05] sm:text-6xl lg:text-7xl font-extrabold tracking-[-0.035em] text-ink-900">
              People and vehicles.
              <br />
              <span className="text-aurora">Accounted for.</span>
            </h1>

            <p className="animate-fadeInUp [animation-delay:160ms] mt-6 max-w-2xl mx-auto text-lg sm:text-xl text-ink-600 leading-relaxed">
              AccessHub records employee attendance from the cameras you already have, registers and
              tracks visitors, and checks every vehicle at the gate against your block and allow
              lists — one platform for a single office or many sites.
            </p>

            <div className="animate-fadeInUp [animation-delay:240ms] mt-10 flex flex-col sm:flex-row items-center justify-center gap-3">
              <Link to={primaryCta.to} className="ah-btn ah-btn-lg ah-btn-primary w-full sm:w-auto group">
                {primaryCta.label}
                <ArrowRight className="w-4 h-4 transition-transform group-hover:translate-x-0.5" />
              </Link>
              <a href="#modules" className="ah-btn ah-btn-lg ah-btn-secondary w-full sm:w-auto">
                Explore the modules
              </a>
            </div>

            <ul className="animate-fadeInUp [animation-delay:320ms] mt-8 flex flex-wrap items-center justify-center gap-x-6 gap-y-3">
              {TRUST_POINTS.map(({ icon: Icon, label }) => (
                <li key={label} className="inline-flex items-center gap-2 text-sm text-ink-600">
                  <Icon className="w-4 h-4 text-brand-600" />
                  {label}
                </li>
              ))}
            </ul>
          </div>

          <div className="animate-fadeInUp [animation-delay:420ms] mt-16 sm:mt-20 max-w-5xl mx-auto">
            <ProductPreview />
          </div>
        </div>
      </section>

      {/* ── Live stats ────────────────────────────────────────────── */}
      <section aria-label="Platform highlights" className="relative">
        <div className="max-w-6xl mx-auto px-4 sm:px-6 lg:px-8">
          <Reveal className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-px bg-ink-200 rounded-2xl border border-ink-200 shadow-sm overflow-hidden">
            {PROOF_POINTS.map((point) => (
              <ProofPoint key={point.value} {...point} />
            ))}
          </Reveal>
        </div>
      </section>

      {/* ── Modules ───────────────────────────────────────────────── */}
      <section id="modules" className="pt-24 sm:pt-28 scroll-mt-16">
        <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8">
          <SectionHeading
            eyebrow="Modules"
            title="Four modules, one platform"
            description="Use one module or all four. They share the same sites, roles and reports — so people, visitors, vehicles and events are managed in one place."
          />
          <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-4 gap-5">
            {MODULES.map(({ id, icon: Icon, name, tagline, steps, extras, link }, i) => (
              <Reveal key={id} delay={i * 90} className="flex flex-col rounded-2xl border border-ink-200 bg-white p-6 sm:p-7">
                <div className="flex items-center gap-3">
                  <span className="w-11 h-11 rounded-xl bg-aurora text-white shadow-aurora flex items-center justify-center shrink-0">
                    <Icon className="w-5 h-5" />
                  </span>
                  <div>
                    <h3 className="font-display text-xl font-bold tracking-tight text-ink-900">{name}</h3>
                    <p className="text-sm text-ink-600">{tagline}</p>
                  </div>
                </div>
                <ol className="mt-6 space-y-4 flex-1">
                  {steps.map((step, n) => (
                    <li key={step} className="flex gap-3">
                      <span className="w-6 h-6 shrink-0 rounded-full border border-ink-200 bg-ink-50 text-xs font-bold text-ink-900 flex items-center justify-center">
                        {n + 1}
                      </span>
                      <span className="text-[1.0714rem] text-ink-700 leading-snug">{step}</span>
                    </li>
                  ))}
                </ol>
                <ul className="mt-6 pt-5 border-t border-ink-100 flex flex-wrap gap-2">
                  {extras.map((extra) => (
                    <li key={extra} className="inline-flex items-center gap-1.5 h-7 px-2.5 rounded-full bg-brand-50 text-xs font-semibold text-brand-700">
                      <Check className="w-3 h-3" strokeWidth={3} /> {extra}
                    </li>
                  ))}
                </ul>
                {link && (
                  <Link to={link.to} className="mt-5 inline-flex items-center gap-1.5 text-sm font-semibold text-brand-700 hover:text-brand-800 group">
                    {link.label} <ArrowRight className="w-4 h-4 transition-transform group-hover:translate-x-0.5" />
                  </Link>
                )}
              </Reveal>
            ))}
          </div>
        </div>
      </section>

      <UpcomingEvents />

      {/* ── Platform (features) ───────────────────────────────────── */}
      <section id="platform" className="py-24 sm:py-28 scroll-mt-16">
        <span id="features" className="sr-only" aria-hidden="true" />
        <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8">
          <SectionHeading
            eyebrow="Platform"
            title="Everything at the door, in one place"
            description="Capabilities shared across all three modules — from the first employee through the gate to visitors at reception and vehicles at the barrier."
          />

          <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-4 sm:gap-5">
            {FEATURES.map(({ icon: Icon, title, description, details, featured }, i) => (
              <Reveal
                key={title}
                delay={(i % 4) * 70}
                className={`group relative rounded-2xl border border-ink-200 bg-white p-6 sm:p-7 transition-all duration-300 hover:-translate-y-0.5 hover:shadow-xl hover:border-brand-200 overflow-hidden ${
                  featured ? 'md:col-span-1 lg:col-span-2' : ''
                }`}
              >
                {featured && (
                  <div className="absolute -right-16 -top-16 w-56 h-56 rounded-full bg-aurora opacity-[0.08] blur-2xl transition-opacity duration-500 group-hover:opacity-[0.16]" aria-hidden="true" />
                )}
                <span className={`relative inline-flex w-11 h-11 rounded-xl items-center justify-center mb-5 ${
                  featured ? 'bg-aurora text-white shadow-aurora' : 'bg-brand-50 text-brand-600 ring-1 ring-inset ring-brand-100'
                }`}>
                  <Icon className="w-5 h-5" />
                </span>
                <h3 className={`relative font-display font-bold tracking-tight text-ink-900 ${featured ? 'text-xl sm:text-2xl' : 'text-lg'}`}>
                  {title}
                </h3>
                <p className="relative mt-2 text-[1.0714rem] text-ink-600 leading-relaxed">{description}</p>
                {details && (
                  <ul className="relative mt-6 grid grid-cols-1 sm:grid-cols-2 gap-2.5">
                    {details.map((detail) => (
                      <li key={detail} className="flex items-center gap-2.5 text-sm text-ink-700">
                        <span className="w-5 h-5 rounded-full bg-brand-50 text-brand-600 flex items-center justify-center shrink-0">
                          <Check className="w-3 h-3" strokeWidth={3} />
                        </span>
                        {detail}
                      </li>
                    ))}
                  </ul>
                )}
              </Reveal>
            ))}
          </div>
        </div>
      </section>

      {/* ── Who it's for ──────────────────────────────────────────── */}
      <section id="teams" className="pb-24 sm:pb-28 scroll-mt-16">
        <div className="max-w-6xl mx-auto px-4 sm:px-6 lg:px-8">
          <SectionHeading
            eyebrow="Who it's for"
            title="Built for a single office or a multi-site organization"
            description="Start simple at one site, then add locations, departments and roles as you grow — without switching systems."
          />
          <div className="grid grid-cols-1 md:grid-cols-2 gap-5">
            {AUDIENCES.map(({ icon: Icon, eyebrow, title, description, points }, i) => (
              <Reveal
                key={title}
                delay={i * 90}
                className={`relative rounded-2xl p-7 sm:p-9 overflow-hidden ${
                  i === 1 ? 'ah-band' : 'border border-ink-200 bg-white'
                }`}
              >
                <span className={`inline-flex w-11 h-11 rounded-xl items-center justify-center ${
                  i === 1 ? 'bg-white/10 ring-1 ring-white/15 text-white' : 'bg-brand-50 text-brand-600 ring-1 ring-inset ring-brand-100'
                }`}>
                  <Icon className="w-5 h-5" />
                </span>
                <p className={`mt-5 text-xs font-semibold uppercase tracking-[0.14em] ${i === 1 ? 'text-brand-300' : 'text-brand-600'}`}>
                  {eyebrow}
                </p>
                <h3 className={`mt-2 font-display text-2xl font-bold tracking-tight ${i === 1 ? 'text-white' : 'text-ink-900'}`}>{title}</h3>
                <p className={`mt-2 text-[1.0714rem] leading-relaxed ${i === 1 ? 'text-white/75' : 'text-ink-600'}`}>{description}</p>
                <ul className={`mt-6 pt-6 border-t space-y-3 ${i === 1 ? 'border-white/15' : 'border-ink-100'}`}>
                  {points.map((point) => (
                    <li key={point} className={`flex items-start gap-3 text-sm ${i === 1 ? 'text-white/90' : 'text-ink-700'}`}>
                      <span className={`mt-px w-5 h-5 rounded-full flex items-center justify-center shrink-0 ${
                        i === 1 ? 'bg-white/15 text-white' : 'bg-brand-50 text-brand-600'
                      }`}>
                        <Check className="w-3 h-3" strokeWidth={3} />
                      </span>
                      {point}
                    </li>
                  ))}
                </ul>
              </Reveal>
            ))}
          </div>
        </div>
      </section>

      {/* ── Product tour ──────────────────────────────────────────── */}
      <div className="bg-white border-y border-ink-200/70">
        <DemoSection />
      </div>

      {/* ── Industries ────────────────────────────────────────────── */}
      <section id="industries" className="py-24 sm:py-28 scroll-mt-16">
        <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8">
          <SectionHeading
            eyebrow="Industries"
            title="Fits the way your industry works"
            description="From office campuses to hospital shifts and factory gates — the same platform, configured for how you work."
          />
          <div className="grid grid-cols-1 md:grid-cols-2 gap-5">
            {USE_CASES.map(({ industry, icon: Icon, description, features }, i) => (
              <Reveal key={industry} delay={(i % 2) * 80} className="rounded-2xl border border-ink-200 bg-white p-7 sm:p-8 hover:shadow-lg transition-shadow duration-300">
                <div className="flex items-start gap-4">
                  <span className="shrink-0 w-12 h-12 rounded-2xl bg-ink-900 text-white flex items-center justify-center">
                    <Icon className="w-5 h-5" />
                  </span>
                  <div>
                    <h3 className="font-display text-xl font-bold tracking-tight text-ink-900">{industry}</h3>
                    <p className="mt-1.5 text-[1.0714rem] text-ink-600 leading-relaxed">{description}</p>
                  </div>
                </div>
                <ul className="mt-6 pt-6 border-t border-ink-100 grid grid-cols-1 sm:grid-cols-2 gap-2.5">
                  {features.map((feature) => (
                    <li key={feature} className="flex items-center gap-2.5 text-sm text-ink-700">
                      <Check className="w-4 h-4 text-brand-600 shrink-0" strokeWidth={2.5} />
                      {feature}
                    </li>
                  ))}
                </ul>
              </Reveal>
            ))}
          </div>
        </div>
      </section>

      {/* ── Testimonials ──────────────────────────────────────────── */}
      {TESTIMONIALS.length > 0 && (
      <section className="pb-24 sm:pb-28">
        <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8">
          <SectionHeading eyebrow="Customers" title="What teams say about AccessHub" />
          <div className="grid grid-cols-1 md:grid-cols-3 gap-5">
            {TESTIMONIALS.map((t, i) => (
              <Reveal as="figure" key={t.author} delay={i * 80} className="flex flex-col rounded-2xl border border-ink-200 bg-white p-7">
                <Quote className="w-7 h-7 text-brand-200 mb-4" />
                <blockquote className="flex-1 text-[1.0714rem] text-ink-700 leading-relaxed">“{t.quote}”</blockquote>
                <figcaption className="mt-6 pt-5 border-t border-ink-100 flex items-center gap-3">
                  <span className="w-10 h-10 rounded-full bg-brand-50 text-brand-700 text-sm font-bold flex items-center justify-center">
                    {t.author.split(' ').filter((w) => !w.endsWith('.')).map((w) => w[0]).join('').slice(0, 2)}
                  </span>
                  <span>
                    <span className="block text-sm font-semibold text-ink-900">{t.author}</span>
                    <span className="block text-xs text-ink-500">{t.role}, {t.company}</span>
                  </span>
                </figcaption>
              </Reveal>
            ))}
          </div>
        </div>
      </section>
      )}

      {/* ── FAQ ───────────────────────────────────────────────────── */}
      <section id="faq" className="py-24 sm:py-28 bg-white border-y border-ink-200/70 scroll-mt-16">
        <div className="max-w-6xl mx-auto px-4 sm:px-6 lg:px-8 grid lg:grid-cols-[1fr_1.4fr] gap-10 lg:gap-16">
          <div>
            <SectionHeading
              align="left"
              eyebrow="FAQ"
              title="Questions, answered"
              description="Can't find what you're looking for? Our team is happy to help."
            />
            <a href="#contact" className="ah-btn ah-btn-md ah-btn-secondary -mt-6">Contact support</a>
          </div>
          <div className="divide-y divide-ink-200 border-y border-ink-200">
            {FAQ_ITEMS.map((faq) => (
              <details key={faq.question} className="group py-5">
                <summary className="flex items-center justify-between gap-4 cursor-pointer list-none [&::-webkit-details-marker]:hidden rounded-lg">
                  <span className="font-display text-lg font-semibold text-ink-900">{faq.question}</span>
                  <span className="shrink-0 w-8 h-8 rounded-full border border-ink-200 flex items-center justify-center text-ink-500 transition-transform duration-200 group-open:rotate-45 group-open:bg-ink-900 group-open:text-white group-open:border-ink-900">
                    <Plus className="w-4 h-4" />
                  </span>
                </summary>
                <p className="mt-3 pr-12 text-[1.0714rem] text-ink-600 leading-relaxed">{faq.answer}</p>
              </details>
            ))}
          </div>
        </div>
      </section>

      {/* ── CTA band ──────────────────────────────────────────────── */}
      <section className="py-20 sm:py-24">
        <div className="max-w-6xl mx-auto px-4 sm:px-6 lg:px-8">
          <Reveal className="ah-band relative overflow-hidden rounded-[2rem] px-6 py-14 sm:px-14 sm:py-16 text-center">
            <div className="absolute inset-0 bg-dot-grid bg-dot opacity-30 [mask-image:radial-gradient(ellipse_at_center,black_20%,transparent_70%)]" aria-hidden="true" />
            <div className="relative">
              <h2 className="font-display text-3xl sm:text-5xl font-bold tracking-tight text-white">
                Know who is on site. Always.
              </h2>
              <p className="mt-4 max-w-xl mx-auto text-lg text-white/70">
                Employees, visitors and vehicles — who came in, when, and who is still inside, at one site or across many.
              </p>
              <div className="mt-9 flex flex-col sm:flex-row items-center justify-center gap-3">
                <Link to={primaryCta.to} className="ah-btn ah-btn-lg w-full sm:w-auto bg-white text-ink-900 hover:bg-white shadow-xl group">
                  {primaryCta.label}
                  <ArrowRight className="w-4 h-4 transition-transform group-hover:translate-x-0.5" />
                </Link>
                <a href="#contact" className="ah-btn ah-btn-lg ah-btn-outline-light w-full sm:w-auto">Talk to us</a>
              </div>
            </div>
          </Reveal>
        </div>
      </section>

      {/* ── Contact ───────────────────────────────────────────────── */}
      <section id="contact" className="pb-24 sm:pb-28 scroll-mt-16">
        <div className="max-w-6xl mx-auto px-4 sm:px-6 lg:px-8 grid lg:grid-cols-[1fr_1.3fr] gap-10 lg:gap-16 items-start">
          <div>
            <SectionHeading
              align="left"
              eyebrow="Get in touch"
              title="Let's talk about your sites"
              description="Tell us about your organization and we'll set up a personalized demo."
            />
            {CONTACT_CHANNELS.length > 0 && (
              <ul className="-mt-4 space-y-3">
                {CONTACT_CHANNELS.map(({ icon: Icon, label, value, href }) => (
                  <li key={label}>
                    <a href={href} className="flex items-center gap-4 rounded-2xl border border-ink-200 bg-white p-4 hover:border-brand-200 transition-colors">
                      <span className="w-10 h-10 rounded-xl bg-brand-50 text-brand-600 flex items-center justify-center">
                        <Icon className="w-5 h-5" />
                      </span>
                      <span>
                        <span className="block text-xs text-ink-500">{label}</span>
                        <span className="block text-sm font-semibold text-ink-900">{value}</span>
                      </span>
                    </a>
                  </li>
                ))}
              </ul>
            )}
          </div>

          <Reveal className="rounded-2xl border border-ink-200 bg-white shadow-lg p-6 sm:p-8">
            {formSubmitted ? (
              <div className="text-center py-14 animate-scale-in" role="status">
                <div className="w-14 h-14 rounded-2xl bg-green-50 text-green-600 flex items-center justify-center mx-auto mb-5">
                  <Check className="w-7 h-7" strokeWidth={2.5} />
                </div>
                <h3 className="font-display text-2xl font-bold text-ink-900 mb-2">Thank you!</h3>
                <p className="text-ink-600">We've received your message and will get back to you within 24 hours.</p>
              </div>
            ) : (
              <form onSubmit={handleContactSubmit} className="space-y-5">
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-5">
                  <div>
                    <label htmlFor="name" className="ah-label">Full name <span className="text-brand-600">*</span></label>
                    <input type="text" id="name" required value={contactForm.name} onChange={(e) => updateContactForm('name', e.target.value)} className={fieldClass} placeholder="Your full name" autoComplete="name" />
                  </div>
                  <div>
                    <label htmlFor="email" className="ah-label">Work email <span className="text-brand-600">*</span></label>
                    <input type="email" id="email" required value={contactForm.email} onChange={(e) => updateContactForm('email', e.target.value)} className={fieldClass} placeholder="you@company.com" autoComplete="email" />
                  </div>
                </div>
                <div>
                  <label htmlFor="company" className="ah-label">Company</label>
                  <input type="text" id="company" value={contactForm.company} onChange={(e) => updateContactForm('company', e.target.value)} className={fieldClass} placeholder="Your company name" autoComplete="organization" />
                </div>
                <div>
                  <label htmlFor="message" className="ah-label">Message <span className="text-brand-600">*</span></label>
                  <textarea id="message" rows={5} required value={contactForm.message} onChange={(e) => updateContactForm('message', e.target.value)} className={`${fieldClass} h-auto py-3 resize-y`} placeholder="Tell us about your requirements and how we can help…" />
                </div>
                <button type="submit" className="ah-btn ah-btn-lg ah-btn-primary w-full sm:w-auto group">
                  Send message
                  <ArrowRight className="w-4 h-4 transition-transform group-hover:translate-x-0.5" />
                </button>
              </form>
            )}
          </Reveal>
        </div>
      </section>

      {/* ── Footer ────────────────────────────────────────────────── */}
      <footer className="border-t border-ink-200/70 bg-white">
        <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-12 grid gap-10 md:grid-cols-[1.5fr_1fr_1fr]">
          <div>
            <BrandLogo size="md" />
            <p className="mt-4 max-w-xs text-sm text-ink-500 leading-relaxed">
              Attendance, visitor and vehicle management for organizations of every size.
            </p>
          </div>
          <div>
            <p className="text-xs font-semibold uppercase tracking-[0.14em] text-ink-500 mb-4">Product</p>
            <ul className="space-y-2.5 text-sm">
              {NAV_LINKS.map((link) => (
                <li key={link.href}><a href={link.href} className="text-ink-600 hover:text-brand-600 transition-colors">{link.label}</a></li>
              ))}
              <li><Link to="/events" className="text-ink-600 hover:text-brand-600 transition-colors">Upcoming events</Link></li>
            </ul>
          </div>
          <div>
            <p className="text-xs font-semibold uppercase tracking-[0.14em] text-ink-500 mb-4">Account</p>
            <ul className="space-y-2.5 text-sm">
              {isAuthenticated ? (
                <li><Link to={primaryCta.to} className="text-ink-600 hover:text-brand-600 transition-colors">Dashboard</Link></li>
              ) : (
                <>
                  <li><Link to="/login" className="text-ink-600 hover:text-brand-600 transition-colors">Sign in</Link></li>
                  <li><Link to="/forgot-password" className="text-ink-600 hover:text-brand-600 transition-colors">Reset password</Link></li>
                </>
              )}
              <li><a href="#contact" className="text-ink-600 hover:text-brand-600 transition-colors">Contact</a></li>
            </ul>
          </div>
        </div>
        <div className="border-t border-ink-100">
          <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 h-14 flex items-center justify-between text-xs text-ink-500">
            <p>© {new Date().getFullYear()} AccessHub. All rights reserved.</p>
            <p className="hidden sm:flex items-center gap-1.5"><ShieldCheck className="w-3.5 h-3.5" /> Secure by design</p>
          </div>
        </div>
      </footer>
    </div>
  );
};

export default LandingPage;
