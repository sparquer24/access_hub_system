import React, { useState, useEffect, useCallback } from 'react';
import { useNavigate, useLocation, Link } from 'react-router-dom';
import { useAuth } from '../../contexts/AuthContext';
import { useToast } from '../../contexts/ToastContext';
import { User, Lock, Eye, EyeOff, AlertCircle, ArrowRight } from 'lucide-react';
import AuthShell from './AuthShell';
import { Button, Input } from '../ui';
import { getDashboardRoute } from '../../utils/dashboardRoute';

/** Where the visitor was headed before being sent to log in, query string included
 *  (a desktop alert links to ?alerts=open). */
export const returnPath = (from) => (from?.pathname ? `${from.pathname}${from.search || ''}${from.hash || ''}` : null);

const LoginV2 = () => {
  const [formData, setFormData] = useState({ username: '', password: '' });
  const [error, setError] = useState('');
  const [isLoading, setIsLoading] = useState(false);
  const [showPassword, setShowPassword] = useState(false);

  const navigate = useNavigate();
  const location = useLocation();
  const { login, isAuthenticated, user } = useAuth();
  const { success, error: showError } = useToast();

  const getDefaultRoute = useCallback(
    (roleNameOrId, targetUser = user) => getDashboardRoute(targetUser, roleNameOrId),
    [user]
  );

  // Redirect if already authenticated
  useEffect(() => {
    if (isAuthenticated && user) {
      const roleIdentifier = user.role?.id || user.role?.name || user.role;
      const from = returnPath(location.state?.from) || getDefaultRoute(roleIdentifier);
      navigate(from, { replace: true });
    }
  }, [isAuthenticated, user, navigate, location, getDefaultRoute]);

  const handleChange = (e) => {
    const { name, value } = e.target;
    setFormData((prev) => ({ ...prev, [name]: value }));
    if (error) setError('');
  };

  const handleSubmit = async (e) => {
    e.preventDefault();

    if (!formData.username || !formData.password) {
      showError('Please enter both username and password');
      return;
    }

    setError('');
    setIsLoading(true);

    try {
      const response = await login(formData.username, formData.password);

      if (!response || !response.success) {
        throw new Error(response?.message || 'Login failed');
      }

      success('Login successful! Redirecting...');

      const userRole = response.user?.role;
      const roleIdentifier = typeof userRole === 'string' ? userRole : (userRole?.id || userRole?.name);
      const from = returnPath(location.state?.from) || getDefaultRoute(roleIdentifier, response.user || user);

      setTimeout(() => {
        navigate(from, { replace: true });
      }, 500);

    } catch (err) {
      showError(err.message || 'Login failed. Please check your credentials.');
      setError(err.message || 'Login failed. Please check your credentials.');
    } finally {
      setIsLoading(false);
    }
  };

  return (
    <AuthShell>
      <div key="login" className="animate-fadeInUp">
        <div className="mb-8">
          <h1 className="font-display text-[2rem] sm:text-3xl font-bold tracking-tight text-fg">Welcome back</h1>
          <p className="mt-2 text-sm text-fg-muted">Sign in to your AccessHub workspace.</p>
        </div>

        {error && (
          <div role="alert" className="mb-5 flex items-start gap-2.5 rounded-xl border border-red-200 bg-red-50 px-3.5 py-3 text-sm text-red-700 animate-fadeIn">
            <AlertCircle className="w-4 h-4 mt-0.5 shrink-0" />
            <span>{error}</span>
          </div>
        )}

        <form onSubmit={handleSubmit} className="space-y-5" noValidate>
          <Input
            id="username"
            name="username"
            label="Username or email"
            icon={User}
            value={formData.username}
            onChange={handleChange}
            placeholder="you@company.com"
            required
            disabled={isLoading}
            autoComplete="username"
            autoFocus
          />

          <div>
            <div className="flex items-center justify-between mb-1.5">
              <label htmlFor="password" className="text-[0.9286rem] font-semibold text-fg">Password</label>
              <Link to="/forgot-password" className="text-[0.9286rem] font-semibold text-brand-600 hover:text-brand-700 rounded">
                Forgot password?
              </Link>
            </div>
            <Input
              id="password"
              name="password"
              type={showPassword ? 'text' : 'password'}
              icon={Lock}
              value={formData.password}
              onChange={handleChange}
              placeholder="Enter your password"
              required
              disabled={isLoading}
              autoComplete="current-password"
              trailing={
                <button
                  type="button"
                  onClick={() => setShowPassword((v) => !v)}
                  disabled={isLoading}
                  className="w-8 h-8 inline-flex items-center justify-center rounded-lg text-fg-subtle hover:text-fg hover:bg-ink-100 transition-colors"
                  aria-label={showPassword ? 'Hide password' : 'Show password'}
                  aria-pressed={showPassword}
                >
                  {showPassword ? <EyeOff className="w-4 h-4" /> : <Eye className="w-4 h-4" />}
                </button>
              }
            />
          </div>

          <label className="flex items-center gap-2.5 cursor-pointer select-none w-fit">
            <input type="checkbox" className="w-4 h-4 rounded border-line-strong" />
            <span className="text-sm text-fg-muted">Keep me signed in</span>
          </label>

          <Button
            type="submit"
            variant="primary"
            size="lg"
            fullWidth
            loading={isLoading}
            disabled={!formData.username || !formData.password}
            icon={isLoading ? undefined : ArrowRight}
          >
            {isLoading ? 'Signing in…' : 'Sign in'}
          </Button>
        </form>

        <p className="mt-8 text-center text-sm text-fg-muted">
          Don't have an account?{' '}
          <span className="font-semibold text-fg">Contact your administrator</span>
        </p>
      </div>
    </AuthShell>
  );
};

export default LoginV2;
