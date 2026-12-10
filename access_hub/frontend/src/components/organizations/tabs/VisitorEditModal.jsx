import React, { useEffect, useRef, useState } from 'react';
import { Modal } from 'antd';
import { Camera, Loader2, ScanFace, Upload } from 'lucide-react';
import { useToast } from '../../../contexts/ToastContext';
import { visitorService } from '../../../services/visitorService';
import { faceService } from '../../../services/faceService';
import { visitorsAPI } from '../../../services/apiServices';
import WebcamCapture from '../../common/WebcamCapture.jsx';
import FaceAngleCapture from '../../common/FaceAngleCapture';
import FaceStatusBadge from '../../common/FaceStatusBadge';
import {
  ANGLE_STEPS,
  faceAnglesEqual,
  prefillFaceAngles,
  serializeFaceAngles,
  stripDataUrlPrefix,
  toDataUrl,
} from '../../../utils/faceAngles';
import { stopAllCameras } from '../../../utils/camera';

const EMPTY_FORM = {
  name: '',
  phone: '',
  email: '',
  gender: '',
  visitor_type: 'regular',
  purpose_of_visit: '',
  host_name: '',
  host_number: '',
  allowed_location_id: '',
  from_date: '',
  to_date: '',
};

// The API sends dates either as ISO ("2026-11-13") or as an HTTP date
// ("Fri, 13 Nov 2026 00:00:00 GMT"); <input type="date"> and the backend need YYYY-MM-DD.
const toDateInput = (value) => {
  if (!value || typeof value !== 'string') return '';
  if (/^\d{4}-\d{2}-\d{2}/.test(value)) return value.slice(0, 10);
  const parsed = new Date(value);
  if (Number.isNaN(parsed.getTime())) return '';
  // HTTP dates are midnight GMT: read the UTC parts so the day does not shift
  return parsed.toISOString().slice(0, 10);
};

/**
 * Modal to inspect and update a visitor's profile, latest visit details, primary photo,
 * and multi-angle face photos (`left`, `right`, `up`, `down`), re-enrolling Qdrant vectors on change.
 */
const VisitorEditModal = ({ open, organizationId, visitor, onClose, onSaved }) => {
  const { success, error: showError } = useToast();
  const [formState, setFormState] = useState(EMPTY_FORM);
  const [detail, setDetail] = useState(null);
  const [locations, setLocations] = useState([]);
  const [visitorPhoto, setVisitorPhoto] = useState(null);
  const [faceAngles, setFaceAngles] = useState({});
  const [showWebcam, setShowWebcam] = useState(false);
  const [showAngleCapture, setShowAngleCapture] = useState(false);
  const [loading, setLoading] = useState(false);
  const [saving, setSaving] = useState(false);

  const initialPhotoRef = useRef(null);
  const initialAnglesRef = useRef({});
  const requestIdRef = useRef(0);
  const visitorRef = useRef(visitor);
  visitorRef.current = visitor;
  const showErrorRef = useRef(showError);
  showErrorRef.current = showError;

  const targetVisitorId = visitor?.visitor_id || visitor?.id || null;

  useEffect(() => {
    if (!open) {
      requestIdRef.current += 1;
      stopAllCameras();
      setShowWebcam(false);
      setShowAngleCapture(false);
    }
  }, [open]);

  useEffect(() => () => stopAllCameras(), []);

  useEffect(() => {
    if (!open || !organizationId || !targetVisitorId) return undefined;

    const reqId = ++requestIdRef.current;
    const seed = visitorRef.current;
    setLoading(true);
    setDetail(null);
    setShowWebcam(false);
    setShowAngleCapture(false);
    setFaceAngles({});
    initialAnglesRef.current = {};

    const basePhoto = toDataUrl(seed?.photo_base64 || seed?.visitor_image || seed?.image_base64);
    initialPhotoRef.current = basePhoto;
    setVisitorPhoto(basePhoto);
    setFormState({
      name: seed?.name || '',
      phone: seed?.phone || '',
      email: seed?.email || '',
      gender: seed?.gender || '',
      visitor_type: seed?.visitor_type || 'regular',
      purpose_of_visit: seed?.purpose_of_visit || '',
      host_name: seed?.host_name || '',
      host_number: seed?.host_number || '',
      allowed_location_id: seed?.allowed_location_id || '',
      from_date: toDateInput(seed?.from_date),
      to_date: toDateInput(seed?.to_date),
    });

    Promise.all([
      visitorService.getVisitorById(organizationId, targetVisitorId),
      visitorsAPI.getLocations(organizationId).catch(() => ({ data: [] })),
    ])
      .then(([visitorRes, locationsRes]) => {
        if (requestIdRef.current !== reqId) return;
        const locs = locationsRes?.data?.locations || locationsRes?.data || [];
        setLocations(Array.isArray(locs) ? locs : []);

        const v = visitorRes?.data?.id ? visitorRes.data : visitorRes?.data;
        if (v) {
          setDetail(v);
          setFormState({
            name: v.name || '',
            phone: v.phone || '',
            email: v.email || '',
            gender: v.gender || '',
            visitor_type: v.visitor_type || 'regular',
            purpose_of_visit: v.purpose_of_visit || '',
            host_name: v.host_name || '',
            host_number: v.host_number || '',
            allowed_location_id: v.allowed_location_id || '',
            from_date: toDateInput(v.from_date),
            to_date: toDateInput(v.to_date),
          });
          const photo = toDataUrl(v.photo_base64 || v.visitor_image || v.image_base64);
          initialPhotoRef.current = photo;
          setVisitorPhoto(photo);
          const prefilled = prefillFaceAngles(v.face_angles);
          initialAnglesRef.current = prefilled;
          setFaceAngles(prefilled);
        }
      })
      .catch((err) => {
        if (requestIdRef.current !== reqId) return;
        showErrorRef.current(err.response?.data?.message || 'Could not load visitor details');
      })
      .finally(() => {
        if (requestIdRef.current === reqId) setLoading(false);
      });

    return () => {
      stopAllCameras();
    };
  }, [open, organizationId, targetVisitorId]);

  const handleClose = () => {
    requestIdRef.current += 1;
    stopAllCameras();
    setShowWebcam(false);
    setShowAngleCapture(false);
    onClose?.();
  };

  const handleFieldChange = (e) => {
    const { name, value } = e.target;
    setFormState((prev) => ({ ...prev, [name]: value }));
  };

  const handlePhotoUpload = (e) => {
    const file = e.target.files?.[0];
    if (!file) return;
    if (file.size > 5 * 1024 * 1024) {
      showError('Photo size must be less than 5MB');
      return;
    }
    const reader = new FileReader();
    reader.onload = (event) => {
      setVisitorPhoto(event.target.result);
      setShowWebcam(false);
    };
    reader.readAsDataURL(file);
  };

  const handleSave = async (e) => {
    e.preventDefault();
    if (!formState.name.trim() || !formState.phone.trim()) {
      showError('Name and mobile number are required');
      return;
    }

    setSaving(true);
    try {
      const photoChanged =
        !!visitorPhoto &&
        stripDataUrlPrefix(visitorPhoto) !== stripDataUrlPrefix(initialPhotoRef.current);
      const anglesChanged = !faceAnglesEqual(faceAngles, initialAnglesRef.current);
      const selectedLoc = locations.find((l) => String(l.id) === String(formState.allowed_location_id));

      const payload = {
        name: formState.name.trim(),
        phone: formState.phone.trim(),
        email: formState.email.trim() || null,
        gender: formState.gender || null,
        visitor_type: formState.visitor_type || 'regular',
        purpose_of_visit: formState.purpose_of_visit.trim(),
        host_name: formState.host_name.trim() || null,
        host_number: formState.host_number.trim() || null,
        allowed_location_id: formState.allowed_location_id || null,
        ...(selectedLoc ? {
          allowed_floor: selectedLoc.floor || null,
          allowed_tower: selectedLoc.building || null,
        } : {}),
        from_date: formState.from_date || null,
        to_date: formState.to_date || null,
        ...(photoChanged ? { photo_base64: stripDataUrlPrefix(visitorPhoto) } : {}),
      };

      await visitorService.updateVisitor(organizationId, targetVisitorId, payload);
      success('Visitor details saved');

      if (visitorPhoto && (photoChanged || anglesChanged)) {
        try {
          await faceService.enrollFaceVms(targetVisitorId, {
            mainPhoto: visitorPhoto,
            faceAngles: serializeFaceAngles(faceAngles),
          });
        } catch (enrollErr) {
          showError('Saved details, but face registration could not start yet. Try again from the Visitors list.');
        }
      }

      stopAllCameras();
      onSaved?.(targetVisitorId);
      handleClose();
    } catch (err) {
      showError(err.response?.data?.message || err.message || 'Failed to update visitor');
    } finally {
      setSaving(false);
    }
  };

  const activeAnglesCount = Object.keys(faceAngles).length;

  return (
    <Modal
      open={open}
      onCancel={handleClose}
      afterClose={stopAllCameras}
      footer={null}
      width={705}
      destroyOnClose
      title={
        <div className="flex flex-wrap items-center gap-3 pr-6">
          <span className="text-lg font-bold text-ink-900">
            Edit Visitor{formState.name ? ` · ${formState.name}` : ''}
          </span>
          {detail && <FaceStatusBadge entity={detail} />}
        </div>
      }
    >
      {loading ? (
        <div className="py-16 flex flex-col items-center justify-center gap-2 text-ink-500">
          <Loader2 className="w-6 h-6 animate-spin text-brand-600" />
          <p className="text-sm">Loading visitor profile and saved face angles…</p>
        </div>
      ) : (
        <form onSubmit={handleSave} className="mt-3 space-y-6">
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
            {/* Left column: Profile & Visit fields */}
            <div className="space-y-4">
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                <div>
                  <label className="form-field-label">Full Name *</label>
                  <input
                    type="text"
                    name="name"
                    value={formState.name}
                    onChange={handleFieldChange}
                    required
                    className="form-field-input"
                  />
                </div>
                <div>
                  <label className="form-field-label">Mobile Number *</label>
                  <input
                    type="tel"
                    name="phone"
                    value={formState.phone}
                    onChange={handleFieldChange}
                    required
                    className="form-field-input"
                  />
                </div>
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                <div>
                  <label className="form-field-label">Email</label>
                  <input
                    type="email"
                    name="email"
                    value={formState.email}
                    onChange={handleFieldChange}
                    placeholder="visitor@example.com"
                    className="form-field-input"
                  />
                </div>
                <div>
                  <label className="form-field-label">Gender</label>
                  <select
                    name="gender"
                    value={formState.gender}
                    onChange={handleFieldChange}
                    className="form-field-input"
                  >
                    <option value="">Select gender</option>
                    <option value="male">Male</option>
                    <option value="female">Female</option>
                    <option value="other">Other</option>
                  </select>
                </div>
              </div>

              <div className="pt-2 border-t border-ink-100 space-y-3">
                <h4 className="text-xs font-semibold uppercase tracking-wider text-ink-500">
                  Latest Visit Details
                </h4>
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                  <div>
                    <label className="form-field-label">Visitor Type</label>
                    <select
                      name="visitor_type"
                      value={formState.visitor_type}
                      onChange={handleFieldChange}
                      className="form-field-input"
                    >
                      <option value="regular">Guest / Regular</option>
                      <option value="vip">VIP Guest</option>
                      <option value="vendor">Vendor / Supplier</option>
                      <option value="contractor">Contractor</option>
                      <option value="delivery">Delivery</option>
                    </select>
                  </div>
                  <div>
                    <label className="form-field-label">Allowed Floor / Area</label>
                    <select
                      name="allowed_location_id"
                      value={formState.allowed_location_id}
                      onChange={handleFieldChange}
                      className="form-field-input"
                    >
                      <option value="">Select location</option>
                      {locations.map((loc) => (
                        <option key={loc.id} value={loc.id}>
                          {loc.name || [loc.building, loc.floor].filter(Boolean).join(' · ') || 'Location'}
                        </option>
                      ))}
                    </select>
                  </div>
                </div>

                <div>
                  <label className="form-field-label">Purpose of Visit</label>
                  <input
                    type="text"
                    name="purpose_of_visit"
                    value={formState.purpose_of_visit}
                    onChange={handleFieldChange}
                    placeholder="Meeting, delivery, interview..."
                    className="form-field-input"
                  />
                </div>

                <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                  <div>
                    <label className="form-field-label">Meeting / Host Name</label>
                    <input
                      type="text"
                      name="host_name"
                      value={formState.host_name}
                      onChange={handleFieldChange}
                      className="form-field-input"
                    />
                  </div>
                  <div>
                    <label className="form-field-label">Host Phone</label>
                    <input
                      type="tel"
                      name="host_number"
                      value={formState.host_number}
                      onChange={handleFieldChange}
                      className="form-field-input"
                    />
                  </div>
                </div>

                <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                  <div>
                    <label className="form-field-label">From Date</label>
                    <input
                      type="date"
                      name="from_date"
                      value={formState.from_date}
                      onChange={handleFieldChange}
                      className="form-field-input"
                    />
                  </div>
                  <div>
                    <label className="form-field-label">To Date</label>
                    <input
                      type="date"
                      name="to_date"
                      value={formState.to_date}
                      onChange={handleFieldChange}
                      className="form-field-input"
                    />
                  </div>
                </div>
              </div>
            </div>

            {/* Right column: Primary Photo + Multi-angle Face Capture */}
            <div className="border-t pt-4 lg:border-t-0 lg:pt-0 lg:border-l lg:pl-6 border-ink-200 space-y-4">
              <h4 className="text-sm font-bold text-ink-800">Visitor Photo &amp; Face Angles</h4>

              <div className="flex flex-wrap gap-2">
                <label className="flex-1 min-w-[10rem] cursor-pointer px-4 py-2.5 bg-white border border-ink-300 text-ink-800 rounded-lg hover:bg-ink-50 transition-all text-xs font-semibold flex items-center justify-center gap-2">
                  <Upload className="w-4 h-4" />
                  Upload Photo
                  <input type="file" accept="image/*" onChange={handlePhotoUpload} className="hidden" />
                </label>
                {!showWebcam ? (
                  <button
                    type="button"
                    onClick={() => {
                      setShowAngleCapture(false);
                      setShowWebcam(true);
                    }}
                    className="flex-1 min-w-[10rem] px-4 py-2.5 bg-brand-600 text-white rounded-lg hover:brightness-95 transition-all text-xs font-semibold flex items-center justify-center gap-2"
                  >
                    <Camera className="w-4 h-4" />
                    Take New Photo
                  </button>
                ) : (
                  <button
                    type="button"
                    onClick={() => {
                      stopAllCameras();
                      setShowWebcam(false);
                    }}
                    className="px-4 py-2.5 bg-ink-100 text-ink-700 rounded-lg hover:bg-ink-200 text-xs font-semibold"
                  >
                    Close Camera
                  </button>
                )}
              </div>

              {showWebcam && (
                <WebcamCapture
                  faceCrop
                  onImageCapture={(base64) => {
                    stopAllCameras();
                    setVisitorPhoto(base64);
                    setShowWebcam(false);
                    success('Photo captured');
                  }}
                  onBack={() => {
                    stopAllCameras();
                    setShowWebcam(false);
                  }}
                />
              )}

              {visitorPhoto ? (
                <div className="bg-brand-50/70 rounded-lg p-3 border border-green-200">
                  <p className="text-xs font-semibold text-green-700 mb-2">Primary face photo</p>
                  <img
                    src={toDataUrl(visitorPhoto)}
                    alt={formState.name || 'Visitor'}
                    className="mx-auto h-56 aspect-[7/9] object-cover rounded-lg border border-ink-200"
                  />
                </div>
              ) : (
                <div className="rounded-lg border border-dashed border-ink-300 bg-ink-50 p-6 text-center text-xs text-ink-500">
                  No primary photo saved yet. Upload or take a clear straight-facing photo first to add face angles.
                </div>
              )}

              {visitorPhoto && (
                <div className="rounded-lg border border-ink-200 p-4 bg-white">
                  <div className="flex items-start justify-between gap-3">
                    <div>
                      <h5 className="text-sm font-semibold text-ink-800">
                        Face angles <span className="font-normal text-ink-500">(recommended)</span>
                      </h5>
                      <p className="mt-0.5 text-xs text-ink-500">
                        Four more views (turned left and right, chin up and down) so the cameras recognise this visitor while walking. Angles saved earlier are prefilled and kept unless changed.
                      </p>
                    </div>
                    {activeAnglesCount > 0 && !showAngleCapture && (
                      <span className="shrink-0 rounded-full bg-green-50 px-2 py-0.5 text-xs font-semibold text-green-700 border border-green-200">
                        {activeAnglesCount} of {ANGLE_STEPS.length}
                      </span>
                    )}
                  </div>

                  {showAngleCapture ? (
                    <div className="mt-3">
                      <FaceAngleCapture
                        straightPhoto={toDataUrl(visitorPhoto)}
                        value={faceAngles}
                        onChange={setFaceAngles}
                        onDone={() => {
                          stopAllCameras();
                          setShowAngleCapture(false);
                        }}
                      />
                    </div>
                  ) : (
                    <>
                      {activeAnglesCount > 0 && (
                        <div className="mt-3 grid grid-cols-2 gap-2 sm:grid-cols-4">
                          {ANGLE_STEPS.filter((s) => faceAngles[s.key]).map((s) => (
                            <figure key={s.key} className="text-center">
                              <img
                                src={toDataUrl(faceAngles[s.key].image)}
                                alt={s.title}
                                className="mx-auto h-16 aspect-[7/9] rounded object-cover border border-ink-200"
                              />
                              <figcaption className="mt-1 text-[0.7857rem] text-ink-500">{s.title}</figcaption>
                            </figure>
                          ))}
                        </div>
                      )}
                      <button
                        type="button"
                        onClick={() => {
                          setShowWebcam(false);
                          setShowAngleCapture(true);
                        }}
                        className="mt-3 w-full ah-btn ah-btn-secondary ah-btn-sm"
                      >
                        <ScanFace className="w-4 h-4" />
                        {activeAnglesCount > 0 ? 'Change face angles' : 'Add face angles'}
                      </button>
                    </>
                  )}
                </div>
              )}
            </div>
          </div>

          <div className="flex justify-end gap-3 pt-4 border-t border-ink-200">
            <button
              type="button"
              onClick={handleClose}
              className="px-5 py-2 bg-ink-100 text-ink-700 rounded-lg hover:bg-ink-200 font-semibold text-sm transition-colors"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={saving}
              className="px-6 py-2 bg-brand-600 text-white rounded-lg hover:brightness-95 font-semibold text-sm transition-all disabled:opacity-50 inline-flex items-center gap-2"
            >
              {saving && <Loader2 className="w-4 h-4 animate-spin" />}
              {saving ? 'Saving…' : 'Save Changes'}
            </button>
          </div>
        </form>
      )}
    </Modal>
  );
};

export default VisitorEditModal;
