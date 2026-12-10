/**
 * Desktop security alerts through browser push.
 *
 * Once an admin turns them on, this browser keeps receiving their organization's
 * alerts even with the app closed or after logging out (the subscription is left
 * in place on logout on purpose). A super admin receives the organization they
 * opened last. Push needs HTTPS or localhost.
 */
import { notificationsService } from './notificationsService';

const SW_URL = '/push-sw.js';
// Set when the admin turns desktop alerts off here, so page loads don't quietly turn them back on
const OPT_OUT_KEY = 'ah_desktop_alerts_off';
let configPromise = null;

const optedOut = () => {
  try { return window.localStorage.getItem(OPT_OUT_KEY) === '1'; } catch (e) { return false; }
};
const setOptedOut = (off) => {
  try {
    if (off) window.localStorage.setItem(OPT_OUT_KEY, '1');
    else window.localStorage.removeItem(OPT_OUT_KEY);
  } catch (e) { /* private mode: ignore */ }
};

export const PUSH_ROLES = ['org_admin', 'admin', 'super_admin'];

export function pushSupported() {
  return typeof window !== 'undefined'
    && window.isSecureContext
    && 'serviceWorker' in navigator
    && 'PushManager' in window
    && 'Notification' in window;
}

function base64UrlToBytes(value) {
  const padded = (value + '='.repeat((4 - (value.length % 4)) % 4)).replace(/-/g, '+').replace(/_/g, '/');
  const raw = window.atob(padded);
  return Uint8Array.from(raw, (c) => c.charCodeAt(0));
}

function sameKey(buffer, publicKey) {
  if (!buffer) return true;
  const a = new Uint8Array(buffer);
  const b = base64UrlToBytes(publicKey);
  return a.length === b.length && a.every((v, i) => v === b[i]);
}

function getConfig() {
  if (!configPromise) {
    configPromise = notificationsService.pushConfig().catch((err) => {
      configPromise = null; // try again next time
      throw err;
    });
  }
  return configPromise;
}

/** Forget the cached server config (e.g. after logging in as someone else). */
export function resetPushConfig() {
  configPromise = null;
}

/**
 * Make sure this browser is subscribed and the server knows it belongs to the
 * current admin (and, for a super admin, which organization is open).
 *
 * prompt: the admin asked for it (a click). Asks for notification permission if
 * it hasn't been decided yet (browsers block or hide prompts that come from
 * nowhere) and clears an earlier "turn off".
 *
 * Returns { state }: 'on' | 'default' (not asked yet) | 'paused' (turned off
 * here) | 'denied' | 'off' (server not set up) | 'unsupported'.
 */
export async function syncPush({ organizationId = null, prompt = false } = {}) {
  if (!pushSupported()) return { state: 'unsupported' };
  const config = await getConfig();
  if (!config?.enabled || !config.public_key) return { state: 'off' };
  if (!prompt && optedOut()) return { state: 'paused' };

  let permission = Notification.permission;
  if (permission === 'default' && prompt) {
    permission = await Notification.requestPermission();
  }
  if (permission === 'denied') return { state: 'denied' };
  if (permission !== 'granted') return { state: 'default' };

  const registration = await navigator.serviceWorker.register(SW_URL, { scope: '/' });
  await navigator.serviceWorker.ready;
  let subscription = await registration.pushManager.getSubscription();
  // A subscription made with an older server key no longer works
  if (subscription && !sameKey(subscription.options?.applicationServerKey, config.public_key)) {
    await subscription.unsubscribe();
    subscription = null;
  }
  if (!subscription) {
    subscription = await registration.pushManager.subscribe({
      userVisibleOnly: true,
      applicationServerKey: base64UrlToBytes(config.public_key),
    });
  }
  await notificationsService.pushSubscribe(subscription.toJSON(), organizationId);
  setOptedOut(false);
  return { state: 'on' };
}

/** Stop desktop alerts on this browser. */
export async function disablePush() {
  setOptedOut(true);
  if (!pushSupported()) return;
  const registration = await navigator.serviceWorker.getRegistration('/');
  const subscription = registration ? await registration.pushManager.getSubscription() : null;
  if (!subscription) return;
  try {
    await notificationsService.pushUnsubscribe(subscription.endpoint);
  } finally {
    await subscription.unsubscribe();
  }
}

/** Whether this browser currently holds a push subscription. */
export async function hasPushSubscription() {
  if (!pushSupported()) return false;
  const registration = await navigator.serviceWorker.getRegistration('/');
  return Boolean(registration && (await registration.pushManager.getSubscription()));
}
