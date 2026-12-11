import { describe, expect, it } from 'vitest';
import { render, screen } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { AIAssistantPage } from '@/features/ai/AIAssistantPage';

describe('Phase 5 AI Assistant UI', () => {
  it('shows sign-in gate for unauthenticated visitors', () => {
    const qc = new QueryClient();
    render(
      <QueryClientProvider client={qc}>
        <MemoryRouter>
          <AIAssistantPage />
        </MemoryRouter>
      </QueryClientProvider>,
    );
    expect(screen.getByText('Optional AI Office Assistant')).toBeInTheDocument();
  });
});
