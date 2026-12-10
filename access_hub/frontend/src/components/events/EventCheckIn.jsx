/**
 * Gate check-in for one event. Scan a pass (camera, or a handheld scanner that
 * types into the box) or type the registration number; the participant list
 * opens and the operator ticks who has arrived. People already in today show
 * when and by whom, and can't be checked in twice.
 */
import React, { useCallback, useEffect, useRef, useState } from 'react';
import { message } from 'antd';
import {
  AlertTriangle, ArrowLeft, Camera, CameraOff, CheckCircle2, Clock, MapPin, ScanLine, UserCheck, XCircle,
} from 'lucide-react';
import { eventsService, apiMessage } from '../../services/eventsService';
import QrScanner from './QrScanner';
import { fmtRange, REG_STATUS } from './eventUtils';

const EventCheckIn = ({ orgId, eventId, onBack }) => {
  const [overview, setOverview] = useState(null);
  const [code, setCode] = useState('');
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState(null);
  const [selected, setSelected] = useState([]);
  const [camera, setCamera] = useState(false);
  const [recent, setRecent] = useState([]);
  const inputRef = useRef(null);

  const loadOverview = useCallback(async () => {
    try {
      setOverview((await eventsService.checkinOverview(orgId, eventId)).data);
    } catch (e) {
      message.error(apiMessage(e, 'Could not load the event'));
    }
  }, [orgId, eventId]);

  useEffect(() => { loadOverview(); }, [loadOverview]);

  const focusInput = () => setTimeout(() => inputRef.current?.focus(), 50);

  const lookup = async (text) => {
    const value = (text || '').trim();
    if (!value || busy) return;
    setBusy(true);
    try {
      const data = (await eventsService.lookup(orgId, eventId, value)).data;
      setResult(data);
      const waiting = (data.registration?.participants || []).filter((p) => !p.checked_in_today);
      // A personal QR (from a group's per-person passes) picks just that person
      const scanned = waiting.find((p) => p.id === data.scanned_participant_id);
      setSelected(data.valid && scanned ? [scanned.id] : data.valid && waiting.length === 1 ? [waiting[0].id] : []);
    } catch (e) {
      setResult({ valid: false, message: apiMessage(e, 'Could not look up this pass'), registration: null });
    } finally {
      setBusy(false);
      setCode('');
      focusInput();
    }
  };

  const checkIn = async () => {
    if (!selected.length) return;
    setBusy(true);
    try {
      const data = (await eventsService.checkIn(orgId, eventId, result.registration.id, selected)).data;
      setResult({ ...data, valid: true });
      setSelected([]);
      const reg = data.registration;
      if (data.checked_in_now.length) {
        message.success(data.message);
        setRecent((r) => [{
          at: new Date(), name: reg.company_name || reg.contact_name, count: data.checked_in_now.length, number: reg.registration_number,
        }, ...r].slice(0, 8));
      } else {
        message.info(data.message);
      }
      loadOverview();
    } catch (e) {
      message.error(apiMessage(e, 'Check-in failed'));
    } finally {
      setBusy(false);
      focusInput();
    }
  };

  const reg = result?.registration;
  const waiting = (reg?.participants || []).filter((p) => !p.checked_in_today);
  const toggle = (id) => setSelected((s) => (s.includes(id) ? s.filter((x) => x !== id) : [...s, id]));

  const banner = (() => {
    if (!result) return null;
    if (!result.valid) return { tone: 'red', icon: XCircle, text: result.message || 'This pass can’t be used.' };
    if (result.reason === 'ALREADY_CHECKED_IN' || (reg && !waiting.length)) {
      return { tone: 'amber', icon: AlertTriangle, text: result.message || 'Everyone on this pass is already in today.' };
    }
    return { tone: 'green', icon: CheckCircle2, text: result.message || 'Valid pass. Tick who has arrived.' };
  })();
  const toneClass = {
    red: 'border-red-200 bg-red-50 text-red-700',
    amber: 'border-amber-200 bg-amber-50 text-amber-800',
    green: 'border-green-200 bg-green-50 text-green-700',
  };

  return (
    <div className="space-y-5">
      {/* Event header */}
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div className="min-w-0">
          {onBack && (
            <button type="button" onClick={onBack} className="mb-2 flex items-center gap-1.5 text-sm font-medium text-fg-muted hover:text-brand-700">
              <ArrowLeft className="h-4 w-4" aria-hidden="true" /> Back
            </button>
          )}
          <p className="ah-eyebrow"><ScanLine className="h-3.5 w-3.5" aria-hidden="true" /> Check-in</p>
          <h2 className="mt-1 font-display text-xl font-bold text-fg">{overview?.title || 'Loading…'}</h2>
          {overview && (
            <p className="mt-1 flex flex-wrap items-center gap-x-4 gap-y-1 text-sm text-fg-muted">
              <span className="inline-flex items-center gap-1.5"><Clock className="h-4 w-4" aria-hidden="true" />{fmtRange(overview.start_at, overview.end_at)}</span>
              {overview.venue && <span className="inline-flex items-center gap-1.5"><MapPin className="h-4 w-4" aria-hidden="true" />{overview.venue}</span>}
            </p>
          )}
        </div>
        {overview && (
          <div className="ah-card flex w-full items-center justify-between px-4 py-3 sm:block sm:w-auto sm:px-5 sm:text-right">
            <p className="ah-kpi-label">Checked in today</p>
            <p className="font-display text-xl font-bold text-fg tabular sm:text-2xl">
              {overview.checked_in_today}
              <span className="text-base font-semibold text-fg-subtle"> / {overview.confirmed_participants}</span>
            </p>
          </div>
        )}
      </div>

      {overview && !overview.checkin_open && (
        <p className="flex items-center gap-2 rounded-xl border border-amber-200 bg-amber-50 px-4 py-3 text-sm text-amber-800">
          <AlertTriangle className="h-4 w-4 shrink-0" aria-hidden="true" />
          {overview.checkin_message} You can still look up passes.
        </p>
      )}

      <div className="grid gap-5 lg:grid-cols-[minmax(0,5fr)_minmax(0,7fr)]">
        {/* Scan */}
        <div className="space-y-4">
          <form onSubmit={(e) => { e.preventDefault(); lookup(code); }} className="ah-card p-4 space-y-3">
            <label htmlFor="checkin-code" className="ah-label">Scan a pass or type the registration number</label>
            <div className="flex gap-2">
              <input
                id="checkin-code"
                ref={inputRef}
                className="ah-input min-w-0 flex-1 font-mono"
                value={code}
                onChange={(e) => setCode(e.target.value)}
                placeholder="e.g. K7Q-4MZ2"
                autoFocus
                autoComplete="off"
                spellCheck={false}
              />
              <button type="submit" className="ah-btn ah-btn-md ah-btn-primary shrink-0" disabled={busy || !code.trim()}>Find</button>
            </div>
            <p className="ah-help">Handheld scanners type straight into this box.</p>
            <button type="button" onClick={() => setCamera((c) => !c)} className="ah-btn ah-btn-md ah-btn-secondary w-full">
              {camera ? <CameraOff className="h-4 w-4" aria-hidden="true" /> : <Camera className="h-4 w-4" aria-hidden="true" />}
              {camera ? 'Turn camera off' : 'Scan with camera'}
            </button>
            {camera && <QrScanner onResult={lookup} paused={busy} />}
          </form>

          {recent.length > 0 && (
            <div className="ah-card p-4">
              <p className="ah-field-label">Just checked in</p>
              <ul className="divide-y divide-line">
                {recent.map((r, i) => (
                  <li key={i} className="flex items-center justify-between gap-3 py-2 text-sm">
                    <span className="min-w-0 truncate"><span className="font-semibold text-fg">{r.name}</span> <span className="text-fg-subtle">{r.number}</span></span>
                    <span className="shrink-0 text-fg-muted">+{r.count} · {r.at.toLocaleTimeString('en-IN', { hour: 'numeric', minute: '2-digit' })}</span>
                  </li>
                ))}
              </ul>
            </div>
          )}
        </div>

        {/* Result */}
        <div className="ah-card min-h-[12rem] p-4 sm:min-h-[18rem] sm:p-5">
          {!result && (
            <div className="flex h-full min-h-[10rem] flex-col items-center justify-center gap-2 text-center text-fg-subtle sm:min-h-[16rem]">
              <ScanLine className="h-10 w-10" aria-hidden="true" />
              <p className="font-medium text-fg-muted">Scan a pass to begin</p>
              <p className="text-sm">The registration and its people will show here.</p>
            </div>
          )}

          {result && (
            <div className="space-y-4" aria-live="polite">
              {banner && (
                <p className={`flex items-start gap-2 rounded-xl border px-4 py-3 text-sm font-medium ${toneClass[banner.tone]}`}>
                  <banner.icon className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
                  {banner.text}
                </p>
              )}

              {reg && (
                <>
                  <div className="flex flex-wrap items-start justify-between gap-3">
                    <div className="min-w-0">
                      <p className="font-display text-lg font-bold text-fg">{reg.company_name || reg.contact_name}</p>
                      <p className="text-sm text-fg-muted">
                        {reg.registration_type} · <span className="font-mono">{reg.registration_number}</span>
                        {reg.company_name && <> · Coordinator {reg.contact_name}</>}
                      </p>
                    </div>
                    <span className={`ah-badge ${(REG_STATUS[reg.status] || REG_STATUS.PENDING).className}`}>
                      {(REG_STATUS[reg.status] || REG_STATUS.PENDING).short}
                    </span>
                  </div>

                  <div className="flex items-center justify-between gap-2 text-sm">
                    <span className="font-semibold text-fg">
                      {reg.checked_in_today} of {reg.participant_count} arrived today
                    </span>
                    {result.valid && waiting.length > 1 && (
                      <button type="button" className="font-semibold text-brand-700 hover:underline"
                        onClick={() => setSelected(selected.length === waiting.length ? [] : waiting.map((p) => p.id))}>
                        {selected.length === waiting.length ? 'Clear selection' : `Select all ${waiting.length} waiting`}
                      </button>
                    )}
                  </div>

                  <ul className="max-h-[26rem] space-y-1.5 overflow-y-auto pr-1">
                    {reg.participants.map((p) => {
                      const ticked = selected.includes(p.id);
                      const canTick = result.valid && !p.checked_in_today;
                      return (
                        <li key={p.id}>
                          <label className={`flex items-start gap-3 rounded-xl border px-3 py-3 sm:items-center sm:py-2.5 ${
                            p.checked_in_today ? 'border-green-200 bg-green-50/60' : ticked ? 'border-brand-400 bg-brand-50' : 'border-line'
                          } ${canTick ? 'cursor-pointer' : ''}`}>
                            <input
                              type="checkbox"
                              className="mt-0.5 h-5 w-5 shrink-0 accent-brand-600 sm:mt-0"
                              checked={p.checked_in_today || ticked}
                              disabled={!canTick}
                              onChange={() => toggle(p.id)}
                            />
                            <div className="flex min-w-0 flex-1 flex-col gap-0.5 sm:flex-row sm:items-center sm:justify-between sm:gap-3">
                              <span className="min-w-0 flex-1">
                                <span className="block truncate font-medium text-fg">{p.full_name}</span>
                                {p.designation && <span className="block truncate text-xs text-fg-subtle">{p.designation}</span>}
                              </span>
                              {p.checked_in_today ? (
                                <span className="shrink-0 text-xs text-green-700 sm:text-right">
                                  <UserCheck className="mr-1 inline h-3.5 w-3.5" aria-hidden="true" />
                                  In at {p.checked_in_at?.slice(11)}{p.checked_in_by ? ` · ${p.checked_in_by}` : ''}
                                </span>
                              ) : p.days_checked_in > 0 ? (
                                <span className="shrink-0 text-xs text-fg-subtle">Came on {p.days_checked_in} earlier day{p.days_checked_in === 1 ? '' : 's'}</span>
                              ) : null}
                            </div>
                          </label>
                        </li>
                      );
                    })}
                  </ul>

                  {result.valid && waiting.length > 0 && (
                    <button type="button" onClick={checkIn} disabled={busy || !selected.length} className="ah-btn ah-btn-lg ah-btn-primary w-full">
                      <UserCheck className="h-5 w-5" aria-hidden="true" />
                      {selected.length ? `Check in ${selected.length} ${selected.length === 1 ? 'person' : 'people'}` : 'Tick who has arrived'}
                    </button>
                  )}
                </>
              )}
            </div>
          )}
        </div>
      </div>
    </div>
  );
};

export default EventCheckIn;
