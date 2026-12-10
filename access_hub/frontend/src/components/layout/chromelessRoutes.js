// Routes that render full-bleed with their own chrome (marketing nav,
// auth split-screen), so the app header and footer stay out of the way.
const CHROMELESS_ROUTES = ['/', '/login', '/login-old', '/forgot-password'];

// Public event pages bring their own light header
const CHROMELESS_PREFIXES = ['/events', '/e/', '/pass/'];

export const isChromelessRoute = (pathname) =>
  CHROMELESS_ROUTES.includes(pathname)
  || CHROMELESS_PREFIXES.some((prefix) => pathname === prefix || (prefix.endsWith('/') ? pathname.startsWith(prefix) : pathname.startsWith(`${prefix}/`)));
