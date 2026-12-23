/**
 * The in-app user guide: one topic per page, its sections (tabs, sub-tabs,
 * views), and "focus" notes for things you select or open on a page.
 *
 * Topic shape:
 *   title, area, summary
 *   roles     who can open the page (omit = everyone, signed in or not)
 *   needs     (modules) => bool: only when the organization has these modules
 *   to        route of the page, or orgTab: the section of the organization page
 *   tasks     "What you can do here": strings or { text, roles }
 *   guides    step-by-step how-tos: { title, steps, roles }
 *   tips      short notes
 *   crud      { create, read, update, delete }: how to add, find, change and
 *             remove what the page manages (items like tasks; `show` = the
 *             data-help-target of the button, for "Show me")
 *   forms     field-by-field guides (helpForms.js)
 *   flows     flowcharts (helpFlows.js)
 *   sections  { id: { title, summary, tasks, guides, tips, crud, forms, flows, to, ref } };
 *             ref = show another topic's guide here (the gate reuses the
 *             organization's Vehicles and Visitors sections)
 *
 * Keep the words plain, and the same as the labels on screen.
 */
import { hasAlerts, hasEmployeeDirectory, hasPeopleModule, usesCameras } from '../../utils/modules';
import { FORMS } from './helpForms';
import { FLOWS } from './helpFlows';

export const ROLE_LABELS = {
  guest: 'Not signed in',
  super_admin: 'Super admin',
  org_admin: 'Organization admin',
  manager: 'Manager',
  security: 'Security / gate',
  employee: 'Employee',
};

const ADMINS = ['super_admin', 'org_admin'];
const SIGNED_IN = ['super_admin', 'org_admin', 'manager', 'security', 'employee'];
const REVIEWERS = ['super_admin', 'org_admin', 'manager', 'security'];

export const AREAS = [
  { id: 'public', label: 'AccessHub' },
  { id: 'platform', label: 'Platform (super admin)' },
  { id: 'organization', label: 'Organization page' },
  { id: 'gate', label: 'Gate & vehicles' },
  { id: 'team', label: 'Team (managers)' },
  { id: 'me', label: 'My work' },
  { id: 'account', label: 'Your account' },
];

// Sections that appear on more than one page
const ONBOARDING_SECTION = {
  title: 'Onboarding',
  summary: 'Invite new staff to fill in their own details and face photos.',
  flows: [FLOWS.onboarding],
  forms: [FORMS.onboardingInvite],
  crud: {
    create: [{ text: 'Invite an employee: job details, then Create link.', show: 'onboarding.invite' }],
    read: ['The list shows each invitation with its status and next step; search by name or filter by status.'],
    update: ['Open a submission to Approve employee or Request a correction.', 'Issue a new link if one expired or got locked.'],
    delete: ['Revoke an invitation that should not be used.'],
  },
  tasks: [
    'Create an invitation: name, email, department, job and shift. Copy the link and send it.',
    'Follow each person: Invited, In progress, Submitted, Needs changes, Approved.',
    'Review a submission: approve it to create the employee, or send back a section or file to fix.',
    'Issue a new link if one expired or got locked.',
  ],
};

const EVENT_CHECKIN_SECTION = {
  title: 'Check-in',
  summary: 'Scan passes at the entrance.',
  tasks: [
    'Scan a pass with the camera, or type the registration number and select Find.',
    'Tick who has arrived: each person on a group pass can be checked in.',
    'See how many checked in today.',
  ],
  tips: ['Handheld scanners type straight into the box.'],
};

export const TOPICS = {
  /* ─────────────────────────── Public pages ─────────────────────────── */
  landing: {
    title: 'Home page',
    area: 'public',
    to: '/',
    summary: 'What AccessHub does, who uses it, and how to get in touch or sign in.',
    tasks: [
      'Read about the modules: employee attendance, visitors, entry log & alerts, vehicle number plates and events.',
      'See how the platform works and which teams and industries use it.',
      'Find quick answers in the FAQ.',
      'Send a message from the contact form to ask for a demo or a price.',
      { text: 'Browse upcoming public events and register for one, no account needed.' },
      { text: 'Sign in to your workspace with the username or email your administrator gave you.', roles: ['guest'] },
      { text: 'Open dashboard takes you straight back to your workspace.', roles: SIGNED_IN },
    ],
    sections: {
      modules: { title: 'Modules', anchor: 'modules', summary: 'The five modules an organization can switch on, in any combination.' },
      platform: { title: 'Platform', anchor: 'platform', summary: 'Cameras, face recognition and live alerts working together.' },
      teams: { title: "Who it's for", anchor: 'teams', summary: 'What admins, managers, gate staff and employees each get.' },
      industries: { title: 'Industries', anchor: 'industries', summary: 'Offices, schools, factories, apartments and more.' },
      faq: { title: 'FAQ', anchor: 'faq', summary: 'Common questions about setup, privacy and cameras.' },
      contact: { title: 'Contact', anchor: 'contact', summary: 'Ask for a demo, a quote or help.' },
    },
    guides: [
      {
        title: 'Sign in for the first time',
        roles: ['guest'],
        steps: [
          'Select Sign in (top right).',
          'Type the username or email and the password your administrator gave you.',
          'You land on your own workspace: what you see depends on your role.',
          'If the password was temporary, change it in Settings → Security.',
        ],
      },
      {
        title: 'Register for an event',
        steps: [
          'Select Events in the menu, or scroll to Upcoming events.',
          'Open the event and select Register.',
          'Fill in the people and pay if the event asks for it.',
          'Save your pass: it is shown on screen and is not emailed.',
        ],
      },
    ],
  },

  'auth.login': {
    title: 'Sign in',
    area: 'public',
    roles: ['guest'],
    to: '/login',
    summary: 'Sign in to your AccessHub workspace.',
    forms: [FORMS.login],
    flows: [FLOWS.signIn],
    tasks: [
      'Sign in with your username or your email, and your password.',
      'Tick Keep me signed in on your own computer only.',
      'Use Forgot password? if you can’t get in.',
    ],
    tips: [
      'Accounts are created by your organization admin. There is no self sign-up.',
      'After signing in you go to the page for your role: admins to their organization, managers to the team dashboard, gate staff to the gate, employees to their dashboard.',
    ],
  },

  'auth.forgot': {
    title: 'Forgot password',
    area: 'public',
    roles: ['guest'],
    to: '/forgot-password',
    summary: 'Get back into your account.',
    flows: [FLOWS.signIn],
    tasks: [
      'Enter your work email to see who can reset your password.',
      'Your organization admin can set a new password for you in Sign-in Accounts.',
      'Select Back to sign in to try again.',
    ],
  },

  'auth.unauthorized': {
    title: 'No access',
    area: 'public',
    summary: 'Your role can’t open the page you tried to reach.',
    tasks: [
      'Go back to your dashboard from the logo at the top left.',
      'Ask your organization admin if you need more access: they choose the role of each sign-in account.',
    ],
  },

  'public.events': {
    title: 'Find an event',
    area: 'public',
    to: '/events',
    summary: 'Upcoming public events from every organization, open for registration.',
    tasks: [
      'Search by event, venue or organizer.',
      'Filter: All upcoming, Happening now, This week or This month.',
      'Open an event to read about it and register.',
    ],
    tips: ['Unlisted events don’t appear here: you need the link the organizer shared.'],
  },

  'public.event': {
    title: 'Event page',
    area: 'public',
    summary: 'Read about the event and register yourself, your group or your company.',
    forms: [FORMS.registration],
    flows: [FLOWS.attendeeRegistration],
    tasks: [
      'Read the date, venue, entry instructions and places left.',
      'Choose a registration type and add each person: everyone needs a phone number or an email.',
      'Pay by UPI or online when the registration type has a price.',
      'Add the event to your calendar or share its link.',
    ],
    guides: [
      {
        title: 'Register and get your pass',
        steps: [
          'Select Register now.',
          'Pick the registration type (for example individual, group or company).',
          'Add the people. Use Add person for each extra person.',
          'If there is a price, pay with UPI or online and keep the payment reference.',
          'Your pass opens on screen. Save or download it: nothing is emailed.',
        ],
      },
    ],
    tips: [
      'Needs organiser approval means your pass is ready only once the organizer approves you.',
      'For UPI payments the organizer confirms the payment, so the pass may take a little while.',
    ],
  },

  'public.pass': {
    title: 'Your event pass',
    area: 'public',
    summary: 'Your QR pass for the event entrance.',
    tasks: [
      'Show the QR code at the entrance: staff scan it to check you in.',
      'Download the pass to keep it offline.',
      'See its status: confirmed, waiting for approval or payment, or cancelled.',
      'Cancel my registration, if the organizer allows it, until the event starts.',
    ],
    tips: ['This page’s link is your pass: keep it private. The QR code alone can’t open it.'],
  },

  kiosk: {
    title: 'Self check-in kiosk',
    area: 'public',
    summary: 'A tablet at reception where visitors check themselves in.',
    flows: [FLOWS.visitorVisit],
    sections: {
      welcome: { title: 'Welcome', summary: 'Choose how to check in.', tasks: ['I have a pass: for guests who were invited and got a code.', 'Walk-in visitor: for guests registering on the spot.'] },
      fast_pass: { title: 'Fast pass check-in', summary: 'Check in with an invitation code.', tasks: ['Type your 6-digit invitation code, or the VP-XXXXXX code from your pass.', 'Check the host, purpose and floor shown, then confirm your check-in.'] },
      walk_in: { title: 'Walk-in registration', summary: 'Register your visit on the spot.', forms: [FORMS.kioskWalkIn], tasks: ['Enter your name and phone (email is optional).', 'Search for the person you are meeting and pick them.', 'Add the purpose of your visit and finish.'] },
      success: { title: 'Checked in', summary: 'You are checked in. Your host is told you arrived.', tasks: ['Select Done / Next Visitor, or wait: the screen resets by itself.'] },
    },
    tips: ['Staff set up the kiosk from the organization’s kiosk link. Visitors don’t need to sign in.'],
  },

  onboard: {
    title: 'Employee onboarding form',
    area: 'public',
    summary: 'New staff fill in their details and take their face photos from the invitation link.',
    flows: [FLOWS.onboarding],
    tasks: [
      'Open the invitation link; you may be asked for a code sent to your email.',
      'Fill in: personal information, contact & address, photo & documents, face capture, emergency contact, job details, then review & submit.',
      'Your progress is saved: you can come back to the same link.',
      'If HR asks for changes, the link opens on the part to fix.',
    ],
    tips: [
      'Face capture takes five views: front, left, right, up and down. Use good light and look at the camera.',
      'Files: JPG or PNG (documents can be PDF), up to 5 MB each.',
    ],
  },

  general: {
    title: 'AccessHub',
    area: 'public',
    summary: 'Help for this page is not written yet. The guide below covers every main page.',
    tasks: ['Use Browse the guide to find the page you need.', 'The logo at the top left always takes you back to your dashboard.'],
  },

  /* ─────────────────────────── Your account ─────────────────────────── */
  'account.profile': {
    title: 'Profile',
    area: 'account',
    roles: ['super_admin', 'manager', 'security', 'employee'],
    to: '/profile',
    summary: 'Your account details, role and permissions.',
    forms: [FORMS.profile],
    tasks: [
      'See your username, email, role and when you last signed in.',
      'Select Edit Profile to change your username or phone number, then Save Changes.',
      'Read Role & Permissions to see what your role can do.',
    ],
  },

  'account.settings': {
    title: 'Settings',
    area: 'account',
    roles: ['super_admin', 'manager', 'security', 'employee'],
    to: '/settings',
    summary: 'Your preferences and password.',
    sections: {
      general: { title: 'General', summary: 'Look and language.', tasks: ['Choose Light or Dark theme (also the moon/sun button in the header).', 'Choose your language.'] },
      notifications: { title: 'Notifications', summary: 'What you are told about.', tasks: ['Switch email and push notifications on or off.', 'Choose attendance alerts and leave updates.'] },
      privacy: { title: 'Privacy', summary: 'Who sees your information.', tasks: ['Choose whether your profile is public.', 'Choose who can see your attendance.'] },
      security: {
        title: 'Security',
        summary: 'Change your password.',
        forms: [FORMS.password],
        flows: [FLOWS.signIn],
        tasks: ['Enter your current password, then the new one twice, and save.'],
        tips: ['Change a temporary password from your admin the first time you sign in.'],
      },
    },
  },

  'account.notifications': {
    title: 'Notifications (bell)',
    area: 'account',
    roles: SIGNED_IN,
    summary: 'The bell at the top right lists new alerts and updates.',
    tasks: [
      'Select the bell to see your latest notifications; a number shows how many are unread.',
      'Select a notification to open it where it happened (an alert opens in the Alerts panel).',
      'Mark all read to clear the count.',
      { text: 'Turn on desktop alerts to get security alerts on this computer even when AccessHub is closed.', roles: ADMINS },
    ],
    tips: [{ text: 'Desktop alerts need the app opened over HTTPS (or on localhost), and your browser asks you to allow them.', roles: ADMINS }],
  },

  /* ─────────────────────────── Platform (super admin) ─────────────────────────── */
  'sa.dashboard': {
    title: 'Platform dashboard',
    area: 'platform',
    roles: ['super_admin'],
    to: '/super-admin/dashboard',
    summary: 'Every organization on the platform at a glance.',
    tasks: [
      'See totals: organizations, employees, visitors and cameras.',
      'Check platform health: recognition, presence events, unknown faces and camera use.',
      'See which modules organizations use.',
      'Go to Organizations to open or set up an organization.',
    ],
  },

  'sa.organizations': {
    title: 'Organizations',
    area: 'platform',
    roles: ['super_admin'],
    to: '/super-admin/organizations',
    summary: 'All organizations: open one, add a new one, or change one.',
    flows: [FLOWS.orgSetup],
    forms: [FORMS.organization],
    crud: {
      create: [{ text: 'Add Organization: a 5-step form (basics, contact, hours, plan & modules, admin login).', show: 'organizations.add' }],
      read: ['Search, filter by Active or Inactive, and Open an organization to see everything in it.'],
      update: ['Edit changes details, hours, modules and the admin login.', 'Turn off pauses access, cameras and alerts; Turn on brings it back. Settings are kept.'],
      delete: ['Remove deletes the organization from the list. Prefer Turn off if they may come back.'],
    },
    tasks: [
      'Search and filter organizations by Active or Inactive.',
      'Open an organization to manage its people, cameras and alerts.',
      'Add Organization to set up a new customer.',
      'Edit or Remove an organization from its actions.',
    ],
    guides: [
      {
        title: 'Set up a new organization',
        steps: [
          'Select Add Organization.',
          'Basics: name, code and type (office, school, apartment, home...).',
          'Contact: email, phone, address and website.',
          'Working hours: open days, opening and closing time, time zone.',
          'Plan & modules: switch on the modules this organization paid for.',
          'Admin login: username and email of their admin. A temporary password is shown once: pass it on.',
          'Open the new organization and follow Getting started on its Home.',
        ],
      },
    ],
  },

  'sa.orgForm': {
    title: 'Organization form',
    area: 'platform',
    roles: ['super_admin'],
    summary: 'Create an organization or change its details, plan and admin login.',
    forms: [FORMS.organization],
    sections: {
      basic: { title: 'Basics', summary: 'Name, code and type of organization.', tasks: ['The code is short and unique, for example ACME01.', 'The type helps suggest sensible defaults.'] },
      contact: { title: 'Contact', summary: 'How to reach the organization.' },
      hours: { title: 'Working hours', summary: 'Open days, opening and closing times, time zone.', tasks: ['Pick Mon–Fri, Mon–Sat or Every day, or choose days one by one.'] },
      plan: {
        title: 'Plan & modules',
        summary: 'Which modules this organization can use.',
        tasks: [
          'Employee Management: attendance, shifts, leaves, reports.',
          'Visitor Management: check-in, passes, kiosk.',
          'Access Control: unknown-person alerts, entry log, who’s here now.',
          'License Plate Recognition: vehicle log at the gates.',
          'Event Management: events, registration and QR check-in.',
        ],
        tips: ['Pages for modules that are off are hidden from the organization’s menu.'],
      },
      admin: {
        title: 'Admin login',
        summary: 'The organization admin’s sign-in.',
        tasks: ['Create a temporary password (shown once) or set one now.', 'When editing, keep the current password unless they lost it.'],
      },
    },
    tasks: ['Use Next and Back to move between the steps, then save.', 'Cancel leaves without saving.'],
  },

  'sa.records': {
    title: 'Platform records',
    area: 'platform',
    roles: ['super_admin'],
    summary: 'Lists across every organization, for checks and support.',
    sections: {
      employees: { title: 'Employees', to: '/super-admin/employees', summary: 'Every employee on the platform.', tasks: ['Search and filter, open an employee to see details.'] },
      cameras: { title: 'Cameras', to: '/super-admin/cameras', summary: 'Every camera and whether it is working.' },
      'presence-events': { title: 'Presence events', to: '/super-admin/presence-events', summary: 'Each time a camera saw someone.' },
      'face-embeddings': { title: 'Face records', to: '/super-admin/face-embeddings', summary: 'Enrolled faces and their quality.' },
      anomalies: { title: 'Anomalies', to: '/super-admin/anomalies', summary: 'Unusual events the system flagged.' },
      visitors: { title: 'Visitors', to: '/super-admin/visitors', summary: 'Every visitor on the platform.' },
    },
    tips: ['To change anything, open the organization the record belongs to.'],
  },

  /* ─────────────────────────── Organization page ─────────────────────────── */
  'org.info': {
    title: 'Home',
    area: 'organization',
    roles: ADMINS,
    orgTab: 'info',
    summary: 'Today at a glance, and what needs your attention.',
    flows: [FLOWS.orgSetup, FLOWS.recognition],
    tasks: [
      'Today at a Glance: employees at work, visitors inside, alerts to review and cameras working. Select a number to open it.',
      'The dot and label next to the title sum it up: green is all good, amber means something to check, red means alerts to review.',
      'Refresh loads the latest numbers. Who’s Here Now opens the live list of everyone inside.',
      'Needs Your Attention, under the numbers, lists what to fix, like a camera that stopped working.',
      'Get Started: a short checklist to set the organization up, in order.',
      'Trends: how attendance and visits changed over time.',
      'What’s switched on for you: the modules this organization has.',
      { text: 'Edit (top right) changes the name, contact details, working hours and modules; Turn off pauses the organization.', roles: ['super_admin'] },
    ],
  },

  'org.onsite': {
    title: "Who's Here Now",
    area: 'organization',
    roles: ['super_admin', 'org_admin', 'security'],
    orgTab: 'onsite',
    needs: hasPeopleModule,
    summary: 'Everyone currently inside, live: employees, visitors and vehicles.',
    flows: [FLOWS.evacuation],
    tasks: [
      'See the head count: total on site, employees, active visitors and vehicles.',
      'Search by name, code or pass.',
      'Print the roster, or download the evacuation roll call (CSV) in an emergency.',
      'Refresh to update straight away (it also updates by itself).',
    ],
    tips: ['Someone stays on the list until a camera or the gate records them leaving.'],
  },

  'org.access': {
    title: 'Entry Log',
    area: 'organization',
    roles: ADMINS,
    orgTab: 'access',
    needs: hasPeopleModule,
    summary: 'Everyone who came in, went out, or was seen by a camera, with the photo.',
    flows: [FLOWS.recognition],
    sections: {
      floorLogs: {
        title: 'All Activity',
        summary: 'Every entry, exit and camera sighting.',
        tasks: [
          'Filter by people (employee, visitor, unknown), by what happened (came in, left, seen inside) and by access.',
          'Pick Today, This week, This month, All time, or your own dates.',
          'Search by name, code or phone.',
          'Open a row to see the photo the camera took.',
        ],
      },
      unauthorized: {
        title: 'Unknown People',
        summary: 'People the cameras could not recognise, or who were not allowed in an area.',
        tasks: ['Open one to see the photo.', 'To name them or make them a visitor or employee, use the Alerts section.'],
      },
    },
  },

  'org.alerts': {
    title: 'Alerts',
    area: 'organization',
    roles: REVIEWERS,
    orgTab: 'alerts',
    needs: hasAlerts,
    summary: 'Review alerts, act on many at once, and name the unknown people cameras saw.',
    flows: [FLOWS.alertToPerson, FLOWS.recognition],
    forms: [FORMS.identify],
    crud: {
      create: ['Alerts are created by the cameras: unknown faces, zone and after-hours alerts, spoofs and blocked people.'],
      read: [{ text: 'To review, Reviewed and All; filter by category, severity, person type and dates; search; open one for the photo.', show: 'alerts.list' }],
      update: ['Review (one) or Mark reviewed (ticked ones).', 'Identify / Make Visitor / Make Employee / Link Existing to name the person.'],
      delete: [{ text: 'Delete photos of reviewed alerts (the history stays).', roles: ADMINS }, { text: 'Only admins can delete alert photos.', roles: ['manager', 'security'] }],
    },
    tasks: [
      'Switch between To review, Reviewed and All.',
      'Filter by category, severity, person type and dates, or search by name, code or phone.',
      'Choose the card view (photos) or the table view.',
      'Review marks an alert as handled. Identify names the person in it.',
      'Tick several alerts to act on them together.',
      { text: 'Delete photos removes the photos of reviewed alerts you selected (the history stays).', roles: ADMINS },
    ],
    guides: [
      {
        title: 'Turn an unknown face into a visitor or employee',
        steps: [
          'Tick the alerts that show the same person (or select Identify on one).',
          'Choose Make Visitor, Make Employee or Link Existing.',
          'Fill in the details. The alert photos become their face photos, so cameras recognise them next time.',
          'For a visitor, tick Check in as an active visitor immediately so the cameras stop raising unknown alerts.',
        ],
      },
      {
        title: 'Clear the queue quickly',
        steps: [
          'Stay on To review.',
          'Filter by category or severity to group similar alerts.',
          'Tick the ones you have checked, then Mark reviewed.',
        ],
      },
    ],
    tips: [
      'The Alerts button in the organization header opens a side panel, so you can review alerts from any section.',
      'Up to 12 photos are enrolled per person.',
    ],
  },

  'org.employees': {
    title: 'Employees',
    area: 'organization',
    roles: ADMINS,
    orgTab: 'employees',
    needs: hasEmployeeDirectory,
    summary: 'Your team, their attendance, departments and shifts.',
    sections: {
      list: {
        title: 'People',
        summary: 'The employee directory.',
        forms: [FORMS.employee],
        flows: [FLOWS.dailyAttendance],
        crud: {
          create: [{ text: 'Add employee (with a photo).', show: 'employees.add' }, 'Or invite them from Onboarding, or Make Employee from an alert.'],
          read: ['The list shows everyone with face status; search, and select an employee’s attendance to open their calendar.', 'Download the list.'],
          update: ['Edit (pencil) changes details and photo.', 'Currently working here: switch off when someone leaves.', 'Sign-in access (key) gives them a login.'],
          delete: ['Delete (bin) removes them after you confirm. To keep their history, switch them off instead.'],
        },
        tasks: [
          'Add employee with a clear, front-facing photo so cameras can recognise them.',
          'Edit details, switch an employee on or off, or delete them.',
          'Sign-in access gives an employee a login for the app.',
          'Download the list.',
          'Select an employee’s attendance to open their calendar.',
        ],
        guides: [
          {
            title: 'Add an employee',
            steps: [
              'Select Add employee.',
              'Enter the full name, phone, department, job title, work shift and joining date.',
              'Add a photo: face the camera, good light, no hat or sunglasses.',
              'Save. “Face not registered” means the photo couldn’t be used: try a sharper one.',
            ],
          },
        ],
      },
      onboarding: ONBOARDING_SECTION,
      logs: {
        title: 'Daily Attendance',
        summary: 'Who came in and when, day by day.',
        flows: [FLOWS.dailyAttendance],
        crud: {
          create: ['Records are made by cameras and Mark Attendance; employees ask for missing days with a correction request.'],
          read: ['Pick a date, filter, and View a record with its photos.'],
          update: ['Edit sets the check-in, check-out time and status; Save.'],
          delete: ['Delete removes a wrong record after you confirm.'],
        },
        tasks: ['Pick a date and filter by department or status.', 'View a record to see the photos; Edit to correct times; Delete a wrong record.'],
      },
      calendar: { title: 'Calendar', summary: 'One employee’s month at a glance.', tasks: ['Pick an employee and a month to see present, absent, late and leave days.'] },
      records: { title: 'Monthly Report', summary: 'Attendance totals per employee for a month.', tasks: ['Pick the month and download the report.'] },
      analytics: { title: 'Summary', summary: 'Attendance numbers and trends.', tasks: ['See attendance rates, late arrivals and hours over time.'] },
      departments: {
        title: 'Departments',
        summary: 'The teams employees belong to.',
        forms: [FORMS.department],
        crud: {
          create: [{ text: 'Create Department: name (code is optional).', show: 'departments.add' }],
          read: ['The list shows each department with its code and status.'],
          update: ['Edit (pencil), or switch Active off to stop using it.'],
          delete: ['Delete (bin) after you confirm.'],
        },
      },
      shifts: {
        title: 'Shifts',
        summary: 'Working hours, overtime rules and holidays.',
        forms: [FORMS.shift, FORMS.holiday],
        crud: {
          create: [{ text: 'Add Shift (Work Shifts tab).', show: 'shifts.add' }, { text: 'Add Holiday (Holiday Calendar tab).', show: 'holidays.add' }],
          read: ['Work Shifts lists timings, days and rules; Holiday Calendar lists holidays (filter by year).'],
          update: ['Edit Shift / Edit Holiday (pencil).'],
          delete: ['Delete Shift / Delete Holiday (bin).'],
        },
        tasks: [
          'Add Shift: timings, working days, grace time and overtime rules. Night shifts are supported.',
          'Add Holiday: public, optional or restricted; one-time or every year.',
          'Filter holidays by year; edit or delete shifts and holidays.',
        ],
      },
    },
  },

  'org.visitors': {
    title: 'Visitors',
    area: 'organization',
    roles: ['super_admin', 'org_admin', 'security'],
    orgTab: 'visitors',
    needs: (m) => Boolean(m?.visitor_management),
    summary: 'Check visitors in and out, and invite guests ahead of time.',
    flows: [FLOWS.visitorVisit, FLOWS.expectedVisitor],
    crud: {
      create: ['Check In a Visitor (walk-in), Add Expected Visitor (invite), the reception kiosk, or Make Visitor from an alert.'],
      read: ['Inside Now, Visitors List (with History) and Visit History; search and filter.'],
      update: ['Edit a visitor’s details and face photos; Check Out when they leave.'],
      delete: ['Visitors can’t be deleted: their visits stay in the history.'],
    },
    sections: {
      activeVisitors: { title: 'Inside Now', summary: 'Visitors who are on site right now.', tasks: ['See who each visitor is meeting and since when.', 'Check Out a visitor when they leave.'] },
      visitors: {
        title: 'Visitors List',
        summary: 'Everyone who has visited.',
        forms: [FORMS.visitorEdit],
        tasks: ['Search for a visitor.', 'Edit their details and face photos (face angles).', 'History shows each of their visits.'],
      },
      checkin: {
        title: 'Check In a Visitor',
        summary: 'Register a guest who has just arrived.',
        forms: [FORMS.visitorCheckIn],
        flows: [FLOWS.visitorVisit],
        guides: [
          {
            title: 'Check in a walk-in visitor',
            steps: [
              'Who is visiting? Name, mobile, email, gender and visitor type (guest, vendor, contractor...).',
              'Take the visitor’s photo, and the face angles if you can: cameras recognise them better.',
              'Who are they meeting? Host name and phone, purpose, and the place they may go.',
              'When are they visiting? The visit end is optional.',
              'Tick “This guest visits regularly” for daily vendors.',
              'Select Check In Visitor.',
            ],
          },
        ],
      },
      preRegistration: {
        title: 'Expected Visitors',
        summary: 'Invite guests ahead of time and give them a pass.',
        forms: [FORMS.expectedVisitor],
        flows: [FLOWS.expectedVisitor],
        crud: {
          create: [{ text: 'Add Expected Visitor.', show: 'visitors.expected.add' }],
          read: ['Search by name, phone, host or pass code; View QR pass.'],
          update: ['Generate Digital Pass; Check In when they arrive (scan or type the pass code).'],
          delete: ['Not needed: a visitor who never comes stays Not arrived yet.'],
        },
        tasks: [
          'Add Expected Visitor with the date, host and purpose.',
          'Generate Digital Pass, then copy, print or show its QR code.',
          'Check In an expected visitor when they arrive: the host is told.',
        ],
      },
      floorLogs: { title: 'Visit History', summary: 'Every visit, past and present.', tasks: ['Filter and search visits.', 'Open the full Entry Log for camera sightings.'] },
      overview: { title: 'Summary', summary: 'Visitor numbers and trends.' },
    },
    tips: ['Guests with a pass code can also check themselves in at the reception kiosk.'],
  },

  'org.lpr': {
    title: 'Vehicles',
    area: 'organization',
    roles: ['super_admin', 'org_admin', 'security'],
    orgTab: 'lpr',
    needs: (m) => Boolean(m?.lpr_integration),
    summary: 'Vehicles that came in or went out, read automatically from their number plates.',
    flows: [FLOWS.vehicleGate],
    crud: {
      create: ['Plates are read by the gate cameras; Add Vehicle by Hand for the ones they miss.'],
      read: ['Vehicle Log with search by plate and date; Summary for today’s numbers.'],
      update: ['Exit records that the vehicle left; Pass prints its gate pass.'],
      delete: ['Vehicle movements can’t be deleted.'],
    },
    sections: {
      logs: {
        title: 'Vehicle Log',
        summary: 'Every vehicle movement at the gates.',
        tasks: [
          'Search by vehicle number and date, then Apply Filters.',
          'Inside means the vehicle has not left yet; Overstay means it stayed too long.',
          'Exit records that a vehicle left. Pass prints its gate pass.',
          { text: 'Manual Entry / Inspection records a vehicle the camera missed.', show: 'lpr.manual' },
        ],
      },
      overview: { title: 'Summary', summary: 'Entries today, vehicle alerts, VIP movements and camera status.' },
      manualEntry: {
        title: 'Add Vehicle by Hand',
        summary: 'Record a vehicle at the gate yourself.',
        forms: [FORMS.vehicleManual],
        guides: [
          {
            title: 'Record a vehicle by hand',
            steps: [
              'Type the vehicle number.',
              'Add the driver’s details and the purpose.',
              'Take photos of the plate and vehicle with the webcam if needed.',
              'Tick the inspection checks (PUC, insurance) you verified.',
              'Save: you are told at once if the vehicle is blocked or authorized.',
            ],
          },
        ],
      },
    },
  },

  'org.events': {
    title: 'Events',
    area: 'organization',
    roles: ADMINS,
    orgTab: 'events',
    needs: (m) => Boolean(m?.event_management),
    summary: 'Events, registrations and QR check-in.',
    flows: [FLOWS.eventLifecycle],
    crud: {
      create: [{ text: 'New event (saved as a draft).', show: 'events.new' }],
      read: ['All events by status; open one for its overview, registrations and arrivals.'],
      update: ['Edit; Publish; Move back to draft; Cancel event.'],
      delete: ['Delete event (from the event’s menu) after you confirm.'],
    },
    sections: {
      list: {
        title: 'All events',
        summary: 'Your events: drafts, published and cancelled.',
        tasks: [
          'New event to create one.',
          'Copy link to share a published event.',
          'Check-in opens the scanner for an event.',
          'Pass branding: your logo and colours on passes.',
          'Payments: your UPI ID and GST, for paid registration types.',
        ],
      },
      new: {
        title: 'New event',
        summary: 'Create an event.',
        forms: [FORMS.event],
        guides: [
          {
            title: 'Create and publish an event',
            steps: [
              'Name, description, venue, dates and time zone.',
              'Who registers: add registration types (individual, group, company) with places, people per registration and price.',
              'Options: needs approval, attendees can cancel, entry instructions, access areas.',
              'Preview pass to check how passes look, then save.',
              'Open the event and select Publish to get the registration link.',
            ],
          },
        ],
        tips: ['Unlisted events are reachable only by their link; public ones also appear on the AccessHub events page.'],
      },
      overview: {
        title: 'Event overview',
        summary: 'Places, arrivals and the event’s status.',
        tasks: [
          'Publish a draft to open registration; Copy or Open its link.',
          'Edit the event, Open check-in on the day.',
          'See places by registration type and arrivals by day.',
          'From the menu: move back to draft, cancel or delete the event.',
          'Set up payments if a registration type has a price.',
        ],
      },
      registrations: {
        title: 'Registrations',
        summary: 'Everyone who registered, with payment and arrival.',
        crud: {
          create: ['Add registration: register someone yourself.'],
          read: ['Filter by type, payment and arrival; search; Export to Excel.'],
          update: ['Edit, Approve, Reject, Mark as paid, New pass link, New QR code.'],
          delete: ['Cancel a registration (it stays in the list as cancelled).'],
        },
        tasks: [
          'Filter by type, payment and arrival; search by name, company or number.',
          'Approve or Reject registrations that need approval.',
          'Mark as paid after checking a UPI payment, or Check with Razorpay for online ones.',
          'Add registration by hand; edit or cancel one.',
          'New pass link or New QR code if a pass was shared by mistake.',
          'Export to Excel; print tickets or A4 passes.',
        ],
      },
      edit: { title: 'Edit event', summary: 'Change the event details, registration types and options.', forms: [FORMS.event], tips: ['Changes show on the public page straight away.'] },
      'check-in': EVENT_CHECKIN_SECTION,
    },
  },

  'org.cameras': {
    title: 'Cameras',
    area: 'organization',
    roles: ADMINS,
    orgTab: 'cameras',
    needs: usesCameras,
    summary: 'Add cameras, their door lines and security zones, and check they are working.',
    flows: [FLOWS.recognition, FLOWS.doorLine, FLOWS.zoneSetup],
    forms: [FORMS.camera, FORMS.zone],
    crud: {
      create: [{ text: 'Add Camera.', show: 'cameras.add' }, { text: 'Doors: add a door and its line.', show: 'cameras.doors' }, { text: 'Zones & alerts: Add zone.', show: 'cameras.zones' }],
      read: ['The list shows each camera’s status; filter it, View live, or open Status and history.'],
      update: ['Edit (pencil), Reconnect, switch it on or off, or put it in a zone.'],
      delete: ['Delete (bin) after you confirm. Zones and doors have their own remove buttons.'],
    },
    tasks: [
      'Add Camera with its stream link and the area it watches.',
      'Filter: Working, Needs attention, Switched on/off, Entry, Exit, CCTV, with a door line, in a zone.',
      'View live, Status and history, Reconnect, Edit or Delete a camera.',
      'Doors: draw the line people cross, for attendance by direction.',
      'Crossings: check the door crossings the system was unsure about.',
      'Zones & alerts: red zones and restricted areas that raise alerts.',
    ],
    guides: [
      {
        title: 'Add a camera',
        steps: [
          'Select Add Camera.',
          'Network (IP) camera: paste its video stream link (rtsp://...). Or pick a USB camera plugged into a computer.',
          'Choose the area it watches (add areas first in Sites & Areas).',
          'What should this camera do? Entry camera, Exit camera, or General monitoring (CCTV).',
          'Save, then check it shows Working within a minute.',
        ],
      },
      {
        title: 'Set up a red zone or restricted area',
        steps: [
          'Select Zones & alerts.',
          'Add a red zone (nobody may be there) or a restricted area (only some people).',
          'Pick the cameras that watch the place, the hours, and who may be there.',
          'Choose how serious the alert is: info, warning or critical.',
        ],
      },
    ],
    tips: [
      'Entry and Exit cameras record attendance; others are for monitoring and the entry log.',
      'A camera that shows offline usually has a wrong stream link or a network problem.',
    ],
  },

  'org.locations': {
    title: 'Sites & Areas',
    area: 'organization',
    roles: ADMINS,
    orgTab: 'locations',
    summary: 'Gates, floors and rooms your cameras watch.',
    forms: [FORMS.location],
    crud: {
      create: [{ text: 'Add Location.', show: 'locations.add' }],
      read: ['Filter by status and type (entry, exit, both).'],
      update: ['Edit (pencil), or switch it off.'],
      delete: ['Delete (bin). Move its cameras to another place first.'],
    },
    tasks: [
      'Add Location: name, building, floor, area and type (entry point, exit point, or both).',
      'Filter by status and type; edit or delete a location.',
      'Map position is optional.',
    ],
    tips: [
      'Add sites first: cameras and visits are linked to them.',
      'Use clear names like “Main Gate · Ground Floor” so alerts say exactly where.',
    ],
  },

  'org.accounts': {
    title: 'Sign-in Accounts',
    area: 'organization',
    roles: ADMINS,
    orgTab: 'accounts',
    summary: 'Usernames, passwords and roles of everyone who can sign in.',
    forms: [FORMS.account],
    flows: [FLOWS.signIn],
    crud: {
      create: [{ text: 'Add account.', show: 'accounts.add' }],
      read: ['Search accounts; see role, linked employee, status and last sign-in.'],
      update: ['Manage: username, email, role, a new password, or Can sign in.'],
      delete: ['Accounts aren’t deleted: switch off Can sign in to block one.'],
    },
    tasks: [
      'Create an account: username, email and role.',
      'Roles: Organization admin (everything), Manager (team attendance, leave approvals, reports), Team lead, Security / gate (vehicles and visitors only), Employee (own attendance, leaves and profile).',
      'The Employee column shows whose account it is. To give an employee their own login, use Employees → Sign-in access.',
      'Manage changes the username, email or role, sets a new password, or blocks sign-in.',
    ],
    guides: [
      {
        title: 'Give someone a login',
        steps: [
          'Select Add account.',
          'Type a username (letters, digits, dot, dash or underscore) and their email.',
          'Choose the role.',
          'Choose Create a temporary password, then Create account: the password is shown once, for you to pass on.',
          'They sign in with the username or email and change the password in Settings.',
        ],
      },
    ],
  },

  /* Older organization-admin pages, still reachable from the org admin dashboard */
  'orgadmin.dashboard': {
    title: 'Organization dashboard',
    area: 'organization',
    roles: ADMINS,
    to: '/org-admin/dashboard',
    summary: 'Totals for your organization and quick links.',
    tasks: [
      'See employees, present today, departments, cameras and pending leave requests.',
      'Use Quick Actions to add an employee, manage departments, view reports or open vehicle access.',
    ],
    tips: ['Your organization page (the Organization menu) has the same tools with more options.'],
  },

  'orgadmin.pages': {
    title: 'Organization admin pages',
    area: 'organization',
    roles: ADMINS,
    summary: 'Single-purpose pages for your organization.',
    sections: {
      employees: { title: 'Employees', to: '/org-admin/employees', summary: 'Your employee list.' },
      'employees/create': { title: 'Add employee', to: '/org-admin/employees/create', summary: 'Add an employee with a photo.' },
      visitors: { title: 'Visitors', to: '/org-admin/visitors', summary: 'Your visitors.' },
      analytics: { title: 'Analytics', to: '/org-admin/analytics', summary: 'Attendance and visit numbers.' },
      departments: { title: 'Departments', to: '/org-admin/departments', summary: 'Your teams.' },
      attendance: { title: 'Attendance', to: '/org-admin/attendance', summary: 'Attendance records.' },
      leaves: { title: 'Leaves', to: '/org-admin/leaves', summary: 'Leave requests to approve.' },
      cameras: { title: 'Cameras', to: '/org-admin/cameras', summary: 'Your cameras.' },
      locations: { title: 'Locations', to: '/org-admin/locations', summary: 'Your sites and areas.' },
    },
    tips: ['The organization page (Organization in the menu) has the same tools with more options.'],
  },

  /* ─────────────────────────── Gate & vehicles ─────────────────────────── */
  'security.gate': {
    title: 'Gate',
    area: 'gate',
    roles: ['security', 'org_admin', 'super_admin'],
    to: '/security/gate',
    summary: 'Your gate workstation: who is on site, vehicles and visitors.',
    flows: [FLOWS.vehicleGate, FLOWS.visitorVisit],
    sections: {
      onsite: { title: 'Who Is On Site', ref: 'org.onsite' },
      vehicles: { title: 'Vehicles', ref: 'org.lpr' },
      visitors: { title: 'Visitors', ref: 'org.visitors' },
    },
    tips: ['Gate staff can add records but not remove list entries or see employee data.'],
  },

  'security.events': {
    title: 'Event check-in',
    area: 'gate',
    roles: ['security', 'org_admin'],
    to: '/security/events',
    needs: (m) => Boolean(m?.event_management),
    summary: 'Check attendees in at the entrance of an event.',
    flows: [FLOWS.eventLifecycle],
    sections: {
      choose: { title: 'Choose an event', summary: 'Events that are on now or coming up.', tasks: ['Pick the event you are checking people in for.'] },
      scan: { ...EVENT_CHECKIN_SECTION, title: 'Scan passes' },
    },
  },

  'lpr.dashboard': {
    title: 'Vehicle access',
    area: 'gate',
    roles: ['security', 'org_admin', 'super_admin'],
    to: '/org-admin/lpr/dashboard',
    needs: (m) => Boolean(m?.lpr_integration),
    summary: 'Number plate register, vehicles on site and gate alerts.',
    flows: [FLOWS.vehicleGate],
    tasks: [
      'See vehicles on site now, overstaying ones (8h+) and block-list hits today.',
      'Record vehicle entry for a vehicle at the gate.',
      'Mark exit when a vehicle leaves.',
      'Recent activity updates every 30 seconds; Full register lists everything.',
    ],
  },

  'lpr.search': {
    title: 'Plate search',
    area: 'gate',
    roles: ['security', 'org_admin', 'super_admin'],
    to: '/org-admin/lpr/search',
    needs: (m) => Boolean(m?.lpr_integration),
    summary: 'Find a vehicle’s visits by its number plate.',
    tasks: ['Type a plate: partial plates work too.', 'See each visit with gate, entry and exit time, driver and time on site.'],
  },

  'lpr.alerts': {
    title: 'Vehicle alerts',
    area: 'gate',
    roles: ['security', 'org_admin', 'super_admin'],
    to: '/org-admin/lpr/alerts',
    needs: (m) => Boolean(m?.lpr_integration),
    summary: 'Blocked and authorized vehicles, and block-list hits.',
    forms: [FORMS.vehicleBlock, FORMS.vehicleAllow],
    flows: [FLOWS.vehicleGate],
    crud: {
      create: [{ text: 'Block a vehicle.', show: 'lpr.block' }, { text: 'Authorize a vehicle.', show: 'lpr.allow' }],
      read: ['Blocked vehicles, Authorized vehicles, and Block-list hits (Live).'],
      update: ['To change an entry, remove it and add it again.'],
      delete: [{ text: 'Remove a vehicle from a list.', roles: ADMINS }, { text: 'Removing needs an admin.', roles: ['security'] }],
    },
    tasks: [
      'Block a vehicle: add it to the block list with the reason, severity and reference / FIR number. The gate is alerted when it is seen.',
      'Authorize a vehicle: add it to the allow list (VIP / priority access) with owner and department.',
      'See block-list hits as they happen (Live).',
      { text: 'Remove a vehicle from a list.', roles: ADMINS },
    ],
  },

  /* ─────────────────────────── Team (managers) ─────────────────────────── */
  'manager.dashboard': {
    title: 'Team dashboard',
    area: 'team',
    roles: ['manager', 'org_admin', 'super_admin'],
    to: '/manager/dashboard',
    needs: (m) => Boolean(m?.employee_attendance),
    summary: 'Your team today: who is in, who is late, and what needs approval.',
    tasks: [
      'See team members, present today, late arrivals and average work hours.',
      'Pending leaves shows requests waiting for you.',
      'Quick Actions take you to your team, leave approvals and reports.',
      'Recent activities and team analysis show patterns worth a look.',
    ],
  },

  'manager.team': {
    title: 'My Team',
    area: 'team',
    roles: ['manager', 'org_admin', 'super_admin'],
    to: '/manager/team',
    needs: (m) => Boolean(m?.employee_attendance),
    summary: 'Your team members, cameras and locations.',
    sections: {
      team: { title: 'Team', summary: 'Everyone in your team.', tasks: ['Search and filter by status: present, absent, on leave.', 'View Details for contact info and emergency contact.'] },
      onboarding: ONBOARDING_SECTION,
      cameras: { title: 'Cameras', summary: 'Camera status for your organization.' },
      locations: { title: 'Locations', summary: 'Your organization’s sites and areas.' },
    },
  },

  'manager.leaves': {
    title: 'Leaves & approvals',
    area: 'team',
    roles: ['manager', 'org_admin', 'super_admin'],
    to: '/manager/leaves',
    needs: (m) => Boolean(m?.employee_attendance),
    summary: 'Review your team’s leave requests and attendance corrections.',
    flows: [FLOWS.leave, FLOWS.correction],
    crud: {
      create: ['Employees create the requests; you review them.'],
      read: ['Filter by status, search, and open a request for its details.'],
      update: ['Approve or reject.'],
      delete: ['Requests are kept for the record.'],
    },
    sections: {
      leaves: {
        title: 'Leave requests',
        summary: 'Leave your team asked for.',
        tasks: ['Filter by status: pending, approved, rejected.', 'Open a request to see dates, reason and handover notes.', 'Approve or reject it.'],
      },
      attendance_corrections: {
        title: 'Attendance Corrections',
        summary: 'Requests to fix a day’s attendance.',
        tasks: ['See time corrections, missed punches and status corrections.', 'Approve to update the attendance record, or reject.'],
      },
    },
  },

  'manager.reports': {
    title: 'Team reports',
    area: 'team',
    roles: ['manager', 'org_admin', 'super_admin'],
    to: '/manager/reports',
    needs: (m) => Boolean(m?.employee_attendance),
    summary: 'Attendance, payroll, task time and leave reports for your team.',
    tasks: ['Pick the report type, the date range and the department.', 'Export CSV or Excel (.xlsx).'],
    sections: {
      attendance: { title: 'Attendance Report', summary: 'Present, absent, late and half days, and hours per employee.' },
      payroll: { title: 'Monthly Payroll Report', summary: 'Payable days, paid leave and overtime per employee.' },
      performance: { title: 'Task Time Report', summary: 'Time spent on tasks.' },
      leaves: { title: 'Leave Report', summary: 'Leave by type, and approved, pending and rejected requests.' },
    },
  },

  /* ─────────────────────────── My work (employees) ─────────────────────────── */
  'employee.dashboard': {
    title: 'My dashboard',
    area: 'me',
    roles: ['employee', 'manager', 'org_admin', 'super_admin'],
    to: '/employee/dashboard',
    needs: (m) => Boolean(m?.employee_attendance),
    summary: 'Your attendance and leave at a glance.',
    flows: [FLOWS.dailyAttendance],
    tasks: [
      'See present days and hours this month, and leave left.',
      'Quick Actions: mark attendance, view attendance, apply for leave, my profile.',
    ],
  },

  'employee.attendance': {
    title: 'My Attendance',
    area: 'me',
    roles: ['employee', 'manager', 'org_admin', 'super_admin'],
    to: '/employee/attendance',
    needs: (m) => Boolean(m?.employee_attendance),
    summary: 'Your attendance history and totals.',
    flows: [FLOWS.dailyAttendance, FLOWS.correction],
    tasks: ['Pick the last 7, 30, 60 or 90 days.', 'See total, present and absent days, attendance rate and hours.', 'Export your attendance.'],
    sections: {
      list: { title: 'List view', summary: 'Each day with check-in, check-out, break and duration.', tasks: ['Request a correction for a day that looks wrong.'] },
      calendar: { title: 'Calendar view', summary: 'Your month at a glance.' },
      corrections: {
        title: 'Correction Requests',
        summary: 'Your requests to fix attendance, and their status.',
        forms: [FORMS.correction],
        flows: [FLOWS.correction],
        guides: [
          {
            title: 'Fix a wrong or missing day',
            steps: [
              'Choose the day and the type: time correction, missed punch / manual entry, or status correction.',
              'Enter the right times and a reason.',
              'Send it: your manager approves or rejects it.',
            ],
          },
        ],
      },
    },
  },

  'employee.mark': {
    title: 'Mark Attendance',
    area: 'me',
    roles: ['employee', 'manager', 'org_admin', 'super_admin'],
    to: '/employee/mark-attendance',
    needs: (m) => Boolean(m?.employee_attendance),
    summary: 'Check in or out with your face.',
    flows: [FLOWS.dailyAttendance],
    tasks: ['Allow the camera, keep your face inside the frame, then Check In or Check Out.', 'Retry Camera if the picture doesn’t show.'],
    tips: ['Good light and no sunglasses help the match.'],
  },

  'employee.leaves': {
    title: 'My Leave Requests',
    area: 'me',
    roles: ['employee', 'manager', 'org_admin', 'super_admin'],
    to: '/employee/leaves',
    needs: (m) => Boolean(m?.employee_attendance),
    summary: 'Apply for leave and follow your requests.',
    forms: [FORMS.leave],
    flows: [FLOWS.leave],
    crud: {
      create: [{ text: 'Apply for Leave.', show: 'leave.apply' }],
      read: ['See every request and its status; filter by status.'],
      update: ['A sent request can’t be edited: delete it and apply again while it is pending.'],
      delete: ['Delete Request (bin) while it is still pending.'],
    },
    tasks: [
      'See your annual and sick leave balance.',
      'Apply for Leave: leave type, period (full or half day), dates and reason, then Submit Request.',
      'Filter by status; delete a request that is still pending.',
    ],
  },

  'employee.profile': {
    title: 'My Profile',
    area: 'me',
    roles: ['employee', 'manager', 'org_admin', 'super_admin'],
    to: '/employee/profile',
    summary: 'Your employee details: department, position, contact and hire date.',
    tasks: ['Check your details are right. Ask HR or your admin to change your department or position.'],
  },
};

/**
 * Notes for something the user has selected or opened on a page. A page turns
 * one on with useHelpFocus(key, active, data); the panel shows it first.
 */
export const FOCUS = {
  'zones.editor': { title: ({ editing } = {}) => (editing ? 'Edit zone' : 'Add a zone'), summary: 'Where, who and when for one security zone.', forms: [FORMS.zone], flows: [FLOWS.zoneSetup] },
  'locations.editor': { title: ({ editing } = {}) => (editing ? 'Edit site or area' : 'Add a site or area'), summary: 'A place your cameras and visits are linked to.', forms: [FORMS.location] },
  'departments.editor': { title: ({ editing } = {}) => (editing ? 'Edit department' : 'Create a department'), summary: 'A team employees belong to.', forms: [FORMS.department] },
  'shifts.editor': { title: ({ editing } = {}) => (editing ? 'Edit shift' : 'Create a shift'), summary: 'Working hours and attendance rules.', forms: [FORMS.shift] },
  'holidays.editor': { title: ({ editing } = {}) => (editing ? 'Edit holiday' : 'Add a holiday'), summary: 'A day off for everyone.', forms: [FORMS.holiday] },
  'visitors.expected.editor': { title: 'Expected visitor', summary: 'Invite a guest and give them a pass.', forms: [FORMS.expectedVisitor], flows: [FLOWS.expectedVisitor] },
  'leave.editor': { title: 'Apply for leave', summary: 'Your request goes to your manager.', forms: [FORMS.leave], flows: [FLOWS.leave] },
  'correction.editor': { title: 'Attendance correction', summary: 'Ask your manager to fix a day.', forms: [FORMS.correction], flows: [FLOWS.correction] },
  'alerts.selection': {
    title: ({ count = 0 } = {}) => `${count} alert${count === 1 ? '' : 's'} selected`,
    summary: 'What you can do with the alerts you ticked.',
    tasks: [
      'Mark reviewed: handles them all at once.',
      'Make Visitor / Make Employee: one new person from the faces in these alerts.',
      'Link Existing: add these faces to someone already registered.',
      { text: 'Delete photos: removes the photos of the reviewed ones (history stays).', roles: ADMINS },
      'Clear unticks them.',
    ],
    tips: ['Tick only alerts of the same person before you make or link someone.'],
  },
  'alerts.assign': {
    title: 'Identify a person',
    summary: 'Name the person in these alert photos.',
    forms: [FORMS.identify],
    tasks: [
      'New Visitor or New Employee: register them; the photos become their face photos.',
      'Existing Visitor or Existing Employee: add these photos to them.',
      'Pick the photo angle if the camera didn’t detect it.',
      'For a visitor, tick Check in as an active visitor immediately to stop repeat unknown alerts.',
    ],
  },
  'alerts.panel': {
    title: 'Alerts panel',
    summary: 'The side panel opened from the Alerts button.',
    tasks: ['Review alerts while you work in another section.', 'Open the full Alerts section for filters and bulk actions.', 'Close the panel with its X.'],
  },
  'cameras.editor': {
    title: ({ editing } = {}) => (editing ? 'Edit camera' : 'Add a camera'),
    summary: 'The camera’s source, place and job. Fields marked * are needed.',
    forms: [FORMS.camera],
  },
  'cameras.live': {
    title: 'Live view',
    summary: 'What the camera sees right now.',
    tasks: ['See who is in frame and who was recognised recently.', 'Save snapshot or go full screen.', 'Open in new tab if the stream can’t play inside the page.'],
  },
  'cameras.doors': {
    title: 'Doors',
    summary: 'Door lines record attendance by the direction people cross.',
    flows: [FLOWS.doorLine],
    tasks: [
      'Add your main gate or reception door, then the cameras that watch it.',
      'Draw the crossing line on the camera picture, and the inside / outside areas.',
      'Test walk: check a walk is counted as entry, exit or nothing, then activate.',
    ],
    tips: ['Cameras on the same door count one crossing once, not once per camera.'],
  },
  'cameras.crossings': {
    title: 'Crossings',
    summary: 'Each time someone crossed a door line.',
    tasks: ['Needs review: crossings the system was unsure about. Confirm or correct them.', 'Recorded: crossings that already count for attendance.'],
  },
  'cameras.zones': {
    title: 'Zones & alerts',
    summary: 'Places where seeing someone raises an alert.',
    flows: [FLOWS.zoneSetup],
    crud: {
      create: ['Add zone (or Add a red zone / Add a restricted area when there are none).'],
      read: ['Each zone shows its cameras, who may be here, hours and alerts.'],
      update: ['Edit, or the switch to turn a zone off and on.'],
      delete: ['Delete (bin) after you confirm.'],
    },
    tasks: [
      'Add a red zone: nobody may be there.',
      'Add a restricted area: only the people you list may be there, during the hours you set.',
      'Emergency override pauses zone alerts for 15 minutes to 8 hours; End now resumes them.',
    ],
    tips: ['Blocked people and photo / screen spoofs always raise a critical alert, in every zone.'],
  },
  'employees.form': {
    title: ({ editing } = {}) => (editing ? 'Edit employee' : 'Add an employee'),
    summary: 'Their details and the photo cameras use to recognise them. Fields marked * are needed when adding.',
    forms: [FORMS.employee],
  },
  'accounts.editor': {
    title: ({ editing } = {}) => (editing ? 'Manage account' : 'New account'),
    summary: 'A sign-in for this organization.',
    forms: [FORMS.account],
  },
  'events.payments': {
    title: 'Event payments',
    summary: 'How attendees pay for paid registration types.',
    tasks: ['Direct UPI: your UPI ID; you confirm each payment by its UTR.', 'Razorpay: online payment with automatic confirmation.', 'GST details for the invoice.'],
    tips: ['Try a payment yourself before you publish.'],
  },
  'events.branding': {
    title: 'Pass branding',
    summary: 'Your logo and colours on event passes.',
    tasks: ['Upload a logo (PNG with a transparent background works best).', 'Set the Hosted by name and colours, or use AccessHub colours.'],
  },
};

/** What to do first, per role. Steps open a topic (and its section). */
export const ROLE_START = {
  guest: [
    { label: 'See what AccessHub does', topic: 'landing', section: 'modules' },
    { label: 'Find an event to register for', topic: 'public.events' },
    { label: 'Sign in to your workspace', topic: 'auth.login' },
  ],
  super_admin: [
    { label: 'Check the platform dashboard', topic: 'sa.dashboard' },
    { label: 'Add an organization', topic: 'sa.organizations' },
    { label: 'Open an organization and create its admin login', topic: 'org.accounts' },
    { label: 'Add its sites, cameras and employees', topic: 'org.locations' },
  ],
  org_admin: [
    { label: 'Create the logins for your team', topic: 'org.accounts' },
    { label: 'Add your sites and areas', topic: 'org.locations' },
    { label: 'Connect your cameras', topic: 'org.cameras' },
    { label: 'Add employees with a photo', topic: 'org.employees', section: 'list' },
    { label: 'Review alerts every day', topic: 'org.alerts' },
  ],
  manager: [
    { label: 'See who is in today', topic: 'manager.dashboard' },
    { label: 'Approve leave and corrections', topic: 'manager.leaves' },
    { label: 'Download team reports', topic: 'manager.reports' },
    { label: 'Change your password', topic: 'account.settings', section: 'security' },
  ],
  security: [
    { label: 'Check who is on site', topic: 'security.gate', section: 'onsite' },
    { label: 'Record a vehicle', topic: 'security.gate', section: 'vehicles' },
    { label: 'Check in a visitor', topic: 'security.gate', section: 'visitors' },
    { label: 'Check people in to an event', topic: 'security.events' },
  ],
  employee: [
    { label: 'Mark your attendance', topic: 'employee.mark' },
    { label: 'Check your attendance', topic: 'employee.attendance' },
    { label: 'Apply for leave', topic: 'employee.leaves' },
    { label: 'Change your password', topic: 'account.settings', section: 'security' },
  ],
};

/** Items (tasks, tips, guides) the role may see. */
export const forRole = (items, role) =>
  (items || []).filter((item) => typeof item === 'string' || !item.roles || item.roles.includes(role));

export const itemText = (item) => (typeof item === 'string' ? item : item.text);

/** Whether a role (and its organization's modules, when known) can open a topic. */
export const canSeeTopic = (topic, role, modules) => {
  if (!topic) return false;
  if (topic.roles && !topic.roles.includes(role)) return false;
  if (topic.needs && modules && !topic.needs(modules)) return false;
  return true;
};

export const titleOf = (entry, data) => (typeof entry?.title === 'function' ? entry.title(data || {}) : entry?.title);
