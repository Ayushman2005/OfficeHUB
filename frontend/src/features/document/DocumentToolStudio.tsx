import { useEffect, useMemo, useRef, useState } from 'react';
import { Plus, Trash2 } from 'lucide-react';
import { ToolWorkspace } from '@/components/ToolWorkspace';
import { Button } from '@/components/ui/Button';
import { Badge } from '@/components/ui/Primitives';
import { useJobRunner } from '@/hooks/useJobRunner';
import { sanitizeHtml } from '@/utils/sanitizeHtml';
import type { ToolDefinition } from '@/types';

interface InvoiceItem {
  description: string;
  qty: number;
  unit_price: number;
}

export function DocumentToolStudio({ tool }: { tool: ToolDefinition }) {
  const runner = useJobRunner();
  const [files, setFiles] = useState<File[]>([]);
  const editorRef = useRef<HTMLDivElement | null>(null);

  const [docxMode, setDocxMode] = useState<'view' | 'edit'>('view');
  const [docTitle, setDocTitle] = useState('OfficeHub Document');
  const docHtmlDraftRef = useRef(
    '<h1>Project Proposal</h1><p>Write or edit formatted content here and export directly to DOCX.</p>',
  );

  const [markdown, setMarkdown] = useState(
    '# OfficeHub Markdown Studio\n\nWrite **clean Markdown** with live preview.\n\n- Export to sanitized HTML\n- Export to paginated PDF\n\n| Metric | Value |\n| --- | --- |\n| Status | Ready |',
  );
  const [mdFormat, setMdFormat] = useState<'pdf' | 'html'>('pdf');

  const [textInput, setTextInput] = useState('');
  const [textOp, setTextOp] = useState('analyze');
  const [caseMode, setCaseMode] = useState('title');
  const [findStr, setFindStr] = useState('');
  const [replaceStr, setReplaceStr] = useState('');
  const [useRegex, setUseRegex] = useState(false);

  const [cmpA, setCmpA] = useState('Line 1\nLine 2\nOriginal value');
  const [cmpB, setCmpB] = useState('Line 1\nLine 2 updated\nNew value');

  const [metaFields, setMetaFields] = useState({ title: '', author: '', subject: '', keywords: '', comments: '' });

  // Resume state
  const [resume, setResume] = useState({
    full_name: 'Alex Morgan',
    headline: 'Senior Product Engineer',
    contact: 'alex@officehub.local · (555) 234-5678 · Seattle, WA',
    summary: 'Full-stack engineer specializing in document workflows, distributed systems, and accessible web design.',
    experience: 'Staff Software Engineer — CloudDocs (2022–Present)\nLed PDF and real-time collaborative editor architecture.',
    education: 'B.S. Computer Science — University of Washington',
    skills: 'TypeScript, React, Python, FastAPI, PostgreSQL, Docker',
  });

  // Invoice state
  const [invoiceMeta, setInvoiceMeta] = useState({
    invoice_number: 'INV-2026-042',
    sender: 'OfficeHub Studio LLC\n100 Innovation Way',
    client: 'Acme Enterprises\n500 Market St',
    currency: '$',
    tax_percent: 8.5,
    notes: 'Payment due within 30 days.',
  });
  const [invoiceItems, setInvoiceItems] = useState<InvoiceItem[]>([
    { description: 'Platform Architecture & Integration', qty: 12, unit_price: 165 },
    { description: 'UI/UX Design System', qty: 8, unit_price: 140 },
  ]);

  // Letter & Certificate state
  const [letter, setLetter] = useState({
    sender: 'Alex Morgan\nSeattle, WA',
    recipient: 'Hiring Committee\nNorthstar Labs',
    subject: 'Application for Principal Software Engineer',
    salutation: 'Dear Hiring Committee,',
    body: 'I am excited to apply for the Principal Software Engineer role. Over the past eight years I have delivered high-reliability web platforms and automated document pipelines.',
    sign_off: 'Sincerely,\nAlex Morgan',
  });

  const [cert, setCert] = useState({
    recipient_name: 'Alex Morgan',
    certificate_title: 'Certificate of Excellence',
    description: 'For outstanding completion of Enterprise Productivity Architecture',
    issuer: 'OfficeHub Academy',
    issue_date: 'December 2026',
  });

  useEffect(() => {
    setFiles([]);
    runner.reset();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [tool.slug]);

  const liveStats = useMemo(() => {
    const t = textInput;
    const words = t.trim() ? t.trim().split(/\s+/).length : 0;
    const chars = t.length;
    const noSpaces = t.replace(/\s/g, '').length;
    const lines = t ? t.split(/\r?\n/).length : 0;
    return { words, chars, noSpaces, lines };
  }, [textInput]);

  useEffect(() => {
    if (tool.slug === 'docx-viewer' && docxMode === 'edit' && editorRef.current) {
      editorRef.current.innerHTML = sanitizeHtml(docHtmlDraftRef.current);
    }
  }, [tool.slug, docxMode]);

  const liveMdPreviewHtml = useMemo(() => {
    const raw = markdown
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/^### (.*)$/gm, '<h3>$1</h3>')
      .replace(/^## (.*)$/gm, '<h2>$1</h2>')
      .replace(/^# (.*)$/gm, '<h1>$1</h1>')
      .replace(/\*\*(.*?)\*\*/g, '<strong>$1</strong>')
      .replace(/\*(.*?)\*/g, '<em>$1</em>')
      .replace(/`(.*?)`/g, '<code>$1</code>')
      .replace(/^- (.*)$/gm, '<li>$1</li>')
      .replace(/\n\n/g, '<br/><br/>');
    return sanitizeHtml(raw);
  }, [markdown]);

  const optionalUploadTool =
    tool.slug === 'markdown-studio' || tool.slug === 'txt-to-word' || tool.slug === 'doc-compare';

  const noUploadRequired =
    (tool.slug === 'markdown-studio' && Boolean(markdown.trim())) ||
    tool.slug === 'text-utilities' ||
    (tool.slug === 'doc-compare' && Boolean(cmpA.trim() || cmpB.trim())) ||
    tool.slug === 'resume-builder' ||
    tool.slug === 'invoice-generator' ||
    tool.slug === 'letter-generator' ||
    tool.slug === 'certificate-generator' ||
    (tool.slug === 'txt-to-word' && Boolean(textInput.trim())) ||
    (tool.slug === 'docx-viewer' && docxMode === 'edit');

  const handleExecute = () => {
    let parameters: Record<string, unknown> = {};
    if (tool.slug === 'docx-viewer') {
      const currentHtml = sanitizeHtml(editorRef.current?.innerHTML || docHtmlDraftRef.current);
      parameters =
        docxMode === 'edit'
          ? { action: 'save', title: docTitle, html_content: currentHtml }
          : { action: 'view' };
    } else if (tool.slug === 'markdown-studio') {
      parameters = { markdown_content: markdown, target_format: mdFormat };
    } else if (tool.slug === 'text-utilities') {
      parameters = {
        text_content: textInput,
        operation: textOp,
        case_mode: caseMode,
        find: findStr,
        replace: replaceStr,
        regex: useRegex,
      };
    } else if (tool.slug === 'txt-to-word') {
      parameters = { text_content: textInput };
    } else if (tool.slug === 'doc-compare') {
      parameters = { text_a: cmpA, text_b: cmpB };
    } else if (tool.slug === 'docx-metadata') {
      parameters = metaFields;
    } else if (tool.slug === 'resume-builder') {
      parameters = resume;
    } else if (tool.slug === 'invoice-generator') {
      parameters = { ...invoiceMeta, items: invoiceItems };
    } else if (tool.slug === 'letter-generator') {
      parameters = letter;
    } else if (tool.slug === 'certificate-generator') {
      parameters = cert;
    }

    runner.runJob({
      endpoint: `/document/run/${tool.slug}`,
      files,
      parameters,
      toolName: tool.name,
    });
  };

  const formatCmd = (cmd: string, val?: string) => {
    document.execCommand(cmd, false, val);
    if (editorRef.current) {
      docHtmlDraftRef.current = editorRef.current.innerHTML;
    }
  };

  const renderOptions = () => {
    switch (tool.slug) {
      case 'docx-viewer':
        return (
          <div className="space-y-4">
            <div className="flex gap-2">
              <Button size="sm" variant={docxMode === 'view' ? 'primary' : 'secondary'} onClick={() => setDocxMode('view')}>
                View Uploaded DOCX
              </Button>
              <Button size="sm" variant={docxMode === 'edit' ? 'primary' : 'secondary'} onClick={() => setDocxMode('edit')}>
                Rich Word Editor → Save DOCX
              </Button>
            </div>
            {docxMode === 'edit' && (
              <div className="space-y-3">
                <input
                  value={docTitle}
                  onChange={(e) => setDocTitle(e.target.value)}
                  placeholder="Document Title"
                  className="h-10 w-full rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 text-sm font-medium"
                />
                <div className="flex flex-wrap gap-1.5 rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-muted)] p-2">
                  {[
                    { label: 'H1', cmd: 'formatBlock', val: '<h1>' },
                    { label: 'H2', cmd: 'formatBlock', val: '<h2>' },
                    { label: 'P', cmd: 'formatBlock', val: '<p>' },
                    { label: 'Bold', cmd: 'bold' },
                    { label: 'Italic', cmd: 'italic' },
                    { label: 'Bullet List', cmd: 'insertUnorderedList' },
                  ].map((b) => (
                    <button
                      key={b.label}
                      type="button"
                      onClick={() => formatCmd(b.cmd, b.val)}
                      className="rounded-lg bg-[var(--bg-surface)] px-2.5 py-1 text-xs font-medium shadow-xs hover:bg-zinc-200 dark:hover:bg-zinc-800"
                    >
                      {b.label}
                    </button>
                  ))}
                </div>
                <div
                  ref={editorRef}
                  contentEditable
                  suppressContentEditableWarning
                  onInput={(e) => {
                    docHtmlDraftRef.current = e.currentTarget.innerHTML;
                  }}
                  className="prose prose-sm min-h-[220px] max-w-none rounded-2xl border border-[var(--border-subtle)] bg-white p-4 text-zinc-950 outline-none focus:border-zinc-950 dark:bg-zinc-950 dark:text-zinc-100 dark:focus:border-white"
                />
              </div>
            )}
          </div>
        );

      case 'markdown-studio':
        return (
          <div className="space-y-4">
            <div className="flex items-center justify-between">
              <span className="text-xs font-medium text-zinc-500">Split Markdown Editor & Live Preview</span>
              <select
                value={mdFormat}
                onChange={(e) => setMdFormat(e.target.value as 'pdf' | 'html')}
                className="h-9 rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 text-xs font-medium"
              >
                <option value="pdf">Export as PDF</option>
                <option value="html">Export as HTML</option>
              </select>
            </div>
            <div className="grid gap-4 md:grid-cols-2">
              <textarea
                rows={12}
                value={markdown}
                onChange={(e) => setMarkdown(e.target.value)}
                className="w-full rounded-2xl border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-3 font-mono text-xs"
              />
              <div
                className="prose prose-sm max-h-[300px] max-w-none overflow-auto rounded-2xl border border-[var(--border-subtle)] bg-[var(--bg-muted)] p-4 dark:prose-invert"
                dangerouslySetInnerHTML={{ __html: liveMdPreviewHtml }}
              />
            </div>
          </div>
        );

      case 'text-utilities':
        return (
          <div className="space-y-4">
            <div className="flex flex-wrap gap-2">
              <Badge tone="indigo">Words: {liveStats.words}</Badge>
              <Badge tone="indigo">Chars: {liveStats.chars}</Badge>
              <Badge tone="slate">No Spaces: {liveStats.noSpaces}</Badge>
              <Badge tone="slate">Lines: {liveStats.lines}</Badge>
            </div>
            <textarea
              rows={7}
              value={textInput}
              onChange={(e) => setTextInput(e.target.value)}
              placeholder="Paste or type text here (or upload a .txt/.md file above)..."
              className="w-full rounded-2xl border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-3 text-sm"
            />
            <div className="grid gap-3 sm:grid-cols-2">
              <div>
                <label className="mb-1 block text-xs font-medium">Operation</label>
                <select
                  value={textOp}
                  onChange={(e) => setTextOp(e.target.value)}
                  className="h-10 w-full rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 text-sm"
                >
                  <option value="analyze">Analyze Word & Char Counts</option>
                  <option value="remove_duplicates">Remove Duplicate Lines</option>
                  <option value="case">Convert Text Case</option>
                  <option value="find_replace">Find & Replace</option>
                  <option value="format">Normalize Whitespace & Empty Lines</option>
                </select>
              </div>
              {textOp === 'case' && (
                <div>
                  <label className="mb-1 block text-xs font-medium">Target Case</label>
                  <select
                    value={caseMode}
                    onChange={(e) => setCaseMode(e.target.value)}
                    className="h-10 w-full rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 text-sm"
                  >
                    <option value="title">Title Case</option>
                    <option value="upper">UPPERCASE</option>
                    <option value="lower">lowercase</option>
                    <option value="sentence">Sentence case</option>
                    <option value="snake">snake_case</option>
                  </select>
                </div>
              )}
              {textOp === 'find_replace' && (
                <div className="sm:col-span-2 grid gap-3 sm:grid-cols-3">
                  <input
                    value={findStr}
                    onChange={(e) => setFindStr(e.target.value)}
                    placeholder="Find..."
                    className="h-10 rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 text-sm"
                  />
                  <input
                    value={replaceStr}
                    onChange={(e) => setReplaceStr(e.target.value)}
                    placeholder="Replace with..."
                    className="h-10 rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 text-sm"
                  />
                  <label className="flex items-center gap-2 text-xs">
                    <input type="checkbox" checked={useRegex} onChange={(e) => setUseRegex(e.target.checked)} />
                    Regex match
                  </label>
                </div>
              )}
            </div>
          </div>
        );

      case 'txt-to-word':
        return (
          <textarea
            rows={7}
            value={textInput}
            onChange={(e) => setTextInput(e.target.value)}
            placeholder="Paste plain text here (or upload a .txt file above)..."
            className="w-full rounded-2xl border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-3 text-sm"
          />
        );

      case 'doc-compare':
        return (
          <div className="grid gap-4 md:grid-cols-2">
            <div>
              <label className="mb-1 block text-xs font-medium">Document A (or upload 2 files above)</label>
              <textarea
                rows={7}
                value={cmpA}
                onChange={(e) => setCmpA(e.target.value)}
                className="w-full rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-3 text-xs font-mono"
              />
            </div>
            <div>
              <label className="mb-1 block text-xs font-medium">Document B</label>
              <textarea
                rows={7}
                value={cmpB}
                onChange={(e) => setCmpB(e.target.value)}
                className="w-full rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-3 text-xs font-mono"
              />
            </div>
          </div>
        );

      case 'docx-metadata':
        return (
          <div className="grid gap-3 sm:grid-cols-2">
            {(['title', 'author', 'subject', 'keywords', 'comments'] as const).map((k) => (
              <div key={k}>
                <label className="mb-1 block text-xs font-medium capitalize">{k}</label>
                <input
                  value={metaFields[k]}
                  onChange={(e) => setMetaFields((p) => ({ ...p, [k]: e.target.value }))}
                  className="h-10 w-full rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 text-sm"
                />
              </div>
            ))}
          </div>
        );

      case 'resume-builder':
        return (
          <div className="grid gap-3 sm:grid-cols-2">
            <input
              value={resume.full_name}
              onChange={(e) => setResume({ ...resume, full_name: e.target.value })}
              placeholder="Full Name"
              className="h-10 rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 text-sm"
            />
            <input
              value={resume.headline}
              onChange={(e) => setResume({ ...resume, headline: e.target.value })}
              placeholder="Professional Headline"
              className="h-10 rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 text-sm"
            />
            <input
              value={resume.contact}
              onChange={(e) => setResume({ ...resume, contact: e.target.value })}
              placeholder="Contact Line"
              className="sm:col-span-2 h-10 rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 text-sm"
            />
            {(['summary', 'experience', 'education', 'skills'] as const).map((k) => (
              <div key={k} className="sm:col-span-2">
                <label className="mb-1 block text-xs font-medium capitalize">{k}</label>
                <textarea
                  rows={3}
                  value={resume[k]}
                  onChange={(e) => setResume({ ...resume, [k]: e.target.value })}
                  className="w-full rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-2.5 text-sm"
                />
              </div>
            ))}
          </div>
        );

      case 'invoice-generator':
        return (
          <div className="space-y-4">
            <div className="grid gap-3 sm:grid-cols-3">
              <input
                value={invoiceMeta.invoice_number}
                onChange={(e) => setInvoiceMeta({ ...invoiceMeta, invoice_number: e.target.value })}
                placeholder="Invoice #"
                className="h-10 rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 text-sm"
              />
              <input
                value={invoiceMeta.currency}
                onChange={(e) => setInvoiceMeta({ ...invoiceMeta, currency: e.target.value })}
                placeholder="Currency ($)"
                className="h-10 rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 text-sm"
              />
              <input
                type="number"
                step="0.5"
                value={invoiceMeta.tax_percent}
                onChange={(e) => setInvoiceMeta({ ...invoiceMeta, tax_percent: Number(e.target.value) })}
                placeholder="Tax %"
                className="h-10 rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 text-sm"
              />
            </div>
            <div className="grid gap-3 sm:grid-cols-2">
              <textarea
                rows={2}
                value={invoiceMeta.sender}
                onChange={(e) => setInvoiceMeta({ ...invoiceMeta, sender: e.target.value })}
                placeholder="From (Sender)"
                className="rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-2.5 text-sm"
              />
              <textarea
                rows={2}
                value={invoiceMeta.client}
                onChange={(e) => setInvoiceMeta({ ...invoiceMeta, client: e.target.value })}
                placeholder="Bill To (Client)"
                className="rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-2.5 text-sm"
              />
            </div>
            <div className="space-y-2">
              <div className="flex items-center justify-between text-xs font-semibold">
                <span>Line Items</span>
                <Button
                  size="sm"
                  variant="secondary"
                  onClick={() => setInvoiceItems([...invoiceItems, { description: 'Item', qty: 1, unit_price: 100 }])}
                >
                  <Plus className="h-3.5 w-3.5" /> Add Item
                </Button>
              </div>
              {invoiceItems.map((it, idx) => (
                <div key={idx} className="flex flex-wrap items-center gap-2">
                  <input
                    value={it.description}
                    onChange={(e) => {
                      const next = [...invoiceItems];
                      next[idx].description = e.target.value;
                      setInvoiceItems(next);
                    }}
                    className="h-9 flex-1 rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 text-xs"
                  />
                  <input
                    type="number"
                    value={it.qty}
                    onChange={(e) => {
                      const next = [...invoiceItems];
                      next[idx].qty = Number(e.target.value);
                      setInvoiceItems(next);
                    }}
                    className="h-9 w-20 rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2 text-xs"
                  />
                  <input
                    type="number"
                    value={it.unit_price}
                    onChange={(e) => {
                      const next = [...invoiceItems];
                      next[idx].unit_price = Number(e.target.value);
                      setInvoiceItems(next);
                    }}
                    className="h-9 w-28 rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2 text-xs"
                  />
                  <button
                    type="button"
                    onClick={() => setInvoiceItems(invoiceItems.filter((_, i) => i !== idx))}
                    className="p-1.5 text-zinc-500 hover:text-zinc-950 dark:hover:text-white"
                  >
                    <Trash2 className="h-4 w-4" />
                  </button>
                </div>
              ))}
            </div>
          </div>
        );

      case 'letter-generator':
        return (
          <div className="grid gap-3 sm:grid-cols-2">
            <textarea
              rows={2}
              value={letter.sender}
              onChange={(e) => setLetter({ ...letter, sender: e.target.value })}
              placeholder="Sender"
              className="rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-2.5 text-sm"
            />
            <textarea
              rows={2}
              value={letter.recipient}
              onChange={(e) => setLetter({ ...letter, recipient: e.target.value })}
              placeholder="Recipient"
              className="rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-2.5 text-sm"
            />
            <input
              value={letter.subject}
              onChange={(e) => setLetter({ ...letter, subject: e.target.value })}
              placeholder="Subject"
              className="sm:col-span-2 h-10 rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 text-sm"
            />
            <textarea
              rows={5}
              value={letter.body}
              onChange={(e) => setLetter({ ...letter, body: e.target.value })}
              placeholder="Letter body"
              className="sm:col-span-2 rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-2.5 text-sm"
            />
          </div>
        );

      case 'certificate-generator':
        return (
          <div className="grid gap-3 sm:grid-cols-2">
            {(['recipient_name', 'certificate_title', 'issuer', 'issue_date', 'description'] as const).map((k) => (
              <div key={k} className={k === 'description' ? 'sm:col-span-2' : ''}>
                <label className="mb-1 block text-xs font-medium capitalize">{k.replace('_', ' ')}</label>
                <input
                  value={cert[k]}
                  onChange={(e) => setCert({ ...cert, [k]: e.target.value })}
                  className="h-10 w-full rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 text-sm"
                />
              </div>
            ))}
          </div>
        );

      default:
        return null;
    }
  };

  const renderResultExtras = () => {
    const meta = runner.job?.result_metadata;
    if (!meta) return null;
    if (typeof meta.html === 'string') {
      const cleanPreview = sanitizeHtml(meta.html);
      return (
        <div
          className="prose prose-sm max-h-72 max-w-none overflow-auto rounded-2xl border border-[var(--border-subtle)] bg-white p-4 text-zinc-950"
          dangerouslySetInnerHTML={{ __html: cleanPreview }}
        />
      );
    }
    if (typeof meta.result_text === 'string') {
      return (
        <pre className="max-h-64 overflow-auto rounded-xl bg-zinc-950 p-3 text-xs text-zinc-100">
          {meta.result_text}
        </pre>
      );
    }
    if (typeof meta.diff_text === 'string') {
      return (
        <pre className="max-h-64 overflow-auto rounded-xl bg-zinc-950 p-3 text-xs text-zinc-200">
          {meta.diff_text}
        </pre>
      );
    }
    return null;
  };

  return (
    <ToolWorkspace
      tool={tool}
      runner={runner}
      files={files}
      setFiles={setFiles}
      requireFiles={!noUploadRequired}
      optionalFiles={optionalUploadTool}
      onExecute={handleExecute}
      beforeAfterSlot={renderResultExtras()}
    >
      {renderOptions()}
    </ToolWorkspace>
  );
}
