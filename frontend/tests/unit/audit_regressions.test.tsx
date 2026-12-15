import { describe, expect, it, vi } from 'vitest';
import { act, fireEvent, render, screen } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { sanitizeHtml } from '@/utils/sanitizeHtml';
import { CalculatorsPanel, DevUtilitiesPanel } from '@/features/productivity/InstantProductivityTools';
import { DocumentToolStudio } from '@/features/document/DocumentToolStudio';
import { PageReorderGrid } from '@/features/pdf/PdfViewerPanel';
import { AuthPage } from '@/pages/AuthPage';
import { GlobalLoadingIndicator, LoadingScreen } from '@/components/ui/LoadingScreen';
import { GoogleCalendarPanel } from '@/components/google/GoogleCalendarPanel';
import { GoogleDriveModal } from '@/components/google/GoogleDriveModal';
import { normalizeApiBaseUrl } from '@/services/api';
import { useLoadingStore } from '@/stores/useLoadingStore';
import type { ToolDefinition } from '@/types';

describe('Audit regression tests', () => {
  it('sanitizes dangerous HTML tags, event handlers, and javascript URIs', () => {
    const dirty =
      '<h1>Title</h1><script>alert(1)</script><img src="x" onerror="steal()" /><iframe src="https://evil"></iframe><a href="javascript:alert(2)" target="_blank">Click</a><a href="https://officehub.local">Safe</a>';
    const clean = sanitizeHtml(dirty);
    expect(clean).toContain('<h1>Title</h1>');
    expect(clean).not.toContain('<script');
    expect(clean).not.toContain('<iframe');
    expect(clean).not.toContain('onerror');
    expect(clean).not.toContain('javascript:');
    expect(clean).toContain('https://officehub.local');
    expect(clean).toContain('rel="noopener noreferrer"');
  });

  it('handles malformed URL decoding, large Base64, future DOB, and zero-tenure EMI safely', () => {
    render(
      <div>
        <DevUtilitiesPanel />
        <CalculatorsPanel />
      </div>,
    );

    // Switch DevUtilities to URL Codec and test malformed % sequence
    fireEvent.click(screen.getByRole('button', { name: 'URL Codec' }));
    const textarea = document.querySelector('textarea') as HTMLTextAreaElement;
    fireEvent.change(textarea, { target: { value: '%E0%A4%A' } });
    fireEvent.click(screen.getByRole('button', { name: 'URL Decode' }));
    expect(screen.getByText('Invalid URL-encoded input')).toBeInTheDocument();

    // Verify large (>70KB) Base64 encode/decode does not trigger stack overflow
    fireEvent.click(screen.getByRole('button', { name: 'Base64 Codec' }));
    fireEvent.change(textarea, { target: { value: 'A'.repeat(70000) } });
    fireEvent.click(screen.getByRole('button', { name: 'Base64 Encode' }));
    expect(screen.getAllByText(/QUFBQUFB/).length).toBeGreaterThan(0);

    // Switch to Age and verify future DOB error message
    fireEvent.click(screen.getByRole('button', { name: 'Age' }));
    const dateInputs = document.querySelectorAll('input[type="date"]');
    fireEvent.change(dateInputs[0], { target: { value: '2099-01-01' } });
    expect(screen.getByText('Birth date cannot be in the future')).toBeInTheDocument();

    // Switch to EMI and test zero months guard
    fireEvent.click(screen.getByRole('button', { name: 'EMI Loan' }));
    const numInputs = document.querySelectorAll('input[type="number"]');
    fireEvent.change(numInputs[2], { target: { value: '0' } });
    expect(screen.queryByText(/NaN|Infinity/)).toBeNull();
  });

  it('supports touch/keyboard page reorder controls in PageReorderGrid', () => {
    const orders: number[][] = [];
    const file = new File(['%PDF-1.4'], 'demo.pdf', { type: 'application/pdf' });
    Object.defineProperty(file, 'arrayBuffer', {
      value: async () => new Uint8Array([37, 80, 68, 70]).buffer,
    });
    render(<PageReorderGrid file={file} order={[1, 2, 3]} setOrder={(next) => orders.push(next)} />);

    fireEvent.click(screen.getByLabelText('Move page 1 later'));
    expect(orders[0]).toEqual([2, 1, 3]);
  });

  it('opens reset password mode when routed to /reset-password with token', () => {
    const qc = new QueryClient();
    render(
      <QueryClientProvider client={qc}>
        <MemoryRouter initialEntries={['/reset-password?token=sample-token']}>
          <AuthPage />
        </MemoryRouter>
      </QueryClientProvider>,
    );
    expect(screen.getByText('Set a new password')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Update Password' })).toBeInTheDocument();
  });

  it('keeps upload dropzone visible in Markdown Studio while allowing direct processing', () => {
    const qc = new QueryClient();
    const mdTool: ToolDefinition = {
      slug: 'markdown-studio',
      category: 'document',
      name: 'Markdown Studio',
      description: 'Edit Markdown.',
      accepted_extensions: ['.md', '.txt'],
      supports_batch: false,
      supports_client_local: false,
      guest_allowed: true,
      experimental: false,
      limitation_note: null,
      related_slugs: [],
      is_enabled: true,
      max_file_size_mb: 50,
    };
    render(
      <QueryClientProvider client={qc}>
        <MemoryRouter>
          <DocumentToolStudio tool={mdTool} />
        </MemoryRouter>
      </QueryClientProvider>,
    );
    expect(screen.getByText(/Drag & drop files here/i)).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /Process Now/i })).not.toBeDisabled();
  });

  it('renders LoadingScreen and shows GlobalLoadingIndicator when loading store is active', () => {
    vi.useFakeTimers();
    const qc = new QueryClient();
    useLoadingStore.setState({ apiRequests: 0, manualTasks: 0, activeLabel: null });

    render(
      <QueryClientProvider client={qc}>
        <LoadingScreen title="Loading test view..." subtitle="Unit verification" />
        <GlobalLoadingIndicator />
      </QueryClientProvider>,
    );

    expect(screen.getByText('Loading test view...')).toBeInTheDocument();
    expect(screen.queryByText('Syncing workspace...')).toBeNull();

    act(() => {
      useLoadingStore.getState().startLoading('Syncing workspace...');
    });
    act(() => {
      vi.advanceTimersByTime(150);
    });
    expect(screen.getByText('Syncing workspace...')).toBeInTheDocument();

    act(() => {
      useLoadingStore.getState().stopLoading();
    });
    expect(screen.queryByText('Syncing workspace...')).toBeNull();
    vi.useRealTimers();
  });

  it('renders GoogleCalendarPanel and GoogleDriveModal connect controls cleanly', () => {
    const qc = new QueryClient();
    render(
      <QueryClientProvider client={qc}>
        <GoogleCalendarPanel compact />
        <GoogleDriveModal open onClose={() => {}} onImportComplete={() => {}} />
      </QueryClientProvider>,
    );
    expect(screen.getByText('Google Calendar')).toBeInTheDocument();
    expect(screen.getByText('Connect Google Calendar & Drive')).toBeInTheDocument();
    expect(screen.getByText('Import from Google Drive')).toBeInTheDocument();
  });

  it('normalizes VITE_API_BASE_URL trailing slashes and appends /api/v1 when omitted', () => {
    expect(normalizeApiBaseUrl(undefined)).toBe('/api/v1');
    expect(normalizeApiBaseUrl('https://officehub-iup0.onrender.com/')).toBe('https://officehub-iup0.onrender.com/api/v1');
    expect(normalizeApiBaseUrl('https://officehub-iup0.onrender.com')).toBe('https://officehub-iup0.onrender.com/api/v1');
    expect(normalizeApiBaseUrl('https://officehub-iup0.onrender.com/api/v1/')).toBe('https://officehub-iup0.onrender.com/api/v1');
  });
});
