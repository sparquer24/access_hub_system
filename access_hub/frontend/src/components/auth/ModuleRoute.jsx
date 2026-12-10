/**
 * Shows its page only when the signed-in user's organization has one of the
 * given modules; otherwise explains that the module isn't enabled (instead of a
 * page full of failed requests). Users without an organization (super admins)
 * always pass.
 */
import React from 'react';
import PropTypes from 'prop-types';
import { Link } from 'react-router-dom';
import { Blocks } from 'lucide-react';
import { useAuth } from '../../contexts/AuthContext';
import { getUserModules, MODULE_LABELS } from '../../utils/modules';
import { getDashboardRoute } from '../../utils/dashboardRoute';

const ModuleRoute = ({ modules, children }) => {
  const { user } = useAuth();
  const userModules = getUserModules(user);
  if (!userModules || modules.some((key) => userModules[key])) return children;

  const names = modules.map((key) => MODULE_LABELS[key] || key).join(' or ');
  return (
    <div className="min-h-[60vh] flex items-center justify-center px-4">
      <div className="ah-card max-w-md w-full p-8 text-center">
        <span className="mx-auto mb-4 inline-flex h-12 w-12 items-center justify-center rounded-2xl bg-brand-50 text-brand-600 ring-1 ring-inset ring-brand-100">
          <Blocks className="w-6 h-6" />
        </span>
        <h1 className="font-display text-lg font-bold text-fg">{names} isn&apos;t enabled</h1>
        <p className="mt-2 text-sm text-fg-muted">
          Your organization hasn&apos;t switched this module on. Ask your administrator if you need it.
        </p>
        {/* The dashboard itself may be the page that needs the module, so offer the profile too */}
        <div className="mt-5 flex items-center justify-center gap-2">
          {getDashboardRoute(user) !== window.location.pathname && (
            <Link to={getDashboardRoute(user)} className="ah-btn ah-btn-secondary ah-btn-sm inline-flex">
              Back to dashboard
            </Link>
          )}
          <Link to="/profile" className="ah-btn ah-btn-secondary ah-btn-sm inline-flex">
            Your profile
          </Link>
        </div>
      </div>
    </div>
  );
};

ModuleRoute.propTypes = {
  modules: PropTypes.arrayOf(PropTypes.string).isRequired,
  children: PropTypes.node.isRequired,
};

export default ModuleRoute;
