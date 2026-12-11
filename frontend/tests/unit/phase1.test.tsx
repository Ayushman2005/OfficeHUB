import { describe, expect, it } from 'vitest';
import { fireEvent, render, screen } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { formatBytes, formatDurationMs, fuzzyScore } from '@/utils/format';
import { ErrorBoundary } from '@/components/ErrorBoundary';
import { OfficeHubLogo } from '@/components/OfficeHubLogo';
import { AuthPage } from '@/pages/AuthPage';

describe('Phase 1 utilities and components', () => {
  it('formats byte sizes and durations accurately', () => {
    expect(formatBytes(0)).toBe('0 B');
    expect(formatBytes(1024)).toBe('1.0 KB');
    expect(formatBytes(5 * 1024 * 1024)).toBe('5.0 MB');
    expect(formatDurationMs(450)).toBe('450 ms');
    expect(formatDurationMs(2450)).toBe('2.45 s');
  });

  it('scores fuzzy search matches correctly', () => {
    expect(fuzzyScore('merge', 'Merge PDF')).toBeGreaterThan(0);
    expect(fuzzyScore('xyzq', 'Merge PDF')).toBe(0);
  });

  it('renders AuthPage login and register views with Firebase Google buttons', () => {
    const qc = new QueryClient();
    render(
      <QueryClientProvider client={qc}>
        <MemoryRouter>
          <AuthPage />
        </MemoryRouter>
      </QueryClientProvider>,
    );
    expect(screen.getByText('Sign in to OfficeHub')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Sign in with Google' })).toBeInTheDocument();
    expect(screen.getByText('Officehub')).toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: 'Create an account' }));
    expect(screen.getByText('Create your account')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Sign up with Google' })).toBeInTheDocument();
  });

  it('renders OfficeHubLogo variants cleanly', () => {
    const { container } = render(
      <div>
        <OfficeHubLogo variant="horizontal" showSubtitle />
        <OfficeHubLogo variant="stacked" />
        <OfficeHubLogo variant="mark" />
      </div>,
    );
    expect(container.querySelectorAll('svg').length).toBe(3);
    expect(screen.getAllByText('Officehub').length).toBe(2);
  });

  it('renders children inside ErrorBoundary cleanly', () => {
    render(
      <ErrorBoundary>
        <div>Healthy child</div>
      </ErrorBoundary>,
    );
    expect(screen.getByText('Healthy child')).toBeInTheDocument();
  });
});
