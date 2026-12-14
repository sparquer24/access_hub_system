/**
 * Event Management API.
 *   eventsService:       /api/v2/organizations/:orgId/...  (signed in: org admins; check-in also security)
 *   publicEventsService: /api/v2/public/...                 (no sign-in)
 */
import api, { API_BASE } from './api';

const org = (orgId) => `/api/v2/organizations/${orgId}`;
const ev = (orgId, eventId) => `${org(orgId)}/events/${eventId}`;
const data = (res) => res.data;

export const eventsService = {
  list: (orgId, params = {}) => api.get(`${org(orgId)}/events`, { params }).then(data),
  get: (orgId, eventId) => api.get(ev(orgId, eventId)).then(data),
  create: (orgId, payload) => api.post(`${org(orgId)}/events`, payload).then(data),
  update: (orgId, eventId, payload) => api.put(ev(orgId, eventId), payload).then(data),
  remove: (orgId, eventId) => api.delete(ev(orgId, eventId)).then(data),
  setStatus: (orgId, eventId, action) => api.post(`${ev(orgId, eventId)}/${action}`).then(data),

  categories: (orgId) => api.get(`${org(orgId)}/event-categories`).then(data),
  createCategory: (orgId, name) => api.post(`${org(orgId)}/event-categories`, { name }).then(data),
  updateCategory: (orgId, id, payload) => api.put(`${org(orgId)}/event-categories/${id}`, payload).then(data),
  deleteCategory: (orgId, id) => api.delete(`${org(orgId)}/event-categories/${id}`).then(data),

  registrations: (orgId, eventId, params = {}) => api.get(`${ev(orgId, eventId)}/registrations`, { params }).then(data),
  registration: (orgId, eventId, regId) => api.get(`${ev(orgId, eventId)}/registrations/${regId}`).then(data),
  register: (orgId, eventId, payload) => api.post(`${ev(orgId, eventId)}/registrations`, payload).then(data),
  updateRegistration: (orgId, eventId, regId, payload) =>
    api.put(`${ev(orgId, eventId)}/registrations/${regId}`, payload).then(data),
  registrationAction: (orgId, eventId, regId, action, payload = {}) =>
    api.post(`${ev(orgId, eventId)}/registrations/${regId}/${action}`, payload).then(data),
  /** Backup: ask Razorpay now about every open online payment of the event. */
  syncEventPayments: (orgId, eventId) => api.post(`${ev(orgId, eventId)}/payments/sync`).then(data),

  summary: (orgId, eventId) => api.get(`${ev(orgId, eventId)}/summary`).then(data),
  exportFile: (orgId, eventId, level) =>
    api.get(`${ev(orgId, eventId)}/export`, { params: { level }, responseType: 'blob' }),

  // UPI payments: the organisation's UPI ID and GST
  paymentSettings: (orgId) => api.get(`${org(orgId)}/event-payment-settings`).then(data),
  updatePaymentSettings: (orgId, payload) => api.put(`${org(orgId)}/event-payment-settings`, payload).then(data),

  // Pass design: the organisation's branding, and pass PDFs (responses are blobs)
  branding: (orgId) => api.get(`${org(orgId)}/event-branding`).then(data),
  updateBranding: (orgId, payload) => api.put(`${org(orgId)}/event-branding`, payload).then(data),
  passPdf: (orgId, eventId, regId, params = {}) =>
    api.get(`${ev(orgId, eventId)}/registrations/${regId}/pass.pdf`, { params, responseType: 'blob' }),
  passesPdf: (orgId, eventId, params = {}) =>
    api.get(`${ev(orgId, eventId)}/passes.pdf`, { params, responseType: 'blob' }),
  passPreviewPdf: (orgId, eventId, params = {}) =>
    api.get(`${ev(orgId, eventId)}/pass-preview.pdf`, { params, responseType: 'blob' }),

  checkinEvents: (orgId) => api.get(`${org(orgId)}/event-check-in/events`).then(data),
  checkinOverview: (orgId, eventId) => api.get(`${ev(orgId, eventId)}/check-in`).then(data),
  lookup: (orgId, eventId, code) => api.post(`${ev(orgId, eventId)}/check-in/lookup`, { code }).then(data),
  checkIn: (orgId, eventId, registrationId, participantIds) =>
    api.post(`${ev(orgId, eventId)}/check-in`, { registration_id: registrationId, participant_ids: participantIds }).then(data),
};

export const publicEventsService = {
  list: (params = {}) => api.get('/api/v2/public/events', { params }).then(data),
  get: (slug) => api.get(`/api/v2/public/events/${encodeURIComponent(slug)}`).then(data),
  register: (slug, payload) => api.post(`/api/v2/public/events/${encodeURIComponent(slug)}/registrations`, payload).then(data),
  pass: (token) => api.get(`/api/v2/public/event-passes/${encodeURIComponent(token)}`).then(data),
  cancelPass: (token) => api.post(`/api/v2/public/event-passes/${encodeURIComponent(token)}/cancel`).then(data),
  /** The attendee paid by UPI: send the 12-digit UPI reference (UTR) for the organiser to check. */
  submitPayment: (token, reference) =>
    api.post(`/api/v2/public/event-passes/${encodeURIComponent(token)}/payment`, { reference }).then(data),
  /** Razorpay gateway checkout order, signature verification, and status sync. */
  createGatewayOrder: (token) =>
    api.post(`/api/v2/public/event-passes/${encodeURIComponent(token)}/gateway/order`).then(data),
  verifyGatewayPayment: (token, body) =>
    api.post(`/api/v2/public/event-passes/${encodeURIComponent(token)}/gateway/verify`, body).then(data),
  syncGatewayPayment: (token) =>
    api.post(`/api/v2/public/event-passes/${encodeURIComponent(token)}/gateway/sync`).then(data),
  passPdf: (token, params = {}) =>
    api.get(`/api/v2/public/event-passes/${encodeURIComponent(token)}/pdf`, { params, responseType: 'blob' }),
};

/** Branding images come back as API paths ('/api/v2/public/event-assets/...'). */
export const assetUrl = (path) => (path ? `${API_BASE || ''}${path}` : null);

/** Links people can open: the public event page and a pass. */
export const eventPageUrl = (slug) => `${window.location.origin}/e/${slug}`;
export const passUrl = (token) => `${window.location.origin}/pass/${token}`;

/** Field errors from an API error ({ 'participants.0.phone': 'Required', ... }). */
export const apiFieldErrors = (error) => error?.response?.data?.errors || {};
export const apiMessage = (error, fallback = 'Something went wrong') => error?.response?.data?.message || fallback;

/** apiMessage for blob requests (PDF downloads), whose error body arrives as a Blob. */
export const blobApiMessage = async (error, fallback = 'Something went wrong') => {
  const body = error?.response?.data;
  if (body instanceof Blob) {
    try {
      return JSON.parse(await body.text())?.message || fallback;
    } catch {
      return fallback;
    }
  }
  return apiMessage(error, fallback);
};
