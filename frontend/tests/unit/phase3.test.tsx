import { describe, expect, it } from 'vitest';
import { render, screen } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { DocumentToolStudio } from '@/features/document/DocumentToolStudio';
import { SpreadsheetToolStudio } from '@/features/spreadsheet/SpreadsheetToolStudio';
import { MediaToolStudio } from '@/features/media/MediaToolStudio';
import type { ToolDefinition } from '@/types';

const makeTool = (slug: string, category: ToolDefinition['category'], name: string): ToolDefinition => ({
  slug,
  category,
  name,
  description: `${name} description`,
  accepted_extensions: [],
  supports_batch: false,
  supports_client_local: false,
  guest_allowed: true,
  experimental: false,
  limitation_note: null,
  related_slugs: [],
  is_enabled: true,
  max_file_size_mb: 100,
});

describe('Phase 3 Document, Spreadsheet, and Media Studios', () => {
  it('renders Markdown Studio split editor', () => {
    const qc = new QueryClient();
    render(
      <QueryClientProvider client={qc}>
        <MemoryRouter>
          <DocumentToolStudio tool={makeTool('markdown-studio', 'document', 'Markdown Studio')} />
        </MemoryRouter>
      </QueryClientProvider>,
    );
    expect(screen.getByText('Split Markdown Editor & Live Preview')).toBeInTheDocument();
  });

  it('renders Spreadsheet Studio cleaning controls', () => {
    const qc = new QueryClient();
    render(
      <QueryClientProvider client={qc}>
        <MemoryRouter>
          <SpreadsheetToolStudio tool={makeTool('spreadsheet-studio', 'spreadsheet', 'Excel & CSV Studio')} />
        </MemoryRouter>
      </QueryClientProvider>,
    );
    expect(screen.getByText('Remove Duplicate Rows')).toBeInTheDocument();
  });

  it('renders MediaToolStudio audio format options', () => {
    const qc = new QueryClient();
    render(
      <QueryClientProvider client={qc}>
        <MemoryRouter>
          <MediaToolStudio tool={makeTool('media-extract-audio', 'media', 'Extract Audio')} />
        </MemoryRouter>
      </QueryClientProvider>,
    );
    expect(screen.getByText('Output Audio Format')).toBeInTheDocument();
  });
});
