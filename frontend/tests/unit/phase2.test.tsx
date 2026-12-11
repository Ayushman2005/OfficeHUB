import { describe, expect, it } from 'vitest';
import { render, screen } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { BeforeAfterSlider } from '@/features/image/BeforeAfterSlider';
import { ImageToolStudio } from '@/features/image/ImageToolStudio';
import { PdfToolStudio } from '@/features/pdf/PdfToolStudio';
import type { ToolDefinition } from '@/types';

const pdfCompressTool: ToolDefinition = {
  slug: 'pdf-compress',
  category: 'pdf',
  name: 'Compress PDF',
  description: 'Reduce PDF file size.',
  accepted_extensions: ['.pdf'],
  supports_batch: false,
  supports_client_local: false,
  guest_allowed: true,
  experimental: false,
  limitation_note: null,
  related_slugs: [],
  is_enabled: true,
  max_file_size_mb: 100,
};

const qrGenTool: ToolDefinition = {
  slug: 'qr-generator',
  category: 'image',
  name: 'QR Code Generator',
  description: 'Create QR codes.',
  accepted_extensions: [],
  supports_batch: false,
  supports_client_local: false,
  guest_allowed: true,
  experimental: false,
  limitation_note: null,
  related_slugs: [],
  is_enabled: true,
  max_file_size_mb: 100,
};

describe('Phase 2 PDF and Image Studios', () => {
  it('renders BeforeAfterSlider with accessible range control', () => {
    render(<BeforeAfterSlider beforeUrl="data:image/png;base64," afterUrl="data:image/png;base64," />);
    expect(screen.getByLabelText('Before and after comparison slider')).toBeInTheDocument();
  });

  it('renders PdfToolStudio compression options', () => {
    const qc = new QueryClient();
    render(
      <QueryClientProvider client={qc}>
        <MemoryRouter>
          <PdfToolStudio tool={pdfCompressTool} />
        </MemoryRouter>
      </QueryClientProvider>,
    );
    expect(screen.getByText('Compress PDF')).toBeInTheDocument();
    expect(screen.getByText('Compression Level')).toBeInTheDocument();
  });

  it('renders ImageToolStudio for QR Generator without requiring file upload', () => {
    const qc = new QueryClient();
    render(
      <QueryClientProvider client={qc}>
        <MemoryRouter>
          <ImageToolStudio tool={qrGenTool} />
        </MemoryRouter>
      </QueryClientProvider>,
    );
    expect(screen.getByText('QR Code Generator')).toBeInTheDocument();
    expect(screen.getByText('Process Now')).not.toBeDisabled();
  });
});
