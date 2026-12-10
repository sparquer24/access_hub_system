import api from './api';

export const onsiteService = {
  /**
   * Get live roster of employees, visitors, and vehicles currently on site
   * @param {string} organizationId
   */
  getOnsiteRoster: async (organizationId) => {
    const response = await api.get(`/api/v2/organizations/${organizationId}/on-site`);
    return response.data;
  },
};

export default onsiteService;
