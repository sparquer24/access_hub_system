/**
 * Sign-in accounts: every login of this organization, with or without an
 * employee record. A super admin creates a new organization's first admin
 * login here, and admins set usernames, passwords and roles, and block or
 * restore sign-in. Passwords are never shown, except a newly generated
 * temporary one, once.
 */
import React, { useCallback, useEffect, useMemo, useState } from 'react';
import PropTypes from 'prop-types';
import { Modal, Switch } from 'antd';
import { KeyRound, UserPlus, Pencil, Copy, Check, Search, ShieldCheck, RefreshCw } from 'lucide-react';
import { organizationsService } from '../../../services/organizationsService';
import { useToast } from '../../../contexts/ToastContext';
import { useAuth } from '../../../contexts/AuthContext';
import { Button, Badge, EmptyState, Skeleton } from '../../ui';
import { ACCOUNT_ROLES, roleMeta } from '../accountRoles';
import { useHelpFocus } from '../../help/HelpContext';
import { HelpLink } from '../../help/HelpButton';

const EMPTY_FORM = { username: '', email: '', role: 'org_admin', login_enabled: true, passwordMode: 'generate', password: '' };

const formatDate = (iso) => (iso ? new Date(`${iso}${iso.endsWith('Z') ? '' : 'Z'}`).toLocaleString() : null);

/* Credentials shown once after a temporary password is created */
export const CredentialsView = ({ username, password, name, onDone }) => {
  const [copied, setCopied] = useState(false);
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(`Username: ${username}\nPassword: ${password}`);
      setCopied(true);
    } catch {
      setCopied(false);
    }
  };
  return (
    <div className="space-y-4">
      <p className="text-sm text-fg-muted">
        Share these details with {name || 'the account holder'}. The password is shown only once; create a new one if it is lost.
      </p>
      <div className="rounded-xl border border-line bg-surface-muted p-4 font-mono text-sm space-y-1">
        <div>Username: <span className="font-semibold text-fg">{username}</span></div>
        <div>Password: <span className="font-semibold text-fg">{password}</span></div>
      </div>
      <div className="flex gap-2 justify-end">
        <Button variant="secondary" icon={copied ? Check : Copy} iconPosition="left" onClick={copy}>{copied ? 'Copied' : 'Copy'}</Button>
        <Button onClick={onDone}>Done</Button>
      </div>
    </div>
  );
};

CredentialsView.propTypes = {
  username: PropTypes.string.isRequired,
  password: PropTypes.string.isRequired,
  name: PropTypes.string,
  onDone: PropTypes.func.isRequired,
};

/* Create or edit one account */
const AccountModal = ({ organizationId, account, open, isSelf, onClose, onSaved }) => {
  const { success, error: showError } = useToast();
  const isNew = !account;
  const [form, setForm] = useState(EMPTY_FORM);
  const [saving, setSaving] = useState(false);
  const [issued, setIssued] = useState(null); // { username, password }

  useEffect(() => {
    if (!open) return;
    setIssued(null);
    setForm(account
      ? { username: account.username, email: account.email, role: account.role || 'employee', login_enabled: account.login_enabled, passwordMode: 'keep', password: '' }
      : EMPTY_FORM);
  }, [open, account]);

  const set = (key) => (e) => setForm((f) => ({ ...f, [key]: e?.target ? e.target.value : e }));

  const save = async (e) => {
    e?.preventDefault();
    if (form.passwordMode === 'set' && form.password.length < 8) {
      showError('Password must be at least 8 characters');
      return;
    }
    setSaving(true);
    try {
      const body = { username: form.username.trim(), email: form.email.trim(), role: form.role, login_enabled: form.login_enabled };
      if (form.passwordMode === 'set') body.password = form.password;
      if (!isNew && form.passwordMode === 'generate') body.generate_password = true;
      const res = isNew
        ? await organizationsService.createAccount(organizationId, body)
        : await organizationsService.updateAccount(organizationId, account.id, body);
      const data = res.data || {};
      onSaved();
      if (data.temporary_password) {
        setIssued({ username: data.username, password: data.temporary_password });
        success(isNew ? 'Account created. Share the temporary password now; it is not shown again.' : 'New temporary password created.');
      } else {
        success(isNew ? 'Account created' : 'Account saved');
        onClose();
      }
    } catch (err) {
      showError(err.response?.data?.message || 'Could not save the account');
    } finally {
      setSaving(false);
    }
  };

  const hint = roleMeta(form.role).hint;
  const passwordOptions = isNew
    ? [{ value: 'generate', label: 'Create a temporary password' }, { value: 'set', label: 'Set a password now' }]
    : [{ value: 'keep', label: 'Keep current password' }, { value: 'generate', label: 'Create a temporary password' }, { value: 'set', label: 'Set a new password' }];

  return (
    <Modal
      open={open}
      onCancel={onClose}
      footer={null}
      destroyOnClose
      title={(
        <span className="inline-flex items-center gap-2">
          <KeyRound className="w-4 h-4 text-brand-600" />
          {isNew ? 'New sign-in account' : `Sign-in account · ${account.employee?.full_name || account.username}`}
          <HelpLink />
        </span>
      )}
    >
      {issued ? (
        <CredentialsView username={issued.username} password={issued.password} name={account?.employee?.full_name} onDone={onClose} />
      ) : (
        <form className="space-y-4" onSubmit={save}>
          <div>
            <label htmlFor="acct-username" className="ah-label">Username</label>
            <input id="acct-username" className="ah-input font-mono" value={form.username} onChange={set('username')} autoComplete="off" required minLength={3} maxLength={64} />
            <p className="ah-help">Letters, digits, dot, dash or underscore. People sign in with this or their email.</p>
          </div>
          <div>
            <label htmlFor="acct-email" className="ah-label">Email</label>
            <input id="acct-email" type="email" className="ah-input" value={form.email} onChange={set('email')} autoComplete="off" required />
          </div>
          <div>
            <label htmlFor="acct-role" className="ah-label">Role</label>
            <select id="acct-role" className="ah-input" value={form.role} onChange={set('role')} disabled={isSelf}>
              {ACCOUNT_ROLES.map((r) => <option key={r.value} value={r.value}>{r.label}</option>)}
            </select>
            <p className="ah-help">{isSelf ? 'You cannot change your own role.' : hint}</p>
          </div>
          <fieldset>
            <legend className="ah-label">Password</legend>
            <div className="ah-segmented" role="radiogroup" aria-label="Password">
              {passwordOptions.map((o) => (
                <button
                  key={o.value}
                  type="button"
                  role="radio"
                  aria-checked={form.passwordMode === o.value}
                  className={`ah-segment ${form.passwordMode === o.value ? 'ah-segment-active' : 'ah-segment-idle'}`}
                  onClick={() => setForm((f) => ({ ...f, passwordMode: o.value, password: '' }))}
                >
                  {o.label}
                </button>
              ))}
            </div>
            {form.passwordMode === 'set' && (
              <div className="mt-3">
                <label htmlFor="acct-password" className="sr-only">New password</label>
                <input id="acct-password" type="password" className="ah-input" value={form.password} onChange={set('password')} autoComplete="new-password" placeholder="At least 8 characters" minLength={8} />
              </div>
            )}
            {form.passwordMode === 'generate' && (
              <p className="ah-help">A 12-character password is shown once after saving, for you to pass on.</p>
            )}
          </fieldset>
          <label className="flex items-center justify-between gap-3 rounded-xl border border-line px-4 py-3">
            <span>
              <span className="block text-sm font-semibold text-fg">Can sign in</span>
              <span className="block text-xs text-fg-subtle">
                {isSelf ? 'You cannot block your own sign-in.' : 'Turn off to block sign-in without deleting anything'}
              </span>
            </span>
            <Switch checked={form.login_enabled} onChange={set('login_enabled')} disabled={isSelf} />
          </label>
          {account?.last_login && <p className="text-xs text-fg-subtle">Last signed in {formatDate(account.last_login)}</p>}
          <div className="flex justify-end gap-2 pt-2">
            <Button variant="secondary" onClick={onClose}>Cancel</Button>
            <Button type="submit" loading={saving}>{isNew ? 'Create account' : 'Save'}</Button>
          </div>
        </form>
      )}
    </Modal>
  );
};

AccountModal.propTypes = {
  organizationId: PropTypes.string.isRequired,
  account: PropTypes.object,
  open: PropTypes.bool.isRequired,
  isSelf: PropTypes.bool,
  onClose: PropTypes.func.isRequired,
  onSaved: PropTypes.func.isRequired,
};

const OrganizationAccounts = ({ organizationId, organization }) => {
  const { user } = useAuth();
  const { error: showError } = useToast();
  const [accounts, setAccounts] = useState([]);
  const [loading, setLoading] = useState(true);
  const [query, setQuery] = useState('');
  const [roleFilter, setRoleFilter] = useState('all');
  const [editing, setEditing] = useState(null); // account, 'new', or null
  useHelpFocus('accounts.editor', Boolean(editing), { editing: Boolean(editing) && editing !== 'new' });

  const load = useCallback(async () => {
    try {
      const res = await organizationsService.listAccounts(organizationId);
      setAccounts(res.data?.items || []);
    } catch (err) {
      showError(err.response?.data?.message || 'Could not load sign-in accounts');
    } finally {
      setLoading(false);
    }
  }, [organizationId]); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => { load(); }, [load]);

  const visible = useMemo(() => {
    const q = query.trim().toLowerCase();
    return accounts.filter((a) => (roleFilter === 'all' || a.role === roleFilter)
      && (!q || [a.username, a.email, a.employee?.full_name].some((v) => v && v.toLowerCase().includes(q))));
  }, [accounts, query, roleFilter]);

  const adminCount = accounts.filter((a) => a.role === 'org_admin' && a.login_enabled).length;
  const editingAccount = editing && editing !== 'new' ? editing : null;

  return (
    <div className="space-y-3 flex-1">
      <div className="ah-card overflow-visible">
        <div className="px-4 py-3.5 sm:px-5 sm:py-4 flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
          <div className="min-w-0">
            <div className="flex items-center gap-2.5">
              <span className="inline-flex h-9 w-9 items-center justify-center rounded-xl bg-brand-50 ring-1 ring-inset ring-brand-100">
                <KeyRound className="w-[18px] h-[18px] text-brand-700" />
              </span>
              <h2 className="font-display text-lg sm:text-xl font-bold tracking-tight text-fg">Sign-in accounts</h2>
            </div>
            <p className="mt-1 text-xs sm:text-sm text-ink-600">
              Who can sign in to {organization?.name || 'this organization'}, with which role. Create logins for admins, managers and gate staff here.
            </p>
          </div>
          <Button icon={UserPlus} iconPosition="left" onClick={() => setEditing('new')} data-help-target="accounts.add">Add account</Button>
        </div>
      </div>

      {!loading && accounts.length > 0 && adminCount === 0 && (
        <div className="ah-callout flex items-start gap-2 !text-amber-800 !bg-amber-50 !border-amber-200">
          <ShieldCheck className="w-4 h-4 mt-0.5 shrink-0" />
          <span>No one can administer this organization yet: there is no active organization admin. Add one, or give an existing account the admin role.</span>
        </div>
      )}

      <div className="ah-card">
        {loading ? (
          <div className="p-5 space-y-3">
            {[0, 1, 2].map((i) => <Skeleton key={i} className="h-12 w-full" />)}
          </div>
        ) : accounts.length === 0 ? (
          <EmptyState
            icon={KeyRound}
            title="No sign-in accounts yet"
            description="Nobody can sign in to this organization. Start by creating a login for its administrator."
            action={<Button icon={UserPlus} iconPosition="left" onClick={() => setEditing('new')}>Create admin login</Button>}
          />
        ) : (
          <>
            <div className="ah-card-header flex-wrap">
              <div className="relative flex-1 min-w-[200px] max-w-sm">
                <Search className="w-4 h-4 text-fg-subtle absolute left-3 top-1/2 -translate-y-1/2" aria-hidden="true" />
                <input className="ah-input !h-9 pl-9" placeholder="Search username, email or name" value={query} onChange={(e) => setQuery(e.target.value)} aria-label="Search accounts" />
              </div>
              <div className="flex items-center gap-2">
                <select className="ah-input !h-9 !w-auto" value={roleFilter} onChange={(e) => setRoleFilter(e.target.value)} aria-label="Filter by role">
                  <option value="all">All roles ({accounts.length})</option>
                  {ACCOUNT_ROLES.map((r) => {
                    const n = accounts.filter((a) => a.role === r.value).length;
                    return n ? <option key={r.value} value={r.value}>{r.label} ({n})</option> : null;
                  })}
                </select>
                <Button variant="ghost" size="sm" icon={RefreshCw} onClick={load} aria-label="Refresh" />
              </div>
            </div>
            <div className="overflow-x-auto">
              <table className="w-full text-sm">
                <thead>
                  <tr className="text-left text-xs font-semibold text-fg-subtle border-b border-line">
                    <th className="px-5 py-2.5">Account</th>
                    <th className="px-3 py-2.5">Role</th>
                    <th className="px-3 py-2.5">Employee</th>
                    <th className="px-3 py-2.5">Status</th>
                    <th className="px-3 py-2.5">Last sign-in</th>
                    <th className="px-5 py-2.5 text-right"><span className="sr-only">Actions</span></th>
                  </tr>
                </thead>
                <tbody>
                  {visible.map((a) => {
                    const role = roleMeta(a.role);
                    const self = String(a.id) === String(user?.id);
                    return (
                      <tr key={a.id} className="border-b border-line last:border-0 hover:bg-surface-muted/60">
                        <td className="px-5 py-3">
                          <div className="font-mono font-semibold text-fg">{a.username}{self && <span className="ml-2 font-sans text-xs font-medium text-fg-subtle">(you)</span>}</div>
                          <div className="text-xs text-fg-subtle">{a.email}</div>
                        </td>
                        <td className="px-3 py-3 whitespace-nowrap"><Badge tone={role.tone}>{role.label}</Badge></td>
                        <td className="px-3 py-3 text-fg-muted">{a.employee ? a.employee.full_name : <span className="text-fg-subtle">None</span>}</td>
                        <td className="px-3 py-3 whitespace-nowrap">
                          {a.login_enabled ? <Badge tone="success" dot>Can sign in</Badge> : <Badge tone="danger" dot>Blocked</Badge>}
                        </td>
                        <td className="px-3 py-3 text-xs text-fg-muted whitespace-nowrap">{formatDate(a.last_login) || 'Never'}</td>
                        <td className="px-5 py-3 text-right">
                          <Button variant="secondary" size="sm" icon={Pencil} iconPosition="left" onClick={() => setEditing(a)}>Manage</Button>
                        </td>
                      </tr>
                    );
                  })}
                  {visible.length === 0 && (
                    <tr><td colSpan={6} className="px-5 py-8 text-center text-sm text-fg-subtle">No accounts match.</td></tr>
                  )}
                </tbody>
              </table>
            </div>
          </>
        )}
      </div>

      <AccountModal
        organizationId={organizationId}
        account={editingAccount}
        open={Boolean(editing)}
        isSelf={Boolean(editingAccount) && String(editingAccount.id) === String(user?.id)}
        onClose={() => setEditing(null)}
        onSaved={load}
      />
    </div>
  );
};

OrganizationAccounts.propTypes = {
  organizationId: PropTypes.string.isRequired,
  organization: PropTypes.object,
};

export default OrganizationAccounts;
