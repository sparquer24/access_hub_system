import '@testing-library/jest-dom';
import { TextEncoder, TextDecoder } from 'util';

// React Router 7 needs TextEncoder/TextDecoder, which this Jest's jsdom lacks
Object.assign(global, { TextEncoder, TextDecoder });

// Browser APIs jsdom doesn't implement: antd reads matchMedia, the landing page's
// scroll animations use IntersectionObserver.
window.matchMedia = window.matchMedia || ((query) => ({
  matches: false,
  media: query,
  onchange: null,
  addListener: () => {},
  removeListener: () => {},
  addEventListener: () => {},
  removeEventListener: () => {},
  dispatchEvent: () => false,
}));

window.IntersectionObserver = window.IntersectionObserver || class {
  observe() {}
  unobserve() {}
  disconnect() {}
  takeRecords() { return []; }
};
