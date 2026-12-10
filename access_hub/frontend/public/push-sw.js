/*
 * Service worker for desktop security alerts (Web Push). It shows alerts that
 * arrive while the app is closed or nobody is logged in, as long as the browser
 * runs. It does nothing else: no fetch handler and no caching, so it never
 * serves a stale build.
 */

// AccessHub logo as PNG: Windows and Android can't show SVG (or .ico) in notifications
const ICON = '/notification-icon-192.png';
const BADGE = '/notification-badge-96.png'; // white silhouette for phone status bars

self.addEventListener('install', () => self.skipWaiting());
self.addEventListener('activate', (event) => event.waitUntil(self.clients.claim()));

self.addEventListener('push', (event) => {
  let data = {};
  try {
    data = event.data ? event.data.json() : {};
  } catch (e) {
    data = { body: event.data ? event.data.text() : '' };
  }
  event.waitUntil((async () => {
    // While the app is in front the admin already gets the in-app pop-up, so the desktop
    // one comes and goes; otherwise it stays on screen until they act on it
    const windows = await self.clients.matchAll({ type: 'window', includeUncontrolled: true });
    const appInFront = windows.some((c) => c.focused && c.visibilityState === 'visible');
    const options = {
      body: data.body || '',
      icon: ICON,
      badge: BADGE,
      data: { url: data.url || '/' },
      timestamp: data.timestamp || Date.now(),
      requireInteraction: !appInFront,
      renotify: Boolean(data.tag), // a repeat of the same alert still makes a sound
      vibrate: [200, 100, 200],
      actions: [
        { action: 'review', title: 'Review alert' },
        { action: 'dismiss', title: 'Dismiss' },
      ],
    };
    // Same tag as the in-page desktop notification, so one alert never shows twice; the
    // app also closes it by this tag once the alert has been reviewed
    if (data.tag) options.tag = data.tag;
    await self.registration.showNotification(data.title || 'Security alert', options);
  })());
});

self.addEventListener('notificationclick', (event) => {
  event.notification.close();
  if (event.action === 'dismiss') return;
  const target = new URL((event.notification.data && event.notification.data.url) || '/', self.location.origin).href;
  event.waitUntil((async () => {
    const windows = await self.clients.matchAll({ type: 'window', includeUncontrolled: true });
    const tab = windows.find((c) => new URL(c.url).origin === self.location.origin);
    if (tab) {
      try {
        const moved = await tab.navigate(target); // reloads the tab on the alert section
        await (moved || tab).focus();
        return;
      } catch (e) {
        // A tab this worker doesn't control can't be redirected: open a new one instead
      }
    }
    await self.clients.openWindow(target);
  })());
});
