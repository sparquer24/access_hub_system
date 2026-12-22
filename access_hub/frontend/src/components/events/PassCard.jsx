/**
 * The event pass on screen: the same design as the PDF (AccessHub header, the
 * organisation's block, QR, details, access and entry instructions).
 *
 * PDFs are made by the server (vector QR, embedded fonts, A4 or compact
 * ticket); `pdf(format, { perAttendee })` returns that download. There is no
 * email or SMS, so download and the pass link are how a pass reaches people.
 */
import React, { useEffect, useRef, useState } from 'react';
import { QRCode, message } from 'antd';
import {
  CalendarDays, Check, Clock, Copy, Download, Eye, KeyRound, MapPin, ShieldCheck, Ticket, User, Users,
} from 'lucide-react';
import { BrandMark } from '../brand/BrandMark';
import { assetUrl } from '../../services/eventsService';
import { awaitingPayment, copyText, fmtDate, fmtTime, saveBlob } from './eventUtils';
import { categoryOf, initials, PASS, PASS_STATUS, readableOn } from './passDesign';
import PassPreviewModal, { usePassDownload } from './PassPreviewModal';

const Label = ({ children, className = '', light = false }) => (
  <p className={`text-[0.6875rem] font-semibold uppercase tracking-[0.14em] ${className}`}
    style={{ color: light ? PASS.headerLabel : PASS.inkSubtle }}>{children}</p>
);

const Detail = ({ icon: Icon, label, children }) => (
  <div className="flex gap-2.5">
    <Icon className="mt-0.5 h-4 w-4 shrink-0" style={{ color: PASS.indigo600 }} aria-hidden="true" />
    <div className="min-w-0">
      <Label>{label}</Label>
      <div className="mt-0.5 break-words" style={{ color: PASS.ink }}>{children}</div>
    </div>
  </div>
);

const StatusPill = ({ status }) => {
  const s = PASS_STATUS[status] || PASS_STATUS.PENDING;
  return (
    <span className="inline-flex shrink-0 items-center gap-1 rounded-full px-2.5 py-1 text-[0.6875rem] font-bold uppercase tracking-wide"
      style={{ background: s.bg, color: s.fg }}>
      {status === 'CONFIRMED' && <Check className="h-3 w-3" aria-hidden="true" />}{s.label}
    </span>
  );
};

/** Concentric arches, the AccessHub mark's portal, as quiet header decoration. */
const Arches = () => (
  <svg className="pointer-events-none absolute -bottom-1 right-0 h-full w-48 opacity-[0.09]" viewBox="0 0 200 120" fill="none" aria-hidden="true">
    {[30, 50, 70, 90, 110].map((r) => <path key={r} d={`M${160 - r} 120a${r} ${r} 0 0 1 ${2 * r} 0`} stroke="#fff" strokeWidth="1.4" />)}
  </svg>
);

const PassCard = ({ pass, link, compact = false, pdf, autoDownload = false }) => {
  const [copied, setCopied] = useState(false);
  const [preview, setPreview] = useState(false);
  const { busy, download } = usePassDownload();
  const pdfRef = useRef(pdf);
  pdfRef.current = pdf;
  const autoTriggeredRef = useRef(false);

  const event = pass.event || {};
  const brand = pass.branding || {};
  const cat = categoryOf(pass.pass_category || (pass.participant_count > 1 ? 'GROUP' : 'GENERAL'));
  const primary = brand.primary_color || PASS.defaultPrimary;
  const accent = brand.accent_color || PASS.defaultAccent;
  const orgName = brand.organization_name || event.organization_name;
  const unpaid = awaitingPayment(pass.status, pass.payment?.status);
  const status = event.status === 'CANCELLED' ? 'EVENT_CANCELLED' : unpaid ? 'PAYMENT_DUE' : pass.status;
  const canDownload = pdf && pass.pdf_available !== false; // no PDF before the payment is confirmed
  const isGroup = pass.participant_count > 1;
  const start = event.start_at;
  const end = event.end_at;
  const sameDay = start && end && start.slice(0, 10) === end.slice(0, 10);
  const areas = pass.access_areas?.length ? pass.access_areas : [cat.access];
  const holder = isGroup
    ? pass.company_name || `${pass.contact_name}’s group`
    : pass.participants?.[0] || pass.contact_name;
  const qrSize = compact ? 172 : 188;
  const fileBase = `pass-${pass.registration_number}`;

  useEffect(() => {
    if (!autoDownload || pass.status !== 'CONFIRMED' || !canDownload || !pass.registration_number) return;
    if (autoTriggeredRef.current) return;
    const key = `ah_pass_downloaded_${pass.registration_number}`;
    try {
      if (sessionStorage.getItem(key)) return;
      sessionStorage.setItem(key, '1');
    } catch {
      // Ignore storage failures in restricted contexts
    }
    autoTriggeredRef.current = true;
    Promise.resolve(pdfRef.current('a4'))
      .then((res) => {
        if (res) saveBlob(res, `${fileBase}.pdf`);
      })
      .catch(() => {
        // Fail silently; manual download buttons remain on screen
      });
  }, [autoDownload, pass.status, pass.registration_number, canDownload, fileBase]);

  const copy = async () => {
    if (await copyText(link)) {
      setCopied(true);
      message.success('Pass link copied');
      setTimeout(() => setCopied(false), 2000);
    }
  };

  const qrBlock = (
    <div className="flex flex-col items-center text-center">
      {pass.qr ? (
        <div className="rounded-2xl border bg-white p-3" style={{ borderColor: PASS.line }}>
          <QRCode value={pass.qr} size={qrSize} bordered={false} color={PASS.navy900} bgColor="#ffffff" errorLevel="Q" />
        </div>
      ) : (
        <div className="flex items-center justify-center rounded-2xl border-2 border-dashed px-5 text-sm"
          style={{ width: qrSize + 26, height: qrSize + 26, borderColor: '#C7D2FE', color: PASS.inkSubtle }}>
          {unpaid ? 'Your QR code appears here once your payment is confirmed.'
            : pass.status === 'PENDING' ? 'Your QR code appears here once the organiser approves.' : 'No QR code: this pass can’t be used for entry.'}
        </div>
      )}
      <Label className="mt-3">Registration no.</Label>
      <p className="font-mono text-xl font-bold tracking-[0.14em]" style={{ color: PASS.ink }}>{pass.registration_number}</p>
      {pass.qr && (
        <p className="mt-0.5 inline-flex items-center gap-1 text-xs" style={{ color: PASS.inkSubtle }}>
          <ShieldCheck className="h-3.5 w-3.5" style={{ color: PASS.indigo600 }} aria-hidden="true" />
          {isGroup ? `Group QR · admits ${pass.participant_count} people` : 'Signed QR · verified at entry'}
        </p>
      )}
    </div>
  );

  const details = (
    <div className="space-y-3.5 text-sm">
      <Detail icon={CalendarDays} label="Date">
        <p className="font-semibold">{fmtDate(start) || 'To be announced'}</p>
        {!sameDay && end && <p style={{ color: PASS.inkMuted }}>to {fmtDate(end)}</p>}
      </Detail>
      {start && (
        <Detail icon={Clock} label="Time">
          {sameDay ? `${fmtTime(start)} – ${fmtTime(end)}` : `Starts ${fmtTime(start)} · Ends ${fmtTime(end)}`}
        </Detail>
      )}
      {event.venue && <Detail icon={MapPin} label="Venue">{event.venue}</Detail>}
      <Detail icon={isGroup ? Users : User} label={isGroup ? 'Group' : 'Attendee'}>
        <p className="text-base font-bold leading-snug">{holder}</p>
        {!isGroup && pass.attendee_detail && <p style={{ color: PASS.inkMuted }}>{pass.attendee_detail}</p>}
        {isGroup && (
          <p style={{ color: PASS.inkMuted }}>{pass.participant_count} attendees{pass.contact_name ? ` · Lead contact: ${pass.contact_name}` : ''}</p>
        )}
        {isGroup && pass.participants?.length > 0 && (
          <ol className="mt-1.5 list-decimal space-y-0.5 pl-5 text-[0.8125rem]" style={{ color: PASS.inkMuted }}>
            {pass.participants.slice(0, 12).map((name, i) => <li key={i}>{name}</li>)}
            {pass.participants.length > 12 && <li className="list-none">+ {pass.participants.length - 12} more</li>}
          </ol>
        )}
      </Detail>
      <Detail icon={Ticket} label="Pass type">
        <p className="font-semibold">
          {pass.registration_type && ![cat.label, cat.long].includes(pass.registration_type) ? `${pass.registration_type} · ${cat.long}` : cat.long}
        </p>
      </Detail>
    </div>
  );

  return (
    <div className="space-y-3">
      {/* Fixed light colours in both themes: the pass is a physical-looking object */}
      <article className="overflow-hidden rounded-2xl border bg-white shadow-sm" style={{ borderColor: PASS.line, color: PASS.ink, fontFamily: PASS.font }}
        aria-label={`Event pass ${pass.registration_number}`}>
        <header className="relative overflow-hidden px-5 pb-5 pt-4"
          style={{ background: `linear-gradient(110deg, ${PASS.navy950} 0%, ${PASS.navy900} 55%, #1E1B66 100%)` }}>
          <Arches />
          <div className="relative flex items-center justify-between gap-3">
            <div className="flex items-center gap-2">
              <BrandMark className="h-7 w-7 shrink-0" />
              <div className="leading-none">
                <p className="text-[0.95rem] font-extrabold text-white">AccessHub</p>
                <p className="mt-0.5 text-[0.5625rem] font-semibold uppercase tracking-[0.18em]" style={{ color: PASS.headerLabel }}>by SPARQUER</p>
              </div>
            </div>
            <div className="flex items-center gap-2">
              <Label light className="hidden min-[380px]:block">Event pass</Label>
              <span className="rounded-full px-2.5 py-1 text-[0.6875rem] font-bold uppercase tracking-wide" style={{ background: cat.fill, color: cat.text }}>
                {cat.label}
              </span>
            </div>
          </div>
          {event.category_name && <Label light className="relative mt-4">{event.category_name}</Label>}
          <h3 className={`relative font-extrabold leading-tight text-white ${event.category_name ? 'mt-1' : 'mt-4'} ${compact ? 'text-xl' : 'text-xl sm:text-2xl'}`}
            style={{ fontFamily: 'inherit' /* the pass font, not the global heading font */ }}>
            {event.title}
          </h3>
        </header>
        <div className="h-1" style={{ background: `linear-gradient(90deg, ${primary}, ${accent})` }} />
        {event.banner_url && (
          <img src={assetUrl(event.banner_url)} alt="" className={`w-full object-cover ${compact ? 'h-24' : 'h-28 sm:h-36'}`} />
        )}

        <div className="flex items-center gap-3 border-b px-5 py-3.5" style={{ borderColor: PASS.line }}>
          {brand.logo_url ? (
            <img src={assetUrl(brand.logo_url)} alt="" className="h-9 max-w-[7.5rem] shrink-0 object-contain" />
          ) : (
            <span className="flex h-9 w-9 shrink-0 items-center justify-center rounded-lg text-sm font-extrabold"
              style={{ background: primary, color: readableOn(primary) }} aria-hidden="true">{initials(orgName)}</span>
          )}
          <div className="min-w-0 flex-1">
            <Label>Hosted by</Label>
            <p className="truncate font-semibold">{orgName || 'Event organiser'}</p>
          </div>
          <StatusPill status={status} />
        </div>

        {event.status === 'CANCELLED' && (
          <p className="mx-5 mt-4 rounded-lg bg-red-50 px-3 py-2 text-sm font-semibold text-red-700">This event has been cancelled.</p>
        )}

        <div className={compact ? 'space-y-5 p-5' : 'grid gap-6 p-5 sm:grid-cols-[minmax(0,1fr)_auto]'}>
          <div className={compact ? '' : 'order-last sm:order-first'}>{details}</div>
          <div className={compact ? '' : 'order-first sm:order-last'}>{qrBlock}</div>
        </div>

        <div className="px-5 pb-5">
          <div className="flex items-center gap-1.5"><KeyRound className="h-4 w-4" style={{ color: PASS.indigo600 }} aria-hidden="true" /><Label>Access</Label></div>
          <div className="mt-1.5 flex flex-wrap gap-1.5">
            {areas.map((a) => (
              <span key={a} className="inline-flex items-center gap-1 rounded-full border px-2.5 py-1 text-xs font-semibold"
                style={{ background: PASS.indigo50, color: PASS.indigo700, borderColor: PASS.indigo100 }}>
                <Check className="h-3 w-3" aria-hidden="true" />{a}
              </span>
            ))}
          </div>
        </div>

        {pass.instructions?.length > 0 && (
          <>
            {/* Perforation */}
            <div className="relative h-0 border-t border-dashed" style={{ borderColor: PASS.line }}>
              <span className="absolute -left-2.5 -top-2.5 h-5 w-5 rounded-full border bg-white" style={{ borderColor: PASS.line }} />
              <span className="absolute -right-2.5 -top-2.5 h-5 w-5 rounded-full border bg-white" style={{ borderColor: PASS.line }} />
            </div>
            <div className="px-5 py-4 text-[0.8125rem]" style={{ background: PASS.surface }}>
              <Label>Entry instructions</Label>
              <ul className="mt-1.5 space-y-1" style={{ color: PASS.inkMuted }}>
                {pass.instructions.map((line, i) => (
                  <li key={i} className="flex gap-2"><span className="mt-[0.45rem] h-1 w-1 shrink-0 rounded-full" style={{ background: PASS.indigo600 }} />{line}</li>
                ))}
              </ul>
            </div>
          </>
        )}
        <div className="flex items-center justify-between gap-3 border-t px-5 py-2 text-[0.6875rem]" style={{ borderColor: PASS.line, color: PASS.inkSubtle }}>
          <span className="inline-flex items-center gap-1.5"><BrandMark className="h-3.5 w-3.5" /> Engineered by SPARQUER AI</span>
          <span className="font-mono">Ref {pass.registration_number}</span>
        </div>
      </article>

      <div className="flex flex-col gap-2 sm:flex-row sm:flex-wrap">
        {canDownload && (
          <>
            <button type="button" className="ah-btn ah-btn-md ah-btn-primary w-full sm:w-auto" disabled={Boolean(busy)}
              onClick={() => download('a4', () => pdf('a4'), `${fileBase}.pdf`)}>
              <Download className="h-4 w-4" aria-hidden="true" /> {busy === 'a4' ? 'Preparing…' : 'Download pass (A4)'}
            </button>
            <button type="button" className="ah-btn ah-btn-md ah-btn-secondary w-full sm:w-auto" disabled={Boolean(busy)}
              onClick={() => download('ticket', () => pdf('ticket'), `${fileBase}-ticket.pdf`)}>
              <Ticket className="h-4 w-4" aria-hidden="true" /> {busy === 'ticket' ? 'Preparing…' : 'Ticket size'}
            </button>
            <button type="button" className="ah-btn ah-btn-md ah-btn-ghost w-full sm:w-auto" onClick={() => setPreview(true)}>
              <Eye className="h-4 w-4" aria-hidden="true" /> Preview
            </button>
            {isGroup && pass.qr && (
              <button type="button" className="ah-btn ah-btn-md ah-btn-ghost w-full sm:w-auto" disabled={Boolean(busy)}
                title="A ticket for each person, each with its own QR code that admits only them"
                onClick={() => download('each', () => pdf('ticket', { perAttendee: true }), `${fileBase}-attendees.pdf`)}>
                <Users className="h-4 w-4" aria-hidden="true" /> {busy === 'each' ? 'Preparing…' : 'One pass per person'}
              </button>
            )}
          </>
        )}
        {link && (
          <button type="button" onClick={copy} className="ah-btn ah-btn-md ah-btn-secondary w-full sm:w-auto">
            {copied ? <Check className="h-4 w-4" aria-hidden="true" /> : <Copy className="h-4 w-4" aria-hidden="true" />}
            {copied ? 'Copied' : 'Copy pass link'}
          </button>
        )}
      </div>
      {canDownload && (
        <PassPreviewModal open={preview} onClose={() => setPreview(false)} title={`Pass ${pass.registration_number}`}
          load={(format) => pdf(format)} />
      )}
    </div>
  );
};

export default PassCard;
