import api from './api';

const BASE = '/api/v2/organizations';

export const floorLogService = {
  /**
   * Unified floor log (employees, visitors, unrecognised people), newest first.
   * @param {string} organizationId
   * @param {Object} params - {person_type, access_status, direction, camera_id, source, q,
   *                           date_from, date_to (YYYY-MM-DD, organization-local), limit, offset}
   * @returns {Promise<{success, data: {logs, total, limit, offset, summary}}>}
   */
  list: async (organizationId, params = {}) => {
    const clean = Object.fromEntries(
      Object.entries(params).filter(([, v]) => v !== undefined && v !== null && v !== '' && v !== 'all'),
    );
    const response = await api.get(`${BASE}/${organizationId}/floor-logs`, { params: clean });
    return response.data;
  },

  /** The person's photo for one row, as a data URL (loaded on demand). */
  snapshot: async (organizationId, logId) => {
    const response = await api.get(`${BASE}/${organizationId}/floor-logs/${logId}/snapshot`);
    return response.data?.data?.image || null;
  },
};

export default floorLogService;
