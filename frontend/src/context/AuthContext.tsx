import React, { createContext, useContext, useEffect, useState } from 'react';
import { apiFetch, getStoredTokens, setStoredTokens } from '../api/client';

export interface UserSession {
  user_id: string | null;
  email: string;
  role: string;
  mfa_enabled?: boolean;
  permissions: string[];
  organization: { id: string; name: string; slug: string; tier: string } | null;
}

interface AuthContextValue {
  session: UserSession | null;
  loading: boolean;
  darkMode: boolean;
  toggleTheme: () => void;
  login: (email: string, password: string) => Promise<{ mfaRequired: boolean; challengeToken?: string }>;
  verifyMfa: (challengeToken: string, code: string) => Promise<void>;
  registerOrg: (payload: { organization_name: string; full_name: string; email: string; password: string; seed_demo: boolean }) => Promise<void>;
  logout: () => Promise<void>;
  refreshSession: () => Promise<void>;
  hasPermission: (perm: string) => boolean;
}

const AuthContext = createContext<AuthContextValue | undefined>(undefined);

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const [session, setSession] = useState<UserSession | null>(null);
  const [loading, setLoading] = useState(true);
  const [darkMode, setDarkMode] = useState(() => localStorage.getItem('suraksha_theme') !== 'light');

  useEffect(() => {
    const root = document.documentElement;
    if (darkMode) root.classList.add('dark');
    else root.classList.remove('dark');
    localStorage.setItem('suraksha_theme', darkMode ? 'dark' : 'light');
  }, [darkMode]);

  const loadMe = async () => {
    try {
      const me = await apiFetch<UserSession>('/auth/me');
      setSession(me);
    } catch {
      setSession(null);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    const { accessToken } = getStoredTokens();
    if (!accessToken) {
      loadMe();
    } else {
      loadMe();
    }
  }, []);

  const login = async (email: string, password: string) => {
    const data = await apiFetch<{
      mfa_required?: boolean;
      mfa_challenge_token?: string;
      access_token?: string;
      refresh_token?: string;
    }>('/auth/login', {
      method: 'POST',
      body: JSON.stringify({ email, password }),
    });
    if (data.mfa_required && data.mfa_challenge_token) {
      return { mfaRequired: true, challengeToken: data.mfa_challenge_token };
    }
    setStoredTokens(data.access_token || null, data.refresh_token || null);
    await loadMe();
    return { mfaRequired: false };
  };

  const verifyMfa = async (challengeToken: string, code: string) => {
    const data = await apiFetch<{ access_token: string; refresh_token: string }>('/auth/mfa/verify', {
      method: 'POST',
      body: JSON.stringify({ mfa_challenge_token: challengeToken, code }),
    });
    setStoredTokens(data.access_token, data.refresh_token);
    await loadMe();
  };

  const registerOrg = async (payload: { organization_name: string; full_name: string; email: string; password: string; seed_demo: boolean }) => {
    const data = await apiFetch<{ access_token: string; refresh_token: string }>('/auth/register', {
      method: 'POST',
      body: JSON.stringify(payload),
    });
    setStoredTokens(data.access_token, data.refresh_token);
    await loadMe();
  };

  const logout = async () => {
    const { refreshToken } = getStoredTokens();
    if (refreshToken) {
      try {
        await apiFetch('/auth/logout', { method: 'POST', body: JSON.stringify({ refresh_token: refreshToken }) });
      } catch {
        // ignore logout network errors
      }
    }
    setStoredTokens(null, null);
    setSession(null);
  };

  const hasPermission = (perm: string) => {
    if (!session) return false;
    return session.permissions.includes('*') || session.permissions.includes(perm);
  };

  return (
    <AuthContext.Provider
      value={{
        session,
        loading,
        darkMode,
        toggleTheme: () => setDarkMode((d) => !d),
        login,
        verifyMfa,
        registerOrg,
        logout,
        refreshSession: loadMe,
        hasPermission,
      }}
    >
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth() {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error('useAuth must be used inside AuthProvider');
  return ctx;
}
