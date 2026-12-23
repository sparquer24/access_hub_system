/**
 * Field-by-field guides for the app's forms, shown in the Help panel.
 *
 * Form shape:
 *   title     what the form does
 *   opener    the button that opens it, as on screen
 *   show      data-help-target of that button ("Show me" in the panel)
 *   fields    [{ label, required, help, example, options, group, roles }]
 *             required: true, false, or 'new' (only when adding)
 *   save      what happens when you save
 *   tips      common mistakes
 *
 * Labels match the screen word for word, so people can find each field.
 */

const ADMINS = ['super_admin', 'org_admin'];

export const FORMS = {
  login: {
    title: 'Sign in',
    fields: [
      { label: 'Username or email', required: true, help: 'The username or email your admin gave you. Either works.', example: 'ravi.k or ravi@company.com' },
      { label: 'Password', required: true, help: 'Your password. A temporary one from your admin works the first time.' },
      { label: 'Keep me signed in', required: false, help: 'Tick only on your own computer.' },
    ],
    save: 'You go straight to your own workspace.',
  },

  password: {
    title: 'Change your password',
    opener: 'Settings → Security',
    fields: [
      { label: 'Current Password', required: true, help: 'The password you signed in with (the temporary one, the first time).' },
      { label: 'New Password', required: true, help: 'Something only you know. Longer is safer.' },
      { label: 'Confirm New Password', required: true, help: 'Type the new password again, exactly the same.' },
    ],
    save: 'Use the new password next time you sign in.',
  },

  profile: {
    title: 'Edit your profile',
    opener: 'Edit Profile',
    fields: [
      { label: 'Username', required: true, help: 'The name you sign in with.' },
      { label: 'Phone Number', required: false, help: 'So your organization can reach you.', example: '9876543210' },
    ],
    save: 'Select Save Changes. Cancel leaves everything as it was.',
  },

  organization: {
    title: 'Add or edit an organization',
    opener: 'Add Organization',
    show: 'organizations.add',
    fields: [
      { group: 'Basics', label: 'Organization name', required: true, help: 'At least 2 characters.', example: 'Acme Technologies' },
      { group: 'Basics', label: 'Organization code', required: true, help: 'Short and unique. Made from the name; you can change it.', example: 'ACME01' },
      { group: 'Basics', label: 'Organization type', required: false, help: 'Office, school, apartment, home... Helps pick sensible defaults.' },
      { group: 'Contact', label: 'Contact email', required: false, example: 'admin@acme.com' },
      { group: 'Contact', label: 'Contact phone', required: false, help: 'Digits, spaces, +, - or ( ) only.', example: '+91 98765 43210' },
      { group: 'Contact', label: 'Address / Website', required: false, help: 'Website as a full address.', example: 'acme.com' },
      { group: 'Working hours', label: 'Open days', required: false, help: 'Mon–Fri, Mon–Sat, Every day, or pick days one by one.' },
      { group: 'Working hours', label: 'Opens at / Closes at', required: false, help: 'Used for late marks and after-hours alerts.', example: '09:00 – 18:00' },
      { group: 'Working hours', label: 'Time zone', required: false, help: 'Your browser’s time zone is filled in.', example: 'Asia/Kolkata' },
      { group: 'Plan & modules', label: 'Plan and modules', required: false, help: 'Switch on what they paid for: Employee Management, Visitor Management, Access Control, License Plate Recognition, Event Management.' },
      { group: 'Admin login', label: 'Admin username and email', required: 'new', help: 'Username: 3–64 letters, digits, dot, dash or underscore. The admin gets full access to this organization only.' },
      { group: 'Admin login', label: 'Password', required: 'new', help: 'Create a temporary password (shown once), or set one now (at least 8 characters). When editing, Keep current password unless they lost it.' },
    ],
    save: 'The organization is created with its admin login. Pass the password on: it is shown only once.',
    tips: ['Next is blocked until the step’s required fields are filled; the step with a problem is marked.'],
  },

  employee: {
    title: 'Add or edit an employee',
    opener: 'Add employee',
    show: 'employees.add',
    fields: [
      { label: 'Full Name', required: 'new', example: 'Ravi Kumar' },
      { label: 'Phone Number', required: 'new', example: '9876543210' },
      { label: 'Gender', required: 'new' },
      { label: 'Date of Birth', required: 'new' },
      { label: 'Job Title', required: 'new', example: 'Accountant' },
      { label: 'Employment Type', required: 'new', options: ['Full Time', 'Part Time', 'Contract', 'Intern'] },
      { label: 'Department', required: 'new', help: 'Create departments first in Employees → Departments.' },
      { label: 'Joining Date', required: 'new' },
      { label: 'Work Shift', required: 'new', help: 'Decides their working hours and late marks. Create shifts in Employees → Shifts.' },
      { label: 'Address', required: 'new', example: 'Flat 4B, MG Road, Bengaluru' },
      { label: 'Currently working here', required: false, help: 'Switch off when someone leaves: they stop being recognised for attendance but their history stays.' },
      { label: 'Photo', required: false, help: 'Upload Photo, or take one with the webcam. One person, facing the camera, good light, no hat or sunglasses. Cameras use it to recognise them.' },
    ],
    save: 'The employee is added and their photo is enrolled for face recognition.',
    tips: [
      '“Face not registered” means the photo couldn’t be used: try a sharper, brighter one.',
      'When editing, only the fields you change are saved.',
    ],
  },

  onboardingInvite: {
    title: 'Invite an employee (onboarding)',
    opener: 'Employees → Onboarding',
    show: 'onboarding.invite',
    fields: [
      { label: 'Full name', required: true, example: 'Priya Sharma' },
      { label: 'Invitation email', required: true, example: 'priya@gmail.com' },
      { label: 'Department', required: true },
      { label: 'Designation', required: true, example: 'Sales Executive' },
      { label: 'Joining date', required: true },
      { label: 'Employment type', required: true },
      { label: 'Shift (optional)', required: false },
      { label: 'Also require proof of address', required: false, help: 'They always add a profile photo and proof of identity.' },
      { label: 'Email the verification code to the employee', required: false, help: 'Otherwise you pass the code on yourself.' },
    ],
    save: 'Create link shows the personal link and code once. Send them through different channels (for example link by email, code by phone). The link expires in 7 days.',
  },

  department: {
    title: 'Create or edit a department',
    opener: 'Create Department',
    show: 'departments.add',
    fields: [
      { label: 'Department Name', required: true, example: 'Finance' },
      { label: 'Department Code (optional)', required: false, help: 'Made for you if left empty.', example: 'FIN' },
      { label: 'Description (optional)', required: false },
      { label: 'Active', required: false, help: 'Switch off to hide it from new employees.' },
    ],
    save: 'The department can now be chosen for employees.',
  },

  shift: {
    title: 'Add or edit a shift',
    opener: 'Add Shift',
    show: 'shifts.add',
    fields: [
      { label: 'Shift Name', required: true, example: 'General Morning Shift' },
      { label: 'Description', required: false },
      { label: 'Start Time / End Time', required: true, example: '09:00 – 18:00' },
      { label: 'Grace Period (min)', required: false, help: 'Minutes after the start time before a check-in counts as late.', example: '15' },
      { label: 'OT Threshold (hrs)', required: false, help: 'Hours worked beyond this count as overtime.', example: '8' },
      { label: 'Break (min)', required: false, help: 'Unpaid break.', example: '60' },
      { label: 'Working Days', required: false, help: 'Tick the days this shift works.' },
      { label: 'Night Shift', required: false, help: 'For shifts that cross midnight (for example 22:00 – 06:00).' },
      { label: 'Shift Active', required: false },
    ],
    save: 'The shift can now be given to employees.',
  },

  holiday: {
    title: 'Add or edit a holiday',
    opener: 'Add Holiday',
    show: 'holidays.add',
    fields: [
      { label: 'Holiday Name', required: true, example: 'Independence Day' },
      { label: 'Date', required: true },
      { label: 'Holiday Type', required: true, options: ['Public Holiday', 'Optional Holiday', 'Restricted Holiday'] },
      { label: 'Description', required: false },
      { label: 'Recurs Annually', required: false, help: 'Repeats every year on the same date.' },
    ],
    save: 'Attendance treats the day as a holiday.',
  },

  visitorCheckIn: {
    title: 'Check in a visitor',
    opener: 'Visitors → Check In a Visitor',
    fields: [
      { group: 'Who is visiting?', label: 'Visitor Name', required: true, example: 'Anil Mehta' },
      { group: 'Who is visiting?', label: 'Mobile Number', required: true, help: '10 digits, starting with 6–9.', example: '9876543210' },
      { group: 'Who is visiting?', label: 'Email Address', required: true, example: 'anil@vendor.com' },
      { group: 'Who is visiting?', label: 'Gender', required: true },
      { group: 'Who is visiting?', label: 'Visitor Type', required: true, options: ['Guest', 'Vendor', 'Contractor', 'Delivery person', 'Interview Candidate', 'Service Provider'] },
      { group: 'Who is visiting?', label: 'Visitor photo', required: true, help: 'Ask them to look at the camera. If we already have their photo, Confirm reuses it or Retake takes a new one.' },
      { group: 'Who is visiting?', label: 'Face angles (recommended)', required: false, help: 'A few extra views (left, right, up, down) so cameras recognise them from any side.' },
      { group: 'Who are they meeting?', label: 'Host name', required: true, help: 'The person or department they are meeting.', example: 'Ravi Kumar, Finance' },
      { group: 'Who are they meeting?', label: 'Host phone', required: true, example: '9876501234' },
      { group: 'Who are they meeting?', label: 'Purpose of visit', required: true, example: 'Meeting, Delivery, Service' },
      { group: 'Who are they meeting?', label: 'Place', required: true, help: 'Where they may go. Cameras elsewhere can alert.' },
      { group: 'Who are they meeting?', label: 'This guest visits regularly', required: false, help: 'For daily vendors and similar.' },
      { group: 'When are they visiting?', label: 'Visit date', required: true, help: 'Today by default.' },
      { group: 'When are they visiting?', label: 'Visit ends (optional)', required: false },
    ],
    save: 'Check In Visitor: the visitor shows in Inside Now and their face is enrolled, so cameras recognise them.',
    tips: ['If face registration couldn’t start, retry from Visitors List → Edit.'],
  },

  expectedVisitor: {
    title: 'Add an expected visitor',
    opener: 'Add Expected Visitor',
    show: 'visitors.expected.add',
    fields: [
      { label: 'Visitor Name', required: true },
      { label: 'Phone Number', required: true, example: '9876543210' },
      { label: 'Email Address', required: false },
      { label: 'Visitor Type', required: true, options: ['Guest', 'Client', 'Vendor / Supplier', 'Contractor', 'Interview Candidate', 'VIP Visitor'] },
      { label: 'Reason for the Visit', required: true, example: 'Client project review' },
      { label: 'Employee they are meeting', required: false, help: 'This employee is told as soon as the visitor arrives.' },
      { label: 'Where are they going?', required: false },
      { label: 'Visit Date', required: true },
      { label: 'Expected arrival time', required: false },
    ],
    save: 'Generate Digital Pass gives a pass code and QR. Send it to the guest; at the gate scan it or type the code to check them in.',
  },

  visitorEdit: {
    title: 'Edit a visitor',
    opener: 'Visitors List → Edit',
    fields: [
      { label: 'Full Name / Mobile Number', required: true },
      { label: 'Email, Gender, Visitor Type', required: false },
      { label: 'Allowed Floor / Area', required: false },
      { label: 'Purpose, Meeting / Host Name, Host Phone', required: false },
      { label: 'From Date / To Date', required: false },
      { label: 'Face angles', required: false, help: 'Add or retake views to improve recognition.' },
    ],
    save: 'Changes apply to their next sightings.',
  },

  camera: {
    title: 'Add or edit a camera',
    opener: 'Add Camera',
    show: 'cameras.add',
    roles: ADMINS,
    fields: [
      { group: 'About this camera', label: 'Camera Name', required: true, example: 'Main Gate Camera 1' },
      { group: 'About this camera', label: 'What is this camera for?', required: true, options: ['Entry camera (people coming in)', 'Exit camera (people leaving)', 'General monitoring (CCTV)'], help: 'Entry and Exit cameras record attendance.' },
      { group: 'About this camera', label: 'How is it connected?', required: true, options: ['Network (IP) camera', 'USB camera plugged into a computer', 'Video stream link (RTSP)'] },
      { group: 'About this camera', label: 'Where is it placed?', required: true, help: 'A site or area from Sites & Areas. Add the area first if it isn’t in the list.' },
      { group: 'About this camera', label: 'Video link (RTSP)', required: 'new', help: 'From the camera or recorder (NVR). When editing, leave blank to keep the current link.', example: 'rtsp://user:pass@192.168.1.100:554/stream' },
      { group: 'What should this camera do?', label: 'Used for', required: true, options: ['Employee attendance', 'Visitors', 'Entry log (everyone it sees)', 'All modules'] },
      { group: 'What should this camera do?', label: 'Check people out automatically after', required: false, help: 'Hours after which someone not seen leaving is checked out.', example: '12' },
      { group: 'What should this camera do?', label: 'Send notifications', required: false, help: 'Bell alerts for unknown people, spoofs and unauthorized visitors seen here, and when the camera goes offline.' },
      { group: 'What should this camera do?', label: 'Camera switched on', required: false },
      { group: 'What should this camera do?', label: 'Security zone', required: false, help: 'Which zone this camera watches. No zone = default rules.' },
      { group: 'Advanced (usually not needed)', label: 'Browser preview link, Video size, Pictures per second', required: false },
      { group: 'Advanced (usually not needed)', label: 'How sure a match must be', required: false, help: '0 to 1. Higher means fewer wrong matches but more people missed.', example: '0.6' },
      { group: 'Advanced (usually not needed)', label: 'Reject photos and phone screens', required: false, help: 'Stops someone holding up a photo or phone to the camera.' },
    ],
    save: 'The camera starts within a minute. Check it shows Working in the list.',
    tips: ['Offline or Needs attention usually means a wrong RTSP link, username or password, or a network problem.'],
  },

  location: {
    title: 'Add or edit a site or area',
    opener: 'Add Location',
    show: 'locations.add',
    fields: [
      { label: 'Name', required: true, example: 'Main Gate' },
      { label: 'What is it used for?', required: true, options: ['Entry point (people come in)', 'Exit point (people leave)', 'Both entry and exit'] },
      { label: 'Building', required: false, example: 'Building A' },
      { label: 'Floor', required: false, example: 'Ground Floor' },
      { label: 'Area or zone', required: false, example: 'Reception' },
      { label: 'Notes (optional)', required: false, example: 'Next to the reception desk' },
      { label: 'Latitude / Longitude', required: false, help: 'Map position, optional.', example: '12.9716, 77.5946' },
      { label: 'Switched on', required: false },
    ],
    save: 'The place can now be chosen for cameras and visits.',
  },

  account: {
    title: 'Add or manage a sign-in account',
    opener: 'Add account',
    show: 'accounts.add',
    fields: [
      { label: 'Username', required: true, help: '3 to 64 letters, digits, dot, dash or underscore. People sign in with this or their email.', example: 'ravi.k' },
      { label: 'Email', required: true, example: 'ravi@company.com' },
      { label: 'Role', required: true, options: ['Organization admin', 'Manager', 'Team lead', 'Security / gate', 'Employee'], help: 'Decides what they see. You can’t change your own role.' },
      { label: 'Password', required: true, help: 'Create a temporary password (12 characters, shown once), or set one now (at least 8 characters). When managing: Keep current password.' },
      { label: 'Can sign in', required: false, help: 'Switch off to block the account without deleting it.' },
    ],
    save: 'Create account shows the username and password once, for you to pass on.',
  },

  identify: {
    title: 'Identify a person from alerts',
    opener: 'Alerts → Identify, Make Visitor, Make Employee or Link Existing',
    show: 'alerts.list',
    fields: [
      { label: 'What would you like to do?', required: true, options: ['New Visitor', 'New Employee', 'Existing Employee', 'Existing Visitor'] },
      { group: 'New Visitor', label: 'Visitor Name', required: true },
      { group: 'New Visitor', label: 'Phone, Email, Host Name, Purpose of Visit, Visitor Type', required: false },
      { group: 'New Visitor', label: 'Allowed Location / Area, Valid Until', required: false },
      { group: 'New Visitor', label: 'Check in as an active visitor immediately', required: false, help: 'Tick it so cameras stop raising unknown alerts for them.' },
      { group: 'New Employee', label: 'Full Name', required: true },
      { group: 'New Employee', label: 'Department', required: true },
      { group: 'New Employee', label: 'Employee Code, Designation, Employment Type', required: false },
      { group: 'Existing person', label: 'Pick them from the list', required: true, help: 'Search by name; the photos are added to them.' },
      { group: 'Photos', label: 'Display photo and Angle / CCTV view', required: false, help: 'Pick the clearest photo. Leave the angle on Auto-detect from camera unless it is wrong. Upload adds another photo.' },
    ],
    save: 'The person is registered or updated and the alert photos become their face photos (up to 12 per person). Cameras recognise them next time.',
  },

  zone: {
    title: 'Add or edit a zone',
    opener: 'Cameras → Zones & alerts → Add zone',
    show: 'cameras.zones',
    fields: [
      { label: 'Name', required: true, example: 'Server room' },
      { label: 'Notes (optional)', required: false, example: '3rd floor, behind the IT desk' },
      { label: 'Type of zone', required: true, options: ['Red zone: nobody unless named', 'Restricted area: only those you allow', 'Staff only: every employee', 'Open area: anyone'] },
      { label: 'Cameras that watch this place', required: true, help: 'Everyone these cameras see is checked against this zone. A camera belongs to one zone at most.' },
      { label: 'Who may be here', required: false, help: 'Add departments, job titles, people or visitor types. Leave dates empty for a permanent permission.' },
      { label: 'When people may be here', required: false, help: 'Any time, Working hours, or Set hours (days, Opens at, Closes at). Outside the hours even allowed people raise an after-hours alert.' },
      { label: 'Level for people who aren’t allowed', required: true, options: ['Critical', 'Warning', 'Info'] },
      { label: 'Alert on unknown faces', required: false },
      { label: 'Zone switched on', required: false },
    ],
    save: 'Save zone: alerts appear in the bell and the Alerts panel, with the camera photo.',
  },

  event: {
    title: 'Create or edit an event',
    opener: 'New event',
    show: 'events.new',
    fields: [
      { group: 'Event details', label: 'Title', required: true, example: 'Technology Conference 2027' },
      { group: 'Event details', label: 'Event type', required: false, help: 'Your own labels, like Conference or Workshop.' },
      { group: 'Event details', label: 'Venue', required: false, example: 'Main Auditorium, Hyderabad' },
      { group: 'Event details', label: 'Description', required: false, help: 'What the event is about, the agenda, what to bring.' },
      { group: 'Date and time', label: 'Starts / Ends', required: true, help: 'In the event’s time zone.' },
      { group: 'Date and time', label: 'Registration opens / closes', required: false, help: 'Empty: open as soon as you publish, until the event ends.' },
      { group: 'Registration types', label: 'Name', required: true, example: 'Individual, Company, VIP' },
      { group: 'Registration types', label: 'Who registers', required: true, options: ['Individual: one person', 'Group: several people, one group name', 'Company: a company registering its people'] },
      { group: 'Registration types', label: 'Places, Min. people, Max. people', required: false, help: 'Places = total people allowed. Empty = no limit.' },
      { group: 'Registration types', label: 'Needs approval / Open', required: false, help: 'Needs approval: you approve each registration. Open: accepting registrations now.' },
      { group: 'Registration types', label: 'Price per person (before GST)', required: false, help: '0 = free. Paid types need payment settings first.' },
      { group: 'Registration types', label: 'Pass category, Access areas, Short note', required: false, example: 'Main hall, VIP lounge' },
      { group: 'Registration form', label: 'Ask for', required: false, help: 'Full name is always asked. Choose Email, Phone, Designation, Organisation, City, ID (type + last 4 digits only), and which are required. Each person needs a phone or an email.' },
      { group: 'Pass design', label: 'Banner, Entry instructions', required: false, help: 'Instructions: one per line, shown first on the pass. Preview pass shows the result.' },
      { group: 'Who can find it', label: 'Public or Unlisted', required: true, help: 'Public: listed on the AccessHub events page. Unlisted: only people with the link.' },
      { group: 'Who can find it', label: 'Attendees can cancel', required: false },
    ],
    save: 'The event is saved as a draft. Publish it (from the event page) to open registration.',
  },

  registration: {
    title: 'Register for an event',
    opener: 'Register now',
    fields: [
      { label: 'Registration type', required: true, help: 'Individual, group or company, as the organizer set up.' },
      { label: 'Coordinator name / phone', required: true, help: 'For groups and companies: who the organizer contacts.' },
      { label: 'Full name (each person)', required: true },
      { label: 'Email, Phone, Designation, Organisation, City', required: false, help: 'Whatever the organizer asks for. Each person needs a phone or an email.' },
      { label: 'ID type + last 4 digits', required: false, help: 'Only the last 4 characters are stored, never the full number.' },
      { label: 'Payment', required: false, help: 'Shown when the type has a price: pay by UPI or online.' },
    ],
    save: 'Your pass opens on screen. Save it: nothing is emailed.',
  },

  vehicleManual: {
    title: 'Add a vehicle by hand',
    opener: 'Manual Entry / Inspection',
    show: 'lpr.manual',
    fields: [
      { group: 'Vehicle Information', label: 'Vehicle Details (number plate)', required: true, example: 'KA01AB1234' },
      { group: 'Vehicle Information', label: 'Entry Point', required: false, options: ['Main Gate', 'Gate 2 (Service)', 'VIP Gate'] },
      { group: 'Vehicle Information', label: 'Vehicle Type', required: true, options: ['Car / SUV', 'Two Wheeler', 'Truck / Lorry', 'Van / Pickup'] },
      { group: 'Vehicle Information', label: 'Date / Time', required: false },
      { group: 'Vehicle Inspection Photos', label: 'Add Photo', required: false, help: 'Plate, front, rear, load: take them with the webcam.' },
      { group: 'Driver Details', label: 'Driver Name, Phone Number, License ID', required: false },
      { group: 'Security Checklist', label: 'Valid PUC, Valid Insurance, No Prohibited Items, Undercarriage OK', required: false, help: 'Tick what you checked.' },
      { group: 'Other', label: 'Material Inward Declaration, Security / Inspection Notes', required: false },
    ],
    save: 'Create Entry & Generate Pass: the vehicle is logged and you are told at once if it is blocked or authorized.',
  },

  vehicleBlock: {
    title: 'Block a vehicle',
    opener: 'Vehicle alerts → Block a vehicle',
    show: 'lpr.block',
    fields: [
      { label: 'Number plate', required: true, example: 'KA01AB1234' },
      { label: 'Reason', required: true, help: 'At least 5 characters.', example: 'Reported stolen' },
      { label: 'Severity', required: false, options: ['Critical', 'Warning', 'Info'] },
      { label: 'Reference / FIR no.', required: false },
      { label: 'Reported by', required: false },
    ],
    save: 'Add to block list: the gate is alerted whenever the plate is seen.',
  },

  vehicleAllow: {
    title: 'Authorize a vehicle',
    opener: 'Vehicle alerts → Authorize a vehicle',
    show: 'lpr.allow',
    fields: [
      { label: 'Number plate', required: true },
      { label: 'Owner name', required: true, example: 'Dr. S. Rao' },
      { label: 'Designation / Department', required: false },
      { label: 'Priority', required: false, options: ['High', 'Medium', 'Low'] },
    ],
    save: 'Add to allow list: the vehicle is shown as authorized at the gate.',
  },

  leave: {
    title: 'Apply for leave',
    opener: 'Apply for Leave',
    show: 'leave.apply',
    fields: [
      { label: 'Leave Type', required: true, options: ['Sick Leave', 'Casual Leave', 'Earned Leave', 'Unpaid Leave'] },
      { label: 'Duration Type', required: false, options: ['Full Day', 'Half Day (0.5 days)'] },
      { label: 'Leave Period', required: true, help: 'First and last day.' },
      { label: 'Total Days', required: false, help: 'Worked out for you.' },
      { label: 'Reason', required: true, example: 'Family function in my home town' },
    ],
    save: 'Submit Request: it waits for your manager. You can delete it while it is pending.',
  },

  correction: {
    title: 'Request an attendance correction',
    opener: 'My Attendance → request a correction',
    fields: [
      { label: 'Correction Type', required: true, options: ['Time Correction', 'Missed Punch / Manual Entry', 'Status Correction'] },
      { label: 'Date', required: true },
      { label: 'Requested Check-In / Check-Out', required: false, help: 'For time corrections and missed punches.' },
      { label: 'Requested Status', required: false, help: 'For status corrections (for example Present, Half-Day, On Duty).' },
      { label: 'Reason', required: true, help: 'At least 10 characters.', example: 'Camera did not capture my check-in at 09:15' },
    ],
    save: 'It goes to your manager; your attendance changes only if they approve it.',
  },

  kioskWalkIn: {
    title: 'Walk-in registration (kiosk)',
    opener: 'Walk-in visitor',
    fields: [
      { label: 'Your Full Name', required: true },
      { label: 'Phone Number', required: true },
      { label: 'Email Address (Optional)', required: false },
      { label: 'Who you are meeting', required: true, help: 'Search the employee list and pick them.' },
      { label: 'Purpose of Visit', required: true, example: 'Meeting' },
    ],
    save: 'You are checked in and your host is told you arrived.',
  },
};
