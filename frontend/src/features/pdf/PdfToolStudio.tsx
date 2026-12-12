import { useEffect, useState } from 'react';
import { ToolWorkspace } from '@/components/ToolWorkspace';
import { useJobRunner } from '@/hooks/useJobRunner';
import type { ToolDefinition } from '@/types';
import { BrowserPdfViewer, PageReorderGrid, SignaturePad } from './PdfViewerPanel';

export function PdfToolStudio({ tool }: { tool: ToolDefinition }) {
  const runner = useJobRunner();
  const [files, setFiles] = useState<File[]>([]);
  const [params, setParams] = useState<Record<string, unknown>>({
    mode: 'every_page',
    ranges: '1-2',
    pages: '1',
    angle: 90,
    copies: 1,
    left: 20,
    right: 20,
    top: 20,
    bottom: 20,
    level: 'medium',
    image_dpi: 130,
    image_quality: 65,
    grayscale_scanned: false,
    password: '',
    owner_password: '',
    text: 'CONFIDENTIAL',
    opacity: 0.25,
    font_size: 48,
    position: 'bottom-center',
    format: 'Page {n} of {total}',
    start_number: 1,
    terms: '',
    page: 1,
    x: 72,
    y: 620,
    width: 180,
    height: 64,
    signature_data_url: '',
    typed_signature: '',
    title: '',
    author: '',
    subject: '',
    keywords: '',
    dpi: 150,
    html_content: '<h1>OfficeHub PDF Export</h1><p>Edit this HTML and click Process Now.</p>',
    text_content: '',
    highlight_terms: '',
    underline_terms: '',
    query: '',
    regex: false,
  });
  const [reorderList, setReorderList] = useState<number[]>([]);

  useEffect(() => {
    setFiles([]);
    setReorderList([]);
    runner.reset();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [tool.slug]);

  const setField = (k: string, v: unknown) => setParams((prev) => ({ ...prev, [k]: v }));

  const noUploadNeeded =
    (tool.slug === 'html-to-pdf' && Boolean(String(params.html_content || '').trim())) ||
    (tool.slug === 'text-to-pdf' && Boolean(String(params.text_content || '').trim()));

  const isClientViewer = tool.slug === 'pdf-viewer';

  const handleExecute = () => {
    if (isClientViewer) return;
    const payloadParams =
      tool.slug === 'pdf-reorder' && reorderList.length
        ? { ...params, order: reorderList }
        : params;
    runner.runJob({
      endpoint: `/pdf/run/${tool.slug}`,
      files,
      parameters: payloadParams,
      toolName: tool.name,
    });
  };

  const renderOptions = () => {
    switch (tool.slug) {
      case 'pdf-viewer':
        return files[0] ? (
          <BrowserPdfViewer file={files[0]} />
        ) : (
          <p className="text-xs text-zinc-500">Upload a PDF above to inspect pages interactively inside your browser.</p>
        );
      case 'pdf-split':
        return (
          <div className="grid gap-4 sm:grid-cols-2">
            <div>
              <label className="mb-1 block text-xs font-medium">Split Mode</label>
              <select
                value={String(params.mode)}
                onChange={(e) => setField('mode', e.target.value)}
                className="h-10 w-full rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 text-sm"
              >
                <option value="every_page">Every page into separate PDF</option>
                <option value="ranges">Custom page ranges</option>
              </select>
            </div>
            {params.mode === 'ranges' && (
              <div>
                <label className="mb-1 block text-xs font-medium">Ranges (comma-separated)</label>
                <input
                  value={String(params.ranges)}
                  onChange={(e) => setField('ranges', e.target.value)}
                  placeholder="1-3,4-6"
                  className="h-10 w-full rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 text-sm"
                />
              </div>
            )}
          </div>
        );
      case 'pdf-extract':
      case 'pdf-delete':
        return (
          <div>
            <label className="mb-1 block text-xs font-medium">Pages / Ranges (e.g. 1-3,5)</label>
            <input
              value={String(params.pages)}
              onChange={(e) => setField('pages', e.target.value)}
              className="h-10 w-full max-w-sm rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 text-sm"
            />
          </div>
        );
      case 'pdf-reorder':
        return files[0] ? (
          <PageReorderGrid file={files[0]} order={reorderList} setOrder={setReorderList} />
        ) : (
          <p className="text-xs text-zinc-500">Upload a PDF to drag-and-drop reorder its pages.</p>
        );
      case 'pdf-rotate':
        return (
          <div className="grid gap-4 sm:grid-cols-2">
            <div>
              <label className="mb-1 block text-xs font-medium">Rotation Angle</label>
              <select
                value={Number(params.angle)}
                onChange={(e) => setField('angle', Number(e.target.value))}
                className="h-10 w-full rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 text-sm"
              >
                <option value={90}>90° Clockwise</option>
                <option value={180}>180°</option>
                <option value={270}>270° (90° Counter-clockwise)</option>
              </select>
            </div>
            <div>
              <label className="mb-1 block text-xs font-medium">Target Pages (e.g. all or 1,3-4)</label>
              <input
                value={String(params.pages)}
                onChange={(e) => setField('pages', e.target.value)}
                className="h-10 w-full rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 text-sm"
              />
            </div>
          </div>
        );
      case 'pdf-duplicate':
        return (
          <div className="grid gap-4 sm:grid-cols-2">
            <div>
              <label className="mb-1 block text-xs font-medium">Pages to Duplicate</label>
              <input
                value={String(params.pages)}
                onChange={(e) => setField('pages', e.target.value)}
                className="h-10 w-full rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 text-sm"
              />
            </div>
            <div>
              <label className="mb-1 block text-xs font-medium">Extra Copies</label>
              <input
                type="number"
                min={1}
                max={10}
                value={Number(params.copies)}
                onChange={(e) => setField('copies', Number(e.target.value))}
                className="h-10 w-full rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 text-sm"
              />
            </div>
          </div>
        );
      case 'pdf-crop':
        return (
          <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
            {(['left', 'top', 'right', 'bottom'] as const).map((side) => (
              <div key={side}>
                <label className="mb-1 block text-xs font-medium capitalize">{side} margin (pt)</label>
                <input
                  type="number"
                  min={0}
                  max={300}
                  value={Number(params[side])}
                  onChange={(e) => setField(side, Number(e.target.value))}
                  className="h-10 w-full rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 text-sm"
                />
              </div>
            ))}
          </div>
        );
      case 'pdf-compress':
        return (
          <div className="grid gap-4 sm:grid-cols-3">
            <div>
              <label className="mb-1 block text-xs font-medium">Compression Level</label>
              <select
                value={String(params.level)}
                onChange={(e) => setField('level', e.target.value)}
                className="h-10 w-full rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 text-sm"
              >
                <option value="low">Low (High quality)</option>
                <option value="medium">Medium (Recommended)</option>
                <option value="high">High (Smallest size)</option>
                <option value="scanned">Scanned PDF Optimization</option>
              </select>
            </div>
            <div>
              <label className="mb-1 block text-xs font-medium">Image Max DPI ({String(params.image_dpi)})</label>
              <input
                type="range"
                min={72}
                max={220}
                value={Number(params.image_dpi)}
                onChange={(e) => setField('image_dpi', Number(e.target.value))}
                className="mt-2 w-full accent-zinc-950 dark:accent-white"
              />
            </div>
            <div>
              <label className="mb-1 block text-xs font-medium">Image Quality ({String(params.image_quality)}%)</label>
              <input
                type="range"
                min={25}
                max={95}
                value={Number(params.image_quality)}
                onChange={(e) => setField('image_quality', Number(e.target.value))}
                className="mt-2 w-full accent-zinc-950 dark:accent-white"
              />
            </div>
          </div>
        );
      case 'pdf-protect':
      case 'pdf-unlock':
        return (
          <div className="grid gap-4 sm:grid-cols-2">
            <div>
              <label className="mb-1 block text-xs font-medium">
                {tool.slug === 'pdf-protect' ? 'Document Password' : 'Authorized Password'}
              </label>
              <input
                type="password"
                value={String(params.password)}
                onChange={(e) => setField('password', e.target.value)}
                className="h-10 w-full rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 text-sm"
              />
            </div>
            {tool.slug === 'pdf-protect' && (
              <div>
                <label className="mb-1 block text-xs font-medium">Owner Password (Optional)</label>
                <input
                  type="password"
                  value={String(params.owner_password)}
                  onChange={(e) => setField('owner_password', e.target.value)}
                  className="h-10 w-full rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 text-sm"
                />
              </div>
            )}
          </div>
        );
      case 'pdf-watermark':
        return (
          <div className="grid gap-4 sm:grid-cols-3">
            <div>
              <label className="mb-1 block text-xs font-medium">Watermark Text</label>
              <input
                value={String(params.text)}
                onChange={(e) => setField('text', e.target.value)}
                className="h-10 w-full rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 text-sm"
              />
            </div>
            <div>
              <label className="mb-1 block text-xs font-medium">Opacity ({String(params.opacity)})</label>
              <input
                type="range"
                min={0.05}
                max={0.85}
                step={0.05}
                value={Number(params.opacity)}
                onChange={(e) => setField('opacity', Number(e.target.value))}
                className="mt-2 w-full accent-zinc-950 dark:accent-white"
              />
            </div>
            <div>
              <label className="mb-1 block text-xs font-medium">Font Size</label>
              <input
                type="number"
                min={14}
                max={100}
                value={Number(params.font_size)}
                onChange={(e) => setField('font_size', Number(e.target.value))}
                className="h-10 w-full rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 text-sm"
              />
            </div>
          </div>
        );
      case 'pdf-page-numbers':
        return (
          <div className="grid gap-4 sm:grid-cols-3">
            <div>
              <label className="mb-1 block text-xs font-medium">Position</label>
              <select
                value={String(params.position)}
                onChange={(e) => setField('position', e.target.value)}
                className="h-10 w-full rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 text-sm"
              >
                <option value="bottom-center">Bottom Center</option>
                <option value="bottom-left">Bottom Left</option>
                <option value="bottom-right">Bottom Right</option>
                <option value="top-center">Top Center</option>
                <option value="top-right">Top Right</option>
              </select>
            </div>
            <div>
              <label className="mb-1 block text-xs font-medium">Format</label>
              <input
                value={String(params.format)}
                onChange={(e) => setField('format', e.target.value)}
                className="h-10 w-full rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 text-sm"
              />
            </div>
            <div>
              <label className="mb-1 block text-xs font-medium">Start Number</label>
              <input
                type="number"
                min={1}
                value={Number(params.start_number)}
                onChange={(e) => setField('start_number', Number(e.target.value))}
                className="h-10 w-full rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 text-sm"
              />
            </div>
          </div>
        );
      case 'pdf-redact':
        return (
          <div>
            <label className="mb-1 block text-xs font-medium">
              Sensitive Terms to Permanently Redact (comma or newline separated)
            </label>
            <textarea
              rows={3}
              value={String(params.terms)}
              onChange={(e) => setField('terms', e.target.value)}
              placeholder="SSN, Confidential Client Name, 123-45-6789"
              className="w-full rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-3 text-sm"
            />
          </div>
        );
      case 'pdf-sign':
        return (
          <div className="space-y-4">
            <SignaturePad onChange={(url) => setField('signature_data_url', url)} />
            <div className="grid gap-3 sm:grid-cols-4">
              <div>
                <label className="mb-1 block text-xs font-medium">Typed Signature (Alt)</label>
                <input
                  value={String(params.typed_signature)}
                  onChange={(e) => setField('typed_signature', e.target.value)}
                  placeholder="Alex Morgan"
                  className="h-10 w-full rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 text-sm"
                />
              </div>
              <div>
                <label className="mb-1 block text-xs font-medium">Target Page</label>
                <input
                  type="number"
                  min={1}
                  value={Number(params.page)}
                  onChange={(e) => setField('page', Number(e.target.value))}
                  className="h-10 w-full rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 text-sm"
                />
              </div>
              <div>
                <label className="mb-1 block text-xs font-medium">X Offset (pt)</label>
                <input
                  type="number"
                  value={Number(params.x)}
                  onChange={(e) => setField('x', Number(e.target.value))}
                  className="h-10 w-full rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 text-sm"
                />
              </div>
              <div>
                <label className="mb-1 block text-xs font-medium">Y Offset (pt)</label>
                <input
                  type="number"
                  value={Number(params.y)}
                  onChange={(e) => setField('y', Number(e.target.value))}
                  className="h-10 w-full rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 text-sm"
                />
              </div>
            </div>
          </div>
        );
      case 'pdf-metadata':
        return (
          <div className="grid gap-3 sm:grid-cols-2">
            {(['title', 'author', 'subject', 'keywords'] as const).map((field) => (
              <div key={field}>
                <label className="mb-1 block text-xs font-medium capitalize">{field}</label>
                <input
                  value={String(params[field])}
                  onChange={(e) => setField(field, e.target.value)}
                  className="h-10 w-full rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 text-sm"
                />
              </div>
            ))}
          </div>
        );
      case 'pdf-to-jpg':
      case 'pdf-to-png':
        return (
          <div>
            <label className="mb-1 block text-xs font-medium">Render DPI ({String(params.dpi)})</label>
            <input
              type="range"
              min={72}
              max={300}
              step={12}
              value={Number(params.dpi)}
              onChange={(e) => setField('dpi', Number(e.target.value))}
              className="w-full max-w-sm accent-zinc-950 dark:accent-white"
            />
          </div>
        );
      case 'html-to-pdf':
        return (
          <div>
            <label className="mb-1 block text-xs font-medium">HTML Content (or upload an .html file above)</label>
            <textarea
              rows={6}
              value={String(params.html_content)}
              onChange={(e) => setField('html_content', e.target.value)}
              className="w-full rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-3 font-mono text-xs"
            />
          </div>
        );
      case 'text-to-pdf':
        return (
          <div>
            <label className="mb-1 block text-xs font-medium">Text Content (or upload a .txt file above)</label>
            <textarea
              rows={6}
              value={String(params.text_content)}
              onChange={(e) => setField('text_content', e.target.value)}
              placeholder="Paste document text here..."
              className="w-full rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-3 text-sm"
            />
          </div>
        );
      case 'pdf-annotate':
        return (
          <div className="grid gap-4 sm:grid-cols-2">
            <div>
              <label className="mb-1 block text-xs font-medium">Highlight Terms (comma-separated)</label>
              <input
                value={String(params.highlight_terms)}
                onChange={(e) => setField('highlight_terms', e.target.value)}
                placeholder="Important, Deadline"
                className="h-10 w-full rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 text-sm"
              />
            </div>
            <div>
              <label className="mb-1 block text-xs font-medium">Underline Terms (comma-separated)</label>
              <input
                value={String(params.underline_terms)}
                onChange={(e) => setField('underline_terms', e.target.value)}
                placeholder="Signature, Total"
                className="h-10 w-full rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 text-sm"
              />
            </div>
          </div>
        );
      case 'pdf-search':
        return (
          <div className="flex flex-wrap items-center gap-4">
            <input
              value={String(params.query)}
              onChange={(e) => setField('query', e.target.value)}
              placeholder="Enter keyword or pattern..."
              className="h-10 flex-1 rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 text-sm"
            />
            <label className="flex items-center gap-2 text-xs">
              <input
                type="checkbox"
                checked={Boolean(params.regex)}
                onChange={(e) => setField('regex', e.target.checked)}
              />
              Use Regular Expression
            </label>
          </div>
        );
      default:
        return null;
    }
  };

  const resultPreview = () => {
    const meta = runner.job?.result_metadata;
    if (!meta) return null;
    if (typeof meta.preview === 'string' && meta.preview) {
      return (
        <pre className="max-h-64 overflow-auto rounded-xl bg-zinc-950 p-3 text-xs text-zinc-100">
          {meta.preview}
        </pre>
      );
    }
    if (typeof meta.diff_preview === 'string') {
      return (
        <pre className="max-h-64 overflow-auto rounded-xl bg-zinc-950 p-3 text-xs text-zinc-200">
          {meta.diff_preview}
        </pre>
      );
    }
    if (Array.isArray(meta.matches)) {
      return (
        <div className="space-y-2 rounded-xl bg-[var(--bg-muted)] p-3 text-xs">
          <div className="font-semibold">Found matches on {String(meta.total_matching_pages)} page(s)</div>
          {(meta.matches as Array<{ page: number; count: number; snippets: string[] }>).map((m) => (
            <div key={m.page} className="rounded-lg bg-[var(--bg-surface)] p-2">
              <span className="font-semibold text-zinc-950 dark:text-white">Page {m.page}</span> ({m.count} hit(s)):{' '}
              {m.snippets.join(' · ')}
            </div>
          ))}
        </div>
      );
    }
    return null;
  };

  const optionsNode = renderOptions();

  return (
    <ToolWorkspace
      tool={tool}
      runner={runner}
      files={files}
      setFiles={setFiles}
      requireFiles={!noUploadNeeded}
      optionalFiles={tool.slug === 'html-to-pdf' || tool.slug === 'text-to-pdf'}
      disableExecute={isClientViewer}
      onExecute={handleExecute}
      executeLabel={isClientViewer ? 'Loaded in Browser Viewer' : 'Process PDF'}
      beforeAfterSlot={resultPreview()}
    >
      {optionsNode}
    </ToolWorkspace>
  );
}
