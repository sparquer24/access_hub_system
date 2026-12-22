import { useEffect, useState } from 'react';
import { API_BASE } from '../../config';
import './onboarding.css';

export const base = '/api/v2/onboarding';
export const steps = ['Personal information', 'Contact & address', 'Photo & documents', 'Face capture',
  'Emergency contact', 'Job details', 'Review & submit'];
export const poses = ['front', 'left', 'right', 'up', 'down'];
export const labels = {
  full_name: 'Full name', date_of_birth: 'Date of birth', gender: 'Gender', phone_number: 'Phone number',
  address: 'Home address with postal code', contact_name: 'Contact name', relation: 'Relationship',
  contact_phone: 'Emergency phone', portrait: 'Profile photo', identity: 'Proof of identity',
  address_proof: 'Proof of address', job_note: 'Suggest a correction (optional)', face: 'Face capture',
  attendance: 'Attendance choice'
};
export const fields = [
  ['full_name', 'date_of_birth', 'gender'], ['phone_number', 'address'], [], ['attendance'],
  ['contact_name', 'relation', 'contact_phone'], ['job_note']
];
export const types = {full_time: 'Full time', part_time: 'Part time', contract: 'Contract', intern: 'Intern'};
export const states = {
  invited: 'Invited', progress: 'In progress', submitted: 'Submitted', changes: 'Needs changes',
  approved: 'Approved', expired: 'Expired', revoked: 'Revoked', locked: 'Locked'
};
export const message = err => err.response?.data?.message || err.message || 'Please try again.';

export async function applicant(path, session, data, version) {
  const headers = session ? {'X-Onboarding-Session': session} : {};
  const file = data instanceof Blob;
  if (file) headers['X-Draft-Version'] = String(version);
  else if (data) headers['Content-Type'] = 'application/json';
  const response = await fetch(API_BASE + base + path, {
    method: file ? 'PUT' : data ? 'POST' : 'GET', headers,
    body: file ? data : JSON.stringify(data), credentials: 'omit', cache: 'no-store'
  });
  if (!response.ok) {
    const info = await response.json().catch(() => ({}));
    const err = new Error(info.message || 'Request failed. Check the connection and retry.');
    err.status = response.status;
    throw err;
  }
  return data ? response.json() : response.blob();
}

export function Preview({kind, load}) {
  const [url, setUrl] = useState('');
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  useEffect(() => () => { if (url) URL.revokeObjectURL(url); }, [url]);
  async function toggle() {
    if (url) return setUrl('');
    setBusy(true);
    setError('');
    try { setUrl(URL.createObjectURL(await load(kind))); }
    catch { setError('Cannot open the file. Try again or reopen this application.'); }
    finally { setBusy(false); }
  }
  return <div>
    <button type="button" className="ob-link" onClick={toggle} disabled={busy} aria-expanded={!!url}>
      {busy ? 'Opening…' : url ? 'Hide' : 'View'} {labels[kind].toLowerCase()}
    </button>
    {error && <p role="alert">{error}</p>}
    {url && <img src={url} alt={labels[kind]} />}
  </div>;
}

export function Job({job}) {
  return <dl className="ob-grid">
    {Object.entries({Department: job.department, Designation: job.designation, 'Employment type': types[job.employment_type],
      'Joining date': job.joining_date, Shift: job.shift || 'Unassigned', 'Employee code': 'Assigned on approval'})
      .map(([key, value]) => <div key={key}><dt>{key}</dt><dd>{value}</dd></div>)}
  </dl>;
}

export function Summary({row, edit, load}) {
  return steps.slice(0, 6).map((title, index) => <section className="ob-item" key={title}>
    <div className="ob-between"><h3>{title}</h3>
      {edit && (!row.correction || row.correction.step === index) &&
        <button type="button" className="ob-link" aria-label={'Edit ' + title} onClick={() => edit(index)}>Edit</button>}
    </div>
    {index === 1 && <p>{row.email}</p>}
    {index === 2 && ['portrait', ...row.job.documents].map(kind => row.files.includes(kind)
      ? <Preview key={kind} load={load} kind={kind} />
      : <p key={kind}>Missing {labels[kind].toLowerCase()}</p>)}
    {index === 3 && <p>{row.values.attendance === 'assistance' ? 'Attendance assistance requested' :
      poses.filter(p => row.files.includes(p)).length + ' of 5 attendance views captured'}</p>}
    {index === 5 && <Job job={row.job} />}
    {fields[index].filter(k => k !== 'attendance' && row.values[k]).map(key =>
      <p key={key}><strong>{key === 'job_note' ? 'Employee note' : labels[key]}</strong> · {row.values[key]}</p>)}
  </section>);
}
