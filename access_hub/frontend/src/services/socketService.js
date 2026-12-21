/**
 * WebSocket Service for Real-time Alerts
 * Handles connection to backend WebSocket server and event subscriptions
 */

import { io } from 'socket.io-client';
import { SOCKET_URL } from '../config';
import { tokenUtils } from '../utils/tokenUtils';
import api from './api';

// The server only lets a logged-in user of the organization into its rooms. Read the
// token at each join, so a rejoin after a reconnect uses the latest (refreshed) one.
const withToken = (payload) => ({ ...payload, token: tokenUtils.getAccessToken() });

class SocketService {
  constructor() {
    this.socket = null;
    this.isConnected = false;
    this.listeners = new Map();
    this.currentOrganizationId = null;
    this.alertsOrganizationId = null;
  }

  /**
   * Initialize and connect to WebSocket server
   * @param {string} organizationId - Organization ID to auto-join
   */
  connect(organizationId = null) {
    if (this.socket) {
      // One socket per page: socket.io reconnects it by itself. A second io() would orphan
      // this one (its handlers keep forwarding, so events would arrive twice).
      if (organizationId) this.ensureOrganization(organizationId);
      return;
    }

    try {
      this.socket = io(SOCKET_URL, {
        // Websocket only: with several backend workers a polling session can reach a worker that doesn't know it
        transports: ['websocket'],
        reconnection: true,
        reconnectionDelay: 1000,
        reconnectionAttempts: 5,
        timeout: 20000,
      });

      this.socket.on('connect', () => {
        console.log('WebSocket connected:', this.socket.id);
        this.isConnected = true;
        this.emit('connection_change', { connected: true, socketId: this.socket.id });

        // (Re)join the rooms: after a reconnect the server has forgotten them
        const orgId = this.currentOrganizationId || organizationId;
        if (orgId) {
          this.joinOrganization(orgId);
        }
        if (this.alertsOrganizationId) {
          this.joinRoom('subscribe_alerts', this.alertsOrganizationId);
        }
      });

      this.socket.on('disconnect', (reason) => {
        console.log('WebSocket disconnected:', reason);
        this.isConnected = false;
        this.emit('connection_change', { connected: false, reason });
      });

      this.socket.on('connect_error', (error) => {
        console.error('WebSocket connection error:', error);
        this.emit('connection_error', { error: error.message });
      });

      // Register event handlers
      this.socket.on('new_alert', (data) => {
        console.log('New alert received:', data);
        this.emit('new_alert', data);
      });

      // Bell notifications (new alert, camera offline, late arrival, ...)
      this.socket.on('new_notification', (data) => {
        this.emit('new_notification', data);
      });

      // An alert was reviewed, so its bell notifications were marked read
      this.socket.on('notifications_read', (data) => {
        this.emit('notifications_read', data);
      });

      this.socket.on('alert_handled', (data) => {
        console.log('Alert handled:', data);
        this.emit('alert_handled', data);
      });

      this.socket.on('visitor_checkin', (data) => {
        console.log('Visitor checked in:', data);
        this.emit('visitor_checkin', data);
      });

      this.socket.on('visitor_checkout', (data) => {
        console.log('Visitor checked out:', data);
        this.emit('visitor_checkout', data);
      });

      this.socket.on('visitor_movement_logged', (data) => {
        this.emit('visitor_movement_logged', data);
      });

      // Unified floor log: any movement of employees, visitors or unknown people
      this.socket.on('floor_log', (data) => {
        this.emit('floor_log', data);
      });

      // Block-listed vehicle recorded at a gate (LPR)
      this.socket.on('lpr_alert', (data) => {
        this.emit('lpr_alert', data);
      });

      this.socket.on('error', (data) => {
        console.error('WebSocket error:', data);
        this.emit('socket_error', data);
      });

    } catch (error) {
      console.error('Failed to initialize WebSocket:', error);
    }
  }

  /**
   * Disconnect from WebSocket server
   */
  disconnect() {
    if (this.socket) {
      this.socket.disconnect();
      this.socket = null;
      this.isConnected = false;
      this.currentOrganizationId = null;
      this.alertsOrganizationId = null;
    }
  }

  /**
   * Join an organization room to receive alerts for that organization
   * @param {string} organizationId - Organization ID
   */
  joinOrganization(organizationId) {
    // Remembered, so the room is joined on connect / rejoined after a reconnect
    this.currentOrganizationId = organizationId;
    if (!this.socket || !this.isConnected) {
      return;
    }

    this.joinRoom('join_organization', organizationId);
    console.log('Joining organization:', organizationId);
  }

  /**
   * Send a room join with the access token. An expired token (the page sat idle past
   * its 1 h lifetime, then the socket reconnected) is refused: one authenticated API
   * call lets the API client refresh it, then the join is retried once.
   */
  joinRoom(event, organizationId, retried = false) {
    if (!this.socket) return;
    this.socket.emit(event, withToken({ organization_id: organizationId }), (ack) => {
      if (!ack || ack.ok || retried || ack.error !== 'unauthorized') return;
      api.get('/api/v2/auth/me')
        .then(() => this.joinRoom(event, organizationId, true))
        .catch(() => {}); // refresh failed: the API client sends the user to login
    });
  }

  /**
   * Leave an organization room
   * @param {string} organizationId - Organization ID
   */
  leaveOrganization(organizationId) {
    if (!this.socket || !this.isConnected) {
      return;
    }

    this.socket.emit('leave_organization', { organization_id: organizationId });
    if (this.currentOrganizationId === organizationId) {
      this.currentOrganizationId = null;
    }
  }

  /**
   * Subscribe to real-time alerts for an organization
   * @param {string} organizationId - Organization ID
   */
  subscribeToAlerts(organizationId) {
    // Remembered, so the subscription is made on connect / renewed after a reconnect
    this.alertsOrganizationId = organizationId;
    if (!this.socket || !this.isConnected) {
      return;
    }

    this.joinRoom('subscribe_alerts', organizationId);
    console.log('Subscribed to alerts for organization:', organizationId);
  }

  /**
   * Register an event listener
   * @param {string} event - Event name
   * @param {function} callback - Callback function
   */
  on(event, callback) {
    if (!this.listeners.has(event)) {
      this.listeners.set(event, []);
    }
    this.listeners.get(event).push(callback);
  }

  /**
   * Remove an event listener
   * @param {string} event - Event name
   * @param {function} callback - Callback function to remove
   */
  off(event, callback) {
    if (this.listeners.has(event)) {
      const callbacks = this.listeners.get(event);
      const index = callbacks.indexOf(callback);
      if (index > -1) {
        callbacks.splice(index, 1);
      }
    }
  }

  /**
   * Emit an event to internal listeners
   * @param {string} event - Event name
   * @param {any} data - Data to pass to callbacks
   */
  emit(event, data) {
    if (this.listeners.has(event)) {
      this.listeners.get(event).forEach(callback => {
        try {
          callback(data);
        } catch (error) {
          console.error(`Error in ${event} listener:`, error);
        }
      });
    }
  }

  /**
   * Check if connected
   * @returns {boolean}
   */
  isSocketConnected() {
    return this.isConnected;
  }

  /**
   * Get socket ID
   * @returns {string|null}
   */
  getSocketId() {
    return this.socket ? this.socket.id : null;
  }

  /**
   * Make sure the socket is connected and in the organization's room; safe to
   * call from several components (joins again once the connection is up).
   * @param {string} organizationId
   */
  ensureOrganization(organizationId) {
    if (!organizationId) return;
    if (!this.socket) {
      this.currentOrganizationId = organizationId;
      this.connect(organizationId);
      return;
    }
    if (this.currentOrganizationId && this.currentOrganizationId !== organizationId) {
      // A super admin switching organizations: stop receiving the previous one's events
      this.leaveOrganization(this.currentOrganizationId);
    }
    if (this.currentOrganizationId !== organizationId || !this.isConnected) {
      this.joinOrganization(organizationId);  // joins now, or on connect
    }
  }

  /** Underlying socket.io client (null before connect). */
  getSocket() {
    return this.socket;
  }
}

// Export singleton instance
export const socketService = new SocketService();

// Export class for testing or multiple instances
export default SocketService;
