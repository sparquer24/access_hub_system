import axios from 'axios';
import { API_BASE } from '../config';

const API_BASE_URL = `${API_BASE}/api/v2`;

const kioskClient = axios.create({
  baseURL: `${API_BASE_URL}/kiosk`,
  headers: {
    'Content-Type': 'application/json',
  },
  timeout: 10000,
});

export const kioskService = {
  /**
   * Get organization info and active employees list for kiosk host selection
   * @param {string} identifier Org ID or Org Code (e.g., 'IIT')
   */
  getOrgInfo: async (identifier) => {
    const response = await kioskClient.get(`/org/${encodeURIComponent(identifier)}`);
    return response.data;
  },

  /**
   * Verify a pre-registration pass code (VP-XXXXXX)
   * @param {string} passCode
   * @param {string} organizationId optional
   */
  verifyPass: async (passCode, organizationId) => {
    const response = await kioskClient.post('/verify-pass', {
      pass_code: passCode,
      organization_id: organizationId,
    });
    return response.data;
  },

  /**
   * Check in a verified pre-registration pass
   * @param {string} passCode
   * @param {string} organizationId optional
   */
  checkInPass: async (passCode, organizationId) => {
    const response = await kioskClient.post('/check-in-pass', {
      pass_code: passCode,
      organization_id: organizationId,
    });
    return response.data;
  },

  /**
   * Self-register walk-in visitor and check them in
   * @param {Object} data
   */
  walkInCheckIn: async (data) => {
    const response = await kioskClient.post('/walk-in', data);
    return response.data;
  },
};

export default kioskService;
