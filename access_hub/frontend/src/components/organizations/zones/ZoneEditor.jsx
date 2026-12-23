import React, { useEffect, useMemo, useRef, useState } from 'react';
import { Modal, Form, Input, Select, Switch, Checkbox, Button, Segmented, Tag, Tooltip } from 'antd';
import { Plus, Trash2, AlertTriangle, Users, Info, Clock, Camera as CameraIcon, BellRing } from 'lucide-react';
import { useToast } from '../../../contexts/ToastContext';
import { departmentsService, employeesService } from '../../../services/organizationsService';
import { visitorService } from '../../../services/visitorService';
import {
  accessRulesService, ZONE_TYPES, ZONE_TYPE_ORDER, ZONE_TONES, zoneType, isStrict, ZONE_SCHEDULES, WEEKDAYS,
  SEVERITY_LABELS, GRANT_SUBJECTS, EMPLOYMENT_TYPE_LABELS, VISITOR_TYPE_LABELS, grantLabel, grantValidity,
  grantExpired, hoursText,
} from '../../../services/accessRulesService';
import ZoneBadge from './ZoneBadge';
import { useHelpFocus } from '../../help/HelpContext';
import { HelpLink } from '../../help/HelpButton';

const apiError = (e, fallback) => (e?.response?.status === 403
  ? 'Only an administrator can change zones.'
  : e?.response?.data?.message || fallback);

/** The camera sees nothing the zone could check: switched off, or face detection / recognition off. */
export const faceCheckingOff = (camera) => !camera?.is_active || camera.detection_enabled === false
  || camera.recognition_enabled === false;

const BY_ID = ['department', 'employee', 'visitor'];
const SEARCHED = ['employee', 'visitor'];
const EMPTY_GRANT = {
  subject_type: 'department', subject_id: null, subject_name: null, subject_value: '', any_time: false,
  from: '', until: '', note: '',
};

// A local calendar day (YYYY-MM-DD) -> ISO UTC instant at its start / end
const dayStart = (d) => (d ? new Date(`${d}T00:00:00`).toISOString() : null);
const dayEnd = (d) => (d ? new Date(`${d}T23:59:59`).toISOString() : null);

const sameSubject = (a, b) => a.subject_type === b.subject_type
  && (a.subject_id || null) === (b.subject_id || null)
  && (a.subject_value || '').toLowerCase() === (b.subject_value || '').toLowerCase();

const listText = (items) => (items.length <= 1 ? items.join('')
  : `${items.slice(0, -1).join(', ')} and ${items[items.length - 1]}`);

const pendingFilled = (g) => (BY_ID.includes(g.subject_type) ? !!g.subject_id
  : g.subject_type !== 'all_employees' && !!g.subject_value.trim());

/** The four zone types as selectable cards (a Form control: value / onChange). */
const ZoneTypePicker = ({ value, onChange, disabled }) => (
  <div className="grid grid-cols-1 gap-2 sm:grid-cols-2" role="radiogroup" aria-label="Type of zone">
    {ZONE_TYPE_ORDER.map((key) => {
      const type = ZONE_TYPES[key];
      const selected = value === key;
      return (
        <button key={key} type="button" role="radio" aria-checked={selected} disabled={disabled}
          onClick={() => onChange?.(key)}
          className={`rounded-xl border-2 p-3 text-left transition-colors disabled:cursor-not-allowed ${selected
            ? ZONE_TONES[type.tone].card : 'border-ink-200 bg-white hover:border-ink-300'}`}>
          <div className="flex flex-wrap items-center gap-2">
            <ZoneBadge policy={key} />
            <span className="text-xs font-semibold text-ink-700">{type.summary}</span>
          </div>
          <p className="mt-1.5 text-xs leading-5 text-ink-600">{type.hint}</p>
        </button>
      );
    })}
  </div>
);

const Section = ({ icon: Icon, title, hint, children }) => (
  <section className="rounded-xl border border-ink-200 p-4">
    <div className="mb-3">
      <h3 className="flex items-center gap-2 text-sm font-semibold text-ink-900">
        {Icon && <Icon className="h-4 w-4 text-ink-500" />}{title}
      </h3>
      {hint && <p className="mt-0.5 text-xs text-ink-500">{hint}</p>}
    </div>
    {children}
  </section>
);

const WHO_HINTS = {
  no_entry: 'Nobody may be here by default. Name the exceptions, for example the maintenance team.',
  restricted: 'Only the groups and people listed here may be here. Everyone else raises an alert.',
  staff_only: 'Every employee may already be here. Add visitor types or visitors who may also come in, or people who may come in outside the hours.',
  public: 'Everyone may already be here. Add people only to let them in outside the hours.',
};

/**
 * Add or edit a security zone: its type (red zone, restricted, staff only, open), its
 * cameras, who may be there, its hours and its alerts. Changes are sent on Save: the
 * zone, then its cameras, then the permissions removed and added.
 */
const ZoneEditor = ({
  open, organizationId, zone, preset, cameras = [], zones = [], modules, workingHours, canEdit = true,
  onClose, onSaved, onRefresh,
}) => {
  const { success, error: showError } = useToast();
  useHelpFocus('zones.editor', open, { editing: Boolean(zone) });
  const [form] = Form.useForm();
  const [grants, setGrants] = useState([]);
  const [removed, setRemoved] = useState([]);
  const [newGrant, setNewGrant] = useState(EMPTY_GRANT);
  const [departments, setDepartments] = useState([]);
  const [people, setPeople] = useState([]);
  const [searching, setSearching] = useState(false);
  const [saving, setSaving] = useState(false);
  const savedId = useRef(null);
  const searchSeq = useRef(0);
  const searchTimer = useRef(null);
  // Read through a ref: the parent's lists refresh while the editor is open
  const initial = useRef({ zone, preset });
  initial.current = { zone, preset };
  const zoneId = zone?.id || null;

  const policy = Form.useWatch('policy', form) || 'restricted';
  const schedule = Form.useWatch('schedule', form) || 'always';
  const cameraIds = Form.useWatch('camera_ids', form);
  const alertUnknown = Form.useWatch('alert_unknown', form);
  const severity = Form.useWatch('severity', form);
  const isActive = Form.useWatch('is_active', form);
  const customDays = Form.useWatch('custom_days', form);
  const customStart = Form.useWatch('custom_start', form);
  const customEnd = Form.useWatch('custom_end', form);

  useEffect(() => {
    if (!open) return;
    const { zone: z, preset: p } = initial.current;
    savedId.current = z?.id || null;
    form.resetFields();
    form.setFieldsValue({
      name: z?.name ?? p?.name ?? '',
      description: z?.description || '',
      policy: z?.policy || p?.policy || 'restricted',
      schedule: z?.schedule || 'always',
      custom_days: z?.custom_days?.length ? z.custom_days : [1, 2, 3, 4, 5],
      custom_start: z?.custom_start || '09:00',
      custom_end: z?.custom_end || '18:00',
      alert_unknown: z ? z.alert_unknown : true,
      severity: z?.severity || '',
      is_active: z ? z.is_active : true,
      camera_ids: z?.camera_ids || p?.cameraIds || [],
    });
    setGrants(z?.grants || []);
    setRemoved([]);
    setNewGrant(EMPTY_GRANT);
    setPeople([]);
  }, [open, zoneId, form]);

  useEffect(() => {
    if (!open) return;
    departmentsService.list({ organization_id: organizationId, per_page: 200 })
      .then((res) => setDepartments(res.data?.items || res.data || []))
      .catch(() => setDepartments([]));
  }, [open, organizationId]);

  useEffect(() => () => clearTimeout(searchTimer.current), []);

  const subjectOptions = useMemo(() => GRANT_SUBJECTS.filter((s) => modules?.visitor_management
    || !s.value.startsWith('visitor')), [modules]);

  const cameraById = useMemo(() => Object.fromEntries(cameras.map((c) => [c.id, c])), [cameras]);
  const zoneOfCamera = useMemo(() => {
    const map = {};
    zones.forEach((z) => (z.camera_ids || []).forEach((id) => { map[id] = z; }));
    return map;
  }, [zones]);

  const selected = useMemo(() => (cameraIds || []).map((id) => cameraById[id]).filter(Boolean), [cameraIds, cameraById]);
  const moving = selected.filter((c) => zoneOfCamera[c.id] && zoneOfCamera[c.id].id !== (savedId.current || zoneId));
  const checkingOff = selected.filter(faceCheckingOff);

  // ── who may be here ────────────────────────────────────────────────────────

  const runSearch = (text, kind) => {
    clearTimeout(searchTimer.current);
    const query = (text || '').trim();
    const seq = ++searchSeq.current;
    if (kind === 'visitor' && query.length < 2) { setPeople([]); return; }
    searchTimer.current = setTimeout(async () => {
      setSearching(true);
      try {
        let items;
        if (kind === 'employee') {
          const res = await employeesService.list({ organization_id: organizationId, search: query || undefined, per_page: 20, is_active: true });
          items = (res.data?.items || []).map((e) => ({
            value: e.id, label: e.full_name, extra: [e.employee_code, e.designation].filter(Boolean).join(' · '),
          }));
        } else {
          const res = await visitorService.searchVisitors(organizationId, { query, limit: 20 });
          items = (res.data || []).map((v) => ({ value: v.id, label: v.name, extra: v.phone || v.company || '' }));
        }
        if (seq === searchSeq.current) setPeople(items);
      } catch (e) {
        if (seq === searchSeq.current) setPeople([]);
      } finally {
        if (seq === searchSeq.current) setSearching(false);
      }
    }, 250);
  };

  const patchGrant = (patch) => setNewGrant((g) => ({ ...g, ...patch }));

  const addGrant = () => {
    const g = newGrant;
    const item = {
      subject_type: g.subject_type, any_time: schedule !== 'always' && g.any_time, note: g.note.trim() || null,
      valid_from: dayStart(g.from), valid_until: dayEnd(g.until), subject_id: null, subject_value: null, subject_name: null,
    };
    if (BY_ID.includes(g.subject_type)) {
      if (!g.subject_id) { showError('Choose who first.'); return; }
      item.subject_id = g.subject_id;
      item.subject_name = g.subject_name;
    } else if (g.subject_type !== 'all_employees') {
      const value = g.subject_value.trim();
      if (!value) { showError('Fill in who first.'); return; }
      item.subject_value = value;
    }
    if (g.from && g.until && g.until < g.from) { showError('The end date is before the start date.'); return; }
    if (grants.some((x) => sameSubject(x, item))) { showError(`${grantLabel(item)} is already in the list.`); return; }
    setGrants((list) => [...list, { ...item, key: `new-${Date.now()}`, isNew: true }]);
    setNewGrant({ ...EMPTY_GRANT, subject_type: g.subject_type });
    setPeople([]);
  };

  const dropGrant = (grant) => {
    if (!grant.isNew) setRemoved((ids) => [...ids, grant.id]);
    setGrants((list) => list.filter((x) => x !== grant));
  };

  const valueControl = (() => {
    const t = newGrant.subject_type;
    const common = { className: 'min-w-[14rem] flex-1', disabled: !canEdit };
    if (t === 'all_employees') return <span className="self-center text-sm text-ink-600">Every employee of the organization</span>;
    if (t === 'department') {
      return (
        <Select {...common} showSearch optionFilterProp="label" placeholder="Choose a department"
          value={newGrant.subject_id} options={departments.map((d) => ({ value: d.id, label: d.name }))}
          onChange={(id, option) => patchGrant({ subject_id: id, subject_name: option?.label })}
          notFoundContent="No departments yet" />
      );
    }
    if (SEARCHED.includes(t)) {
      return (
        <Select {...common} showSearch filterOption={false} loading={searching}
          placeholder={t === 'employee' ? 'Type a name or employee code' : 'Type a visitor name or phone'}
          value={newGrant.subject_id} options={people}
          onSearch={(text) => runSearch(text, t)}
          onFocus={() => { if (t === 'employee' && people.length === 0) runSearch('', t); }}
          onChange={(id, option) => patchGrant({ subject_id: id, subject_name: option?.label })}
          optionRender={(option) => (
            <div className="flex items-baseline justify-between gap-3">
              <span>{option.data.label}</span>
              {option.data.extra && <span className="text-xs text-ink-400">{option.data.extra}</span>}
            </div>
          )}
          notFoundContent={searching ? 'Searching…' : t === 'visitor' ? 'Type at least 2 letters' : 'Nobody found'} />
      );
    }
    if (t === 'employment_type' || t === 'visitor_type') {
      const labels = t === 'employment_type' ? EMPLOYMENT_TYPE_LABELS : VISITOR_TYPE_LABELS;
      return (
        <Select {...common} placeholder="Choose one" value={newGrant.subject_value || undefined}
          options={Object.entries(labels).map(([value, label]) => ({ value, label }))}
          onChange={(value) => patchGrant({ subject_value: value })} />
      );
    }
    return (
      <Input {...common} placeholder="Exact job title, e.g. Network Engineer" value={newGrant.subject_value}
        onChange={(e) => patchGrant({ subject_value: e.target.value })} onPressEnter={addGrant} />
    );
  })();

  // ── summary ────────────────────────────────────────────────────────────────

  const summary = useMemo(() => {
    const type = zoneType(policy);
    const level = (SEVERITY_LABELS[severity || type.defaultSeverity] || 'Warning').toLowerCase();
    const afterLevel = (SEVERITY_LABELS[severity || 'warning'] || 'Warning').toLowerCase();
    const allowed = grants.map(grantLabel);
    const anyTime = grants.filter((g) => g.any_time).map(grantLabel);
    const hours = hoursText({ schedule, custom_days: customDays, custom_start: customStart, custom_end: customEnd });
    const lines = [];
    if (isActive === false) lines.push({ tone: 'ink', text: 'This zone is switched off: nothing is checked here until you switch it on.' });
    if (!(cameraIds || []).length) lines.push({ tone: 'amber', text: 'No cameras yet, so this zone does nothing. Add the cameras that watch this place.' });
    if (isStrict(policy)) {
      lines.push({
        tone: 'red',
        text: allowed.length
          ? `Anyone recognized here other than ${listText(allowed)} raises a ${level} alert.`
          : `Nobody is allowed yet: every recognized person seen here raises a ${level} alert.`,
      });
    } else if (policy === 'staff_only') {
      lines.push({ text: `Employees may be here. A visitor who isn't allowed here raises a ${level} alert.` });
    } else {
      lines.push({ text: 'Anyone may be here: recognized people never raise an alert just for being here.' });
    }
    if (schedule !== 'always') {
      lines.push({
        text: `Outside ${hours}, people who are allowed raise an after-hours ${afterLevel} alert${anyTime.length ? `, except ${listText(anyTime)}` : ''}.`,
      });
    }
    lines.push(alertUnknown
      ? { text: `Unknown faces raise a ${isStrict(policy) ? 'critical' : 'warning'} alert.` }
      : { text: 'Unknown faces are only written to the entry log, with no alert.' });
    if (checkingOff.length) {
      lines.push({ tone: 'amber', text: `${listText(checkingOff.map((c) => c.name))}: face checking is off, so nobody is checked there.` });
    }
    return lines;
  }, [policy, severity, grants, schedule, customDays, customStart, customEnd, isActive, cameraIds, alertUnknown, checkingOff]);

  // ── save ───────────────────────────────────────────────────────────────────

  const save = async () => {
    let values;
    try {
      values = await form.validateFields();
    } catch (e) {
      return;
    }
    if (pendingFilled(newGrant)) {
      showError('Under "Who may be here", click Add to keep the person you picked, or clear it.');
      return;
    }
    setSaving(true);
    let id = savedId.current;
    try {
      const payload = {
        name: values.name.trim(), description: (values.description || '').trim(), policy: values.policy,
        schedule: values.schedule, alert_unknown: values.alert_unknown, severity: values.severity || null,
        is_active: values.is_active,
      };
      if (values.schedule === 'custom') {
        Object.assign(payload, { custom_days: values.custom_days, custom_start: values.custom_start, custom_end: values.custom_end });
      }
      if (id) {
        await accessRulesService.updateZone(organizationId, id, payload);
      } else {
        const res = await accessRulesService.createZone(organizationId, payload);
        id = res.data.id;
        savedId.current = id;
      }
      const before = [...(zone?.camera_ids || [])].sort().join();
      if (!zone || before !== [...values.camera_ids].sort().join()) {
        await accessRulesService.setZoneCameras(organizationId, id, values.camera_ids);
      }
      for (const grantId of removed) {
        await accessRulesService.removeGrant(organizationId, grantId);
        setRemoved((ids) => ids.filter((x) => x !== grantId));
      }
      for (const g of grants.filter((x) => x.isNew)) {
        const res = await accessRulesService.addGrant(organizationId, id, {
          subject_type: g.subject_type, subject_id: g.subject_id, subject_value: g.subject_value,
          any_time: g.any_time, valid_from: g.valid_from, valid_until: g.valid_until, note: g.note,
        });
        setGrants((list) => list.map((x) => (x.key === g.key ? res.data : x)));
      }
      success(zone ? 'Zone saved' : `${values.name.trim()} added`);
      onSaved?.(id);
    } catch (e) {
      showError(apiError(e, 'Could not save the zone.'));
      if (id) onRefresh?.(); // the zone exists now: show it, and Save again updates it
    } finally {
      setSaving(false);
    }
  };

  const workingHoursText = workingHours?.start && workingHours?.end
    ? hoursText({ schedule: 'custom', custom_days: workingHours.days || [1, 2, 3, 4, 5], custom_start: workingHours.start, custom_end: workingHours.end })
    : null;

  return (
    <Modal
      open={open}
      onCancel={onClose}
      width={980}
      destroyOnHidden
      title={(
        <div className="flex flex-wrap items-center gap-2">
          <span>{zone ? `Zone: ${zone.name}` : 'Add a zone'}</span>
          <ZoneBadge policy={policy} />
          <HelpLink />
        </div>
      )}
      footer={(
        <div className="flex flex-wrap items-center justify-end gap-2">
          {!canEdit && <span className="mr-auto text-xs text-ink-500">View only: only an administrator can change zones.</span>}
          <Button onClick={onClose}>{canEdit ? 'Cancel' : 'Close'}</Button>
          {canEdit && <Button type="primary" loading={saving} onClick={save}>{zone ? 'Save zone' : 'Add zone'}</Button>}
        </div>
      )}
    >
      <Form form={form} layout="vertical" disabled={!canEdit} requiredMark={false}>
        <div className="grid grid-cols-1 gap-4 lg:grid-cols-[minmax(0,1fr)_300px]">
          <div className="space-y-4">
            <div className="grid grid-cols-1 gap-x-4 sm:grid-cols-2">
              <Form.Item name="name" label="Name" className="mb-3"
                rules={[{ required: true, whitespace: true, message: 'Give the zone a name' }, { max: 120 }]}>
                <Input placeholder="e.g. Server room" maxLength={120} />
              </Form.Item>
              <Form.Item name="description" label="Notes (optional)" className="mb-3">
                <Input placeholder="e.g. 3rd floor, behind the IT desk" maxLength={500} />
              </Form.Item>
            </div>

            <Section icon={BellRing} title="Type of zone">
              <Form.Item name="policy" noStyle><ZoneTypePicker disabled={!canEdit} /></Form.Item>
            </Section>

            <Section icon={CameraIcon} title="Cameras that watch this place"
              hint="Everyone these cameras see is checked against this zone. A camera belongs to one zone at most.">
              <Form.Item name="camera_ids" noStyle>
                <Select mode="multiple" className="w-full" placeholder="Choose cameras" optionFilterProp="search"
                  options={[...cameras].sort((a, b) => a.name.localeCompare(b.name)).map((c) => ({
                    value: c.id, label: c.name, search: `${c.name} ${c.location?.name || ''}`,
                  }))}
                  optionRender={(option) => {
                    const cam = cameraById[option.value];
                    const other = zoneOfCamera[option.value];
                    return (
                      <div className="flex items-center justify-between gap-2">
                        <span className="truncate">{cam?.name}{cam?.location?.name ? <span className="text-ink-400"> · {cam.location.name}</span> : null}</span>
                        <span className="flex shrink-0 gap-1">
                          {other && other.id !== (savedId.current || zoneId) && <ZoneBadge policy={other.policy} name={other.name} />}
                          {faceCheckingOff(cam) && <Tag color="orange" className="m-0">face checking off</Tag>}
                        </span>
                      </div>
                    );
                  }} />
              </Form.Item>
              {moving.length > 0 && (
                <p className="mt-2 flex items-start gap-1.5 text-xs text-amber-700">
                  <Info className="mt-0.5 h-3.5 w-3.5 shrink-0" />
                  {listText(moving.map((c) => `${c.name} (now in ${zoneOfCamera[c.id].name})`))} will move to this zone.
                </p>
              )}
            </Section>

            <Section icon={Users} title="Who may be here" hint={WHO_HINTS[policy]}>
              {grants.length > 0 ? (
                <ul className="mb-3 divide-y divide-ink-100 rounded-lg border border-ink-200">
                  {grants.map((g) => (
                    <li key={g.id || g.key} className="flex flex-wrap items-center gap-2 px-3 py-2 text-sm">
                      <span className="font-medium text-ink-900">{grantLabel(g)}</span>
                      {g.any_time && <Tag color="blue" className="m-0">any time</Tag>}
                      {grantValidity(g) && <span className="text-xs text-ink-500">{grantValidity(g)}</span>}
                      {grantExpired(g) && <Tag color="red" className="m-0">expired</Tag>}
                      {g.isNew && <Tag className="m-0">new, saved with the zone</Tag>}
                      {g.note && <span className="truncate text-xs text-ink-500">· {g.note}</span>}
                      {canEdit && (
                        <Tooltip title="Remove">
                          <Button size="small" type="text" danger className="ml-auto" aria-label={`Remove ${grantLabel(g)}`}
                            icon={<Trash2 className="h-3.5 w-3.5" />} onClick={() => dropGrant(g)} />
                        </Tooltip>
                      )}
                    </li>
                  ))}
                </ul>
              ) : isStrict(policy) ? (
                <p className="mb-3 rounded-lg bg-red-50 px-3 py-2 text-xs font-medium text-red-700">
                  Nobody is allowed yet: every recognized person seen here raises an alert.
                </p>
              ) : null}
              {canEdit && (
                <div className="space-y-2 rounded-lg border border-dashed border-ink-300 p-3">
                  <div className="flex flex-wrap gap-2">
                    <Select className="w-48" value={newGrant.subject_type} options={subjectOptions}
                      onChange={(subjectType) => { setNewGrant({ ...EMPTY_GRANT, subject_type: subjectType }); setPeople([]); }} />
                    {valueControl}
                  </div>
                  <div className="flex flex-wrap items-center gap-x-3 gap-y-2 text-xs text-ink-600">
                    {schedule !== 'always' && (
                      <Checkbox checked={newGrant.any_time} onChange={(e) => patchGrant({ any_time: e.target.checked })}>
                        <span className="text-xs">Also outside the hours</span>
                      </Checkbox>
                    )}
                    <label className="flex items-center gap-1.5">
                      From
                      <Input size="small" type="date" style={{ width: 150 }} value={newGrant.from}
                        onChange={(e) => patchGrant({ from: e.target.value })} />
                    </label>
                    <label className="flex items-center gap-1.5">
                      until
                      <Input size="small" type="date" style={{ width: 150 }} value={newGrant.until}
                        onChange={(e) => patchGrant({ until: e.target.value })} />
                    </label>
                    <Input size="small" className="w-52" placeholder="Note (optional)" maxLength={255}
                      value={newGrant.note} onChange={(e) => patchGrant({ note: e.target.value })} />
                    <Button size="small" type="primary" icon={<Plus className="h-3.5 w-3.5" />} onClick={addGrant}>Add</Button>
                  </div>
                  <p className="text-[0.7857rem] text-ink-400">Leave the dates empty for a permanent permission.</p>
                </div>
              )}
            </Section>

            <Section icon={Clock} title="When people may be here"
              hint="Outside these hours, even people who are allowed raise an after-hours alert, unless they are allowed at any time.">
              <Form.Item name="schedule" noStyle>
                <Segmented options={ZONE_SCHEDULES} />
              </Form.Item>
              {schedule === 'working_hours' && (
                <p className="mt-2 text-xs text-ink-600">
                  {workingHoursText
                    ? `Your organization's working hours: ${workingHoursText}, closed on holidays.`
                    : "Your organization has no working hours set, so this is the same as any time."}
                </p>
              )}
              {schedule === 'custom' && (
                <div className="mt-3 space-y-2">
                  <Form.Item name="custom_days" className="mb-1"
                    rules={[{ type: 'array', min: 1, message: 'Choose at least one day' }]}>
                    <Checkbox.Group options={WEEKDAYS} />
                  </Form.Item>
                  <div className="flex flex-wrap items-center gap-2 text-sm text-ink-600">
                    <Form.Item name="custom_start" noStyle rules={[{ required: true }]}>
                      <Input type="time" style={{ width: 140 }} aria-label="Opens at" />
                    </Form.Item>
                    <span>to</span>
                    <Form.Item name="custom_end" noStyle rules={[{ required: true }]}>
                      <Input type="time" style={{ width: 140 }} aria-label="Closes at" />
                    </Form.Item>
                    {customStart && customEnd && customEnd <= customStart && (
                      <span className="text-xs text-ink-500">overnight, ends the next morning</span>
                    )}
                  </div>
                </div>
              )}
            </Section>

            <Section icon={AlertTriangle} title="Alerts">
              <div className="grid grid-cols-1 gap-x-4 sm:grid-cols-3">
                <Form.Item name="severity" label="Level for people who aren't allowed" className="mb-2">
                  <Select options={[
                    { value: '', label: `Default (${SEVERITY_LABELS[zoneType(policy).defaultSeverity]})` },
                    { value: 'critical', label: 'Critical' },
                    { value: 'warning', label: 'Warning' },
                    { value: 'info', label: 'Info' },
                  ]} />
                </Form.Item>
                <Form.Item name="alert_unknown" label="Alert on unknown faces" valuePropName="checked" className="mb-2"
                  tooltip="People the system doesn't recognize. Off: they are only written to the entry log.">
                  <Switch />
                </Form.Item>
                <Form.Item name="is_active" label="Zone switched on" valuePropName="checked" className="mb-2"
                  tooltip="Off: the cameras follow the default rules until you switch it back on.">
                  <Switch />
                </Form.Item>
              </div>
              <p className="text-xs text-ink-500">
                Blocked people and photo / screen spoofs always raise a critical alert, in every zone.
              </p>
            </Section>
          </div>

          <aside className="lg:sticky lg:top-0 lg:self-start">
            <div className="rounded-xl border border-ink-200 bg-ink-50 p-4">
              <h3 className="mb-2 text-sm font-semibold text-ink-900">What will happen</h3>
              <ul className="space-y-2">
                {summary.map((line, i) => (
                  <li key={i} className={`flex gap-2 text-xs leading-5 ${line.tone === 'red' ? 'font-medium text-red-700'
                    : line.tone === 'amber' ? 'font-medium text-amber-700' : 'text-ink-700'}`}>
                    <span className={`mt-1.5 h-1.5 w-1.5 shrink-0 rounded-full ${line.tone === 'red' ? 'bg-red-500'
                      : line.tone === 'amber' ? 'bg-amber-500' : 'bg-ink-400'}`} />
                    {line.text}
                  </li>
                ))}
              </ul>
              <p className="mt-3 border-t border-ink-200 pt-2 text-[0.7857rem] text-ink-500">
                Alerts appear in the bell and the Alerts panel, with the photo from the camera.
              </p>
            </div>
          </aside>
        </div>
      </Form>
    </Modal>
  );
};

export default ZoneEditor;
