/**
 * The organisation's look on its event passes: logo plus a primary and an
 * accent colour. They sit beside AccessHub's own branding (a slim band under
 * the pass header, and the logo in the "Hosted by" row), never replacing it.
 */
import React, { useEffect, useRef, useState } from 'react';
import { Drawer, message } from 'antd';
import { AlertCircle, ImagePlus, RotateCcw, Trash2 } from 'lucide-react';
import { BrandMark } from '../brand/BrandMark';
import { eventsService, apiFieldErrors, apiMessage, assetUrl } from '../../services/eventsService';
import { initials, PASS, readableOn, readImageFile } from './passDesign';
import { useHelpFocus } from '../help/HelpContext';
import { HelpLink } from '../help/HelpButton';

const HEX = /^#[0-9a-f]{6}$/i;

const ColorField = ({ id, label, value, fallback, onChange, error }) => (
  <div>
    <label htmlFor={id} className="ah-label">{label}</label>
    <div className="flex items-center gap-2">
      <input type="color" aria-label={`${label} picker`} value={HEX.test(value) ? value : fallback}
        onChange={(e) => onChange(e.target.value.toUpperCase())}
        className="h-10 w-12 shrink-0 cursor-pointer rounded-lg border border-line bg-surface p-1" />
      <input id={id} className="ah-input font-mono uppercase" value={value} maxLength={7} placeholder={fallback}
        onChange={(e) => onChange(e.target.value.trim())} aria-invalid={error ? 'true' : 'false'} />
    </div>
    {error && <p className="ah-error flex items-center gap-1"><AlertCircle className="h-3.5 w-3.5" aria-hidden="true" />{error}</p>}
  </div>
);

const EventBrandingDrawer = ({ orgId, organizationName, open, onClose }) => {
  useHelpFocus('events.branding', open);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [errors, setErrors] = useState({});
  const [logo, setLogo] = useState(null); // URL of the saved logo, or a new data URL
  const [logoChanged, setLogoChanged] = useState(false);
  const [primary, setPrimary] = useState('');
  const [accent, setAccent] = useState('');
  const fileRef = useRef(null);

  useEffect(() => {
    if (!open) return;
    setLoading(true);
    setErrors({});
    setLogoChanged(false);
    eventsService.branding(orgId)
      .then((res) => {
        setLogo(res.data.logo_url ? assetUrl(res.data.logo_url) : null);
        setPrimary(res.data.primary_color || '');
        setAccent(res.data.accent_color || '');
      })
      .catch((err) => message.error(apiMessage(err, 'Could not load pass branding')))
      .finally(() => setLoading(false));
  }, [open, orgId]);

  const pick = async (e) => {
    const file = e.target.files?.[0];
    e.target.value = '';
    if (!file) return;
    try {
      setLogo(await readImageFile(file, 'logo'));
      setLogoChanged(true);
      setErrors((x) => ({ ...x, logo: undefined }));
    } catch (err) {
      setErrors((x) => ({ ...x, logo: err.message }));
    }
  };

  const save = async () => {
    setSaving(true);
    setErrors({});
    try {
      const payload = { primary_color: primary || null, accent_color: accent || null };
      if (logoChanged) payload.logo = logo;
      await eventsService.updateBranding(orgId, payload);
      message.success('Pass branding saved');
      onClose();
    } catch (err) {
      const fieldErrors = apiFieldErrors(err);
      setErrors(fieldErrors);
      message.error(Object.keys(fieldErrors).length ? 'Please fix the highlighted fields' : apiMessage(err, 'Could not save'));
    } finally {
      setSaving(false);
    }
  };

  const shownPrimary = HEX.test(primary) ? primary : PASS.defaultPrimary;
  const shownAccent = HEX.test(accent) ? accent : PASS.defaultAccent;

  return (
    <Drawer open={open} onClose={onClose} width={Math.min(460, window.innerWidth)} title={<span className="inline-flex items-center gap-2">Pass branding<HelpLink /></span>} destroyOnHidden
      footer={(
        <div className="flex justify-end gap-2">
          <button type="button" className="ah-btn ah-btn-md ah-btn-ghost" onClick={onClose} disabled={saving}>Cancel</button>
          <button type="button" className="ah-btn ah-btn-md ah-btn-primary" onClick={save} disabled={saving || loading}>
            {saving ? 'Saving…' : 'Save branding'}
          </button>
        </div>
      )}>
      {loading ? <div className="space-y-3">{[1, 2].map((i) => <div key={i} className="ah-skeleton h-32" />)}</div> : (
        <div className="space-y-6">
          <p className="text-sm text-fg-muted">
            Your logo and colours appear on every event pass of this organisation, alongside AccessHub’s own branding.
          </p>

          {/* Live preview of the pass header and "Hosted by" row */}
          <div className="overflow-hidden rounded-xl border border-line bg-white shadow-sm" aria-label="Preview">
            <div className="flex items-center justify-between px-4 py-3"
              style={{ background: `linear-gradient(110deg, ${PASS.navy950}, ${PASS.navy900} 55%, #1E1B66)` }}>
              <span className="flex items-center gap-2">
                <BrandMark className="h-6 w-6" />
                <span className="leading-none">
                  <span className="block font-display text-sm font-extrabold text-white">AccessHub</span>
                  <span className="block text-[0.5rem] font-semibold uppercase tracking-[0.18em]" style={{ color: PASS.headerLabel }}>by SPARQUER</span>
                </span>
              </span>
              <span className="rounded-full bg-[#2563EB] px-2 py-0.5 text-[0.625rem] font-bold uppercase text-white">General</span>
            </div>
            <div className="h-1" style={{ background: `linear-gradient(90deg, ${shownPrimary}, ${shownAccent})` }} />
            <div className="flex items-center gap-3 px-4 py-3">
              {logo ? <img src={logo} alt="" className="h-9 max-w-[7.5rem] object-contain" /> : (
                <span className="flex h-9 w-9 items-center justify-center rounded-lg font-display text-sm font-extrabold"
                  style={{ background: shownPrimary, color: readableOn(shownPrimary) }}>{initials(organizationName)}</span>
              )}
              <span className="min-w-0">
                <span className="block text-[0.625rem] font-semibold uppercase tracking-[0.14em]" style={{ color: PASS.inkSubtle }}>Hosted by</span>
                <span className="block truncate text-sm font-semibold" style={{ color: PASS.ink }}>{organizationName || 'Your organisation'}</span>
              </span>
            </div>
          </div>

          <div>
            <span className="ah-label">Logo</span>
            <div className="flex flex-wrap items-center gap-2">
              <input ref={fileRef} type="file" accept="image/png,image/jpeg,image/webp" className="hidden" onChange={pick} />
              <button type="button" className="ah-btn ah-btn-md ah-btn-secondary" onClick={() => fileRef.current?.click()}>
                <ImagePlus className="h-4 w-4" aria-hidden="true" /> {logo ? 'Replace logo' : 'Upload logo'}
              </button>
              {logo && (
                <button type="button" className="ah-btn ah-btn-md ah-btn-ghost text-red-600" onClick={() => { setLogo(null); setLogoChanged(true); }}>
                  <Trash2 className="h-4 w-4" aria-hidden="true" /> Remove
                </button>
              )}
            </div>
            <p className="ah-help">PNG with a transparent background works best. Wide logos are fine.</p>
            {errors.logo && <p className="ah-error flex items-center gap-1"><AlertCircle className="h-3.5 w-3.5" aria-hidden="true" />{errors.logo}</p>}
          </div>

          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
            <ColorField id="brand-primary" label="Primary colour" value={primary} fallback={PASS.defaultPrimary} onChange={setPrimary} error={errors.primary_color} />
            <ColorField id="brand-accent" label="Accent colour" value={accent} fallback={PASS.defaultAccent} onChange={setAccent} error={errors.accent_color} />
          </div>
          {(primary || accent) && (
            <button type="button" className="inline-flex items-center gap-1.5 text-sm font-semibold text-brand-700 hover:underline"
              onClick={() => { setPrimary(''); setAccent(''); }}>
              <RotateCcw className="h-4 w-4" aria-hidden="true" /> Use AccessHub colours
            </button>
          )}
        </div>
      )}
    </Drawer>
  );
};

export default EventBrandingDrawer;
