import api from './api';

const ORG_VISITOR_API_BASE = '/api/v2/organizations';

export const visitorService = {
  /**
   * Get visitor stats
   * @param {string} organizationId - Organization ID
   * @returns {Promise}
   */
  getStats: (organizationId) =>
    api.get(`${ORG_VISITOR_API_BASE}/${organizationId}/visitors/stats`),

  /**
   * Create a new visitor for an organization
   * @param {string} organizationId - Organization ID
   * @param {Object} visitorData - Visitor information
   * @returns {Promise}
   */
  getVisitorsByOrganization: async (organizationId, params = {}) => {
    try {
      console.log('📋 Fetching visitors by organization:', {
        organizationId,
        params,
        endpoint: `${ORG_VISITOR_API_BASE}/${organizationId}/visitors`
      });

      const response = await api.get(
        `${ORG_VISITOR_API_BASE}/${organizationId}/visitors`,
        { params }
      );

      console.log('📊 Visitors list API response:', {
        status: response.status,
        success: response.data?.success,
        visitorsLength: response.data?.data?.items?.length ?? response.data?.data?.visitors?.length,
        pagination: response.data?.data?.pagination
      });

      return response.data;
    } catch (error) {
      console.error('🚨 API Error in getVisitorsByOrganization:', {
        status: error.response?.status,
        statusText: error.response?.statusText,
        data: error.response?.data,
        message: error.message,
        endpoint: `${ORG_VISITOR_API_BASE}/${organizationId}/visitors`
      });
      throw error;
    }
  },

  /**
   * Get a single visitor by ID
   * @param {string} organizationId - Organization ID
   * @param {string} visitorId - Visitor ID
   * @returns {Promise}
   */
  getVisitorById: async (organizationId, visitorId) => {
    try {
      const response = await api.get(
        `${ORG_VISITOR_API_BASE}/${organizationId}/visitors/${visitorId}`
      );
      return response.data;
    } catch (error) {
      throw error;
    }
  },

  /**
   * Check in a visitor (New API v2)
   * Creates or updates visitor record and records entry time
   * @param {string} organizationId - Organization ID
   * @param {Object} visitorData - Check-in information {name, phone, email, gender, visitor_type, host_name, host_phone, purpose_of_visit, allowed_floor, allowed_tower, from_date, to_date}
   * @returns {Promise}
   */
  checkInNewVisitor: async (organizationId, visitorData) => {
    try {
      console.log('📋 Checking in visitor:', { organizationId, visitorData });
      const response = await api.post(
        `${ORG_VISITOR_API_BASE}/${organizationId}/visitors/check-in`,
        visitorData
      );
      console.log('✅ Check-in successful:', response.data);
      return response.data;
    } catch (error) {
      console.error('❌ Check-in failed:', error.response?.data || error.message);
      throw error;
    }
  },

  /**
   * Check out a visitor (New API v2)
   * Records visitor's departure and check-out time
   * @param {string} organizationId - Organization ID
   * @param {string} historyId - Visit history ID (returned from check-in)
   * @returns {Promise}
   */
  checkOutVisitorNew: async (organizationId, historyId) => {
    try {
      console.log('🚪 Checking out visitor:', { organizationId, historyId });
      const response = await api.post(
        `${ORG_VISITOR_API_BASE}/${organizationId}/visitors/${historyId}/check-out`
      );
      console.log('✅ Check-out successful:', response.data);
      return response.data;
    } catch (error) {
      console.error('❌ Check-out failed:', error.response?.data || error.message);
      throw error;
    }
  },

  /**
   * Search an organization's visitors
   * @param {string} organizationId - Organization ID
   * @param {Object} searchParams - Query parameters (e.g. query, limit)
   * @returns {Promise}
   */
  searchVisitors: async (organizationId, searchParams) => {
    try {
      console.log('🔍 Searching visitors:', {
        organizationId,
        searchParams,
        endpoint: `${ORG_VISITOR_API_BASE}/${organizationId}/visitors/search`
      });

      const response = await api.get(
        `${ORG_VISITOR_API_BASE}/${organizationId}/visitors/search`,
        { params: searchParams }
      );

      console.log('🔍 Search response:', {
        success: response.data?.success,
        resultCount: response.data?.data?.length
      });

      return response.data;
    } catch (error) {
      console.error('🚨 Search error:', error);
      throw error;
    }
  },

  /**
   * Get existing visitor by mobile number
   * @param {string} organizationId - Organization ID
   * @param {string} mobileNumber - Visitor mobile number
   * @returns {Promise<Object|null>}
   */
  getExistingVisitorByMobile: async (organizationId, mobileNumber) => {
    try {
      const response = await api.get(
        `${ORG_VISITOR_API_BASE}/${organizationId}/visitors/search`,
        { params: { query: mobileNumber, limit: 1 } }
      );
      
      // Return first match if exists
      if (response.data?.success && response.data?.data?.length > 0) {
        return response.data.data[0];
      }
      
      return null;
    } catch (error) {
      console.error('Error fetching visitor by mobile:', error);
      return null;
    }
  },

  /**
   * Visitors currently checked in
   * @param {string} organizationId - Organization ID
   * @returns {Promise}
   */
  getActiveVisitors: async (organizationId) => {
    try {
      const response = await api.get(
        `${ORG_VISITOR_API_BASE}/${organizationId}/visitors/active`
      );
      return response.data;
    } catch (error) {
      throw error;
    }
  },

  /**
   * Get all visitor alerts (New API v2)
   * @param {string} organizationId - Organization ID
   * @param {Object} params - Query parameters {unacknowledged_only, alert_type, date_from, date_to, limit, offset}
   * @returns {Promise}
   */
  getVisitorAlertsNew: async (organizationId, params = {}) => {
    try {
      console.log('🚨 Fetching visitor alerts:', { organizationId, params});
      const response = await api.get(
        `${ORG_VISITOR_API_BASE}/${organizationId}/visitors/alerts`,
        { params }
      );
      console.log('✅ Alerts fetched:', { count: response.data?.data?.alerts?.length});
      return response.data;
    } catch (error) {
      console.error('❌ Failed to fetch alerts:', error.response?.data || error.message);
      throw error;
    }
  },

  /**
   * Get visitor alerts - Simple method for OrganizationAlerts component
   * @param {string} organizationId - Organization ID
   * @returns {Promise<Object>}
   */
  getAlerts: async (organizationId, params = {}) => {
    try {
      const response = await api.get(
        `${ORG_VISITOR_API_BASE}/${organizationId}/visitors/alerts`,
        { params: { limit: 100, ...params } }
      );
      return response.data;
    } catch (error) {
      console.error('Failed to fetch alerts:', error);
      return { success: false, data: { alerts: [] }, message: 'Failed to fetch alerts' };
    }
  },

  /**
   * Get visitor movement logs / logs (New API v2)
   * @param {string} organizationId - Organization ID
   * @param {Object} params - Query parameters {visitor_id, floor, date_from, date_to, limit, offset}
   * @returns {Promise}
   */
  getVisitorLogsNew: async (organizationId, params = {}) => {
    try {
      console.log('📊 Fetching visitor logs:', { organizationId, params });
      const response = await api.get(
        `${ORG_VISITOR_API_BASE}/${organizationId}/visitors/logs`,
        { params }
      );
      console.log('✅ Logs fetched:', { count: response.data?.data?.logs?.length });
      return response.data;
    } catch (error) {
      console.error('❌ Failed to fetch logs:', error.response?.data || error.message);
      throw error;
    }
  },

  /**
   * Get overview statistics (New API v2)
   * Dashboard stats including active visitors, entries, alerts, etc.
   * @param {string} organizationId - Organization ID
   * @returns {Promise}
   */
  getOverviewStats: async (organizationId) => {
    try {
      console.log('📈 Fetching overview statistics:', { organizationId });
      const response = await api.get(
        `${ORG_VISITOR_API_BASE}/${organizationId}/visitors/overview`
      );
      const overview = response.data?.data?.overview || response.data?.data;
      console.log('✅ Overview stats fetched:', overview);
      return {
        ...response.data,
        data: {
          ...response.data?.data,
          overview
        }
      };
    } catch (error) {
      console.error('❌ Failed to fetch overview:', error.response?.data || error.message);
      throw error;
    }
  },

  /**
   * Get complete visitor history (New API v2)
   * @param {string} organizationId - Organization ID
   * @param {string} visitorId - Visitor ID
   * @returns {Promise}
   */
  getVisitorHistoryNew: async (organizationId, visitorId) => {
    try {
      console.log('📋 Fetching visitor history:', { organizationId, visitorId });
      const response = await api.get(
        `${ORG_VISITOR_API_BASE}/${organizationId}/visitors/${visitorId}/history`
      );
      console.log('✅ History fetched:', { visits: response.data?.data?.history?.length });
      return response.data;
    } catch (error) {
      console.error('❌ Failed to fetch history:', error.response?.data || error.message);
      throw error;
    }
  },

  /**
   * Acknowledge / mark alert as read (New API v2)
   * @param {string} organizationId - Organization ID
   * @param {string} alertId - Alert ID
   * @returns {Promise}
   */
  clearReviewedPhotos: async (organizationId, ids) => {
    const response = await api.post(
      `${ORG_VISITOR_API_BASE}/${organizationId}/visitors/alerts/cleanup`, { ids },
    );
    return response.data;
  },

  acknowledgeAlert: async (organizationId, alertId) => {
    try {
      console.log('✅ Acknowledging alert:', { organizationId, alertId });
      const response = await api.post(
        `${ORG_VISITOR_API_BASE}/${organizationId}/alerts/${alertId}/acknowledge`
      );
      console.log('✅ Alert acknowledged');
      return response.data;
    } catch (error) {
      console.error('❌ Failed to acknowledge alert:', error.response?.data || error.message);
      throw error;
    }
  },

  bulkAcknowledgeAlerts: async (organizationId, ids) => {
    const response = await api.post(
      `${ORG_VISITOR_API_BASE}/${organizationId}/alerts/bulk-acknowledge`,
      { ids }
    );
    return response.data;
  },

  assignAlerts: async (organizationId, payload) => {
    const response = await api.post(
      `${ORG_VISITOR_API_BASE}/${organizationId}/alerts/assign`,
      payload
    );
    return response.data;
  },

  /**
   * Update a visitor record
   * @param {string} organizationId - Organization ID
   * @param {string} visitorId - Visitor ID
   * @param {Object} updateData - Updated visitor information
   * @returns {Promise}
   */
  updateVisitor: async (organizationId, visitorId, updateData) => {
    try {
      const response = await api.put(
        `${ORG_VISITOR_API_BASE}/${organizationId}/visitors/${visitorId}`,
        updateData
      );
      return response.data;
    } catch (error) {
      throw error;
    }
  },

  /**
   * Delete a visitor
   * @param {string} organizationId - Organization ID
   * @param {string} visitorId - Visitor ID
   * @returns {Promise}
   */
  deleteVisitor: async (organizationId, visitorId) => {
    try {
      const response = await api.delete(
        `${ORG_VISITOR_API_BASE}/${organizationId}/visitors/${visitorId}`
      );
      return response.data;
    } catch (error) {
      throw error;
    }
  },

  // ==================== ANALYTICS ====================

  getAnalytics: async (organizationId, dateRange) => {
    try {
      const response = await api.get(
        `${ORG_VISITOR_API_BASE}/${organizationId}/visitors/analytics`,
        { params: dateRange }
      );
      return response.data;
    } catch (error) {
      throw error;
    }
  },


  // ==================== PRE-REGISTRATION ====================

  preRegisterVisitor: async (organizationId, payload) => {
    try {
      const response = await api.post(
        `${ORG_VISITOR_API_BASE}/${organizationId}/visitors/pre-register`,
        payload
      );
      return response.data;
    } catch (error) {
      throw error;
    }
  },

  listPreRegisteredVisitors: async (organizationId, params = {}) => {
    try {
      const response = await api.get(
        `${ORG_VISITOR_API_BASE}/${organizationId}/visitors/pre-registered`,
        { params }
      );
      return response.data;
    } catch (error) {
      throw error;
    }
  },

  verifyVisitorPass: async (organizationId, passCode) => {
    try {
      const response = await api.get(
        `${ORG_VISITOR_API_BASE}/${organizationId}/visitors/verify-pass/${passCode}`
      );
      return response.data;
    } catch (error) {
      throw error;
    }
  },

  checkInPreRegistered: async (organizationId, identifier) => {
    try {
      const response = await api.post(
        `${ORG_VISITOR_API_BASE}/${organizationId}/visitors/pre-registered/${identifier}/check-in`
      );
      return response.data;
    } catch (error) {
      throw error;
    }
  },

};

export default visitorService;
