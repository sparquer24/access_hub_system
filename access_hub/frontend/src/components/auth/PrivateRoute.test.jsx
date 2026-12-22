import { render, screen } from '@testing-library/react';
import { MemoryRouter, Routes, Route } from 'react-router-dom';
import { useAuth } from '../../contexts/AuthContext';
import PrivateRoute from './PrivateRoute';

jest.mock('../../contexts/AuthContext', () => ({ useAuth: jest.fn() }));

test.each(['/super-admin/dashboard', '/admin-panel/organizations', '/admin-panel/organizations/elsewhere',
  '/admin-panel/organizations/mine/edit', '/manager/reports'])('organization admin stays in own organization from %s', (path) => {
  useAuth.mockReturnValue({ user: { role: { name: 'org_admin' }, organization_id: 'mine' }, isAuthenticated: true });
  render(<MemoryRouter initialEntries={[path]}>
    <Routes>
      <Route path="/admin-panel/organizations/mine" element={<PrivateRoute>Own site</PrivateRoute>} />
      <Route path="*" element={<PrivateRoute>Outside</PrivateRoute>} />
    </Routes>
  </MemoryRouter>);
  expect(screen.getByText('Own site')).toBeInTheDocument();
  expect(screen.queryByText('Outside')).toBeNull();
});
