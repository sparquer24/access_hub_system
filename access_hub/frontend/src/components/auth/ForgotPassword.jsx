import React, { useState } from 'react';
import { Link } from 'react-router-dom';
import { Mail, ArrowLeft, Info, MailCheck } from 'lucide-react';
import { useToast } from '../../contexts/ToastContext';
import AuthShell from './AuthShell';
import { Button, Input } from '../ui';

/**
 * UI-only "forgot password" flow. There is no backend endpoint for this yet,
 * so submitting shows a generic confirmation and directs the user to their
 * administrator rather than silently failing or pretending an email was sent.
 */
const ForgotPassword = () => {
  const [email, setEmail] = useState('');
  const [submitted, setSubmitted] = useState(false);
  const { info } = useToast();

  const handleSubmit = (e) => {
    e.preventDefault();
    if (!email) return;
    setSubmitted(true);
    info('Password resets are handled by your organization administrator.');
  };

  const backLink = (
    <Link to="/login" className="inline-flex items-center gap-2 text-sm font-semibold text-fg-muted hover:text-brand-600 transition-colors rounded">
      <ArrowLeft className="w-4 h-4" /> Back to sign in
    </Link>
  );

  return (
    <AuthShell>
      {submitted ? (
        <div key="done" className="animate-fadeInUp">
          <div className="w-12 h-12 rounded-2xl bg-brand-50 text-brand-600 ring-1 ring-inset ring-brand-100 flex items-center justify-center mb-6">
            <MailCheck className="w-6 h-6" />
          </div>
          <h1 className="font-display text-[2rem] font-bold tracking-tight text-fg">Check with your admin</h1>
          <p className="mt-3 text-sm text-fg-muted leading-relaxed">
            AccessHub accounts are managed by your organization administrator. Reach out to them
            to reset the password for <span className="font-semibold text-fg">{email}</span>.
          </p>
          <div className="mt-8">{backLink}</div>
        </div>
      ) : (
        <div key="form" className="animate-fadeInUp">
          <div className="mb-8">
            <h1 className="font-display text-[2rem] sm:text-3xl font-bold tracking-tight text-fg">Reset your password</h1>
            <p className="mt-2 text-sm text-fg-muted">
              Enter your email and we'll point you to the right place to regain access.
            </p>
          </div>

          <div className="mb-6 flex items-start gap-2.5 rounded-xl border border-brand-100 bg-brand-50/70 px-3.5 py-3 text-[0.9286rem] text-brand-800">
            <Info className="w-4 h-4 mt-0.5 shrink-0 text-brand-600" />
            Self-service reset isn't available yet — this confirms who to contact.
          </div>

          <form onSubmit={handleSubmit} className="space-y-5">
            <Input
              id="email"
              type="email"
              label="Work email"
              icon={Mail}
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              placeholder="you@company.com"
              required
              autoComplete="email"
              autoFocus
            />
            <Button type="submit" variant="primary" size="lg" fullWidth>
              Continue
            </Button>
          </form>

          <div className="mt-8 text-center">{backLink}</div>
        </div>
      )}
    </AuthShell>
  );
};

export default ForgotPassword;
