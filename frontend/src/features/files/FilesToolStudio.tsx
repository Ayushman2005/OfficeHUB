import { useEffect, useState } from 'react';
import { Copy } from 'lucide-react';
import { toast } from 'sonner';
import { api, extractApiError } from '@/services/api';
import { ToolWorkspace } from '@/components/ToolWorkspace';
import { Button } from '@/components/ui/Button';
import { Card } from '@/components/ui/Primitives';
import { useJobRunner } from '@/hooks/useJobRunner';
import type { ToolDefinition, UploadedFileItem } from '@/types';
import { formatBytes } from '@/utils/format';

export function FilesToolStudio({ tool }: { tool: ToolDefinition }) {
  const runner = useJobRunner();
  const [files, setFiles] = useState<File[]>([]);
  const [params, setParams] = useState<Record<string, unknown>>({
    archive_name: 'officehub_bundle.zip',
    prefix: '',
    suffix: '',
    find: '',
    replace: '',
    sequential: true,
    start_number: 1,
    include_headers: true,
    expires_minutes: 60,
    max_downloads: 5,
    share_password: '',
  });
  const [shareResult, setShareResult] = useState<{
    share_token: string;
    filename: string;
    expires_at: string;
  } | null>(null);

  useEffect(() => {
    setFiles([]);
    setShareResult(null);
    runner.reset();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [tool.slug]);

  const setField = (k: string, v: unknown) => setParams((p) => ({ ...p, [k]: v }));

  const handleExecute = async () => {
    if (tool.slug === 'temp-share') {
      if (!files[0]) return;
      try {
        const form = new FormData();
        form.append('files', files[0]);
        const up = await api.post<UploadedFileItem[]>('/jobs/upload', form, {
          headers: { 'Content-Type': 'multipart/form-data' },
        });
        const res = await api.post('/files/share', {
          file_id: up.data[0].id,
          expires_minutes: Number(params.expires_minutes),
          max_downloads: Number(params.max_downloads),
          password: String(params.share_password || ''),
        });
        setShareResult(res.data);
        toast.success('Temporary share link created');
      } catch (err) {
        toast.error(extractApiError(err));
      }
      return;
    }

    runner.runJob({
      endpoint: `/files/run/${tool.slug}`,
      files,
      parameters: params,
      toolName: tool.name,
    });
  };

  const renderOptions = () => {
    if (tool.slug === 'zip-create') {
      return (
        <div>
          <label className="mb-1 block text-xs font-medium">Archive Filename</label>
          <input
            value={String(params.archive_name)}
            onChange={(e) => setField('archive_name', e.target.value)}
            className="h-10 w-full max-w-sm rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 text-sm"
          />
        </div>
      );
    }
    if (tool.slug === 'bulk-rename') {
      return (
        <div className="grid gap-3 sm:grid-cols-4">
          <input
            value={String(params.prefix)}
            onChange={(e) => setField('prefix', e.target.value)}
            placeholder="Prefix"
            className="h-10 rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 text-sm"
          />
          <input
            value={String(params.suffix)}
            onChange={(e) => setField('suffix', e.target.value)}
            placeholder="Suffix"
            className="h-10 rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 text-sm"
          />
          <input
            value={String(params.find)}
            onChange={(e) => setField('find', e.target.value)}
            placeholder="Find text"
            className="h-10 rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 text-sm"
          />
          <input
            value={String(params.replace)}
            onChange={(e) => setField('replace', e.target.value)}
            placeholder="Replace with"
            className="h-10 rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 text-sm"
          />
        </div>
      );
    }
    if (tool.slug === 'temp-share') {
      return (
        <div className="space-y-4">
          <div className="grid gap-3 sm:grid-cols-3">
            <div>
              <label className="mb-1 block text-xs font-medium">Expires After (minutes)</label>
              <input
                type="number"
                min={5}
                max={1440}
                value={Number(params.expires_minutes)}
                onChange={(e) => setField('expires_minutes', Number(e.target.value))}
                className="h-10 w-full rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 text-sm"
              />
            </div>
            <div>
              <label className="mb-1 block text-xs font-medium">Max Downloads</label>
              <input
                type="number"
                min={1}
                max={100}
                value={Number(params.max_downloads)}
                onChange={(e) => setField('max_downloads', Number(e.target.value))}
                className="h-10 w-full rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 text-sm"
              />
            </div>
            <div>
              <label className="mb-1 block text-xs font-medium">Optional Password</label>
              <input
                type="password"
                value={String(params.share_password)}
                onChange={(e) => setField('share_password', e.target.value)}
                className="h-10 w-full rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 text-sm"
              />
            </div>
          </div>
          {shareResult && (
            <Card className="bg-[var(--bg-muted)]">
              <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
                <div className="min-w-0">
                  <div className="font-semibold">Share Link Ready ({shareResult.filename})</div>
                  <div className="mt-0.5 break-all font-mono text-zinc-950 dark:text-white">
                    {`${window.location.origin}/share/${shareResult.share_token}`}
                  </div>
                </div>
                <Button
                  size="sm"
                  onClick={() => {
                    navigator.clipboard.writeText(`${window.location.origin}/share/${shareResult.share_token}`);
                    toast.success('Copied share URL');
                  }}
                >
                  <Copy className="h-3.5 w-3.5" /> Copy URL
                </Button>
              </div>
            </Card>
          )}
        </div>
      );
    }
    return null;
  };

  const renderExtras = () => {
    const meta = runner.job?.result_metadata;
    if (!meta) return null;
    if (Array.isArray(meta.files)) {
      return (
        <div className="space-y-2 text-xs">
          <div className="font-semibold">Total size: {formatBytes(Number(meta.total_bytes || 0))}</div>
          {(meta.files as Array<Record<string, unknown>>).map((f, i) => (
            <div key={i} className="rounded-xl bg-[var(--bg-muted)] p-3 font-mono">
              <div className="font-semibold text-zinc-950 dark:text-white">
                {String(f.filename)} ({formatBytes(Number(f.size_bytes))}) — {String(f.detected_mime)}
              </div>
              <div className="mt-1 break-all text-[11px] text-zinc-500">
                SHA-256: {String(f.sha256)}
                <br />
                MD5: {String(f.md5)}
              </div>
            </div>
          ))}
        </div>
      );
    }
    if (Array.isArray(meta.duplicate_groups)) {
      return (
        <div className="rounded-xl bg-[var(--bg-muted)] p-3 text-xs">
          <div className="font-semibold">
            Duplicate Groups: {String(meta.duplicate_group_count)} · Potential Savings:{' '}
            {formatBytes(Number(meta.wasted_bytes || 0))}
          </div>
          <pre className="mt-2 overflow-auto">{JSON.stringify(meta.duplicate_groups, null, 2)}</pre>
        </div>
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
      onExecute={handleExecute}
      beforeAfterSlot={renderExtras()}
    >
      {renderOptions()}
    </ToolWorkspace>
  );
}
