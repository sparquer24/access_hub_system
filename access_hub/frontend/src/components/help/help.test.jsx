import fs from 'fs';
import path from 'path';
import React, { useState } from 'react';
import { act, fireEvent, render, screen, within } from '@testing-library/react';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { useAuth } from '../../contexts/AuthContext';
import { HelpProvider, useHelpFocus, useHelpPage } from './HelpContext';
import HelpButton from './HelpButton';
import { FOCUS, ROLE_LABELS, ROLE_START, TOPICS, canSeeTopic, forRole, titleOf } from './helpContent';
import { FORMS } from './helpForms';
import { FLOWS } from './helpFlows';
import { helpRoleOf, resolveHelpRoute } from './helpRoutes';
import { resolveTopic } from './HelpPanel';

jest.mock('../../contexts/AuthContext', () => ({ useAuth: jest.fn() }));

const ORG = '/admin-panel/organizations/org-1';

// Every route in RoutesV2, with sample parameters
const APP_ROUTES = [
  '/', '/kiosk/ACME', '/kiosk', '/onboard', '/events', '/e/tech-meetup', '/pass/abc123', '/login', '/forgot-password',
  '/unauthorized', '/profile', '/settings', '/super-admin/dashboard', '/super-admin/organizations',
  '/super-admin/organizations/create', '/super-admin/organizations/org-1', '/super-admin/organizations/org-1/edit',
  '/super-admin/employees', '/super-admin/cameras', '/super-admin/presence-events', '/super-admin/face-embeddings',
  '/super-admin/anomalies', '/super-admin/visitors', '/admin-panel/dashboard', '/admin-panel/organizations', ORG,
  `${ORG}/edit`, '/org-admin/dashboard', '/org-admin/employees', '/org-admin/visitors', '/org-admin/analytics',
  '/org-admin/departments', '/org-admin/attendance', '/org-admin/leaves', '/org-admin/cameras', '/org-admin/locations',
  '/org-admin/lpr/dashboard', '/org-admin/lpr/search', '/org-admin/lpr/alerts', '/org-admin/employees/create',
  '/manager/dashboard', '/manager/team', '/manager/leaves', '/manager/reports', '/security/gate', '/security/events',
  '/security/events/ev-1', '/employee/dashboard', '/employee/attendance', '/employee/mark-attendance',
  '/employee/leaves', '/employee/profile',
];

// Organization sections and their sub-tabs (OrganizationDetail's tabSubTabConfig)
const ORG_TABS = {
  info: [], onsite: [], access: ['floorLogs', 'unauthorized'], alerts: [], cameras: [], locations: [], accounts: [],
  employees: ['list', 'onboarding', 'analytics', 'logs', 'records', 'calendar', 'departments', 'shifts'],
  visitors: ['activeVisitors', 'visitors', 'preRegistration', 'floorLogs', 'overview', 'checkin'],
  lpr: ['overview', 'logs', 'manualEntry'],
};

describe('help routes', () => {
  test.each(APP_ROUTES)('%s has a written guide', (path) => {
    const { topic, section } = resolveHelpRoute(path);
    expect(topic).not.toBe('general');
    expect(TOPICS[topic]).toBeDefined();
    if (section) expect(TOPICS[topic].sections?.[section]).toBeDefined();
  });

  test('unknown pages fall back to the general guide', () => {
    expect(resolveHelpRoute('/no/such/page')).toEqual({ topic: 'general' });
  });

  test.each(Object.entries(ORG_TABS))('organization section %s and its sub-tabs have a guide', (tab, subTabs) => {
    expect(resolveHelpRoute(`${ORG}/${tab}`).topic).toBe(`org.${tab}`);
    subTabs.forEach((sub) => {
      const { topic, section } = resolveHelpRoute(`${ORG}/${tab}/${sub}`);
      expect(section).toBe(sub);
      expect(TOPICS[topic].sections[sub]).toBeDefined();
    });
  });

  test.each([
    ['', 'list'], ['/new', 'new'], ['/ev-1', 'overview'], ['/ev-1/registrations', 'registrations'],
    ['/ev-1/edit', 'edit'], ['/ev-1/check-in', 'check-in'],
  ])('events%s is the %s part', (suffix, section) => {
    expect(resolveHelpRoute(`${ORG}/events${suffix}`)).toEqual({ topic: 'org.events', section });
  });

  test('role keys', () => {
    expect(helpRoleOf(null)).toBe('guest');
    expect(helpRoleOf({ role: { name: 'org_admin' } })).toBe('org_admin');
    expect(helpRoleOf({ role: 'Super Admin' })).toBe('super_admin');
    expect(helpRoleOf({ role: { name: 'admin' } })).toBe('org_admin');
    expect(helpRoleOf({ role: { name: 'team_lead' } })).toBe('employee');
  });
});

describe('help content', () => {
  test('every section ref and getting-started step points at a real topic the role can open', () => {
    Object.values(TOPICS).forEach((topic) => {
      Object.values(topic.sections || {}).forEach((section) => {
        if (section.ref) expect(TOPICS[section.ref]).toBeDefined();
      });
    });
    Object.entries(ROLE_START).forEach(([role, steps]) => {
      expect(ROLE_LABELS[role]).toBeDefined();
      steps.forEach((step) => {
        expect(canSeeTopic(TOPICS[step.topic], role, null)).toBe(true);
        if (step.section) expect(TOPICS[step.topic].sections[step.section]).toBeDefined();
      });
    });
  });

  test('every topic has a title, an area and a summary', () => {
    Object.entries(TOPICS).forEach(([id, topic]) => {
      expect([id, Boolean(topic.title && topic.area && topic.summary)]).toEqual([id, true]);
    });
  });

  test('role-only tasks are hidden from other roles', () => {
    const tasks = TOPICS['org.alerts'].tasks;
    const admin = forRole(tasks, 'org_admin').map((t) => (typeof t === 'string' ? t : t.text));
    const guard = forRole(tasks, 'security').map((t) => (typeof t === 'string' ? t : t.text));
    expect(admin.some((t) => t.startsWith('Delete photos'))).toBe(true);
    expect(guard.some((t) => t.startsWith('Delete photos'))).toBe(false);
  });

  test('topics follow the organization modules', () => {
    const noVehicles = { employee_attendance: true, visitor_management: false, access_control: false, lpr_integration: false, event_management: false };
    expect(canSeeTopic(TOPICS['org.lpr'], 'org_admin', noVehicles)).toBe(false);
    expect(canSeeTopic(TOPICS['org.employees'], 'org_admin', noVehicles)).toBe(true);
    expect(canSeeTopic(TOPICS['org.lpr'], 'super_admin', null)).toBe(true); // modules unknown: show
    expect(canSeeTopic(TOPICS['sa.dashboard'], 'org_admin', null)).toBe(false);
  });

  test('the gate shows the vehicles guide for its vehicle tab', () => {
    const { section, refTopic, refSection } = resolveTopic('security.gate', 'vehicles', 'manualEntry');
    expect(section.title).toBe('Vehicles');
    expect(refTopic).toBe(TOPICS['org.lpr']);
    expect(refSection.title).toBe('Add Vehicle by Hand');
  });

  test('focus notes used by pages exist', () => {
    const src = path.join(__dirname, '..', '..');
    const used = new Set();
    const walk = (dir) => fs.readdirSync(dir, { withFileTypes: true }).forEach((d) => {
      const full = path.join(dir, d.name);
      if (d.isDirectory()) walk(full);
      else if (/\.jsx?$/.test(d.name) && !full.includes(`${path.sep}help${path.sep}`)) {
        const text = fs.readFileSync(full, 'utf8');
        [...text.matchAll(/useHelpFocus\(\s*'([^']+)'/g)].forEach((m) => used.add(m[1]));
      }
    });
    walk(src);
    expect(used.size).toBeGreaterThan(15);
    used.forEach((key) => expect([key, Boolean(FOCUS[key])]).toEqual([key, true]));
  });
});

/** Every block of guide: topics, their sections, and focus notes. */
const allEntries = () => [
  ...Object.entries(TOPICS).flatMap(([id, t]) => [[id, t], ...Object.entries(t.sections || {}).map(([sid, s]) => [`${id}/${sid}`, s])]),
  ...Object.entries(FOCUS).map(([id, f]) => [`focus ${id}`, f]),
];

const sourceTargets = () => {
  const src = path.join(__dirname, '..', '..');
  const found = new Set();
  const walk = (dir) => fs.readdirSync(dir, { withFileTypes: true }).forEach((d) => {
    const full = path.join(dir, d.name);
    if (d.isDirectory()) walk(full);
    else if (/\.jsx?$/.test(d.name) && !full.includes(`${path.sep}help${path.sep}`)) {
      const text = fs.readFileSync(full, 'utf8');
      [...text.matchAll(/(?:data-help-target|helpTarget)="([^"]+)"/g)].forEach((m) => found.add(m[1]));
    }
  });
  walk(src);
  return found;
};

describe('flowcharts, CRUD tables and form guides', () => {
  test('every flow and form a guide uses is defined', () => {
    allEntries().forEach(([id, e]) => {
      (e.forms || []).forEach((f) => expect([id, Boolean(f && f.title && f.fields)]).toEqual([id, true]));
      (e.flows || []).forEach((f) => expect([id, Boolean(f && f.title && f.steps)]).toEqual([id, true]));
    });
  });

  test('flows are well formed', () => {
    const check = (steps, where) => {
      expect(steps.length).toBeGreaterThan(0);
      steps.forEach((s) => {
        if (typeof s === 'string') return;
        expect([where, typeof s.text]).toEqual([where, 'string']);
        if (s.kind) expect(['start', 'end', 'step']).toContain(s.kind);
        (s.branches || []).forEach((b) => {
          expect([where, typeof b.label]).toEqual([where, 'string']);
          if (b.tone) expect(['yes', 'no', 'neutral']).toContain(b.tone);
          check(b.steps, `${where} › ${b.label}`);
        });
      });
    };
    Object.entries(FLOWS).forEach(([id, f]) => { expect(f.title).toBeTruthy(); check(f.steps, id); });
  });

  test('form fields say whether they are needed', () => {
    Object.entries(FORMS).forEach(([id, f]) => {
      expect(f.title).toBeTruthy();
      expect(f.fields.length).toBeGreaterThan(0);
      f.fields.forEach((x) => {
        expect([id, Boolean(x.label)]).toEqual([id, true]);
        expect([id, x.label, [true, false, 'new'].includes(x.required)]).toEqual([id, x.label, true]);
      });
    });
  });

  test('CRUD tables only use the four actions', () => {
    allEntries().forEach(([id, e]) => {
      if (!e.crud) return;
      Object.keys(e.crud).forEach((k) => expect([id, ['create', 'read', 'update', 'delete'].includes(k)]).toEqual([id, true]));
    });
  });

  test('every "Show me" points at a button that is marked on its page', () => {
    const found = sourceTargets();
    const wanted = new Set();
    Object.values(FORMS).forEach((f) => f.show && wanted.add(f.show));
    allEntries().forEach(([, e]) => Object.values(e.crud || {}).flat().forEach((i) => i?.show && wanted.add(i.show)));
    allEntries().forEach(([, e]) => (e.tasks || []).forEach((i) => i?.show && wanted.add(i.show)));
    expect(wanted.size).toBeGreaterThan(15);
    wanted.forEach((id) => expect([id, found.has(id)]).toEqual([id, true]));
  });
});

describe('help panel', () => {
  const mount = (path, element, user = null) => {
    useAuth.mockReturnValue({ user, isAuthenticated: Boolean(user) });
    return render(
      <MemoryRouter initialEntries={[path]}>
        <HelpProvider>
          <HelpButton />
          <Routes>
            <Route path="*" element={element || <p>page</p>} />
          </Routes>
        </HelpProvider>
      </MemoryRouter>,
    );
  };
  const panel = () => screen.getByRole('dialog', { name: 'Help & guide' });

  test('the header button opens help for the page and its sub-tab, for the role', () => {
    mount(`${ORG}/employees/shifts`, null, { role: { name: 'org_admin' }, organization_id: 'org-1' });
    fireEvent.click(screen.getByRole('button', { name: 'Help for this page' }));
    const p = within(panel());
    expect(p.getByText('For Organization admin')).toBeInTheDocument();
    expect(p.getByRole('heading', { name: 'Shifts' })).toBeInTheDocument();
    // In the section block, and again in the list of the page's sections
    expect(p.getAllByText('Working hours, overtime rules and holidays.')).toHaveLength(2);
    expect(p.getByText('Sections of Employees')).toBeInTheDocument();
    fireEvent.keyDown(window, { key: 'Escape' });
    expect(screen.queryByRole('dialog')).toBeNull();
  });

  test('F1 opens help on public pages too', () => {
    mount('/');
    fireEvent.keyDown(window, { key: 'F1' });
    expect(within(panel()).getByText('For Not signed in')).toBeInTheDocument();
    expect(within(panel()).getByRole('heading', { name: 'Home page' })).toBeInTheDocument();
  });

  test('"?" does not open help while typing', () => {
    mount('/', <input aria-label="name" />);
    fireEvent.keyDown(screen.getByLabelText('name'), { key: '?' });
    expect(screen.queryByRole('dialog')).toBeNull();
  });

  test('a page tab reported with useHelpPage, and switching it from the guide', () => {
    const Page = () => {
      const [tab, setTab] = useState('general');
      useHelpPage({ topic: 'account.settings', section: tab, goSection: setTab });
      return <p>tab: {tab}</p>;
    };
    mount('/settings', <Page />, { role: { name: 'employee' } });
    fireEvent.click(screen.getByRole('button', { name: 'Help for this page' }));
    expect(within(panel()).getByRole('heading', { name: 'General' })).toBeInTheDocument();
    fireEvent.click(within(panel()).getByRole('button', { name: /Open Security/ }));
    expect(screen.getByText('tab: security')).toBeInTheDocument();
    expect(screen.queryByRole('dialog')).toBeNull();
  });

  test('what is selected comes first, with role-only actions filtered', () => {
    const Page = ({ count }) => {
      useHelpFocus('alerts.selection', count > 0, { count });
      return <p>alerts</p>;
    };
    const { rerender } = mount(`${ORG}/alerts`, <Page count={3} />, { role: { name: 'security' } });
    fireEvent.keyDown(window, { key: 'F1' });
    const p = within(panel());
    expect(p.getByText('Right now')).toBeInTheDocument();
    expect(p.getByRole('heading', { name: '3 alerts selected' })).toBeInTheDocument();
    expect(p.queryByText(/^Delete photos/)).toBeNull();

    // Unticking everything takes the note away while the panel is open
    act(() => {
      rerender(
        <MemoryRouter initialEntries={[`${ORG}/alerts`]}>
          <HelpProvider>
            <HelpButton />
            <Routes><Route path="*" element={<Page count={0} />} /></Routes>
          </HelpProvider>
        </MemoryRouter>,
      );
    });
    expect(within(panel()).queryByText('Right now')).toBeNull();
  });

  test('a section shows its CRUD table, form guide and flowchart; Show me points at the button', () => {
    jest.useFakeTimers();
    try {
      const Page = () => <button type="button" data-help-target="employees.add">Add employee</button>;
      mount(`${ORG}/employees/list`, <Page />, { role: { name: 'org_admin' }, organization_id: 'org-1' });
      fireEvent.keyDown(window, { key: 'F1' });
      const p = within(panel());
      expect(p.getByText('Add, view, change, remove')).toBeInTheDocument();
      expect(p.getByText(`Form: ${FORMS.employee.title}`)).toBeInTheDocument();
      expect(p.getByText(`Flowchart: ${FLOWS.dailyAttendance.title}`)).toBeInTheDocument();
      expect(p.getAllByText(/^Required/).length).toBeGreaterThan(0);

      fireEvent.click(p.getAllByRole('button', { name: /Show me/ })[0]);
      expect(screen.queryByRole('dialog')).toBeNull();
      act(() => { jest.advanceTimersByTime(100); });
      expect(screen.getByRole('button', { name: 'Add employee' })).toHaveClass('ah-help-spotlight');
      act(() => { jest.advanceTimersByTime(3000); });
      expect(screen.getByRole('button', { name: 'Add employee' })).not.toHaveClass('ah-help-spotlight');
    } finally {
      jest.useRealTimers();
    }
  });

  test('no Show me for buttons that are not on the screen', () => {
    mount(`${ORG}/employees/list`, null, { role: { name: 'org_admin' }, organization_id: 'org-1' });
    fireEvent.keyDown(window, { key: 'F1' });
    expect(within(panel()).queryByRole('button', { name: /Show me/ })).toBeNull();
  });

  test('an open form comes first with its field guide, and Back returns to it', () => {
    const Page = () => {
      useHelpFocus('employees.form', true, { editing: false });
      return <p>form</p>;
    };
    mount(`${ORG}/employees/list`, <Page />, { role: { name: 'org_admin' }, organization_id: 'org-1' });
    fireEvent.keyDown(window, { key: 'F1' });
    const p = within(panel());
    const title = titleOf(FOCUS['employees.form'], { editing: false });
    expect(p.getByRole('heading', { name: title })).toBeInTheDocument();
    // Shown once, in the "Right now" card, not again in the section below
    expect(p.getAllByText(`Form: ${FORMS.employee.title}`)).toHaveLength(1);
    fireEvent.click(p.getByRole('button', { name: `Back to ${title}` }));
    expect(screen.queryByRole('dialog')).toBeNull();
  });

  test('search looks inside flowcharts and forms', () => {
    mount(`${ORG}/employees/list`, null, { role: { name: 'org_admin' }, organization_id: 'org-1' });
    fireEvent.keyDown(window, { key: 'F1' });
    fireEvent.change(within(panel()).getByRole('searchbox'), { target: { value: 'joining date' } });
    expect(within(panel()).queryByText(/^Nothing found/)).toBeNull();
  });

  test('browse lists only the pages the role can open, and search finds sections', () => {
    mount('/employee/dashboard', null, { role: { name: 'employee' }, organization_modules: { employee_attendance: true } });
    fireEvent.keyDown(window, { key: 'F1' });
    fireEvent.click(within(panel()).getByRole('button', { name: /Browse the full guide/ }));
    expect(within(panel()).getByText('My Leave Requests')).toBeInTheDocument();
    expect(within(panel()).queryByText('Platform dashboard')).toBeNull();
    expect(within(panel()).queryByText('Sign-in Accounts')).toBeNull();

    fireEvent.change(within(panel()).getByRole('searchbox'), { target: { value: 'correction' } });
    expect(within(panel()).getByText('Correction Requests')).toBeInTheDocument();
  });
});
