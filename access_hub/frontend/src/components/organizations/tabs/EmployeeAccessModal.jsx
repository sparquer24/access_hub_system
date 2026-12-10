/**
 * Sign-in access for one employee: username, email, role, enabled, and a
 * one-time temporary password, so an employee created in the app can sign in.
 */
import React, { useEffect, useState } from 'react';
import { Modal, Switch } from 'antd';
import { KeyRound, Copy, Check } from 'lucide-react';
import { employeesService } from '../../../services/organizationsService';
import { useToast } from '../../../contexts/ToastContext';
import { Button } from '../../ui';
import { ACCOUNT_ROLES } from '../accountRoles';

// Least access first, as before
const ROLES = [...ACCOUNT_ROLES].reverse();

const EmployeeAccessModal = ({ employee, onClose, onSaved }) => {
  const { success, error: showError } = useToast();
  const account = employee?.user || {};
  const [form, setForm] = useState({});
  const [saving, setSaving] = useState(false);
  const [tempPassword, setTempPassword] = useState(null);
  const [copied, setCopied] = useState(false);

  useEffect(() => {
    if (!employee) return;
    setForm({
      username: account.username || '',
      email: account.email || '',
      role: account.role || 'employee',
      login_enabled: account.login_enabled !== false,
    });
    setTempPassword(null);
    setCopied(false);
  }, [employee]); // eslint-disable-line react-hooks/exhaustive-deps

  const save = async (generatePassword = false) => {
    setSaving(true);
    try {
      const body = { ...form };
      if (generatePassword) body.generate_password = true;
      const res = await employeesService.updateAccount(employee.id, body);
      const data = res.data || {};
      if (data.temporary_password) {
        setTempPassword(data.temporary_password);
        success('Temporary password created. Share it with the employee now; it is not shown again.');
      } else {
        success('Sign-in access saved');
        onClose();
      }
      onSaved();
    } catch (err) {
      showError(err.response?.data?.message || 'Could not update sign-in access');
    } finally {
      setSaving(false);
    }
  };

  const copy = async () => {
    try {
      await navigator.clipboard.writeText(`Username: ${form.username}\nPassword: ${tempPassword}`);
      setCopied(true);
    } catch {
      setCopied(false);
    }
  };

  const set = (key) => (e) => setForm((f) => ({ ...f, [key]: e?.target ? e.target.value : e }));
  const roleHint = ROLES.find((r) => r.value === form.role)?.hint;

  return (
    <Modal
      open={Boolean(employee)}
      onCancel={onClose}
      footer={null}
      destroyOnClose
      title={<span className="inline-flex items-center gap-2"><KeyRound className="w-4 h-4 text-brand-600" /> Sign-in access · {employee?.full_name}</span>}
    >
      {tempPassword ? (
        <div className="space-y-4">
          <p className="text-sm text-fg-muted">
            Share these details with {employee?.full_name}. The password is shown only once; generate a new one if it is lost.
          </p>
          <div className="rounded-xl border border-line bg-surface-muted p-4 font-mono text-sm space-y-1">
            <div>Username: <span className="font-semibold text-fg">{form.username}</span></div>
            <div>Password: <span className="font-semibold text-fg">{tempPassword}</span></div>
          </div>
          <div className="flex gap-2 justify-end">
            <Button variant="secondary" icon={copied ? Check : Copy} iconPosition="left" onClick={copy}>{copied ? 'Copied' : 'Copy'}</Button>
            <Button onClick={onClose}>Done</Button>
          </div>
        </div>
      ) : (
        <div className="space-y-4">
          <div>
            <label htmlFor="acc-username" className="ah-label">Username</label>
            <input id="acc-username" className="ah-input font-mono" value={form.username || ''} onChange={set('username')} autoComplete="off" />
            <p className="ah-help">Letters, digits, dot, dash or underscore. Employees sign in with this or their email.</p>
          </div>
          <div>
            <label htmlFor="acc-email" className="ah-label">Email</label>
            <input id="acc-email" type="email" className="ah-input" value={form.email || ''} onChange={set('email')} autoComplete="off" />
          </div>
          <div>
            <label htmlFor="acc-role" className="ah-label">Role</label>
            <select id="acc-role" className="ah-input" value={form.role || 'employee'} onChange={set('role')}>
              {ROLES.map((r) => <option key={r.value} value={r.value}>{r.label}</option>)}
            </select>
            {roleHint && <p className="ah-help">{roleHint}</p>}
          </div>
          <label className="flex items-center justify-between gap-3 rounded-xl border border-line px-4 py-3">
            <span>
              <span className="block text-sm font-semibold text-fg">Can sign in</span>
              <span className="block text-xs text-fg-subtle">Turn off to block sign-in without deleting the employee</span>
            </span>
            <Switch checked={form.login_enabled !== false} onChange={set('login_enabled')} />
          </label>
          {account.last_login && (
            <p className="text-xs text-fg-subtle">Last signed in {new Date(`${account.last_login}Z`).toLocaleString()}</p>
          )}
          <div className="flex flex-wrap gap-2 justify-end pt-2">
            <Button variant="secondary" icon={KeyRound} iconPosition="left" loading={saving} onClick={() => save(true)}>
              Save and create temporary password
            </Button>
            <Button loading={saving} onClick={() => save(false)}>Save</Button>
          </div>
        </div>
      )}
    </Modal>
  );
};

export default EmployeeAccessModal;
