import React, { useState, useEffect, useRef, useCallback } from 'react';
import { Bell, BellRing, Clock, UserX, CheckCircle, XCircle, FileText, Check, RefreshCw, AlertTriangle, Video, VideoOff } from 'lucide-react';
import moment from 'moment';
import { createPortal } from 'react-dom';
import { useLocation, useNavigate } from 'react-router-dom';
import { notificationsService } from '../../services/notificationsService';
// The shared instance (named export); the default export is the class itself
import { socketService } from '../../services/socketService';
import { PUSH_ROLES, syncPush, disablePush, resetPushConfig } from '../../services/pushService';
import { useAuth } from '../../contexts/AuthContext';
import { useToast } from '../../contexts/ToastContext';

const getNotificationIcon = (type, title = '') => {
  switch (type) {
    case 'unknown_visitor':
    case 'security_alert':
      return (
        <div className="w-8 h-8 rounded-full bg-red-100 text-red-600 flex items-center justify-center shrink-0">
          <AlertTriangle className="w-4 h-4" />
        </div>
      );
    case 'camera_offline':
      return (
        <div className="w-8 h-8 rounded-full bg-red-100 text-red-600 flex items-center justify-center shrink-0">
          <VideoOff className="w-4 h-4" />
        </div>
      );
    case 'camera_online':
      return (
        <div className="w-8 h-8 rounded-full bg-emerald-50 text-emerald-600 flex items-center justify-center shrink-0">
          <Video className="w-4 h-4" />
        </div>
      );
    case 'late_arrival':
      return (
        <div className="w-8 h-8 rounded-full bg-amber-50 text-amber-600 flex items-center justify-center shrink-0">
          <Clock className="w-4 h-4" />
        </div>
      );
    case 'absent':
      return (
        <div className="w-8 h-8 rounded-full bg-rose-50 text-rose-600 flex items-center justify-center shrink-0">
          <UserX className="w-4 h-4" />
        </div>
      );
    case 'leave_decision':
      return title.toLowerCase().includes('approved') ? (
        <div className="w-8 h-8 rounded-full bg-emerald-50 text-emerald-600 flex items-center justify-center shrink-0">
          <CheckCircle className="w-4 h-4" />
        </div>
      ) : (
        <div className="w-8 h-8 rounded-full bg-red-50 text-red-600 flex items-center justify-center shrink-0">
          <XCircle className="w-4 h-4" />
        </div>
      );
    case 'correction_decision':
      return (
        <div className="w-8 h-8 rounded-full bg-purple-50 text-purple-600 flex items-center justify-center shrink-0">
          <FileText className="w-4 h-4" />
        </div>
      );
    default:
      return (
        <div className="w-8 h-8 rounded-full bg-blue-50 text-blue-600 flex items-center justify-center shrink-0">
          <AlertTriangle className="w-4 h-4" />
        </div>
      );
  }
};

// Notification types that are security alerts: pop-up, sound, and a desktop notification
const ALERT_TYPES = new Set(['unknown_visitor', 'security_alert']);

let audioContext = null;

/** Two short beeps (Web Audio, no sound file). Silent until the user has interacted with the page. */
function playAlertSound() {
  try {
    const Ctx = window.AudioContext || window.webkitAudioContext;
    if (!Ctx) return;
    audioContext = audioContext || new Ctx();
    if (audioContext.state === 'suspended') audioContext.resume().catch(() => {});
    const start = audioContext.currentTime;
    [0, 0.25].forEach((offset) => {
      const osc = audioContext.createOscillator();
      const gain = audioContext.createGain();
      osc.type = 'sine';
      osc.frequency.value = 880;
      gain.gain.setValueAtTime(0.0001, start + offset);
      gain.gain.exponentialRampToValueAtTime(0.25, start + offset + 0.02);
      gain.gain.exponentialRampToValueAtTime(0.0001, start + offset + 0.18);
      osc.connect(gain).connect(audioContext.destination);
      osc.start(start + offset);
      osc.stop(start + offset + 0.2);
    });
  } catch (e) {
    // Sound is a bonus; never break the bell over it
  }
}

/** Desktop notification while the tab is in the background (only if the user allowed them). */
function showBrowserNotification(notif) {
  try {
    if (!('Notification' in window) || Notification.permission !== 'granted' || !document.hidden) return;
    const n = new Notification((notif.title || 'New alert').replace(/^Alert: /, ''), {
      body: notif.message || '',
      tag: notif.id, // same tag as the push, so one alert shows once
      icon: '/notification-icon-192.png',
      badge: '/notification-badge-96.png',
    });
    n.onclick = () => { window.focus(); n.close(); };
  } catch (e) {
    // ignore
  }
}

// Organization pages a super admin can have open: /super-admin/organizations/<id>/...
const ORG_PAGE = /^\/(?:super-admin|admin-panel)\/organizations\/([^/]+)/;

/** The organization whose notifications the bell shows. */
function useBellOrganization(user, isSuperAdmin) {
  const { pathname } = useLocation();
  if (!isSuperAdmin) return user?.organization_id || user?.organization?.id || null;
  // A super admin belongs to no organization: follow the one they have open
  const match = pathname.match(ORG_PAGE);
  return match && match[1] !== 'create' ? match[1] : null;
}

const PUSH_TEXT = {
  on: 'Desktop alerts are on: security alerts pop up on this computer even when the app is closed.',
  default: 'Get security alerts on this computer even when the app is closed.',
  paused: 'Desktop alerts are off on this computer.',
  denied: 'Desktop alerts are blocked. Allow notifications for this site in the browser settings.',
  off: 'Desktop alerts are not set up on the server yet.',
  error: "Couldn't turn on desktop alerts.",
};

/** Close desktop pop-ups (tag = notification id) for alerts that have been reviewed. */
async function closeDesktopNotifications(ids) {
  try {
    if (!ids || !ids.size || !('serviceWorker' in navigator)) return;
    const registration = await navigator.serviceWorker.getRegistration('/');
    if (!registration) return;
    (await registration.getNotifications()).forEach((n) => { if (ids.has(n.tag)) n.close(); });
  } catch (e) {
    // closing them is a nicety
  }
}

const NotificationBell = () => {
  const [isOpen, setIsOpen] = useState(false);
  const [unreadCount, setUnreadCount] = useState(0);
  const [notifications, setNotifications] = useState([]);
  const [filter, setFilter] = useState('all'); // 'all' | 'unread'
  const [loading, setLoading] = useState(false);
  const [scanning, setScanning] = useState(false);
  const dropdownRef = useRef(null);
  const { user } = useAuth();
  const { success, error: showError, warning } = useToast();

  const userRole = (typeof user?.role === 'string' ? user?.role : user?.role?.name || '').toLowerCase();
  const isManagerOrAdmin = ['org_admin', 'admin', 'super_admin', 'manager'].includes(userRole);
  const isSuperAdmin = userRole === 'super_admin';
  const canPush = PUSH_ROLES.includes(userRole);
  const organizationId = useBellOrganization(user, isSuperAdmin);
  const [pushState, setPushState] = useState(null);
  const [pushBusy, setPushBusy] = useState(false);
  // "Not now" on the permission card hides it for this browser session
  const [askDismissed, setAskDismissed] = useState(() => {
    try { return window.sessionStorage.getItem('ah_desktop_alerts_ask') === 'later'; } catch (e) { return false; }
  });
  const dismissAsk = () => {
    setAskDismissed(true);
    try { window.sessionStorage.setItem('ah_desktop_alerts_ask', 'later'); } catch (e) { /* ignore */ }
  };

  const fetchUnreadCount = useCallback(async () => {
    if (!user) return;
    if (isSuperAdmin && !organizationId) {
      setUnreadCount(0);
      return;
    }
    try {
      const count = await notificationsService.getUnreadCount(organizationId);
      setUnreadCount(count);
    } catch (err) {
      console.error('Failed to get unread count:', err);
    }
  }, [user, isSuperAdmin, organizationId]);

  const seenIds = useRef(new Set());
  const latest = useRef(null);
  const revision = useRef(0);
  const remember = useCallback((id) => {
    const seen = seenIds.current;
    if (seen.has(id)) return false;
    seen.add(id);
    if (seen.size > 500) seen.delete(seen.values().next().value);
    return true;
  }, []);

  const navigate = useNavigate();

  /** Where a security alert is reviewed: its organization's Alerts panel, on that alert.
   *  Admins only (other roles can't open the organization page). */
  const alertLink = useCallback((notif) => {
    const orgId = notif?.organization_id || organizationId;
    if (!canPush || !ALERT_TYPES.has(notif?.type) || !orgId) return null;
    const base = isSuperAdmin ? '/super-admin/organizations' : '/admin-panel/organizations';
    const alertId = notif.data?.alert_id;
    return `${base}/${orgId}?alerts=open${alertId ? `&alert=${alertId}` : ''}`;
  }, [canPush, isSuperAdmin, organizationId]);

  const openAlert = useCallback((notif) => {
    const link = alertLink(notif);
    if (link) navigate(link);
  }, [alertLink, navigate]);

  const announce = useCallback((notif) => {
    const isAlert = ALERT_TYPES.has(notif.type);
    if (!isAlert && notif.type !== 'camera_offline' && !isManagerOrAdmin) return;
    const text = [notif.title, notif.message].filter(Boolean).join(' — ');
    // A security alert's pop-up takes the admin straight to it
    const action = alertLink(notif) ? { label: 'Review alert', onClick: () => openAlert(notif) } : undefined;
    warning(text || 'New alert', isAlert ? 12000 : 8000, { action });
    if (isAlert || canPush) {
      playAlertSound();
      showBrowserNotification(notif);
    }
  }, [warning, alertLink, openAlert, isManagerOrAdmin, canPush]);

  useEffect(() => {
    seenIds.current.clear();
    latest.current = null;
    setNotifications([]);
    setUnreadCount(0);
    setIsOpen(false);
    return () => { revision.current += 1; };
  }, [organizationId, user?.id]);

  // Fetch the actual rows so a missed socket message can still trigger an alert.
  // The first page establishes a baseline without replaying historical alerts.
  const fetchNotifications = useCallback(async (silent = false) => {
    if (!user || !organizationId) return;
    const requestId = ++revision.current;
    if (!silent) setLoading(true);
    try {
      const params = { per_page: 30 };
      if (isOpen && filter === 'unread') params.is_read = false;
      const resp = await notificationsService.list(params, organizationId);
      if (requestId !== revision.current) return;
      const items = resp.data?.items || [];
      const previous = latest.current;
      const reviewed = new Set();
      for (const item of [...items].reverse()) {
        if (item.alert_status === 'handled') reviewed.add(item.id);
        if (remember(item.id) && previous !== null && item.created_at >= previous &&
            !item.is_read && item.alert_status !== 'handled') announce(item);
      }
      latest.current = [previous || '', items[0]?.created_at || ''].sort().pop();
      closeDesktopNotifications(reviewed);
      setNotifications(items);
      setUnreadCount(resp.data?.unread_count ?? 0);
    } catch (err) {
      console.error('Failed to load notifications:', err);
    } finally {
      if (requestId === revision.current) setLoading(false);
    }
  }, [user, organizationId, isOpen, filter, remember, announce]);

  useEffect(() => {
    if (!organizationId) return undefined;
    const sync = () => fetchNotifications(true);
    fetchNotifications(!isOpen);
    const timer = setInterval(sync, 30000);
    window.addEventListener('focus', sync);
    return () => {
      clearInterval(timer);
      window.removeEventListener('focus', sync);
      revision.current += 1;
    };
  }, [fetchNotifications, isOpen, organizationId]);

  useEffect(() => {
    if (!user) return undefined;
    if (organizationId) socketService.ensureOrganization(organizationId);

    const handleNewNotification = (notif) => {
      if (!notif) return;
      // Only the organization the bell shows (a super admin's socket may still be in
      // the alerts room of an organization they opened before)
      if (notif.organization_id && String(notif.organization_id) !== String(organizationId)) return;
      if (notif.user_id && notif.user_id !== user.id) return;
      if (!remember(notif.id)) return;
      revision.current += 1;
      setLoading(false);
      setUnreadCount((prev) => prev + 1);
      setNotifications((prev) => [notif, ...prev.filter((n) => n.id !== notif.id).slice(0, 29)]);
      announce(notif);
    };

    // An alert was reviewed (here, in another tab, or by another admin): its notifications
    // are read now, the bell shows it as reviewed and its desktop pop-up goes away
    const handleNotificationsRead = (payload) => {
      if (!payload || String(payload.organization_id) !== String(organizationId)) return;
      const ids = new Set(payload.ids || []);
      revision.current += 1;
      setLoading(false);
      ids.forEach(remember);
      setNotifications((prev) => prev.map((n) => (
        ids.has(n.id) || (payload.alert_id && n.data?.alert_id === payload.alert_id)
          ? { ...n, is_read: true, alert_status: 'handled' }
          : n
      )));
      fetchUnreadCount();
      closeDesktopNotifications(ids);
    };
    const handleAlertHandled = (payload) => {
      if (!payload?.id || String(payload.organization_id) !== String(organizationId)) return;
      setNotifications((prev) => prev.map((n) => (
        n.data?.alert_id === payload.id ? { ...n, is_read: true, alert_status: 'handled' } : n
      )));
    };

    socketService.on('new_notification', handleNewNotification);
    socketService.on('notifications_read', handleNotificationsRead);
    socketService.on('alert_handled', handleAlertHandled);
    return () => {
      socketService.off('new_notification', handleNewNotification);
      socketService.off('notifications_read', handleNotificationsRead);
      socketService.off('alert_handled', handleAlertHandled);
    };
  }, [user, organizationId, announce, fetchUnreadCount, remember]);

  // Desktop alerts (browser push). Keeps this browser's subscription pointed at the
  // current admin and, for a super admin, at the organization they have open. Left
  // in place on logout, so alerts keep arriving while nobody is logged in.
  useEffect(() => {
    resetPushConfig();
  }, [user?.id]);

  useEffect(() => {
    if (!user || !canPush) return undefined;
    let cancelled = false;
    syncPush({ organizationId: isSuperAdmin ? organizationId : null })
      .then((r) => { if (!cancelled) setPushState(r.state); })
      .catch((err) => {
        console.error('Desktop alerts sync failed:', err);
        if (!cancelled) setPushState('error');
      });
    return () => { cancelled = true; };
  }, [user, canPush, isSuperAdmin, organizationId]);

  const turnPushOn = async () => {
    setPushBusy(true);
    try {
      const r = await syncPush({ organizationId: isSuperAdmin ? organizationId : null, prompt: true });
      setPushState(r.state);
      if (r.state === 'on') success('Desktop alerts turned on');
    } catch (err) {
      console.error('Turning on desktop alerts failed:', err);
      setPushState('error');
    } finally {
      setPushBusy(false);
    }
  };

  const turnPushOff = async () => {
    setPushBusy(true);
    try {
      await disablePush();
      setPushState('paused');
      success('Desktop alerts turned off on this computer');
    } catch (err) {
      console.error('Turning off desktop alerts failed:', err);
      showError('Could not turn off desktop alerts');
    } finally {
      setPushBusy(false);
    }
  };

  // Handle click outside to close dropdown
  useEffect(() => {
    const handleClickOutside = (e) => {
      if (dropdownRef.current && !dropdownRef.current.contains(e.target)) {
        setIsOpen(false);
      }
    };
    if (isOpen) {
      document.addEventListener('mousedown', handleClickOutside);
    }
    return () => {
      document.removeEventListener('mousedown', handleClickOutside);
    };
  }, [isOpen]);

  /** Click on a notification: mark it read and, for a security alert, open the
   *  organization's Alerts panel on that alert (the same place a desktop alert links to). */
  const handleOpen = (notif) => {
    handleMarkAsRead(notif);
    if (alertLink(notif)) {
      setIsOpen(false);
      openAlert(notif);
    }
  };

  const handleMarkAsRead = async (notif) => {
    if (notif.is_read) return;
    try {
      await notificationsService.markRead(notif.id, organizationId);
      setNotifications((prev) =>
        prev.map((n) => (n.id === notif.id ? { ...n, is_read: true } : n))
      );
      setUnreadCount((prev) => Math.max(0, prev - 1));
    } catch (err) {
      console.error('Failed to mark read:', err);
    }
  };

  const handleMarkAllRead = async () => {
    try {
      await notificationsService.markAllRead(organizationId);
      setNotifications((prev) => prev.map((n) => ({ ...n, is_read: true })));
      setUnreadCount(0);
      success('All notifications marked as read');
    } catch (err) {
      console.error('Failed to mark all read:', err);
      showError('Failed to mark all as read');
    }
  };

  const handleScanAbsences = async () => {
    try {
      setScanning(true);
      const resp = await notificationsService.scanAbsent({}, organizationId);
      const count = resp.data?.absent_count || 0;
      success(`Absence scan completed: ${count} absent staff flagged`);
      fetchNotifications();
      fetchUnreadCount();
    } catch (err) {
      console.error('Absence scan failed:', err);
      showError('Failed to run absence scan');
    } finally {
      setScanning(false);
    }
  };

  if (!user) return null;
  const visible = filter === 'unread' ? notifications.filter((n) => !n.is_read) : notifications;

  return (
    <div className="relative" ref={dropdownRef}>
      {/* Bell Button */}
      <button
        type="button"
        onClick={() => {
          setIsOpen((prev) => !prev);
          // Desktop notifications need permission, which browsers only let a click ask for
          try {
            if (canPush) {
              if (pushState === 'default') turnPushOn();
            } else if ('Notification' in window && Notification.permission === 'default') {
              Notification.requestPermission().catch(() => {});
            }
          } catch (e) { /* ignore */ }
        }}
        className="relative inline-flex items-center justify-center w-9 h-9 rounded-xl text-gray-500 hover:text-gray-900 hover:bg-gray-100 dark:hover:bg-white/5 transition-colors"
        aria-label="View notifications"
        aria-expanded={isOpen}
      >
        <Bell className="w-5 h-5" />
        {unreadCount > 0 && (
          <span className="absolute -top-0.5 -right-0.5 flex h-4 min-w-[1rem] px-1 items-center justify-center rounded-full bg-rose-600 text-[0.7143rem] font-bold text-white shadow-sm animate-pulse">
            {unreadCount > 99 ? '99+' : unreadCount}
          </span>
        )}
      </button>

      {/* Dropdown Panel */}
      {isOpen && (
        <div className="absolute right-0 mt-2 w-[calc(100vw-2rem)] max-w-sm sm:w-96 rounded-2xl border border-gray-200 bg-white shadow-2xl p-0 origin-top-right z-50 overflow-hidden animate-fadeIn">
          {/* Header */}
          <div className="p-4 border-b border-gray-100 flex items-center justify-between bg-gray-50/70">
            <div className="flex items-center gap-2">
              <h3 className="font-bold text-gray-900 text-sm">Notifications</h3>
              {unreadCount > 0 && (
                <span className="text-xs bg-brand-50 text-brand-700 px-2 py-0.5 rounded-full font-semibold">
                  {unreadCount} new
                </span>
              )}
            </div>

            <div className="flex items-center gap-1">
              {isManagerOrAdmin && (
                <button
                  type="button"
                  onClick={handleScanAbsences}
                  disabled={scanning}
                  title="Scan for absent staff today"
                  className="text-xs font-medium text-gray-600 hover:text-gray-900 px-2 py-1 rounded hover:bg-gray-200/60 inline-flex items-center gap-1 transition"
                >
                  <RefreshCw className={`w-3 h-3 ${scanning ? 'animate-spin' : ''}`} />
                  Scan
                </button>
              )}
              {unreadCount > 0 && (
                <button
                  type="button"
                  onClick={handleMarkAllRead}
                  className="text-xs font-medium text-brand-600 hover:text-brand-800 px-2 py-1 rounded hover:bg-brand-50 transition"
                >
                  Mark all read
                </button>
              )}
            </div>
          </div>

          {/* Desktop alerts (admins) */}
          {canPush && pushState && pushState !== 'unsupported' && (
            <div className="flex items-start gap-2 border-b border-gray-100 px-4 py-2.5 bg-white text-xs">
              <BellRing className={`w-4 h-4 shrink-0 mt-0.5 ${pushState === 'on' ? 'text-emerald-600' : 'text-gray-400'}`} />
              <div className="flex-1 min-w-0 text-gray-600 leading-relaxed">
                {PUSH_TEXT[pushState] || PUSH_TEXT.error}
                {isSuperAdmin && pushState === 'on' && (
                  <span className="block text-gray-400">
                    {organizationId ? 'You get alerts for this organization.' : 'You get alerts for the organization you opened last.'}
                  </span>
                )}
              </div>
              {pushState === 'on' && (
                <button type="button" onClick={turnPushOff} disabled={pushBusy}
                  className="shrink-0 font-medium text-gray-600 hover:text-gray-900 px-2 py-1 rounded hover:bg-gray-100 transition">
                  Turn off
                </button>
              )}
              {['default', 'paused', 'error'].includes(pushState) && (
                <button type="button" onClick={turnPushOn} disabled={pushBusy}
                  className="shrink-0 font-semibold text-brand-600 hover:text-brand-800 px-2 py-1 rounded hover:bg-brand-50 transition">
                  {pushState === 'error' ? 'Retry' : 'Turn on'}
                </button>
              )}
            </div>
          )}
          {canPush && pushState === 'unsupported' && typeof window !== 'undefined' && !window.isSecureContext && (
            <div className="border-b border-gray-100 px-4 py-2 bg-white text-xs text-gray-400">
              Desktop alerts need the app opened over HTTPS (or on localhost).
            </div>
          )}
          {isSuperAdmin && !organizationId && (
            <div className="border-b border-gray-100 px-4 py-2 bg-amber-50/60 text-xs text-amber-800">
              Open an organization to see its notifications.
            </div>
          )}

          {/* Filter Pills */}
          <div className="flex border-b border-gray-100 px-4 py-2 gap-2 bg-white text-xs">
            <button
              onClick={() => setFilter('all')}
              className={`px-3 py-1 rounded-full font-medium transition ${
                filter === 'all'
                  ? 'bg-gray-900 text-white font-semibold'
                  : 'bg-gray-100 text-gray-600 hover:bg-gray-200'
              }`}
            >
              All
            </button>
            <button
              onClick={() => setFilter('unread')}
              className={`px-3 py-1 rounded-full font-medium transition ${
                filter === 'unread'
                  ? 'bg-gray-900 text-white font-semibold'
                  : 'bg-gray-100 text-gray-600 hover:bg-gray-200'
              }`}
            >
              Unread ({unreadCount})
            </button>
          </div>

          {/* Notifications List */}
          <div className="max-h-96 overflow-y-auto divide-y divide-gray-100">
            {loading ? (
              <div className="p-8 text-center text-xs text-gray-400">Loading notifications...</div>
            ) : visible.length === 0 ? (
              <div className="p-8 text-center">
                <Bell className="w-8 h-8 text-gray-300 mx-auto mb-2" />
                <p className="text-sm font-medium text-gray-700">No notifications</p>
                <p className="text-xs text-gray-400 mt-0.5">
                  {filter === 'unread' ? "You're all caught up!" : 'System alerts and updates will show here.'}
                </p>
              </div>
            ) : (
              visible.map((n) => (
                <div
                  key={n.id}
                  onClick={() => handleOpen(n)}
                  className={`p-3.5 flex items-start gap-3 hover:bg-gray-50 transition cursor-pointer ${
                    !n.is_read ? 'bg-brand-50/20' : ''
                  }`}
                >
                  {getNotificationIcon(n.type, n.title)}
                  <div className="flex-1 min-w-0">
                    <div className="flex items-center justify-between gap-1">
                      <p className={`text-xs font-semibold truncate ${!n.is_read ? 'text-gray-900' : 'text-gray-700'}`}>
                        {n.title}
                      </p>
                      {!n.is_read && (
                        <span className="w-2 h-2 rounded-full bg-brand-600 shrink-0"></span>
                      )}
                    </div>
                    <p className="text-xs text-gray-600 mt-0.5 line-clamp-2 leading-relaxed">
                      {n.message}
                    </p>
                    <div className="flex items-center justify-between gap-2 mt-1">
                      <span className="text-[0.7143rem] text-gray-400">
                        {moment(n.created_at).fromNow()}
                      </span>
                      {ALERT_TYPES.has(n.type) && n.data?.alert_id && (
                        n.alert_status === 'handled' ? (
                          <span className="inline-flex items-center gap-1 text-[0.7143rem] font-semibold text-emerald-700 bg-emerald-50 px-1.5 py-0.5 rounded-full">
                            <Check className="w-3 h-3" /> Reviewed
                          </span>
                        ) : alertLink(n) ? (
                          <span className="text-[0.7143rem] font-semibold text-red-700 bg-red-50 px-1.5 py-0.5 rounded-full">
                            Needs review →
                          </span>
                        ) : null
                      )}
                    </div>
                  </div>
                </div>
              ))
            )}
          </div>
        </div>
      )}

      {/* Permission first: browsers only allow push after the admin clicks Allow, so ask
          with a visible card instead of leaving it hidden in the dropdown */}
      {canPush && pushState === 'default' && !askDismissed && createPortal(
        // Portal: the header's backdrop blur would otherwise pin this "fixed" card to the header
        <div role="dialog" aria-label="Turn on desktop alerts"
          className="fixed bottom-4 right-4 z-50 w-[calc(100vw-2rem)] max-w-sm rounded-2xl border border-gray-200 bg-white shadow-2xl p-4 animate-fadeIn">
          <div className="flex items-start gap-3">
            <div className="w-9 h-9 rounded-full bg-brand-50 text-brand-600 flex items-center justify-center shrink-0">
              <BellRing className="w-5 h-5" />
            </div>
            <div className="flex-1 min-w-0">
              <p className="text-sm font-semibold text-gray-900">Turn on desktop alerts?</p>
              <p className="text-xs text-gray-600 mt-1 leading-relaxed">
                Get security alerts on this computer even when the app is closed or you are logged out.
                Your browser will ask you to allow notifications.
              </p>
              <div className="flex items-center gap-2 mt-3">
                <button type="button" onClick={turnPushOn} disabled={pushBusy}
                  className="ah-btn ah-btn-sm ah-btn-primary">
                  Turn on
                </button>
                <button type="button" onClick={dismissAsk}
                  className="text-xs font-medium text-gray-600 hover:text-gray-900 px-2 py-1 rounded hover:bg-gray-100 transition">
                  Not now
                </button>
              </div>
            </div>
          </div>
        </div>,
        document.body
      )}
    </div>
  );
};

export default NotificationBell;
