/**
 * Shared bits for the Event Management screens. Event times arrive as the
 * event's own wall-clock time ('YYYY-MM-DDTHH:MM') plus its time zone, so they
 * are shown exactly as written, never shifted to the viewer's zone.
 */

const parts = (value) => {
  const m = /^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2})/.exec(value || '');
  return m ? new Date(+m[1], +m[2] - 1, +m[3], +m[4], +m[5]) : null;
};

export const fmtDate = (value) =>
  parts(value)?.toLocaleDateString('en-IN', { weekday: 'short', day: 'numeric', month: 'short', year: 'numeric' }) || '';

export const fmtTime = (value) =>
  parts(value)?.toLocaleTimeString('en-IN', { hour: 'numeric', minute: '2-digit' }) || '';

export const fmtDateTime = (value) => (value ? `${fmtDate(value)}, ${fmtTime(value)}` : '');

/** "Sat, 10 Jan 2027, 9:00 am – 6:00 pm" or across days "Sat, 10 Jan 2027, 9:00 am – Mon, 12 Jan 2027, 6:00 pm" */
export const fmtRange = (start, end) => {
  if (!start) return '';
  if (end && start.slice(0, 10) === end.slice(0, 10)) return `${fmtDate(start)}, ${fmtTime(start)} – ${fmtTime(end)}`;
  return `${fmtDateTime(start)} – ${fmtDateTime(end)}`;
};

/** UTC ISO ('...Z') to the viewer's local date-time. */
export const fmtUtc = (value) =>
  value ? new Date(value).toLocaleString('en-IN', { day: 'numeric', month: 'short', hour: 'numeric', minute: '2-digit' }) : '';

export const EVENT_STATE = {
  draft: { label: 'Draft', className: 'bg-ink-100 text-fg-muted ring-line' },
  upcoming: { label: 'Upcoming', className: 'bg-brand-50 text-brand-700 ring-brand-200' },
  ongoing: { label: 'Happening now', className: 'bg-green-50 text-green-700 ring-green-200' },
  ended: { label: 'Ended', className: 'bg-ink-100 text-fg-subtle ring-line' },
  cancelled: { label: 'Cancelled', className: 'bg-red-50 text-red-700 ring-red-200' },
};

export const REG_STATUS = {
  PENDING: { label: 'Waiting for approval', short: 'Pending', className: 'bg-amber-50 text-amber-700 ring-amber-200' },
  CONFIRMED: { label: 'Confirmed', short: 'Confirmed', className: 'bg-green-50 text-green-700 ring-green-200' },
  REJECTED: { label: 'Not approved', short: 'Rejected', className: 'bg-red-50 text-red-700 ring-red-200' },
  CANCELLED: { label: 'Cancelled', short: 'Cancelled', className: 'bg-ink-100 text-fg-subtle ring-line' },
};

/** Payment of a registration (paid types). PENDING + DUE/SUBMITTED means "waiting for payment", not approval. */
export const PAYMENT_STATUS = {
  DUE: { label: 'Unpaid', className: 'bg-ink-100 text-fg-muted ring-line' },
  SUBMITTED: { label: 'Payment to check', className: 'bg-blue-50 text-blue-700 ring-blue-200' },
  PAID: { label: 'Paid', className: 'bg-green-50 text-green-700 ring-green-200' },
  WAIVED: { label: 'Free of charge', className: 'bg-ink-100 text-fg-muted ring-line' },
};

export const awaitingPayment = (status, paymentStatus) =>
  status === 'PENDING' && ['DUE', 'SUBMITTED'].includes(paymentStatus);

/** REG_STATUS, but a pending registration that isn't paid yet says so. */
export const regStatus = (status, paymentStatus) => (awaitingPayment(status, paymentStatus)
  ? { label: 'Waiting for payment', short: 'Unpaid', className: 'bg-amber-50 text-amber-700 ring-amber-200' }
  : REG_STATUS[status]);

/** ₹1,180 or ₹1,180.50 (rupees in, Indian digit grouping out). */
export const fmtMoney = (value) => {
  const n = Number(value) || 0;
  return new Intl.NumberFormat('en-IN', {
    style: 'currency', currency: 'INR', minimumFractionDigits: Number.isInteger(n) ? 0 : 2, maximumFractionDigits: 2,
  }).format(n);
};

/** Fee, GST and total in rupees for `count` people, rounded like the server (to the paisa, halves up). */
export const quote = (price, count, gstRate) => {
  const feePaise = Math.round((Number(price) || 0) * 100) * (count || 1);
  const taxPaise = Math.round((feePaise * Math.round((Number(gstRate) || 0) * 100)) / 10000);
  return { fee: feePaise / 100, tax: taxPaise / 100, total: (feePaise + taxPaise) / 100 };
};

/** "Free", or "₹1,000 + 18% GST" (per person). */
export const priceLabel = (price, gstRate) => {
  if (!(Number(price) > 0)) return 'Free';
  return Number(gstRate) > 0 ? `${fmtMoney(price)} + ${gstRate}% GST` : fmtMoney(price);
};

export const KIND = {
  INDIVIDUAL: { label: 'Individual', hint: 'One person' },
  GROUP: { label: 'Group', hint: 'Several people, one group name' },
  COMPANY: { label: 'Company', hint: 'A company registering its people' },
};

export const FORM_FIELDS = [
  { key: 'email', label: 'Email' },
  { key: 'phone', label: 'Phone' },
  { key: 'designation', label: 'Designation' },
  { key: 'organization', label: 'Organisation' },
  { key: 'city', label: 'City' },
  { key: 'id_number', label: 'ID (type + last 4 digits only)' },
];

export const ID_TYPES = ['Aadhaar', 'PAN', 'Driving licence', 'Passport', 'Voter ID', 'Employee ID', 'Other'];

export const Badge = ({ className = '', children }) => (
  <span className={`ah-badge ${className}`}>{children}</span>
);

/** Save a blob response (axios responseType: 'blob') as a file. */
export const saveBlob = (response, fallbackName) => {
  const disposition = response.headers?.['content-disposition'] || '';
  const match = /filename="?([^"]+)"?/.exec(disposition);
  const url = URL.createObjectURL(response.data);
  const a = document.createElement('a');
  a.href = url;
  a.download = match ? match[1] : fallbackName;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
};

export const copyText = async (text) => {
  try {
    await navigator.clipboard.writeText(text);
    return true;
  } catch {
    const area = document.createElement('textarea');
    area.value = text;
    document.body.appendChild(area);
    area.select();
    const ok = document.execCommand('copy');
    area.remove();
    return ok;
  }
};

/** Day number and short month of an event-local 'YYYY-MM-DDTHH:MM' string. */
export const dateParts = (value) => {
  const d = parts(value);
  if (!d) return { day: '', month: '', weekday: '' };
  return {
    day: d.getDate(),
    month: d.toLocaleDateString('en-IN', { month: 'short' }),
    weekday: d.toLocaleDateString('en-IN', { weekday: 'short' }),
  };
};

/** Download an .ics file so the attendee can add the event to their calendar. */
export const downloadIcs = ({ title, start_at: start, end_at: end, timezone, venue, description, url }) => {
  const stamp = (v) => (v || '').replace(/[-:]/g, '').slice(0, 13) + '00';
  const esc = (v) => String(v || '').replace(/\\/g, '\\\\').replace(/\n/g, '\\n').replace(/[,;]/g, (m) => `\\${m}`);
  const lines = [
    'BEGIN:VCALENDAR', 'VERSION:2.0', 'PRODID:-//AccessHub//Events//EN', 'BEGIN:VEVENT',
    `UID:${stamp(start)}-${Math.random().toString(36).slice(2)}@accesshub`,
    `DTSTAMP:${new Date().toISOString().replace(/[-:]/g, '').slice(0, 15)}Z`,
    `DTSTART;TZID=${timezone}:${stamp(start)}`,
    `DTEND;TZID=${timezone}:${stamp(end)}`,
    `SUMMARY:${esc(title)}`,
    venue && `LOCATION:${esc(venue)}`,
    (description || url) && `DESCRIPTION:${esc([description, url].filter(Boolean).join('\n\n'))}`,
    url && `URL:${url}`,
    'END:VEVENT', 'END:VCALENDAR',
  ].filter(Boolean);
  const blob = new Blob([lines.join('\r\n')], { type: 'text/calendar;charset=utf-8' });
  const a = document.createElement('a');
  a.href = URL.createObjectURL(blob);
  a.download = `${(title || 'event').replace(/[^a-z0-9]+/gi, '-').toLowerCase()}.ics`;
  document.body.appendChild(a);
  a.click();
  a.remove();
};

/** Native share sheet on phones; copies the link elsewhere. Returns 'shared' | 'copied' | null. */
export const shareLink = async (title, url) => {
  if (navigator.share) {
    try {
      await navigator.share({ title, url });
      return 'shared';
    } catch {
      return null;
    }
  }
  return (await copyText(url)) ? 'copied' : null;
};
