import { render, screen } from '@testing-library/react';
import App from './App';

// Smoke test: the whole app (providers, router, theme) mounts and the public
// landing page renders for a signed-out visitor.
test('renders the landing page', async () => {
  window.history.pushState({}, '', '/');
  render(<App />);
  expect(await screen.findByText(/Every entrance\./i)).toBeInTheDocument();
});
