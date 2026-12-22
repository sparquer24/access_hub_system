import api from './api';

// A super admin belongs to no organization: they pass the one they have open.
// Everyone else's organization comes from their login (the backend ignores this).
const orgParams = (organizationId) => (organizationId ? { organization_id: organizationId } : {});

export const notificationsService = {
  list: async (params = {}, organizationId = null) => {
    try {
      const response = await api.get('/api/v2/notifications', { params: { ...params, ...orgParams(organizationId) } });
      return response.data;
    } catch (error) {
      console.error('Error fetching notifications:', error);
      throw error;
    }
  },

  getUnreadCount: async (organizationId = null) => {
    try {
      const response = await api.get('/api/v2/notifications/unread-count', { params: orgParams(organizationId) });
      return response.data?.data?.unread_count ?? 0;
    } catch (error) {
      console.error('Error fetching unread notification count:', error);
      return 0;
    }
  },

  markRead: async (notificationId, organizationId) => {
    try {
      const response = await api.put(`/api/v2/notifications/${notificationId}/read`, orgParams(organizationId));
      return response.data;
    } catch (error) {
      console.error(`Error marking notification ${notificationId} as read:`, error);
      throw error;
    }
  },

  markAllRead: async (organizationId = null) => {
    try {
      const response = await api.put('/api/v2/notifications/mark-all-read', orgParams(organizationId));
      return response.data;
    } catch (error) {
      console.error('Error marking all notifications as read:', error);
      throw error;
    }
  },

  scanAbsent: async (data = {}, organizationId = null) => {
    try {
      const response = await api.post('/api/v2/notifications/scan-absent', { ...data, ...orgParams(organizationId) });
      return response.data;
    } catch (error) {
      console.error('Error scanning absent employees:', error);
      throw error;
    }
  },

  // Desktop alerts (browser push)
  pushConfig: async () => {
    const response = await api.get('/api/v2/notifications/push/config');
    return response.data?.data || { enabled: false, public_key: null };
  },

  pushSubscribe: async (subscription, organizationId = null) => {
    const response = await api.post('/api/v2/notifications/push/subscribe', {
      subscription,
      ...orgParams(organizationId),
    });
    return response.data;
  },

  pushUnsubscribe: async (endpoint) => {
    const response = await api.post('/api/v2/notifications/push/unsubscribe', { endpoint });
    return response.data;
  },
};

export default notificationsService;
