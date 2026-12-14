/**
 * API and WebSocket base URL, the single source of truth.
 *
 * Production build (served by nginx): same origin; nginx proxies /api and
 * /socket.io to the backend on every port it listens on (80/443/3000).
 * Development (`npm start`, any port): the backend on the same host at :5001,
 * including port-forwarding tunnels (<name>-3000.<region>.devtunnels.ms).
 * No env file needed in the frontend folder.
 *
 * REACT_APP_API_BASE_URL, set at build time, forces one fixed backend URL (Docker
 * builds take it from the project's one .env).
 */

export const FRONTEND_PORT = process.env.REACT_APP_DEV_PORT || '3000';
export const BACKEND_PORT = process.env.REACT_APP_BACKEND_PORT || '5001';

function resolveApiBase() {
  const explicit = (process.env.REACT_APP_API_BASE_URL || '').trim();
  if (explicit) return explicit.replace(/\/+$/, '');

  if (typeof window === 'undefined') return `http://localhost:${BACKEND_PORT}`;
  const { protocol, hostname, origin } = window.location;

  if (process.env.NODE_ENV === 'production') return origin;

  const tunnel = hostname.replace(new RegExp(`-${FRONTEND_PORT}\\.`), `-${BACKEND_PORT}.`);
  if (tunnel !== hostname) return `${protocol}//${tunnel}`;

  return `${protocol}//${hostname}:${BACKEND_PORT}`;
}

export const API_BASE = resolveApiBase();
export const SOCKET_URL = API_BASE;

if (process.env.NODE_ENV !== 'production') {
  console.log('[config] API:', API_BASE, '| Socket:', SOCKET_URL);
}

const config = {
  API_BASE,
  SOCKET_URL,
};

export default config;
