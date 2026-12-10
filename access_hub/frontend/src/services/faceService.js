import api from './api';

const FACE_API_BASE = '/api/v1';

/**
 * Builds the enrollment payload. Accepts:
 * - base64 string -> { entity_id, img_b64 }
 * - string[] -> { entity_id, images_b64 }
 * - { mainPhoto, faceAngles, extraImages } -> { entity_id, img_b64?, face_angles?, images_b64? }
 */
const enrollPayload = (entityId, images) => {
  if (Array.isArray(images)) {
    return { entity_id: entityId, images_b64: images };
  }
  if (images && typeof images === 'object') {
    const payload = { entity_id: entityId };
    if (images.mainPhoto) {
      payload.img_b64 = images.mainPhoto;
    }
    if (images.faceAngles && typeof images.faceAngles === 'object') {
      payload.face_angles = images.faceAngles;
    }
    if (Array.isArray(images.extraImages) && images.extraImages.length > 0) {
      payload.images_b64 = images.extraImages;
    }
    return payload;
  }
  return { entity_id: entityId, img_b64: images };
};

export const faceService = {
  /**
   * Enroll face for recognition (works for both employees and visitors)
   * Unified API endpoint for face enrollment
   * @param {string} entityId - Entity ID (Employee ID or Visitor ID)
   * @param {string|string[]|Object} images - Base64 image, list, or { mainPhoto, faceAngles }
   * @returns {Promise}
   */
  enrollFace: async (entityId, images) => {
    const response = await api.post(`${FACE_API_BASE}/face/enroll`, enrollPayload(entityId, images));
    return response.data;
  },

  /**
   * Enroll visitor face for VMS pipeline.
   * @param {string} entityId - Visitor ID
   * @param {string|string[]|Object} images - Base64 image, list, or { mainPhoto, faceAngles }
   * @returns {Promise}
   */
  enrollFaceVms: async (entityId, images) => {
    const response = await api.post(`${FACE_API_BASE}/face/enroll_VMS`, enrollPayload(entityId, images));
    return response.data;
  },

  /**
   * Re-run an employee's enrollment from the photos already stored.
   * Progress shows in the employee's face_enrollment_status.
   */
  retryEnrollment: async (employeeId) => {
    const response = await api.post(`${FACE_API_BASE}/face/enroll/${employeeId}/retry`);
    return response.data;
  },

  /**
   * Re-run a visitor's VMS enrollment from the photos already stored.
   * Progress shows in the visitor's face_enrollment_status.
   */
  retryVisitorEnrollment: async (visitorId) => {
    const response = await api.post(`${FACE_API_BASE}/face/enroll_VMS/${visitorId}/retry`);
    return response.data;
  },

  /**
   * Check one photo before enrolling it: is there one clear face, and how is the head
   * posed. Returns { usable, faces, yaw, pitch, eye_distance, sharpness, issue, message }.
   * @param {string} image - Base64 image (a data URL is fine)
   */
  checkPhoto: async (image) => {
    const response = await api.post(`${FACE_API_BASE}/face/check`, { img_b64: image });
    return response.data;
  },
};
