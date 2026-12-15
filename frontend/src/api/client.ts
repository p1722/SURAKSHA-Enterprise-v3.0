const API_BASE = '/api/v1';

const STORAGE_ACCESS = 'suraksha_access_token';
const STORAGE_REFRESH = 'suraksha_refresh_token';

export function getStoredTokens() {
  return {
    accessToken: sessionStorage.getItem(STORAGE_ACCESS),
    refreshToken: sessionStorage.getItem(STORAGE_REFRESH),
  };
}

export function setStoredTokens(access: string | null, refresh: string | null) {
  if (access) sessionStorage.setItem(STORAGE_ACCESS, access);
  else sessionStorage.removeItem(STORAGE_ACCESS);
  if (refresh) sessionStorage.setItem(STORAGE_REFRESH, refresh);
  else sessionStorage.removeItem(STORAGE_REFRESH);
}

let refreshPromise: Promise<string | null> | null = null;

async function tryRefreshToken(): Promise<string | null> {
  const { refreshToken } = getStoredTokens();
  if (!refreshToken) return null;
  if (!refreshPromise) {
    refreshPromise = (async () => {
      try {
        const res = await fetch(`${API_BASE}/auth/refresh`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ refresh_token: refreshToken }),
        });
        if (!res.ok) {
          setStoredTokens(null, null);
          return null;
        }
        const data = await res.json();
        setStoredTokens(data.access_token, data.refresh_token);
        return data.access_token as string;
      } catch {
        setStoredTokens(null, null);
        return null;
      } finally {
        refreshPromise = null;
      }
    })();
  }
  return refreshPromise;
}

export async function apiFetch<T = unknown>(path: string, init: RequestInit = {}, retry = true): Promise<T> {
  const { accessToken } = getStoredTokens();
  const headers = new Headers(init.headers || {});
  if (!headers.has('Content-Type') && init.body) {
    headers.set('Content-Type', 'application/json');
  }
  if (accessToken) {
    headers.set('Authorization', `Bearer ${accessToken}`);
  }

  const res = await fetch(`${API_BASE}${path}`, { ...init, headers });
  if (res.status === 401 && retry && !path.startsWith('/auth/login') && !path.startsWith('/auth/register')) {
    const renewed = await tryRefreshToken();
    if (renewed) {
      return apiFetch<T>(path, init, false);
    }
  }

  const text = await res.text();
  let data: unknown = null;
  try {
    data = text ? JSON.parse(text) : null;
  } catch {
    data = text;
  }

  if (!res.ok) {
    let detail =
      (data && typeof data === 'object' && 'detail' in data ? String((data as { detail: unknown }).detail) : '') ||
      `HTTP ${res.status}`;
    if (data && typeof data === 'object' && 'errors' in data && Array.isArray((data as { errors: unknown[] }).errors)) {
      const errs = (data as { errors: Array<{ loc?: unknown[]; msg?: string }> }).errors;
      if (errs.length > 0 && detail === 'Validation error') {
        detail = errs
          .map((e) => `${(e.loc || []).filter((x) => x !== 'body').join('.')}: ${e.msg || 'invalid'}`)
          .join('; ');
      }
    }
    throw new Error(detail);
  }
  return data as T;
}

export async function downloadProtectedFile(path: string, filename: string) {
  const { accessToken } = getStoredTokens();
  const headers = new Headers();
  if (accessToken) headers.set('Authorization', `Bearer ${accessToken}`);
  const res = await fetch(`${API_BASE}${path}`, { headers });
  if (!res.ok) throw new Error(`Export failed (${res.status})`);
  const blob = await res.blob();
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = filename;
  a.click();
  URL.revokeObjectURL(url);
}
