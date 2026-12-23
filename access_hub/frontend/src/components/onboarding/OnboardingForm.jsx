import { useCallback, useEffect, useRef, useState } from 'react';
import { CAPTURE_STEPS } from '../../utils/faceAngles';
import { Job, Preview, Summary, applicant, fields, labels, poses, steps } from './shared';
import './onboarding.css';
import HelpButton from '../help/HelpButton';

const prompts = [
  'Use the name shown on your identity document.',
  'We will use these details to contact you about your application.',
  'Add one file at a time: JPG or PNG (documents can also be a PDF), up to 5 MB each.',
  'Your employer uses face recognition for attendance. You can ask for another option instead.',
  'Who should we call if you need help at work?',
  'Your team filled in your assignment. Suggest a correction if anything looks wrong.',
  'Check your information before sending it.',
];
const poseText = Object.fromEntries(CAPTURE_STEPS.map(step => [step.key, step]));
const PHONE = /^\+?[0-9 ()-]+$/;

const phoneOk = value => PHONE.test((value || '').trim()) && (value || '').replace(/\D/g, '').length >= 7;
const problem = err => (err.status ? err.message : 'Check the connection and try again.');

function Screen({ title, children, org }) {
  const heading = useRef(null);
  useEffect(() => { heading.current?.focus({ preventScroll: true }); }, [title]);
  return (
    <div className="ob ob-page">
      <header className="ob-top"><div><span className="ob-brand">AccessHub</span>{org && <span className="ob-org">{org}</span>}<span style={{ marginLeft: 'auto' }}><HelpButton /></span></div></header>
      <main className="ob-main">
        <section className="ob-panel ob-sheet ob-narrow">
          <h1 tabIndex={-1} ref={heading}>{title}</h1>
          {children}
        </section>
      </main>
    </div>
  );
}

export default function OnboardingForm() {
  // The link carries the invitation in the #fragment: it never reaches a server log or a referrer
  const [token] = useState(() => decodeURIComponent((window.location.hash || '').replace(/^#(t=)?/, '')));
  const [screen, setScreen] = useState('verify');   // verify | welcome | step | submitted | saved
  const [session, setSession] = useState('');
  const [app, setApp] = useState(null);
  const [values, setValues] = useState({});
  const [code, setCode] = useState('');
  const [notice, setNotice] = useState('');
  const [error, setError] = useState('');
  const [saving, setSaving] = useState('');
  const [busy, setBusy] = useState('');
  const [editing, setEditing] = useState(false);
  const [confirmed, setConfirmed] = useState(false);
  const [consent, setConsent] = useState(false);
  const [cameraOn, setCameraOn] = useState(false);
  const videoRef = useRef(null);
  const streamRef = useRef(null);
  const heading = useRef(null);

  const step = app?.step;

  const stopCamera = useCallback(() => {
    streamRef.current?.getTracks().forEach(track => track.stop());
    streamRef.current = null;
    if (videoRef.current) videoRef.current.srcObject = null;
    setCameraOn(false);
  }, []);
  useEffect(() => stopCamera, [stopCamera]);
  useEffect(() => { if (step !== 3) stopCamera(); }, [step, stopCamera]);
  useEffect(() => {
    if (cameraOn && videoRef.current && streamRef.current) {
      videoRef.current.srcObject = streamRef.current;
      videoRef.current.play?.().catch(() => {});
    }
  }, [cameraOn]);
  useEffect(() => { if (screen === 'step') heading.current?.focus({ preventScroll: true }); }, [screen, step]);

  // The session or version is no longer valid: ask for the code again, keeping the saved answers on the server
  function fail(err) {
    if (err.status === 401 || err.status === 409) {
      stopCamera();
      setSession('');
      setApp(null);
      setScreen('verify');
      setNotice(err.status === 409
        ? 'This application changed in another window. Enter your code again to continue.'
        : err.message);
      return;
    }
    setError(problem(err));
    setSaving('retry');
  }

  async function verify(event) {
    event.preventDefault();
    setError('');
    setBusy('verify');
    try {
      const res = await applicant('/verify', '', { token, code: code.replace(/\s/g, '') });
      setSession(res.session);
      setApp(res.application);
      setValues(res.application.values || {});
      setScreen('welcome');
      setNotice('');
      setCode('');
    } catch (err) {
      setError(problem(err));
    } finally { setBusy(''); }
  }

  async function draft(body, version = app.version) {
    setSaving('saving');
    setError('');
    try {
      const res = await applicant('/draft', session, { version, ...body });
      if (res.application) setApp(res.application);
      setSaving('saved');
      return res;
    } catch (err) {
      fail(err);
      throw err;
    }
  }

  async function upload(kind, file) {
    if (!file) return;
    setBusy(kind);
    setError('');
    try {
      const res = await applicant('/files/' + kind, session, file, app.version);
      setApp(res.application);
      setSaving('saved');
    } catch (err) { fail(err); }
    finally { setBusy(''); }
  }

  const loadFile = useCallback(kind => applicant('/files/' + kind, session), [session]);

  const pick = index => Object.fromEntries(fields[index].map(key => [key, values[key] || '']));
  const set = key => event => setValues(prev => ({ ...prev, [key]: event.target.value }));

  function check(index) {
    if (index === 1 && !phoneOk(values.phone_number)) return 'Enter a phone number with at least 7 digits.';
    if (index === 4 && !phoneOk(values.contact_phone)) return 'Enter an emergency phone number with at least 7 digits.';
    if (index === 2) {
      const missing = ['portrait', ...app.job.documents].filter(kind => !app.files.includes(kind));
      if (missing.length) return `Add your ${missing.map(kind => labels[kind].toLowerCase()).join(' and ')} to continue.`;
    }
    if (index === 3) {
      if (!app.values?.attendance) return 'Choose face capture or another option.';
      if (app.values.attendance === 'capture' && !poses.every(pose => app.files.includes(pose))) return 'Capture all five views or choose another option.';
    }
    if (index === 6 && !confirmed) return 'Confirm that your details are accurate.';
    return '';
  }

  async function next(event) {
    event.preventDefault();
    const message = check(step);
    if (message) return setError(message);
    try {
      if (step === 6) {
        await draft({ action: 'submit', confirmed: true });
        setScreen('submitted');
        return;
      }
      await draft({ step, values: step === 3 ? {} : pick(step), advance: true, ...(editing ? { review: true } : {}) });
      setEditing(false);
      setConfirmed(false);
    } catch { /* shown by draft */ }
  }

  async function back() {
    try {
      // Step 3 only holds the attendance choice, which is saved as soon as it is made
      const saved = step === 3 ? null : await draft({ step, values: pick(step) });
      await draft({ step: step - 1, values: {} }, saved?.application?.version ?? app.version);
    } catch { /* shown by draft */ }
  }

  async function edit(index) {
    try { await draft({ step: index, values: {} }); setEditing(true); } catch { /* shown by draft */ }
  }

  async function saveAndExit() {
    try {
      const saved = [3, 6].includes(step) ? null : await draft({ step, values: pick(step) });
      await draft({ action: 'exit' }, saved?.application?.version ?? app.version);
      stopCamera();
      setSession('');
      setScreen('saved');
    } catch { /* shown by draft */ }
  }

  async function chooseAttendance(choice) {
    setError('');
    setValues(prev => ({ ...prev, attendance: choice }));
    if (choice === 'assistance') {
      stopCamera();
      try { await draft({ step: 3, values: { attendance: 'assistance' } }); } catch { /* shown by draft */ }
    }
  }

  async function agreeToCapture() {
    try { await draft({ step: 3, values: { attendance: 'capture' }, consent: true }); } catch { /* shown by draft */ }
  }

  async function startOver() {
    stopCamera();
    try { await draft({ step: 3, values: { attendance: 'capture' }, reset: true }); } catch { /* shown by draft */ }
  }

  async function startCamera() {
    setError('');
    try {
      if (!navigator.mediaDevices?.getUserMedia) throw new Error('unsupported');
      streamRef.current = await navigator.mediaDevices.getUserMedia({
        video: { facingMode: 'user', width: { ideal: 960 }, height: { ideal: 1280 } }, audio: false,
      });
      setCameraOn(true);
    } catch {
      setError('The camera is not available. Allow camera access in your browser, or choose another option.');
    }
  }

  async function capture(pose) {
    const video = videoRef.current;
    if (!video || !video.videoWidth) return setError('The camera is still starting. Try again in a moment.');
    const canvas = document.createElement('canvas');
    canvas.width = video.videoWidth;
    canvas.height = video.videoHeight;
    canvas.getContext('2d').drawImage(video, 0, 0);
    const blob = await new Promise(resolve => canvas.toBlob(resolve, 'image/jpeg', 0.92));
    if (blob) await upload(pose, blob);
  }

  /* ---------- screens ---------- */

  if (!token) {
    return <Screen title="Link unavailable"><p>Open the personal link from your hiring contact, or ask for a new invitation.</p></Screen>;
  }

  if (screen === 'verify') {
    return (
      <Screen title="Verify your invitation">
        <p>Enter the 8-digit code you received separately from this link.</p>
        {notice && <div className="ob-warn" role="alert">{notice}</div>}
        <form onSubmit={verify} autoComplete="off">
          <div className="ob-fields">
            <label className="ob-wide">Verification code
              <input required inputMode="numeric" autoComplete="one-time-code" pattern="[0-9 ]{6,16}" maxLength={16}
                value={code} onChange={e => setCode(e.target.value)} />
            </label>
          </div>
          {error && <div className="ob-warn" role="alert">{error}</div>}
          <div className="ob-buttons">
            <button type="submit" className="ob-primary" disabled={busy === 'verify'}>{busy === 'verify' ? 'Checking…' : 'Continue'}</button>
          </div>
        </form>
      </Screen>
    );
  }

  const org = app?.organization;

  if (screen === 'saved') {
    return (
      <Screen title="Progress saved" org={org}>
        <p>Your answers are saved. To continue, open your personal link again and enter your code.</p>
      </Screen>
    );
  }

  if (screen === 'submitted') {
    return (
      <Screen title="Submitted for review" org={org}>
        <p>{org || 'Your employer'} will contact you if anything needs attention. You can close this page.</p>
      </Screen>
    );
  }

  if (screen === 'welcome') {
    return (
      <Screen title={`Welcome to ${org}`} org={org}>
        <div className="ob-eyebrow">Employee onboarding</div>
        {app.correction && <div className="ob-warn">Requested change · {app.correction.note}</div>}
        <p>Have these ready: a profile photo, {app.job.documents.map(kind => labels[kind].toLowerCase()).join(' and ')} and an emergency contact.
          You can save and come back later, and ask for help if you cannot use a camera.</p>
        <div className="ob-note">Your details and files are private. They are visible only to the people who review your application,
          and are deleted when they are no longer needed.</div>
        <div className="ob-buttons">
          <button type="button" className="ob-primary" onClick={() => setScreen('step')}>{step > 0 ? 'Resume' : 'Start'}</button>
        </div>
      </Screen>
    );
  }

  /* ---------- the seven steps ---------- */

  const correction = app.correction;
  const locked = kind => correction && correction.kind !== kind;
  const nextPose = poses.find(pose => !app.files.includes(pose));
  const attendance = app.values?.attendance;
  const label = step === 6 ? 'Submit for review' : editing || correction ? 'Return to review' : 'Continue →';

  function fileRow(kind) {
    const has = app.files.includes(kind);
    return (
      <div className="ob-item" key={kind}>
        <div className="ob-between">
          <div>
            <h2>{labels[kind]}</h2>
            <small>{has ? '✓ Added' : (kind === 'portrait' ? 'JPG or PNG' : 'PDF, JPG or PNG') + ' · up to 5 MB'}</small>
          </div>
          {locked(kind) ? <span className="ob-badge approved">Accepted</span> : (
            <label className="ob-link" style={{ display: 'inline-flex', alignItems: 'center', minHeight: 44, cursor: 'pointer' }}>
              {busy === kind ? 'Uploading…' : has ? 'Replace' : 'Choose file'}
              <input type="file" style={{ position: 'absolute', width: 1, height: 1, opacity: 0, minHeight: 0 }}
                accept={kind === 'portrait' ? 'image/jpeg,image/png' : 'image/jpeg,image/png,application/pdf'}
                disabled={!!busy} aria-label={`${has ? 'Replace' : 'Choose'} ${labels[kind].toLowerCase()}`}
                onChange={e => { upload(kind, e.target.files[0]); e.target.value = ''; }} />
            </label>
          )}
        </div>
        {has && <Preview kind={kind} load={loadFile} />}
      </div>
    );
  }

  function faceStep() {
    return (
      <div>
        <label className="ob-check"><input type="radio" name="attendance" checked={values.attendance === 'capture'}
          onChange={() => chooseAttendance('capture')} />Use face capture for attendance</label>
        <label className="ob-check"><input type="radio" name="attendance" checked={values.attendance === 'assistance'}
          onChange={() => chooseAttendance('assistance')} />I need another option (a person will help me)</label>
        {values.attendance === 'assistance' && <div className="ob-note">Your team will arrange attendance with you separately.</div>}
        {values.attendance === 'capture' && attendance !== 'capture' && (
          <div className="ob-note">
            <p style={{ color: 'inherit' }}>Five photos of your face from different angles are stored to recognise you at the entrance.
              They are used only for attendance, and are deleted a few weeks after your setup, once they are no longer needed to retry it.</p>
            <label className="ob-check"><input type="checkbox" checked={consent} onChange={e => setConsent(e.target.checked)} />
              I agree to this use of my face photos.</label>
            <button type="button" className="ob-primary" disabled={!consent || saving === 'saving'} onClick={agreeToCapture}>Continue</button>
          </div>
        )}
        {attendance === 'capture' && (nextPose ? (
          <div className="ob-camera">
            {cameraOn
              ? <>
                <video ref={videoRef} muted playsInline aria-label="Camera preview" />
                <div className="ob-pose">
                  <small>View {poses.indexOf(nextPose) + 1} of 5</small>
                  <h2>{poseText[nextPose].instruction}</h2>
                  <small>{poseText[nextPose].hint}</small>
                </div>
                <button type="button" className="ob-primary" disabled={!!busy} onClick={() => capture(nextPose)}>
                  {busy === nextPose ? 'Checking…' : 'Take photo'}
                </button>
              </>
              : <>
                <h2>View {poses.indexOf(nextPose) + 1} of 5 · {poseText[nextPose].title}</h2>
                <button type="button" className="ob-primary" onClick={startCamera}>{app.files.some(f => poses.includes(f)) ? 'Resume camera' : 'Start camera'}</button>
              </>}
          </div>
        ) : (
          <div className="ob-ok" style={{ textAlign: 'center' }}>
            <h2 style={{ color: 'inherit' }}>All five views captured</h2>
            <button type="button" style={{ marginTop: 10 }} onClick={startOver}>Start over</button>
          </div>
        ))}
        {attendance === 'capture' && nextPose && (
          <button type="button" className="ob-link" onClick={() => chooseAttendance('assistance')}>I need another option</button>
        )}
      </div>
    );
  }

  function content() {
    switch (step) {
      case 0: return (
        <div className="ob-fields">
          <label className="ob-wide">Full name<input required maxLength={255} value={values.full_name || ''} onChange={set('full_name')} /></label>
          <label>Date of birth<input required type="date" max={new Date().toISOString().slice(0, 10)} value={values.date_of_birth || ''} onChange={set('date_of_birth')} /></label>
          <label>Gender
            <select required value={values.gender || ''} onChange={set('gender')}>
              <option value="">Select…</option><option value="female">Female</option><option value="male">Male</option><option value="other">Other</option>
            </select>
          </label>
        </div>);
      case 1: return (
        <div className="ob-fields">
          <label className="ob-wide">Verified email<input type="email" readOnly value={app.email} /></label>
          <label className="ob-wide">Phone number<input required type="tel" autoComplete="tel" maxLength={32} value={values.phone_number || ''} onChange={set('phone_number')} /></label>
          <label className="ob-wide">Home address, including postal code
            <textarea required rows={3} maxLength={500} autoComplete="street-address" value={values.address || ''} onChange={set('address')} /></label>
        </div>);
      case 2: return <div>{['portrait', ...app.job.documents].map(fileRow)}</div>;
      case 3: return faceStep();
      case 4: return (
        <div className="ob-fields">
          <label className="ob-wide">Contact name<input required maxLength={120} value={values.contact_name || ''} onChange={set('contact_name')} /></label>
          <label>Relationship<input required maxLength={60} value={values.relation || ''} onChange={set('relation')} /></label>
          <label>Emergency phone<input required type="tel" maxLength={32} value={values.contact_phone || ''} onChange={set('contact_phone')} /></label>
        </div>);
      case 5: return (
        <div>
          <Job job={app.job} />
          <label className="ob-wide" style={{ marginTop: 14 }}>{labels.job_note}
            <textarea rows={3} maxLength={500} value={values.job_note || ''} onChange={set('job_note')} /></label>
        </div>);
      default: return (
        <div>
          <Summary row={{ ...app, values: { ...app.values, ...values } }} edit={edit} load={loadFile} />
          <label className="ob-check"><input type="checkbox" checked={confirmed} onChange={e => setConfirmed(e.target.checked)} />
            I confirm that these details are accurate.</label>
        </div>);
    }
  }

  return (
    <div className="ob ob-page">
      <header className="ob-top"><div><span className="ob-brand">AccessHub</span><span className="ob-org">{org}</span><span style={{ marginLeft: 'auto' }}><HelpButton /></span></div></header>
      <main className="ob-main">
        <div className="ob-wizard">
          <nav className="ob-steps" aria-label="Progress">
            <h2>{org}</h2>
            {steps.map((title, index) => (
              <div key={title} className={'ob-step' + (index === step ? ' current' : index < step ? ' done' : '')}
                aria-current={index === step ? 'step' : undefined}>
                <span className="ob-num">{index < step ? '✓' : index + 1}</span>{title}
              </div>
            ))}
          </nav>
          <form className="ob-panel ob-sheet" onSubmit={next} autoComplete="off" noValidate={step === 2 || step === 3}>
            <div className="ob-between">
              <span className="ob-eyebrow">Step {step + 1} of 7</span>
              <button type="button" className="ob-link" onClick={saveAndExit}>Save &amp; exit</button>
            </div>
            <div className="ob-meter" aria-hidden="true">{steps.map((title, i) => <span key={title} className={i <= step ? 'filled' : ''} />)}</div>
            <h1 tabIndex={-1} ref={heading}>{steps[step]}</h1>
            <p>{prompts[step]}</p>
            {correction && correction.step === step && <div className="ob-warn">Requested change · {correction.note}</div>}
            {content()}
            <div role="alert">{error && <div className="ob-warn">{error}</div>}</div>
            <div className="ob-status" role="status">{saving === 'saving' ? 'Saving…' : saving === 'saved' ? 'Saved' : ''}</div>
            <div className="ob-buttons">
              {step > 0 && !editing && !correction && <button type="button" onClick={back}>Back</button>}
              {!(step === 3 && attendance === 'capture' && nextPose) && (
                <button type="submit" className="ob-primary" disabled={saving === 'saving' || !!busy}>{label}</button>
              )}
            </div>
          </form>
        </div>
      </main>
    </div>
  );
}
