/**
 * Event pass design tokens for the on-screen pass and the editors. They mirror
 * the PDF's theme (backend app/services/event_pass/theme.py), so the pass on
 * screen and the downloaded PDF look like the same object.
 */

export const PASS = {
  // Same family as the PDF pass (backend app/assets/fonts); loaded in public/index.html
  font: "'Poppins', 'Inter', -apple-system, 'Segoe UI', sans-serif",
  navy950: '#070B24',
  navy900: '#0B1033',
  indigo700: '#3730A3',
  indigo600: '#4F46E5',
  indigo100: '#E0E7FF',
  indigo50: '#EEF2FF',
  blue600: '#2563EB',
  ink: '#0F1A3D',
  inkMuted: '#46507A',
  inkSubtle: '#7480A6',
  line: '#E1E5F2',
  surface: '#F6F7FC',
  headerLabel: '#A5B4FC',
  defaultPrimary: '#3730A3',
  defaultAccent: '#2563EB',
};

export const PASS_CATEGORIES = {
  GENERAL: { label: 'General', long: 'General Admission', fill: '#2563EB', text: '#FFFFFF', access: 'General admission',
    hint: 'Standard entry' },
  VIP: { label: 'VIP', long: 'VIP Pass', fill: '#C9A227', text: '#1C1503', access: 'VIP access',
    hint: 'Premium guests' },
  SPEAKER: { label: 'Speaker', long: 'Speaker Pass', fill: '#7C3AED', text: '#FFFFFF', access: 'Speaker access',
    hint: 'Speakers and panelists' },
  STAFF: { label: 'Staff', long: 'Staff Pass', fill: '#0F766E', text: '#FFFFFF', access: 'Staff access',
    hint: 'Crew, volunteers, organisers' },
  GROUP: { label: 'Group', long: 'Group Pass', fill: '#4F46E5', text: '#FFFFFF', access: 'Group admission',
    hint: 'Several people, one pass' },
};

export const categoryOf = (key) => PASS_CATEGORIES[(key || '').toUpperCase()] || PASS_CATEGORIES.GENERAL;

/** Default category for a registration type kind (matches the backend). */
export const defaultCategory = (kind) => (kind === 'GROUP' || kind === 'COMPANY' ? 'GROUP' : 'GENERAL');

export const PASS_STATUS = {
  CONFIRMED: { label: 'Confirmed', bg: '#DCFCE7', fg: '#166534' },
  PENDING: { label: 'Awaiting approval', bg: '#FEF3C7', fg: '#92400E' },
  PAYMENT_DUE: { label: 'Awaiting payment', bg: '#FEF3C7', fg: '#92400E' },
  REJECTED: { label: 'Not approved', bg: '#FEE2E2', fg: '#991B1B' },
  CANCELLED: { label: 'Cancelled', bg: '#EEF0F5', fg: '#475569' },
  EVENT_CANCELLED: { label: 'Event cancelled', bg: '#FEE2E2', fg: '#991B1B' },
};

export const PASS_FORMATS = [
  { id: 'a4', label: 'A4', hint: 'Full page, for printing' },
  { id: 'ticket', label: 'Ticket', hint: 'Compact, for phones' },
];

/** Initials for an organisation without a logo. */
export const initials = (name) =>
  (name || '').replace(/-/g, ' ').split(/\s+/).filter((w) => /^[\p{L}\p{N}]/u.test(w)).slice(0, 2)
    .map((w) => w[0].toUpperCase()).join('') || '•';

/** White or navy text on a colour, whichever reads better. */
export const readableOn = (hex) => {
  const m = /^#?([0-9a-f]{6})$/i.exec(hex || '');
  if (!m) return '#FFFFFF';
  const n = parseInt(m[1], 16);
  const [r, g, b] = [(n >> 16) & 255, (n >> 8) & 255, n & 255].map((v) => v / 255);
  return 0.2126 * r + 0.7152 * g + 0.0722 * b > 0.62 ? PASS.navy900 : '#FFFFFF';
};

const IMAGE_RULES = {
  logo: { maxBytes: 8 * 1024 * 1024, maxSide: 800, type: 'image/png' },
  banner: { maxBytes: 20 * 1024 * 1024, maxSide: 2400, type: 'image/jpeg' },
};

/**
 * A picked image file -> data URL, scaled down in the browser first so a phone
 * photo uploads quickly. The server checks and re-encodes it again anyway.
 * Rejects with a readable message.
 */
export const readImageFile = (file, kind) => new Promise((resolve, reject) => {
  const rules = IMAGE_RULES[kind];
  if (!file) return reject(new Error('No file chosen'));
  if (!/^image\/(png|jpe?g|webp)$/i.test(file.type)) return reject(new Error('Use a PNG, JPG or WebP image'));
  if (file.size > rules.maxBytes) return reject(new Error(`Use an image under ${Math.round(rules.maxBytes / 1048576)} MB`));
  const url = URL.createObjectURL(file);
  const img = new Image();
  img.onload = () => {
    const scale = Math.min(1, rules.maxSide / Math.max(img.width, img.height));
    const canvas = document.createElement('canvas');
    canvas.width = Math.max(1, Math.round(img.width * scale));
    canvas.height = Math.max(1, Math.round(img.height * scale));
    const ctx = canvas.getContext('2d');
    if (rules.type === 'image/jpeg') {
      ctx.fillStyle = '#FFFFFF';
      ctx.fillRect(0, 0, canvas.width, canvas.height);
    }
    ctx.drawImage(img, 0, 0, canvas.width, canvas.height);
    URL.revokeObjectURL(url);
    resolve(canvas.toDataURL(rules.type, 0.9));
  };
  img.onerror = () => { URL.revokeObjectURL(url); reject(new Error('This image could not be read')); };
  img.src = url;
});
