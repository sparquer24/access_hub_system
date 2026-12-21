import React from 'react';
import { Navigate, useLocation } from 'react-router-dom';
import { useAuth } from '../../contexts/AuthContext';
import { getRoleKey } from '../../utils/dashboardRoute';
import Loader from '../common/Loader';

const PrivateRoute = ({ children }) => {
  const { isAuthenticated, loading, user } = useAuth();
  const location = useLocation();

  if (loading) {
    return (
      <div className="flex flex-1 flex-col items-center justify-center min-h-[60vh] bg-canvas">
        <Loader size="large" text="Verifying session..." />
      </div>
    );
  }

  if (!isAuthenticated) {
    // Redirect to login but save the location they were trying to access
    return <Navigate to="/login" state={{ from: location }} replace />;
  }

  if (['org_admin', 'admin'].includes(getRoleKey(user))) {
    const id = user?.organization_id || user?.organization?.id;
    if (!id) return <Navigate to="/unauthorized" replace />;
    const home = `/admin-panel/organizations/${id}`;
    const path = location.pathname;
    const ownPage = path === home || path.startsWith(`${home}/`);
    if (!ownPage || /^\/edit\/?$/i.test(path.slice(home.length))) {
      return <Navigate to={home} replace />;
    }
  }
  return children;
};

export default PrivateRoute;
