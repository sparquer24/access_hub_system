// Full IANA timezone list for organization settings, labelled with the
// current UTC offset ("(UTC+05:30) Asia/Kolkata"). Offsets are computed
// for today, so they follow daylight saving instead of a fixed
// abbreviation like "EST" that is wrong half the year.

// Used only by browsers without Intl.supportedValuesOf (Safari < 15.4).
const FALLBACK_ZONES = [
  'UTC',
  'Pacific/Honolulu', 'America/Anchorage', 'America/Los_Angeles', 'America/Denver',
  'America/Chicago', 'America/New_York', 'America/Toronto', 'America/Mexico_City',
  'America/Bogota', 'America/Sao_Paulo', 'America/Argentina/Buenos_Aires',
  'Europe/London', 'Europe/Dublin', 'Europe/Lisbon', 'Europe/Paris', 'Europe/Berlin',
  'Europe/Madrid', 'Europe/Rome', 'Europe/Amsterdam', 'Europe/Stockholm',
  'Europe/Warsaw', 'Europe/Athens', 'Europe/Istanbul', 'Europe/Moscow',
  'Africa/Lagos', 'Africa/Cairo', 'Africa/Johannesburg', 'Africa/Nairobi',
  'Asia/Riyadh', 'Asia/Qatar', 'Asia/Dubai', 'Asia/Karachi', 'Asia/Kolkata',
  'Asia/Colombo', 'Asia/Kathmandu', 'Asia/Dhaka', 'Asia/Bangkok', 'Asia/Jakarta',
  'Asia/Singapore', 'Asia/Kuala_Lumpur', 'Asia/Manila', 'Asia/Hong_Kong',
  'Asia/Shanghai', 'Asia/Tokyo', 'Asia/Seoul', 'Australia/Perth',
  'Australia/Adelaide', 'Australia/Sydney', 'Pacific/Auckland',
];

// Chrome/Node (CLDR) still report some zones by their legacy names. Map them
// to the current IANA names, which is what the backend stores.
const LEGACY_ALIASES = {
  'Asia/Calcutta': 'Asia/Kolkata',
  'Asia/Katmandu': 'Asia/Kathmandu',
  'Asia/Saigon': 'Asia/Ho_Chi_Minh',
  'Asia/Rangoon': 'Asia/Yangon',
  'Europe/Kiev': 'Europe/Kyiv',
  'America/Godthab': 'America/Nuuk',
  'Atlantic/Faeroe': 'Atlantic/Faroe',
  'Pacific/Enderbury': 'Pacific/Kanton',
  'Pacific/Truk': 'Pacific/Chuuk',
  'Pacific/Ponape': 'Pacific/Pohnpei',
};

const offsetMinutes = (timeZone, date) => {
  const local = new Date(date.toLocaleString('en-US', { timeZone }));
  const utc = new Date(date.toLocaleString('en-US', { timeZone: 'UTC' }));
  return Math.round((local - utc) / 60000);
};

const formatOffset = (minutes) => {
  const sign = minutes < 0 ? '-' : '+';
  const abs = Math.abs(minutes);
  const hh = String(Math.floor(abs / 60)).padStart(2, '0');
  const mm = String(abs % 60).padStart(2, '0');
  return `UTC${sign}${hh}:${mm}`;
};

let cached = null;

/** [{ value: 'Asia/Kolkata', label: '(UTC+05:30) Asia/Kolkata', offset: 330 }], sorted by offset. */
export const getTimezoneOptions = () => {
  if (cached) return cached;

  let zones = [];
  try {
    if (typeof Intl.supportedValuesOf === 'function') {
      zones = Intl.supportedValuesOf('timeZone');
    }
  } catch {
    /* fallback list below */
  }

  const unique = new Set(
    [...FALLBACK_ZONES, ...zones].map((zone) => LEGACY_ALIASES[zone] || zone)
  );

  cached = [...unique]
    .map(toOption)
    .filter(Boolean)
    .sort((a, b) => a.offset - b.offset || a.value.localeCompare(b.value));

  return cached;
};

const toOption = (value) => {
  try {
    const offset = offsetMinutes(value, new Date());
    return { value, offset, label: `(${formatOffset(offset)}) ${value.replaceAll('_', ' ')}` };
  } catch {
    return null; // zone unknown to this browser
  }
};

/** Options guaranteed to contain `current`, so a saved value always renders. */
export const getTimezoneOptionsWith = (current) => {
  const options = getTimezoneOptions();
  if (!current || options.some((o) => o.value === current)) return options;
  return [toOption(current) || { value: current, label: current, offset: 0 }, ...options];
};

/** The viewer's browser timezone — a sensible default for a new organization. */
export const getBrowserTimezone = () => {
  try {
    const zone = Intl.DateTimeFormat().resolvedOptions().timeZone || 'UTC';
    return LEGACY_ALIASES[zone] || zone;
  } catch {
    return 'UTC';
  }
};
