import React, { useEffect, useState, useCallback } from 'react';
import { useNavigate } from 'react-router-dom';
import { useAuth } from '../contexts/AuthContext';
import { ShieldAlert, ArrowLeft, LogOut } from 'lucide-react';
import { Button } from './ui';
import { getDashboardRoute } from '../utils/dashboardRoute';

const Unauthorized = () => {
  const navigate = useNavigate();
  const { user, logout } = useAuth();
  const [redirectCountdown, setRedirectCountdown] = useState(5);

  const handleGoBack = () => {
    navigate(-1);
  };

  const handleGoHome = useCallback(() => {
    navigate(getDashboardRoute(user, user?.role?.name));
  }, [user, navigate]);

  // Auto-redirect after 5 seconds
  useEffect(() => {
    const timer = setTimeout(() => {
      handleGoHome();
    }, 5000);

    // Countdown timer for display
    const countdownTimer = setInterval(() => {
      setRedirectCountdown(prev => {
        if (prev <= 1) {
          clearInterval(countdownTimer);
          return 0;
        }
        return prev - 1;
      });
    }, 1000);

    return () => {
      clearTimeout(timer);
      clearInterval(countdownTimer);
    };
  }, [handleGoHome]);

  const handleLogout = async () => {
    await logout();
    navigate('/login');
  };

  return (
    <div className="flex-1 min-h-full overflow-y-auto bg-canvas ah-atmosphere flex items-center justify-center p-4">
      <div className="max-w-md w-full ah-panel p-8 sm:p-10 text-center animate-fadeInUp">
        <div className="mx-auto mb-6 w-14 h-14 rounded-2xl bg-red-50 text-red-600 ring-1 ring-inset ring-red-100 flex items-center justify-center">
          <ShieldAlert className="w-7 h-7" />
        </div>
        <h1 className="font-display text-2xl sm:text-3xl font-bold tracking-tight text-fg mb-2">Access denied</h1>
        <p className="text-sm text-fg-muted mb-6">
          You don't have permission to view this page.
        </p>

        <dl className="rounded-xl bg-surface-muted border border-line p-4 mb-6 text-left text-sm space-y-1.5">
          <div className="flex justify-between gap-4">
            <dt className="text-fg-subtle">Current role</dt>
            <dd className="font-semibold text-fg capitalize">
              {typeof user?.role === 'string'
                ? user.role
                : user?.role?.name || user?.role?.id || 'Unknown'
              }
            </dd>
          </div>
          <div className="flex justify-between gap-4">
            <dt className="text-fg-subtle">Organization</dt>
            <dd className="font-mono text-xs text-fg-muted">{user?.organization_id || 'None'}</dd>
          </div>
        </dl>

        <p className="flex items-center justify-center gap-2 text-sm text-fg-muted mb-6" aria-live="polite">
          <span className="w-2 h-2 rounded-full bg-brand-500 animate-pulse" />
          Redirecting to your dashboard in <span className="font-semibold text-fg tabular">{redirectCountdown}s</span>
        </p>

        <div className="flex flex-col gap-2.5">
          <Button variant="primary" size="lg" fullWidth onClick={handleGoHome}>
            Go to dashboard
          </Button>
          <div className="grid grid-cols-2 gap-2.5">
            <Button variant="secondary" size="md" icon={ArrowLeft} iconPosition="left" onClick={handleGoBack}>
              Go back
            </Button>
            <Button variant="ghost" size="md" icon={LogOut} iconPosition="left" onClick={handleLogout} className="text-red-600 hover:bg-red-50 hover:text-red-700">
              Sign out
            </Button>
          </div>
        </div>
      </div>
    </div>
  );
};

export default Unauthorized;
