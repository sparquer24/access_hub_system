import React, { useCallback, useEffect, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { ArrowLeft, ShieldAlert, Ban, Crown, Plus, Trash2, BellRing } from 'lucide-react';
import DashboardHeader from '../../common/dashboard/DashboardHeader';
import { Badge, Button, ConfirmModal, EmptyState } from '../../ui';
import { useToast } from '../../../contexts/ToastContext';
import { lprService } from '../../../services/lprService';
import { socketService } from '../../../services/socketService';
import { useLprContext, Plate, NoOrganization, formatTime, fromNow } from './lprShared';

const TABS = [
  { id: 'alerts', label: 'Alerts', icon: BellRing },
  { id: 'hotlist', label: 'Block list', icon: Ban },
  { id: 'whitelist', label: 'Allow list', icon: Crown },
];

const SEVERITY_TONE = { critical: 'danger', warning: 'warning', info: 'neutral' };

const EMPTY_HOT = { vehicle_number: '', reason: '', severity: 'warning', fir_number: '', reporting_officer: '' };
const EMPTY_WHITE = { vehicle_number: '', owner_name: '', designation: '', department: '', priority: 'medium' };

const LPRAlerts = () => {
  const navigate = useNavigate();
  const { user, orgId } = useLprContext();
  const { success, error: showError, warning } = useToast();

  const [tab, setTab] = useState('alerts');
  const [alerts, setAlerts] = useState([]);
  const [hotlist, setHotlist] = useState([]);
  const [whitelist, setWhitelist] = useState([]);
  const [loading, setLoading] = useState(true);
  const [hotForm, setHotForm] = useState(EMPTY_HOT);
  const [whiteForm, setWhiteForm] = useState(EMPTY_WHITE);
  const [saving, setSaving] = useState(false);
  const [toRemove, setToRemove] = useState(null); // { list: 'hotlist'|'whitelist', entry }

  const load = useCallback(async () => {
    if (!orgId) return;
    try {
      const [a, h, w] = await Promise.all([
        lprService.getLogs(orgId, { status: 'flagged,denied', per_page: 50 }),
        lprService.getHotlist(orgId),
        lprService.getWhitelist(orgId),
      ]);
      setAlerts(a.data?.data || []);
      setHotlist(h.data?.data || []);
      setWhitelist(w.data?.data || []);
    } catch (err) {
      showError(err.response?.data?.message || 'Could not load alerts');
    } finally {
      setLoading(false);
    }
  }, [orgId, showError]);

  useEffect(() => { load(); }, [load]);

  // Live: a block-listed plate recorded at any gate shows up immediately.
  useEffect(() => {
    if (!orgId) return undefined;
    socketService.connect(orgId);
    const subscribe = () => socketService.subscribeToAlerts(orgId);
    const t = setTimeout(subscribe, 800);
    const onLpr = (data) => {
      if (data?.organization_id && data.organization_id !== orgId) return;
      (warning || showError)(`Block-listed vehicle ${data?.vehicle_number || ''} at ${data?.gate_name || 'a gate'}`);
      load();
    };
    socketService.on('lpr_alert', onLpr);
    return () => {
      clearTimeout(t);
      socketService.off('lpr_alert', onLpr);
    };
  }, [orgId, load, warning, showError]);

  const submitHot = async (e) => {
    e.preventDefault();
    setSaving(true);
    try {
      await lprService.addToHotlist(orgId, { ...hotForm, fir_number: hotForm.fir_number || null, reporting_officer: hotForm.reporting_officer || null });
      success('Vehicle added to the block list');
      setHotForm(EMPTY_HOT);
      load();
    } catch (err) {
      const d = err.response?.data;
      showError(d?.errors ? Object.values(d.errors).flat().join(' ') : d?.message || 'Could not add vehicle');
    } finally {
      setSaving(false);
    }
  };

  const submitWhite = async (e) => {
    e.preventDefault();
    setSaving(true);
    try {
      await lprService.addToWhitelist(orgId, { ...whiteForm, designation: whiteForm.designation || null, department: whiteForm.department || null });
      success('Vehicle added to the allow list');
      setWhiteForm(EMPTY_WHITE);
      load();
    } catch (err) {
      const d = err.response?.data;
      showError(d?.errors ? Object.values(d.errors).flat().join(' ') : d?.message || 'Could not add vehicle');
    } finally {
      setSaving(false);
    }
  };

  const confirmRemove = async () => {
    if (!toRemove) return;
    setSaving(true);
    try {
      if (toRemove.list === 'hotlist') await lprService.removeFromHotlist(orgId, toRemove.entry.id);
      else await lprService.removeFromWhitelist(orgId, toRemove.entry.id);
      success(`${toRemove.entry.vehicle_number} removed`);
      setToRemove(null);
      load();
    } catch (err) {
      showError(err.response?.data?.message || 'Could not remove vehicle');
    } finally {
      setSaving(false);
    }
  };

  const counts = { alerts: alerts.length, hotlist: hotlist.length, whitelist: whitelist.length };

  return (
    <div className="min-h-full bg-canvas">
      <DashboardHeader title="Alerts & vehicle lists" subtitle="Block-list hits, blocked vehicles and authorized vehicles" user={user} />

      <div className="w-full px-4 sm:px-6 lg:px-8 py-6 space-y-5">
        <button type="button" onClick={() => navigate('/org-admin/lpr/dashboard')} className="flex w-fit items-center gap-1.5 text-sm font-semibold text-fg-muted hover:text-fg">
          <ArrowLeft className="w-4 h-4" /> Vehicle access
        </button>

        {!orgId ? <NoOrganization /> : (
          <>
            <div className="ah-segmented" role="tablist" aria-label="Alerts and lists">
              {TABS.map(({ id, label, icon: Icon }) => (
                <button
                  key={id}
                  type="button"
                  role="tab"
                  aria-selected={tab === id}
                  onClick={() => setTab(id)}
                  className={`ah-segment ${tab === id ? 'ah-segment-active' : 'ah-segment-idle'}`}
                >
                  <Icon className="w-4 h-4" /> {label}
                  <span className="ml-1 text-xs text-fg-subtle tabular">{counts[id]}</span>
                </button>
              ))}
            </div>

            {tab === 'alerts' && (
              <section className="ah-card overflow-hidden">
                <div className="ah-card-header">
                  <h2 className="ah-section-title"><ShieldAlert /> Block-list hits</h2>
                  <span className="text-xs text-fg-subtle">Live</span>
                </div>
                {loading ? (
                  <div className="p-5 space-y-3">{[0, 1, 2].map((i) => <div key={i} className="ah-skeleton h-12" />)}</div>
                ) : alerts.length === 0 ? (
                  <EmptyState icon={ShieldAlert} title="No alerts" description="When a vehicle on the block list is recorded at a gate, it appears here straight away." />
                ) : (
                  <ul className="divide-y divide-line">
                    {alerts.map((log) => (
                      <li key={log.id} className="flex flex-wrap items-center gap-3 px-5 py-4">
                        <span className="w-10 h-10 rounded-xl bg-red-50 text-red-600 flex items-center justify-center shrink-0">
                          <ShieldAlert className="w-5 h-5" />
                        </span>
                        <div className="min-w-0 flex-1">
                          <p className="text-sm font-semibold text-fg">
                            <Plate value={log.vehicle_number} className="mr-2" />
                            recorded at {log.gate_name || 'a gate'}
                          </p>
                          <p className="mt-1 text-xs text-fg-subtle">
                            {formatTime(log.timestamp)} · {fromNow(log.timestamp)}
                            {log.driver_name ? ` · Driver: ${log.driver_name}` : ''}
                            {log.exit_time ? ` · Left ${formatTime(log.exit_time)}` : ' · Still on site'}
                          </p>
                        </div>
                        <Badge tone="danger" dot>Blocked list</Badge>
                      </li>
                    ))}
                  </ul>
                )}
              </section>
            )}

            {tab === 'hotlist' && (
              <div className="grid grid-cols-1 xl:grid-cols-[22rem_1fr] gap-5 items-start">
                <form onSubmit={submitHot} className="ah-card p-5 space-y-4" data-help-target="lpr.block">
                  <h2 className="ah-section-title"><Ban /> Block a vehicle</h2>
                  <div>
                    <label htmlFor="hot-plate" className="ah-label">Number plate *</label>
                    <input id="hot-plate" required className="ah-input font-mono uppercase placeholder:normal-case placeholder:font-sans" placeholder="KA 01 AB 1234" value={hotForm.vehicle_number} onChange={(e) => setHotForm((f) => ({ ...f, vehicle_number: e.target.value }))} />
                  </div>
                  <div>
                    <label htmlFor="hot-reason" className="ah-label">Reason *</label>
                    <input id="hot-reason" required minLength={5} className="ah-input" placeholder="e.g. Reported stolen" value={hotForm.reason} onChange={(e) => setHotForm((f) => ({ ...f, reason: e.target.value }))} />
                  </div>
                  <div>
                    <label htmlFor="hot-sev" className="ah-label">Severity</label>
                    <select id="hot-sev" className="ah-input" value={hotForm.severity} onChange={(e) => setHotForm((f) => ({ ...f, severity: e.target.value }))}>
                      <option value="critical">Critical</option>
                      <option value="warning">Warning</option>
                      <option value="info">Info</option>
                    </select>
                  </div>
                  <div className="grid grid-cols-2 gap-3">
                    <div>
                      <label htmlFor="hot-ref" className="ah-label">Reference / FIR no.</label>
                      <input id="hot-ref" className="ah-input" value={hotForm.fir_number} onChange={(e) => setHotForm((f) => ({ ...f, fir_number: e.target.value }))} />
                    </div>
                    <div>
                      <label htmlFor="hot-off" className="ah-label">Reported by</label>
                      <input id="hot-off" className="ah-input" value={hotForm.reporting_officer} onChange={(e) => setHotForm((f) => ({ ...f, reporting_officer: e.target.value }))} />
                    </div>
                  </div>
                  <Button type="submit" variant="danger" fullWidth icon={Plus} iconPosition="left" loading={saving}>Add to block list</Button>
                </form>

                <section className="ah-card overflow-hidden">
                  <div className="ah-card-header">
                    <h2 className="ah-section-title"><Ban /> Blocked vehicles</h2>
                  </div>
                  {hotlist.length === 0 ? (
                    <EmptyState icon={Ban} title="No blocked vehicles" description="Vehicles you block are flagged the moment they are recorded at a gate." />
                  ) : (
                    <ul className="divide-y divide-line">
                      {hotlist.map((h) => (
                        <li key={h.id} className="flex flex-wrap items-center gap-3 px-5 py-3">
                          <Plate value={h.vehicle_number} />
                          <div className="min-w-0 flex-1">
                            <p className="text-sm text-fg">{h.reason}</p>
                            <p className="text-xs text-fg-subtle">
                              Added {formatTime(h.created_at)}{h.fir_number ? ` · Ref ${h.fir_number}` : ''}{h.reporting_officer ? ` · ${h.reporting_officer}` : ''}
                            </p>
                          </div>
                          <Badge tone={SEVERITY_TONE[h.severity] || 'neutral'}>{h.severity}</Badge>
                          <Button size="sm" variant="ghost" icon={Trash2} iconPosition="left" onClick={() => setToRemove({ list: 'hotlist', entry: h })}>Remove</Button>
                        </li>
                      ))}
                    </ul>
                  )}
                </section>
              </div>
            )}

            {tab === 'whitelist' && (
              <div className="grid grid-cols-1 xl:grid-cols-[22rem_1fr] gap-5 items-start">
                <form onSubmit={submitWhite} className="ah-card p-5 space-y-4" data-help-target="lpr.allow">
                  <h2 className="ah-section-title"><Crown /> Authorize a vehicle</h2>
                  <div>
                    <label htmlFor="w-plate" className="ah-label">Number plate *</label>
                    <input id="w-plate" required className="ah-input font-mono uppercase placeholder:normal-case placeholder:font-sans" placeholder="KA 01 AB 1234" value={whiteForm.vehicle_number} onChange={(e) => setWhiteForm((f) => ({ ...f, vehicle_number: e.target.value }))} />
                  </div>
                  <div>
                    <label htmlFor="w-owner" className="ah-label">Owner name *</label>
                    <input id="w-owner" required minLength={2} className="ah-input" value={whiteForm.owner_name} onChange={(e) => setWhiteForm((f) => ({ ...f, owner_name: e.target.value }))} />
                  </div>
                  <div className="grid grid-cols-2 gap-3">
                    <div>
                      <label htmlFor="w-desig" className="ah-label">Designation</label>
                      <input id="w-desig" className="ah-input" value={whiteForm.designation} onChange={(e) => setWhiteForm((f) => ({ ...f, designation: e.target.value }))} />
                    </div>
                    <div>
                      <label htmlFor="w-dept" className="ah-label">Department</label>
                      <input id="w-dept" className="ah-input" value={whiteForm.department} onChange={(e) => setWhiteForm((f) => ({ ...f, department: e.target.value }))} />
                    </div>
                  </div>
                  <div>
                    <label htmlFor="w-pri" className="ah-label">Priority</label>
                    <select id="w-pri" className="ah-input" value={whiteForm.priority} onChange={(e) => setWhiteForm((f) => ({ ...f, priority: e.target.value }))}>
                      <option value="high">High</option>
                      <option value="medium">Medium</option>
                      <option value="low">Low</option>
                    </select>
                  </div>
                  <Button type="submit" fullWidth icon={Plus} iconPosition="left" loading={saving}>Add to allow list</Button>
                </form>

                <section className="ah-card overflow-hidden">
                  <div className="ah-card-header">
                    <h2 className="ah-section-title"><Crown /> Authorized vehicles</h2>
                  </div>
                  {whitelist.length === 0 ? (
                    <EmptyState icon={Crown} title="No authorized vehicles" description="Allow-listed vehicles are marked VIP when they arrive." />
                  ) : (
                    <ul className="divide-y divide-line">
                      {whitelist.map((w) => (
                        <li key={w.id} className="flex flex-wrap items-center gap-3 px-5 py-3">
                          <Plate value={w.vehicle_number} />
                          <div className="min-w-0 flex-1">
                            <p className="text-sm text-fg">{w.owner_name}{w.designation ? ` · ${w.designation}` : ''}</p>
                            <p className="text-xs text-fg-subtle">{w.department || 'No department'} · Added {formatTime(w.created_at)}</p>
                          </div>
                          <Badge tone={w.priority === 'high' ? 'iris' : 'neutral'}>{w.priority}</Badge>
                          <Button size="sm" variant="ghost" icon={Trash2} iconPosition="left" onClick={() => setToRemove({ list: 'whitelist', entry: w })}>Remove</Button>
                        </li>
                      ))}
                    </ul>
                  )}
                </section>
              </div>
            )}
          </>
        )}
      </div>

      <ConfirmModal
        open={Boolean(toRemove)}
        danger
        title={`Remove ${toRemove?.entry?.vehicle_number || 'vehicle'}?`}
        description={toRemove?.list === 'hotlist'
          ? 'It will no longer be flagged when recorded at a gate.'
          : 'It will no longer be marked as an authorized VIP vehicle.'}
        confirmLabel="Remove"
        loading={saving}
        onConfirm={confirmRemove}
        onCancel={() => setToRemove(null)}
      />
    </div>
  );
};

export default LPRAlerts;
