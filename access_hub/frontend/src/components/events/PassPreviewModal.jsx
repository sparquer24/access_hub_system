/**
 * Preview a pass PDF before downloading it, switching between A4 and the
 * compact ticket. `load(format)` returns the axios blob response.
 *
 * Phones (and browsers without a built-in PDF viewer) can't show a PDF inside
 * the page, so there the modal offers Open and Download instead.
 */
import React, { useCallback, useEffect, useRef, useState } from 'react';
import { Modal, message } from 'antd';
import { Download, ExternalLink, FileText, Loader2 } from 'lucide-react';
import { blobApiMessage } from '../../services/eventsService';
import { saveBlob } from './eventUtils';
import { PASS_FORMATS } from './passDesign';

const canEmbedPdf = () => {
  if (typeof navigator === 'undefined') return false;
  if (navigator.pdfViewerEnabled === false) return false;
  return !window.matchMedia?.('(pointer: coarse)').matches;
};

/** Download a pass PDF with a busy flag and a readable error. */
export const usePassDownload = () => {
  const [busy, setBusy] = useState(null);
  const download = useCallback(async (key, load, fallbackName) => {
    setBusy(key);
    try {
      saveBlob(await load(), fallbackName);
    } catch (err) {
      message.error(await blobApiMessage(err, 'Could not make the PDF. Please try again.'));
    } finally {
      setBusy(null);
    }
  }, []);
  return { busy, download };
};

const PassPreviewModal = ({ open, onClose, title = 'Pass preview', load, initialFormat = 'a4', note }) => {
  const [format, setFormat] = useState(initialFormat);
  const [url, setUrl] = useState(null);
  const [error, setError] = useState(null);
  const [loading, setLoading] = useState(false);
  const responseRef = useRef(null);
  const loadRef = useRef(load);
  loadRef.current = load; // callers needn't memoise load
  const embed = canEmbedPdf();

  useEffect(() => { if (open) setFormat(initialFormat); }, [open, initialFormat]);

  useEffect(() => {
    if (!open) return undefined;
    let cancelled = false;
    let objectUrl = null;
    setLoading(true);
    setError(null);
    setUrl(null);
    loadRef.current(format)
      .then((res) => {
        if (cancelled) return;
        responseRef.current = res;
        objectUrl = URL.createObjectURL(new Blob([res.data], { type: 'application/pdf' }));
        setUrl(objectUrl);
      })
      .catch(async (err) => { if (!cancelled) setError(await blobApiMessage(err, 'Could not make the preview.')); })
      .finally(() => { if (!cancelled) setLoading(false); });
    return () => {
      cancelled = true;
      if (objectUrl) URL.revokeObjectURL(objectUrl);
    };
  }, [open, format]);

  return (
    <Modal open={open} onCancel={onClose} title={title} width={format === 'a4' ? 760 : 520} centered destroyOnHidden
      footer={(
        <div className="flex flex-wrap items-center justify-end gap-2">
          <button type="button" className="ah-btn ah-btn-md ah-btn-ghost" onClick={onClose}>Close</button>
          <button type="button" className="ah-btn ah-btn-md ah-btn-primary" disabled={!url}
            onClick={() => saveBlob(responseRef.current, `pass-${format}.pdf`)}>
            <Download className="h-4 w-4" aria-hidden="true" /> Download {format === 'a4' ? 'A4' : 'ticket'}
          </button>
        </div>
      )}>
      <div className="space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="ah-segmented" role="radiogroup" aria-label="Pass size">
            {PASS_FORMATS.map((f) => (
              <button key={f.id} type="button" role="radio" aria-checked={format === f.id} title={f.hint}
                onClick={() => setFormat(f.id)} className={`ah-segment ${format === f.id ? 'ah-segment-active' : 'ah-segment-idle'}`}>
                {f.label}
              </button>
            ))}
          </div>
          {note && <p className="text-xs text-fg-subtle">{note}</p>}
        </div>

        <div className="overflow-hidden rounded-xl border border-line bg-surface-muted">
          {loading && (
            <div className="flex h-[60vh] items-center justify-center gap-2 text-sm text-fg-muted">
              <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" /> Making the PDF…
            </div>
          )}
          {!loading && error && <div className="flex h-48 items-center justify-center px-6 text-center text-sm text-red-700">{error}</div>}
          {!loading && url && embed && (
            <iframe title={title} src={`${url}#toolbar=0&navpanes=0&view=FitH`} className="h-[70vh] w-full bg-white" />
          )}
          {!loading && url && !embed && (
            <div className="flex flex-col items-center gap-3 px-6 py-12 text-center">
              <FileText className="h-10 w-10 text-brand-600" aria-hidden="true" />
              <p className="text-sm text-fg-muted">Your pass is ready.</p>
              <a href={url} target="_blank" rel="noopener noreferrer" className="ah-btn ah-btn-md ah-btn-secondary">
                <ExternalLink className="h-4 w-4" aria-hidden="true" /> Open PDF
              </a>
            </div>
          )}
        </div>
      </div>
    </Modal>
  );
};

export default PassPreviewModal;
