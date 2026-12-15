import React, { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { apiFetch } from '../api/client';
import { Panel, StatusBadge } from '../components/Badges';
import { useAuth } from '../context/AuthContext';

const ROLES = ['org_admin', 'infra_admin', 'sre_engineer', 'security_analyst', 'auditor', 'read_only'];

export function IamPage() {
  const { session, hasPermission, refreshSession } = useAuth();
  const queryClient = useQueryClient();
  const [userForm, setUserForm] = useState({ email: '', full_name: '', password: '', role: 'sre_engineer' });
  const [keyForm, setKeyForm] = useState({ name: 'CI Automation Key', role: 'sre_engineer' });
  const [newSecret, setNewSecret] = useState('');
  const [mfaSetupData, setMfaSetupData] = useState<{ secret: string; otpauth_uri: string } | null>(null);
  const [mfaCode, setMfaCode] = useState('');
  const [ssoForm, setSsoForm] = useState({ provider_name: 'entra_id', issuer_url: '', client_id: '', default_role: 'read_only', enabled: false });
  const [iamMsg, setIamMsg] = useState('');

  const usersQ = useQuery({
    queryKey: ['iam-users'],
    queryFn: () => apiFetch<Array<Record<string, unknown>>>('/iam/users'),
    enabled: hasPermission('iam:manage'),
  });
  const keysQ = useQuery({
    queryKey: ['iam-keys'],
    queryFn: () => apiFetch<Array<Record<string, unknown>>>('/iam/api-keys'),
    enabled: hasPermission('iam:manage'),
  });

  const addUserMut = useMutation({
    mutationFn: () => apiFetch('/iam/users', { method: 'POST', body: JSON.stringify(userForm) }),
    onSuccess: () => {
      setUserForm({ email: '', full_name: '', password: '', role: 'sre_engineer' });
      queryClient.invalidateQueries({ queryKey: ['iam-users'] });
    },
  });

  const addKeyMut = useMutation({
    mutationFn: () => apiFetch<{ secret: string }>('/iam/api-keys', { method: 'POST', body: JSON.stringify(keyForm) }),
    onSuccess: (res) => {
      setNewSecret(res.secret);
      queryClient.invalidateQueries({ queryKey: ['iam-keys'] });
    },
  });

  const ssoQ = useQuery({
    queryKey: ['sso-config'],
    queryFn: () => apiFetch<Record<string, unknown>>('/auth/sso/config'),
    enabled: hasPermission('iam:manage'),
  });

  const mfaSetupMut = useMutation({
    mutationFn: () => apiFetch<{ secret: string; otpauth_uri: string }>('/auth/mfa/setup', { method: 'POST' }),
    onSuccess: (res) => setMfaSetupData(res),
  });

  const mfaEnableMut = useMutation({
    mutationFn: () => apiFetch('/auth/mfa/enable', { method: 'POST', body: JSON.stringify({ code: mfaCode }) }),
    onSuccess: async () => {
      setIamMsg('TOTP MFA enabled on your account.');
      setMfaSetupData(null);
      setMfaCode('');
      await refreshSession();
    },
    onError: (e: Error) => setIamMsg(e.message),
  });

  const mfaDisableMut = useMutation({
    mutationFn: () => apiFetch('/auth/mfa/disable', { method: 'POST', body: JSON.stringify({ code: mfaCode }) }),
    onSuccess: async () => {
      setIamMsg('TOTP MFA disabled.');
      setMfaCode('');
      await refreshSession();
    },
    onError: (e: Error) => setIamMsg(e.message),
  });

  const ssoMut = useMutation({
    mutationFn: () => apiFetch('/auth/sso/config', { method: 'PUT', body: JSON.stringify(ssoForm) }),
    onSuccess: () => {
      setIamMsg('Enterprise OIDC/SSO configuration saved.');
      queryClient.invalidateQueries({ queryKey: ['sso-config'] });
    },
    onError: (e: Error) => setIamMsg(e.message),
  });

  if (!hasPermission('iam:manage')) {
    return (
      <Panel title="Organization & IAM">
        <p className="text-xs text-slate-500">Your current RBAC role does not grant `iam:manage` permissions.</p>
      </Panel>
    );
  }

  return (
    <div className="space-y-6">
      {iamMsg && <div className="rounded-xl border border-blue-500/30 bg-blue-500/10 p-3 text-xs">{iamMsg}</div>}
      {newSecret && (
        <div className="rounded-xl border border-emerald-500/30 bg-emerald-500/10 p-4 text-xs">
          New API Key (copy now; shown once): <span className="font-mono font-bold select-all">{newSecret}</span>
        </div>
      )}

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        <Panel title="Organization Users & RBAC">
          <div className="divide-y divide-slate-200 dark:divide-slate-800 mb-4">
            {(usersQ.data || []).map((u) => (
              <div key={String(u.id)} className="py-2.5 flex items-center justify-between text-xs">
                <div>
                  <div className="font-semibold">{String(u.full_name)}</div>
                  <div className="text-slate-500">{String(u.email)}</div>
                </div>
                <StatusBadge status={String(u.role)} />
              </div>
            ))}
          </div>
          <form
            onSubmit={(e) => {
              e.preventDefault();
              addUserMut.mutate();
            }}
            className="space-y-2.5 text-xs pt-3 border-t border-slate-200 dark:border-slate-800"
          >
            <input
              required
              type="email"
              placeholder="User email"
              value={userForm.email}
              onChange={(e) => setUserForm({ ...userForm, email: e.target.value })}
              className="w-full rounded-xl border border-slate-300 dark:border-slate-700 bg-transparent px-3 py-2"
            />
            <input
              required
              placeholder="Full name"
              value={userForm.full_name}
              onChange={(e) => setUserForm({ ...userForm, full_name: e.target.value })}
              className="w-full rounded-xl border border-slate-300 dark:border-slate-700 bg-transparent px-3 py-2"
            />
            <div className="grid grid-cols-2 gap-2">
              <input
                required
                type="password"
                minLength={8}
                placeholder="Temp password"
                value={userForm.password}
                onChange={(e) => setUserForm({ ...userForm, password: e.target.value })}
                className="rounded-xl border border-slate-300 dark:border-slate-700 bg-transparent px-3 py-2"
              />
              <select
                value={userForm.role}
                onChange={(e) => setUserForm({ ...userForm, role: e.target.value })}
                className="rounded-xl border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-900 px-3 py-2"
              >
                {ROLES.map((r) => (
                  <option key={r} value={r}>
                    {r}
                  </option>
                ))}
              </select>
            </div>
            <button type="submit" className="w-full py-2 rounded-xl bg-blue-600 text-white font-semibold">
              Add Organization Member
            </button>
          </form>
        </Panel>

        <Panel title="Scoped Organization API Keys">
          <div className="divide-y divide-slate-200 dark:divide-slate-800 mb-4">
            {(keysQ.data || []).map((k) => (
              <div key={String(k.id)} className="py-2.5 flex items-center justify-between text-xs">
                <div>
                  <div className="font-semibold">{String(k.name)}</div>
                  <div className="font-mono text-slate-400">{String(k.key_prefix)}... · {String(k.role)}</div>
                </div>
                <StatusBadge status={k.is_active ? 'ready' : 'revoked'} />
              </div>
            ))}
          </div>
          <form
            onSubmit={(e) => {
              e.preventDefault();
              addKeyMut.mutate();
            }}
            className="space-y-2.5 text-xs pt-3 border-t border-slate-200 dark:border-slate-800"
          >
            <input
              required
              placeholder="API Key Name"
              value={keyForm.name}
              onChange={(e) => setKeyForm({ ...keyForm, name: e.target.value })}
              className="w-full rounded-xl border border-slate-300 dark:border-slate-700 bg-transparent px-3 py-2"
            />
            <select
              value={keyForm.role}
              onChange={(e) => setKeyForm({ ...keyForm, role: e.target.value })}
              className="w-full rounded-xl border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-900 px-3 py-2"
            >
              {ROLES.map((r) => (
                <option key={r} value={r}>
                  {r}
                </option>
              ))}
            </select>
            <button type="submit" className="w-full py-2 rounded-xl bg-emerald-600 text-white font-semibold">
              Generate Scoped API Key
            </button>
          </form>
        </Panel>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        <Panel title="Multi-Factor Authentication (TOTP MFA)" subtitle={`Status: ${session?.mfa_enabled ? 'ENABLED' : 'NOT ENABLED'}`}>
          {session?.mfa_enabled ? (
            <div className="space-y-3 text-xs">
              <div className="text-emerald-500 font-semibold">TOTP MFA is active on {session.email}.</div>
              <div className="flex gap-2">
                <input
                  placeholder="6-digit code to disable"
                  value={mfaCode}
                  onChange={(e) => setMfaCode(e.target.value)}
                  className="rounded-xl border border-slate-300 dark:border-slate-700 bg-transparent px-3 py-2"
                />
                <button onClick={() => mfaDisableMut.mutate()} className="px-4 py-2 rounded-xl bg-rose-600 text-white font-semibold">
                  Disable MFA
                </button>
              </div>
            </div>
          ) : (
            <div className="space-y-3 text-xs">
              {!mfaSetupData ? (
                <button onClick={() => mfaSetupMut.mutate()} className="px-4 py-2 rounded-xl bg-blue-600 text-white font-semibold">
                  Setup Authenticator (TOTP)
                </button>
              ) : (
                <div className="space-y-2.5">
                  <div>
                    Add this secret in Google Authenticator / Authy: <span className="font-mono font-bold select-all">{mfaSetupData.secret}</span>
                  </div>
                  <div className="font-mono text-[10px] break-all bg-slate-100 dark:bg-slate-900 p-2 rounded-lg">{mfaSetupData.otpauth_uri}</div>
                  <div className="flex gap-2">
                    <input
                      placeholder="Enter 6-digit code"
                      value={mfaCode}
                      onChange={(e) => setMfaCode(e.target.value)}
                      className="rounded-xl border border-slate-300 dark:border-slate-700 bg-transparent px-3 py-2"
                    />
                    <button onClick={() => mfaEnableMut.mutate()} className="px-4 py-2 rounded-xl bg-emerald-600 text-white font-semibold">
                      Verify & Enable
                    </button>
                  </div>
                </div>
              )}
            </div>
          )}
        </Panel>

        <Panel
          title="Enterprise OIDC / SSO Federation"
          subtitle={`Current: ${ssoQ.data?.enabled ? `${String(ssoQ.data.provider_name)} (${String(ssoQ.data.issuer_url)})` : 'Not configured'}`}
        >
          <form
            onSubmit={(e) => {
              e.preventDefault();
              ssoMut.mutate();
            }}
            className="space-y-2.5 text-xs"
          >
            <div className="grid grid-cols-2 gap-2">
              <select
                value={ssoForm.provider_name}
                onChange={(e) => setSsoForm({ ...ssoForm, provider_name: e.target.value })}
                className="rounded-xl border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-900 px-3 py-2"
              >
                <option value="entra_id">Microsoft Entra ID</option>
                <option value="okta">Okta OIDC</option>
                <option value="google_workspace">Google Workspace</option>
                <option value="oidc">Generic OIDC</option>
              </select>
              <select
                value={ssoForm.default_role}
                onChange={(e) => setSsoForm({ ...ssoForm, default_role: e.target.value })}
                className="rounded-xl border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-900 px-3 py-2"
              >
                {ROLES.map((r) => (
                  <option key={r} value={r}>
                    {r}
                  </option>
                ))}
              </select>
            </div>
            <input
              required
              placeholder="OIDC Issuer URL (e.g. https://login.microsoftonline.com/<tenant>/v2.0)"
              value={ssoForm.issuer_url}
              onChange={(e) => setSsoForm({ ...ssoForm, issuer_url: e.target.value })}
              className="w-full rounded-xl border border-slate-300 dark:border-slate-700 bg-transparent px-3 py-2"
            />
            <input
              required
              placeholder="OIDC Client ID"
              value={ssoForm.client_id}
              onChange={(e) => setSsoForm({ ...ssoForm, client_id: e.target.value })}
              className="w-full rounded-xl border border-slate-300 dark:border-slate-700 bg-transparent px-3 py-2"
            />
            <label className="flex items-center gap-2">
              <input type="checkbox" checked={ssoForm.enabled} onChange={(e) => setSsoForm({ ...ssoForm, enabled: e.target.checked })} />
              Enable OIDC SSO for organization
            </label>
            <button type="submit" className="w-full py-2 rounded-xl bg-blue-600 text-white font-semibold">
              Save OIDC SSO Configuration
            </button>
          </form>
        </Panel>
      </div>
    </div>
  );
}
