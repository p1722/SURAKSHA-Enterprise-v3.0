import React from 'react';
import '@testing-library/jest-dom/vitest';
import { describe, expect, it, vi } from 'vitest';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { AuthProvider } from '../context/AuthContext';
import { AuthPage } from '../pages/AuthPage';
import { RecoveryPage } from '../pages/RecoveryPage';
import { InventoryPage } from '../pages/InventoryPage';
import { ProvenanceBadge, StatusBadge } from '../components/Badges';
import { apiFetch, setStoredTokens } from '../api/client';

function renderWithProviders(ui: React.ReactNode) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={qc}>
      <AuthProvider>{ui}</AuthProvider>
    </QueryClientProvider>,
  );
}

describe('SURAKSHA Enterprise UI Components', () => {
  it('renders StatusBadge and ProvenanceBadge accurately', () => {
    render(
      <div>
        <StatusBadge status="healthy" />
        <ProvenanceBadge isSimulated={true} />
        <ProvenanceBadge isSimulated={false} />
      </div>,
    );
    expect(screen.getByText('healthy')).toBeInTheDocument();
    expect(screen.getByText('SIMULATED')).toBeInTheDocument();
    expect(screen.getByText('LIVE PROBE')).toBeInTheDocument();
  });

  it('toggles between Sign In and Create Organization tabs', async () => {
    setStoredTokens(null, null);
    vi.stubGlobal(
      'fetch',
      vi.fn(async () => new Response(JSON.stringify({ detail: 'Unauthorized' }), { status: 401 })),
    );
    render(
      <AuthProvider>
        <AuthPage />
      </AuthProvider>,
    );
    expect(screen.getAllByText('Sign In').length).toBe(2);
    fireEvent.click(screen.getByText('Create Organization'));
    await waitFor(() => {
      expect(screen.getByPlaceholderText('Acme Resilience Corp')).toBeInTheDocument();
    });
  });

  it('transitions AuthPage to 6-digit TOTP MFA step when login returns mfa_required', async () => {
    setStoredTokens(null, null);
    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input);
      if (url.includes('/auth/login')) {
        return new Response(JSON.stringify({ mfa_required: true, mfa_challenge_token: 'chal-123' }), { status: 200 });
      }
      return new Response(JSON.stringify({ detail: 'Unauthorized' }), { status: 401 });
    });
    vi.stubGlobal('fetch', fetchMock);

    render(
      <AuthProvider>
        <AuthPage />
      </AuthProvider>,
    );
    fireEvent.change(screen.getByPlaceholderText('sre@company.com'), { target: { value: 'ops@org.com' } });
    fireEvent.change(screen.getByPlaceholderText('••••••••'), { target: { value: 'Pass1234!' } });
    fireEvent.click(screen.getAllByText('Sign In')[1]);

    await waitFor(() => {
      expect(screen.getByPlaceholderText('123456')).toBeInTheDocument();
    });
  });

  it('extracts field-level 422 validation errors in apiFetch', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn(
        async () =>
          new Response(
            JSON.stringify({
              detail: 'Validation error',
              errors: [{ loc: ['body', 'password'], msg: 'String should have at least 8 characters' }],
            }),
            { status: 422 },
          ),
      ),
    );
    await expect(apiFetch('/auth/register', { method: 'POST', body: '{}' })).rejects.toThrow(
      'password: String should have at least 8 characters',
    );
  });

  it('renders RecoveryPage two-person approval workflow and displays self-approval rejection', async () => {
    setStoredTokens('tok', 'ref');
    vi.stubGlobal(
      'fetch',
      vi.fn(async (input: RequestInfo | URL) => {
        const url = String(input);
        if (url.includes('/auth/me')) {
          return new Response(
            JSON.stringify({ user_id: 'u1', email: 'req@org.com', role: 'org_admin', permissions: ['*'], organization: null }),
            { status: 200 },
          );
        }
        if (url.includes('/services')) {
          return new Response(JSON.stringify([{ slug: 'db', name: 'Primary DB', status: 'down', standby_service_id: 'standby' }]), { status: 200 });
        }
        if (url.includes('/policies')) return new Response(JSON.stringify([]), { status: 200 });
        if (url.includes('/incidents')) return new Response(JSON.stringify([]), { status: 200 });
        if (url.includes('/recovery-runs')) {
          return new Response(
            JSON.stringify([
              {
                id: 'run-1',
                service_slug: 'db',
                mode: 'failover',
                status: 'pending_approval',
                verification_status: 'pending',
                fencing_token: 'fence-1-abc',
                requested_by: 'req@org.com',
                approved_by: null,
                pre_recovery_state: {},
                created_at: new Date().toISOString(),
              },
            ]),
            { status: 200 },
          );
        }
        if (url.includes('/recovery/runs/run-1/approve')) {
          return new Response(JSON.stringify({ detail: 'Self-approval is forbidden: approver must be a different user' }), { status: 403 });
        }
        return new Response(JSON.stringify({}), { status: 200 });
      }),
    );

    renderWithProviders(<RecoveryPage />);
    await waitFor(() => {
      expect(screen.getByText('Approve (2nd Operator)')).toBeInTheDocument();
    });
    fireEvent.click(screen.getByText('Approve (2nd Operator)'));
    await waitFor(() => {
      expect(screen.getByText(/Self-approval is forbidden/i)).toBeInTheDocument();
    });
  });

  it('renders InventoryPage with SIMULATED vs LIVE PROBE badges and standby links', async () => {
    setStoredTokens('tok', 'ref');
    vi.stubGlobal(
      'fetch',
      vi.fn(async (input: RequestInfo | URL) => {
        const url = String(input);
        if (url.includes('/auth/me')) {
          return new Response(
            JSON.stringify({ user_id: 'u1', email: 'ops@org.com', role: 'org_admin', permissions: ['*'], organization: null }),
            { status: 200 },
          );
        }
        if (url.includes('/services')) {
          return new Response(
            JSON.stringify([
              { id: 'db', slug: 'db', name: 'Primary DB', provider: 'simulated-local', kind: 'database', environment: 'staging', criticality: 'critical', status: 'healthy', is_simulated: true, depends_on: [], standby_service_id: 'standby' },
              { id: 'live', slug: 'live', name: 'Live API', provider: 'live-http', kind: 'api', environment: 'production', criticality: 'high', status: 'healthy', is_simulated: false, depends_on: ['db'], standby_service_id: null },
            ]),
            { status: 200 },
          );
        }
        if (url.includes('/discovery/integrations')) {
          return new Response(JSON.stringify({ integrations: [], adapter_diagnostics: {} }), { status: 200 });
        }
        return new Response(JSON.stringify({}), { status: 200 });
      }),
    );

    renderWithProviders(<InventoryPage />);
    await waitFor(() => {
      expect(screen.getByText('Primary DB')).toBeInTheDocument();
      expect(screen.getByText('Live API')).toBeInTheDocument();
      expect(screen.getByText('SIMULATED')).toBeInTheDocument();
      expect(screen.getByText('LIVE PROBE')).toBeInTheDocument();
      expect(screen.getByText(/standby: standby/)).toBeInTheDocument();
    });
  });
});
