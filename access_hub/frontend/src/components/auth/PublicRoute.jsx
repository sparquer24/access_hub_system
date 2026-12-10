import React from 'react';
import { Navigate, useLocation } from 'react-router-dom';
import { useAuth } from '../../contexts/AuthContext';
import Loader from '../common/Loader';
import { getDashboardRoute, getRoleKey } from '../../utils/dashboardRoute';
import { returnPath } from './LoginV2';

/**
 * PublicRoute - For routes that should only be accessible when NOT authenticated
 * (like login, register pages)
 */
const PublicRoute = ({ children }) => {
  const { isAuthenticated, loading, user } = useAuth();
  const location = useLocation();

  // Show loading while authentication state is being determined
  if (loading) {
    return (
      <div className="flex flex-col items-center justify-center h-screen bg-canvas">
        <Loader size="large" text="Authenticating..." />
      </div>
    );
  }

  // If user is authenticated and we have complete user data, redirect to appropriate dashboard
  if (isAuthenticated && user?.role) {
    console.log('PublicRoute: Redirecting authenticated user with role:', getRoleKey(user));
    // Back to the page they were sent to log in from (e.g. a desktop alert), else the dashboard
    return <Navigate to={returnPath(location.state?.from) || getDashboardRoute(user)} replace />;
  }

  return children;
};

export default PublicRoute;
