import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import api from '../../services/api';
import { Summary, base, labels, message, states, steps, types } from './shared';
import './onboarding.css';

const EMPTY_FORM = {
  name: '', email: '', department_id: '', designation: '', joining_date: '', employment_type: 'full_time',
  shift_id: '', address_proof: false, email_code: false,
};

// What a reviewer can send back: a whole section, or one file
const correctionOptions = documents => [
  { value: 'step:0', label: steps[0], step: 0 },
  { value: 'step:1', label: steps[1], step: 1 },
  ...['portrait', ...documents].map(kind => ({ value: 'file:' + kind, label: labels[kind], step: 2, kind })),
  { value: 'step:3', label: steps[3], step: 3 },
  { value: 'step:4', label: steps[4], step: 4 },
  { value: 'step:5', label: steps[5], step: 5 },
];

const inviteLink = token => `${window.location.origin}/onboard#${token}`;

function hint(row) {
  switch (row.status) {
    case 'submitted': return 'Ready for your review';
    case 'progress': return `Step ${row.step + 1} of 7 · ${steps[row.step]}`;
    case 'invited': return 'Waiting for the employee';
    case 'changes': return 'Changes requested';
    case 'approved': return row.enrollment ? `Attendance photos: ${String(row.enrollment).replace(/_/g, ' ')}` : 'Employee created';
    case 'locked': return 'Too many wrong codes. Issue a new link';
    case 'expired': return 'Link expired. Issue a new link';
    default: return 'Link disabled';
  }
}

export default function OnboardingQueue({ organizationId, onApproved }) {
  const path = `${base}/organizations/${organizationId}`;
  const [data, setData] = useState({ items: [], departments: [], shifts: [], email_enabled: false });
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const [screen, setScreen] = useState('list');   // list | invite | detail | request | revoke
  const [current, setCurrent] = useState(null);
  const [credentials, setCredentials] = useState(null);   // the link and code, shown once
  const [form, setForm] = useState(EMPTY_FORM);
  const [search, setSearch] = useState('');
  const [filter, setFilter] = useState('');
  const [checked, setChecked] = useState(false);
  const [resolved, setResolved] = useState(false);
  const [copied, setCopied] = useState('');
  const [correction, setCorrection] = useState({ value: 'step:0', note: '' });
  const [emailCode, setEmailCode] = useState(false);
  const firstLoad = useRef(true);
  const heading = useRef(null);

  const load = useCallback(async () => {
    try {
      const res = await api.get(path);
      setData(res.data);
      if (firstLoad.current) {
        firstLoad.current = false;
        // Default to what needs action
        if (res.data.items.some(item => item.status === 'submitted')) setFilter('submitted');
      }
      setError('');
    } catch (err) {
      setError(message(err));
    } finally {
      setLoading(false);
    }
  }, [path]);

  useEffect(() => { load(); }, [load]);
  useEffect(() => { heading.current?.focus({ preventScroll: true }); }, [screen]);

  const counts = useMemo(() => {
    const result = {};
    data.items.forEach(item => { result[item.status] = (result[item.status] || 0) + 1; });
    return result;
  }, [data.items]);

  const shown = useMemo(() => {
    const term = search.toLowerCase().trim();
    return data.items.filter(item => (!filter || item.status === filter) &&
      [item.name, item.email, item.job.department, item.job.designation].join(' ').toLowerCase().includes(term));
  }, [data.items, filter, search]);

  const loadFile = useCallback(async kind => {
    const res = await api.get(`${path}/${current.id}/files/${kind}`, { responseType: 'blob' });
    return res.data;
  }, [path, current]);

  async function run(work) {
    setBusy(true);
    setError('');
    try { await work(); }
    catch (err) {
      setError(message(err));
      // Someone else changed it: show the current state
      if (err.response?.status === 409 && current) openDetail(current.id, true);
    } finally { setBusy(false); }
  }

  async function openDetail(id, keepCredentials = false) {
    const res = await api.get(`${path}/${id}`);
    setCurrent(res.data.application);
    if (!keepCredentials) setCredentials(null);
    setChecked(false);
    setResolved(false);
    setCopied('');
    setScreen('detail');
  }

  const setField = key => event => {
    const value = event.target.type === 'checkbox' ? event.target.checked : event.target.value;
    setForm(prev => ({ ...prev, [key]: value }));
  };

  function sendInvite(event) {
    event.preventDefault();
    run(async () => {
      const { address_proof: wantsAddress, ...rest } = form;
      const body = {
        ...rest,
        documents: wantsAddress ? ['identity', 'address_proof'] : ['identity'],
        email_code: !!(form.email_code && data.email_enabled),
      };
      const res = await api.post(path, body);
      setCurrent(res.data.application);
      setCredentials({ token: res.data.token, code: res.data.code });
      setForm(EMPTY_FORM);
      setScreen('detail');
      await load();
    });
  }

  function act(action, extra = {}) {
    run(async () => {
      const res = await api.post(`${path}/${current.id}`, { version: current.version, action, ...extra });
      setCurrent(res.data.application);
      setCredentials(res.data.token ? { token: res.data.token, code: res.data.code } : null);
      setChecked(false);
      setResolved(false);
      setScreen('detail');
      await load();
      if (action === 'approve' && onApproved) onApproved();
    });
  }

  function sendCorrection(event) {
    event.preventDefault();
    const option = correctionOptions(current.job.documents).find(item => item.value === correction.value);
    act('changes', { step: option.step, kind: option.kind, note: correction.note });
  }

  async function copy(text, what) {
    try {
      await navigator.clipboard.writeText(text);
      setCopied(`${what} copied.`);
    } catch {
      setCopied(`Select the ${what.toLowerCase()} above and copy it.`);
    }
  }

  if (loading) return <div className="ob"><p role="status">Loading onboarding…</p></div>;

  const review = current?.status === 'submitted';
  const open = current && ['invited', 'progress', 'changes', 'locked', 'expired'].includes(current.status);

  return (
    <div className="ob">
      {error && <div className="ob-warn" role="alert">{error}</div>}

      {screen === 'list' && <>
        <div className="ob-between">
          <div>
            <div className="ob-eyebrow">Employees</div>
            <h1 tabIndex={-1} ref={heading}>Onboarding</h1>
            <p>{counts.submitted
              ? `${counts.submitted} ${counts.submitted === 1 ? 'application needs' : 'applications need'} your review.`
              : 'You are up to date on reviews.'}</p>
          </div>
          <button type="button" className="ob-primary" data-help-target="onboarding.invite" onClick={() => { setError(''); setScreen('invite'); }}>＋ Invite employee</button>
        </div>
        <section className="ob-panel" style={{ marginTop: 22 }} aria-label="Invitations">
          <div className="ob-tools">
            <input type="search" aria-label="Search name, email or department" placeholder="Name, email or department"
              value={search} onChange={e => setSearch(e.target.value)} />
            <select aria-label="Filter by status" value={filter} onChange={e => setFilter(e.target.value)}>
              <option value="">All statuses ({data.items.length})</option>
              {Object.entries(states).map(([key, name]) =>
                <option key={key} value={key}>{name} ({counts[key] || 0})</option>)}
            </select>
          </div>
          <div className="ob-entry ob-head" aria-hidden="true">
            <span>Employee</span><span>Department</span><span>Status</span><span>Next step</span><span>Action</span>
          </div>
          <div aria-live="polite">
            {shown.length === 0 && <p className="ob-empty">{data.items.length
              ? 'No matching invitations. Try a different name or status.'
              : 'No invitations yet. Invite an employee to start.'}</p>}
            {shown.map(item => (
              <article className="ob-entry" key={item.id}>
                <strong>{item.name}</strong>
                <span className="ob-muted">{item.job.department}</span>
                <span className={'ob-badge ' + item.status}>{states[item.status]}</span>
                <small>{hint(item)}</small>
                <button type="button" className={item.status === 'submitted' ? 'ob-primary' : ''}
                  aria-label={`${item.status === 'submitted' ? 'Review' : 'View'} ${item.name}`}
                  onClick={() => run(() => openDetail(item.id))}>
                  {item.status === 'submitted' ? 'Review' : 'View'}
                </button>
              </article>
            ))}
          </div>
        </section>
      </>}

      {screen === 'invite' && (
        <section className="ob-panel ob-sheet ob-narrow">
          <button type="button" className="ob-link" onClick={() => setScreen('list')}>← All invitations</button>
          <h1 tabIndex={-1} ref={heading}>Invite an employee</h1>
          <p>Fill in the job details once. The employee confirms them.</p>
          {data.departments.length === 0
            ? <div className="ob-warn">Add an active department first (Employees → Departments).</div>
            : <form onSubmit={sendInvite} autoComplete="off">
              <div className="ob-fields">
                <label>Full name<input required maxLength={255} value={form.name} onChange={setField('name')} /></label>
                <label>Invitation email<input required type="email" maxLength={120} value={form.email} onChange={setField('email')} /></label>
                <label>Department
                  <select required value={form.department_id} onChange={setField('department_id')}>
                    <option value="">Select…</option>
                    {data.departments.map(d => <option key={d.id} value={d.id}>{d.name}</option>)}
                  </select>
                </label>
                <label>Designation<input required maxLength={128} value={form.designation} onChange={setField('designation')} /></label>
                <label>Joining date<input required type="date" value={form.joining_date} onChange={setField('joining_date')} /></label>
                <label>Employment type
                  <select value={form.employment_type} onChange={setField('employment_type')}>
                    {Object.entries(types).map(([key, name]) => <option key={key} value={key}>{name}</option>)}
                  </select>
                </label>
                {data.shifts.length > 0 && <label>Shift (optional)
                  <select value={form.shift_id} onChange={setField('shift_id')}>
                    <option value="">Unassigned</option>
                    {data.shifts.map(s => <option key={s.id} value={s.id}>{s.name}</option>)}
                  </select>
                </label>}
              </div>
              <div className="ob-note">The employee always adds a profile photo and proof of identity. The personal link expires in 7 days.</div>
              <label className="ob-check"><input type="checkbox" checked={form.address_proof} onChange={setField('address_proof')} />Also require proof of address</label>
              {data.email_enabled
                ? <label className="ob-check"><input type="checkbox" checked={form.email_code} onChange={setField('email_code')} />Email the verification code to the employee (otherwise you pass it on yourself)</label>
                : <small>Email delivery is not configured, so you will share the link and code yourself.</small>}
              <div className="ob-buttons">
                <button type="button" onClick={() => setScreen('list')}>Cancel</button>
                <button type="submit" className="ob-primary" disabled={busy}>{busy ? 'Creating…' : 'Create link'}</button>
              </div>
            </form>}
        </section>
      )}

      {screen === 'detail' && current && (
        <section className="ob-panel ob-sheet ob-narrow">
          <button type="button" className="ob-link" onClick={() => { setScreen('list'); setCredentials(null); }}>← All invitations</button>
          <div className="ob-between">
            <h1 tabIndex={-1} ref={heading}>{current.name}</h1>
            <span className={'ob-badge ' + current.status}>{states[current.status]}</span>
          </div>
          <p>{current.job.department} · {current.job.designation} · {current.email}</p>

          {credentials && (
            <div className="ob-ok" role="status">
              <h2>Personal link{credentials.code ? ' and code' : ''}</h2>
              <p style={{ color: 'inherit' }}>
                {credentials.code
                  ? 'Share the link and the code through different channels. They are shown only now.'
                  : 'The code was emailed to the employee. The link is shown only now.'}
              </p>
              <code className="ob-secret" aria-label="Personal link">{inviteLink(credentials.token)}</code>
              {credentials.code && <p className="ob-code" aria-label="Verification code" style={{ color: 'inherit' }}>{credentials.code}</p>}
              <div className="ob-row" style={{ marginTop: 10 }}>
                <button type="button" onClick={() => copy(inviteLink(credentials.token), 'Link')}>Copy link</button>
                {credentials.code && <button type="button" onClick={() => copy(credentials.code, 'Code')}>Copy code</button>}
              </div>
              {copied && <small role="status">{copied}</small>}
            </div>
          )}

          {current.status === 'changes' && current.correction &&
            <div className="ob-warn">Changes requested · {current.correction.note}</div>}
          {!review && <div className="ob-note">{hint(current)}</div>}

          {review && <>
            <div className="ob-note">Check each section before approving.</div>
            <Summary row={current} load={loadFile} />
            {current.values?.job_note && (
              <label className="ob-check"><input type="checkbox" checked={resolved} onChange={e => setResolved(e.target.checked)} />
                I handled the employee’s job note: “{current.values.job_note}”</label>
            )}
            <label className="ob-check"><input type="checkbox" checked={checked} onChange={e => setChecked(e.target.checked)} />
              I checked the documents and the job assignment.</label>
            <div className="ob-buttons">
              <button type="button" onClick={() => { setCorrection({ value: 'step:0', note: '' }); setScreen('request'); }}>Request changes</button>
              <button type="button" className="ob-primary" disabled={busy || !checked || (!!current.values?.job_note && !resolved)}
                onClick={() => act('approve', { confirmed: true, resolved: resolved || undefined })}>
                {busy ? 'Approving…' : 'Approve employee'}
              </button>
            </div>
          </>}

          {current.status === 'approved' && (
            <div className="ob-item">
              <h2>Approved</h2>
              <p>The employee record was created. Sign-in access stays off until you grant it in Employee Access.</p>
              <p>Attendance photos: {String(current.enrollment || 'not requested').replace(/_/g, ' ')}</p>
            </div>
          )}

          {open && <>
            {data.email_enabled && <label className="ob-check"><input type="checkbox" checked={emailCode} onChange={e => setEmailCode(e.target.checked)} />Email the new code to the employee</label>}
            <div className="ob-buttons">
              <button type="button" className="ob-danger" onClick={() => setScreen('revoke')}>Revoke link</button>
              <button type="button" className="ob-primary" disabled={busy}
                onClick={() => act('reissue', { email_code: !!(emailCode && data.email_enabled) })}>Issue a new link</button>
            </div>
          </>}

          {current.history?.length > 0 && (
            <details style={{ marginTop: 20 }}>
              <summary>History</summary>
              <ul className="ob-history">
                {[...current.history].reverse().map((entry, i) =>
                  <li key={i}>{entry.event.replace(/_/g, ' ')} · {new Date(entry.at).toLocaleString()}</li>)}
              </ul>
            </details>
          )}
        </section>
      )}

      {screen === 'request' && current && (
        <section className="ob-panel ob-sheet ob-narrow">
          <button type="button" className="ob-link" onClick={() => setScreen('detail')}>← Review</button>
          <h1 tabIndex={-1} ref={heading}>Request a correction</h1>
          <p>{current.name} goes straight to the flagged item. Everything else stays as accepted.</p>
          <form onSubmit={sendCorrection}>
            <div className="ob-fields">
              <label className="ob-wide">Item to correct
                <select value={correction.value} onChange={e => setCorrection({ ...correction, value: e.target.value })}>
                  {correctionOptions(current.job.documents).map(o => <option key={o.value} value={o.value}>{o.label}</option>)}
                </select>
              </label>
              <label className="ob-wide">What needs to change?
                <textarea required rows={3} maxLength={500} value={correction.note}
                  onChange={e => setCorrection({ ...correction, note: e.target.value })} />
              </label>
            </div>
            <div className="ob-buttons">
              <button type="button" onClick={() => setScreen('detail')}>Cancel</button>
              <button type="submit" className="ob-primary" disabled={busy}>{busy ? 'Sending…' : 'Send request'}</button>
            </div>
          </form>
        </section>
      )}

      {screen === 'revoke' && current && (
        <section className="ob-panel ob-sheet ob-narrow">
          <h1 tabIndex={-1} ref={heading}>Revoke this invitation?</h1>
          <p>{current.name} loses access to the application, and everything they entered is deleted.</p>
          <div className="ob-buttons">
            <button type="button" onClick={() => setScreen('detail')}>Cancel</button>
            <button type="button" className="ob-primary" disabled={busy} onClick={() => act('revoke')}>Revoke link</button>
          </div>
        </section>
      )}
    </div>
  );
}
