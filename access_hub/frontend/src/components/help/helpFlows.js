/**
 * Flowcharts for the Help panel: how the main processes run, step by step.
 *
 * A flow is { title, summary, steps }. A step is a string (one box) or
 *   { text, who, kind }               kind: 'start' | 'end' | 'step' (default)
 *   { text, who, branches: [...] }    a question; each branch is
 *                                     { label, tone: 'yes' | 'no' | 'neutral', steps }
 *   join: true on a question          the flow carries on below the branches
 * `who` names the person or part that does the step (Admin, Visitor, Cameras...).
 */

export const FLOWS = {
  signIn: {
    title: 'Getting into your account',
    steps: [
      { kind: 'start', text: 'You need to use AccessHub' },
      {
        text: 'Do you have a login?',
        join: true,
        branches: [
          { label: 'No', tone: 'no', steps: [{ who: 'You', text: 'Ask your organization admin' }, { who: 'Admin', text: 'Sign-in Accounts → Add account, with your role' }, { who: 'Admin', text: 'Passes you the temporary password' }] },
          { label: 'Yes', tone: 'yes', steps: [{ who: 'You', text: 'Sign in with username or email' }] },
        ],
      },
      {
        text: 'Forgot the password?',
        join: true,
        branches: [
          { label: 'Yes', tone: 'no', steps: [{ who: 'Admin', text: 'Sign-in Accounts → Manage → new temporary password' }] },
          { label: 'No', tone: 'yes', steps: ['Signed in'] },
        ],
      },
      { who: 'You', text: 'First time: Settings → Security → change the password' },
      { kind: 'end', text: 'Your workspace opens, for your role' },
    ],
  },

  orgSetup: {
    title: 'Setting up a new organization',
    steps: [
      { kind: 'start', text: 'New customer' },
      { who: 'Super admin', text: 'Organizations → Add Organization: basics, contact, hours' },
      { who: 'Super admin', text: 'Plan & modules: switch on what they use' },
      { who: 'Super admin', text: 'Admin login: password shown once, pass it on' },
      { who: 'Org admin', text: 'Signs in and changes the password' },
      { who: 'Org admin', text: 'Sites & Areas: gates, floors, rooms' },
      { who: 'Org admin', text: 'Cameras: add each one to its area' },
      {
        text: 'How do employees get in?',
        join: true,
        branches: [
          { label: 'Admin adds them', tone: 'neutral', steps: ['Employees → Add employee, with a photo'] },
          { label: 'They fill it in', tone: 'neutral', steps: ['Employees → Onboarding → invite link', 'Admin approves'] },
        ],
      },
      { who: 'Org admin', text: 'Sign-in Accounts for managers and gate staff' },
      { kind: 'end', text: 'Cameras record attendance and visits' },
    ],
  },

  recognition: {
    title: 'What happens when a camera sees someone',
    steps: [
      { kind: 'start', who: 'Cameras', text: 'A face is seen' },
      {
        text: 'Recognised?',
        branches: [
          {
            label: 'Yes',
            tone: 'yes',
            steps: [
              'Written to the Entry Log, with the photo',
              {
                text: 'Allowed here, at this time?',
                branches: [
                  { label: 'Yes', tone: 'yes', steps: ['Entry or Exit camera: attendance is recorded'] },
                  { label: 'No', tone: 'no', steps: [{ kind: 'end', text: 'Zone alert in the bell and Alerts' }] },
                ],
              },
            ],
          },
          {
            label: 'No',
            tone: 'no',
            steps: ['Unknown-face alert with the photo', { kind: 'end', text: 'Someone reviews it in Alerts' }],
          },
        ],
      },
    ],
  },

  alertToPerson: {
    title: 'Handling an unknown-face alert',
    steps: [
      { kind: 'start', text: 'Alert in To review' },
      'Open it and look at the photo',
      {
        text: 'Do you know who it is?',
        branches: [
          {
            label: 'Yes',
            tone: 'yes',
            steps: [
              {
                text: 'Already registered?',
                branches: [
                  { label: 'Yes', tone: 'yes', steps: ['Link Existing'] },
                  { label: 'No', tone: 'no', steps: ['Make Visitor or Make Employee', 'Fill in the form'] },
                ],
              },
              { kind: 'end', text: 'Photos enrolled: recognised next time' },
            ],
          },
          {
            label: 'No',
            tone: 'no',
            steps: ['Check on site, call security if needed', { kind: 'end', text: 'Mark reviewed' }],
          },
        ],
      },
    ],
  },

  visitorVisit: {
    title: 'A visitor’s visit',
    steps: [
      { kind: 'start', who: 'Visitor', text: 'Arrives at reception' },
      {
        text: 'Invited (has a pass code)?',
        join: true,
        branches: [
          { label: 'Yes', tone: 'yes', steps: ['Scan the QR or type the pass code (reception or kiosk)'] },
          { label: 'No', tone: 'no', steps: ['Check In a Visitor at reception, or Walk-in at the kiosk', 'Photo taken'] },
        ],
      },
      { who: 'System', text: 'Host is told the visitor arrived' },
      { who: 'Cameras', text: 'Visitor shows in Inside Now; sightings go to the Entry Log' },
      { who: 'Reception', text: 'Check Out when they leave' },
      { kind: 'end', text: 'Kept in Visit History' },
    ],
  },

  expectedVisitor: {
    title: 'Inviting a guest ahead of time',
    steps: [
      { kind: 'start', who: 'Staff', text: 'Expected Visitors → Add Expected Visitor' },
      'Generate Digital Pass',
      'Send the pass code or QR to the guest',
      { who: 'Visitor', text: 'Arrives and shows the pass' },
      'Check In (scan, or type the code)',
      { kind: 'end', text: 'Host is told; visitor is Inside Now' },
    ],
  },

  dailyAttendance: {
    title: 'A working day',
    steps: [
      { kind: 'start', who: 'Employee', text: 'Arrives at work' },
      {
        text: 'How is attendance marked?',
        join: true,
        branches: [
          { label: 'Cameras', tone: 'neutral', steps: ['Walks past an Entry camera or door line'] },
          { label: 'By hand', tone: 'neutral', steps: ['Mark Attendance → Check In with the face'] },
        ],
      },
      'Check-in recorded (late after the grace period)',
      'Leaves past an Exit camera, or Check Out',
      'Hours and overtime worked out from the shift',
      {
        text: 'Something wrong?',
        join: true,
        branches: [
          { label: 'Yes', tone: 'no', steps: ['Employee requests a correction', 'Manager approves'] },
          { label: 'No', tone: 'yes', steps: ['Nothing to do'] },
        ],
      },
      { kind: 'end', text: 'Monthly Report and payroll' },
    ],
  },

  correction: {
    title: 'Fixing a day’s attendance',
    steps: [
      { kind: 'start', who: 'Employee', text: 'Sees a wrong or missing day' },
      'My Attendance → request a correction: type, date, times, reason',
      { who: 'Manager', text: 'Leaves & approvals → Attendance Corrections' },
      {
        text: 'Approve?',
        branches: [
          { label: 'Approve', tone: 'yes', steps: [{ kind: 'end', text: 'Attendance record updated' }] },
          { label: 'Reject', tone: 'no', steps: [{ kind: 'end', text: 'Record stays as it was' }] },
        ],
      },
    ],
  },

  leave: {
    title: 'Taking leave',
    steps: [
      { kind: 'start', who: 'Employee', text: 'My Leave Requests → Apply for Leave' },
      'Request is Pending (can still be deleted)',
      { who: 'Manager', text: 'Leaves & approvals → opens the request' },
      {
        text: 'Approve?',
        branches: [
          { label: 'Approve', tone: 'yes', steps: [{ kind: 'end', text: 'Approved: shows in reports and payroll' }] },
          { label: 'Reject', tone: 'no', steps: [{ kind: 'end', text: 'Rejected: employee sees the status' }] },
        ],
      },
    ],
  },

  onboarding: {
    title: 'Onboarding a new employee',
    steps: [
      { kind: 'start', who: 'Admin', text: 'Onboarding → Invite an employee' },
      { who: 'Admin', text: 'Create link: share the link and the code separately' },
      { who: 'Employee', text: 'Opens the link, enters the code' },
      { who: 'Employee', text: 'Fills 7 steps, incl. documents and face capture' },
      { who: 'Admin', text: 'Reviews the submission' },
      {
        text: 'All correct?',
        branches: [
          { label: 'Yes', tone: 'yes', steps: ['Tick “I checked…”, Approve employee', { kind: 'end', text: 'Employee created (sign-in stays off until you grant it)' }] },
          { label: 'No', tone: 'no', steps: ['Request a correction', 'Employee fixes that part and resubmits'] },
        ],
      },
    ],
  },

  vehicleGate: {
    title: 'A vehicle at the gate',
    steps: [
      { kind: 'start', who: 'Vehicle', text: 'Arrives at the gate' },
      {
        text: 'Plate read by the camera?',
        join: true,
        branches: [
          { label: 'Yes', tone: 'yes', steps: ['Logged automatically'] },
          { label: 'No', tone: 'no', steps: ['Gate staff: Add Vehicle by Hand'] },
        ],
      },
      {
        text: 'Which list is it on?',
        join: true,
        branches: [
          { label: 'Block list', tone: 'no', steps: ['Critical alert: stop and check'] },
          { label: 'Allow list', tone: 'yes', steps: ['Authorized / VIP'] },
          { label: 'Neither', tone: 'neutral', steps: ['Normal entry'] },
        ],
      },
      'Inside: shown in the Vehicle Log',
      'Exit when it leaves (Overstay if too long)',
      { kind: 'end', text: 'Kept in the log and plate search' },
    ],
  },

  doorLine: {
    title: 'Attendance by door direction',
    steps: [
      { kind: 'start', who: 'Admin', text: 'Cameras → Doors → add the door' },
      'Add the cameras that watch it',
      'Draw the crossing line and the inside / outside areas',
      'Test walk: entry, exit or nothing?',
      {
        text: 'Counted right?',
        join: true,
        branches: [
          { label: 'No', tone: 'no', steps: ['Move the line, test again'] },
          { label: 'Yes', tone: 'yes', steps: ['Activate'] },
        ],
      },
      { who: 'Cameras', text: 'Each crossing records entry or exit' },
      'Unsure crossings wait in Crossings → Needs review',
      { kind: 'end', text: 'Confirm or correct them' },
    ],
  },

  zoneSetup: {
    title: 'Security zones',
    steps: [
      { kind: 'start', who: 'Admin', text: 'Cameras → Zones & alerts → Add zone' },
      'Type: red zone, restricted area, staff only or open area',
      'Cameras, who may be here, hours, alert level',
      { who: 'Cameras', text: 'Someone is seen in the zone' },
      {
        text: 'Allowed here now?',
        branches: [
          { label: 'Yes', tone: 'yes', steps: [{ kind: 'end', text: 'Nothing happens' }] },
          { label: 'No', tone: 'no', steps: [{ kind: 'end', text: 'Alert with photo in the bell and Alerts' }] },
        ],
      },
    ],
  },

  eventLifecycle: {
    title: 'An event, from setup to the door',
    steps: [
      { kind: 'start', who: 'Organizer', text: 'Events → New event (saved as draft)' },
      'Registration types, form and pass design',
      {
        text: 'Any paid types?',
        join: true,
        branches: [
          { label: 'Yes', tone: 'neutral', steps: ['Set up payments: UPI or Razorpay'] },
          { label: 'No', tone: 'neutral', steps: ['Free'] },
        ],
      },
      'Publish, then share the link',
      { who: 'Attendee', text: 'Registers on the event page' },
      {
        text: 'Needs approval?',
        join: true,
        branches: [
          { label: 'Yes', tone: 'no', steps: ['Organizer approves or rejects'] },
          { label: 'No', tone: 'yes', steps: ['Accepted'] },
        ],
      },
      {
        text: 'How was it paid?',
        join: true,
        branches: [
          { label: 'UPI', tone: 'neutral', steps: ['Organizer checks the UTR → Mark as paid'] },
          { label: 'Online', tone: 'neutral', steps: ['Confirmed automatically'] },
          { label: 'Free', tone: 'neutral', steps: ['Nothing to pay'] },
        ],
      },
      'QR pass ready on the attendee’s pass page',
      { who: 'Gate staff', text: 'On the day: Check-in → scan the pass' },
      { kind: 'end', text: 'Arrival recorded' },
    ],
  },

  attendeeRegistration: {
    title: 'Registering for an event',
    steps: [
      { kind: 'start', who: 'You', text: 'Open the event page' },
      'Register now: choose the type, add the people',
      {
        text: 'Is there a price?',
        join: true,
        branches: [
          { label: 'Yes', tone: 'neutral', steps: ['Pay by UPI or online'] },
          { label: 'No', tone: 'neutral', steps: ['Nothing to pay'] },
        ],
      },
      'Your pass page opens: save it',
      'Wait for approval or payment check if asked',
      { kind: 'end', text: 'Show the QR at the entrance' },
    ],
  },

  evacuation: {
    title: 'In an emergency',
    steps: [
      { kind: 'start', text: 'Alarm or evacuation' },
      "Open Who's Here Now",
      'Download roll call (CSV) or Print',
      'Count people at the assembly point',
      { kind: 'end', text: 'Anyone missing is still on the list' },
    ],
  },
};
