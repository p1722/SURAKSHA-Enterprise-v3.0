import React from 'react';
import '@testing-library/jest-dom/vitest';
import { describe, expect, it, vi } from 'vitest';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { AuthProvider } from '../context/AuthContext';
import { AuthPage } from '../pages/AuthPage';
import { ProvenanceBadge, StatusBadge } from '../components/Badges';
import { apiFetch } from '../api/client';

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
});
