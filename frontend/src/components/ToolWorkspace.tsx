import { useEffect, useMemo, useState, type ReactNode } from 'react';
import { Link } from 'react-router-dom';
import { useDropzone } from 'react-dropzone';
import {
  AlertCircle,
  Archive,
  ArrowRight,
  CheckCircle2,
  Download,
  File as FileIcon,
  HardDrive,
  Info,
  Play,
  RotateCcw,
  Star,
  Trash2,
  UploadCloud,
  XCircle,
} from 'lucide-react';
import { useToolCatalog } from '@/hooks/useCatalog';
import type { useJobRunner } from '@/hooks/useJobRunner';
import { useAuthStore } from '@/stores/useAuthStore';
import { useWorkspaceStore } from '@/stores/useWorkspaceStore';
import type { ToolDefinition } from '@/types';
import { toast } from 'sonner';
import { extractApiError } from '@/services/api';
import { downloadProtectedFile } from '@/utils/download';
import { formatBytes, formatDurationMs } from '@/utils/format';
import { Badge, Card, ProgressBar } from './ui/Primitives';
import { Button } from './ui/Button';
import { OfficeHubSpinner } from './ui/LoadingScreen';
import { GoogleDriveModal } from './google/GoogleDriveModal';
import { GoogleDriveExportButton } from './google/GoogleDriveExportButton';

interface ToolWorkspaceProps {
  tool: ToolDefinition;
  runner: ReturnType<typeof useJobRunner>;
  files: File[];
  setFiles: (files: File[]) => void;
  requireFiles?: boolean;
  optionalFiles?: boolean;
  disableExecute?: boolean;
  onExecute: () => void;
  executeLabel?: string;
  children?: ReactNode;
  beforeAfterSlot?: ReactNode;
  previewSlot?: ReactNode;
}

export function ToolWorkspace({
  tool,
  runner,
  files,
  setFiles,
  requireFiles = true,
  optionalFiles = false,
  disableExecute = false,
  onExecute,
  executeLabel = 'Process Now',
  children,
  beforeAfterSlot,
  previewSlot,
}: ToolWorkspaceProps) {
  const { data: catalog = [] } = useToolCatalog();
  const authenticated = useAuthStore((s) => s.authenticated);
  const favorites = useWorkspaceStore((s) => s.favorites);
  const toggleFavorite = useWorkspaceStore((s) => s.toggleFavorite);
  const recordToolVisit = useWorkspaceStore((s) => s.recordToolVisit);
  const [validationError, setValidationError] = useState<string | null>(null);
  const [driveOpen, setDriveOpen] = useState(false);

  useEffect(() => {
    recordToolVisit(tool.slug);
  }, [tool.slug, recordToolVisit]);

  const isFav = favorites.includes(tool.slug);

  const acceptObj = useMemo(() => {
    if (!tool.accepted_extensions.length) return undefined;
    return { 'application/octet-stream': tool.accepted_extensions };
  }, [tool.accepted_extensions]);

  const maxBytes = tool.max_file_size_mb * 1024 * 1024;

  const { getRootProps, getInputProps, isDragActive } = useDropzone({
    multiple: tool.supports_batch,
    maxSize: maxBytes,
    onDrop: (accepted, rejected) => {
      setValidationError(null);
      if (rejected.length > 0) {
        const firstErr = rejected[0].errors[0]?.message || 'Unsupported or oversized file.';
        setValidationError(firstErr);
      }
      if (accepted.length > 0) {
        const filtered = tool.accepted_extensions.length
          ? accepted.filter((f) => {
              const ext = `.${f.name.split('.').pop()?.toLowerCase() ?? ''}`;
              return tool.accepted_extensions.includes(ext);
            })
          : accepted;
        if (filtered.length < accepted.length) {
          setValidationError(`Only ${tool.accepted_extensions.join(', ')} files are supported.`);
        }
        if (filtered.length > 0) {
          setFiles(tool.supports_batch ? [...files, ...filtered] : [filtered[0]]);
        }
      }
    },
  });

  const [imagePreviews, setImagePreviews] = useState<Array<{ name: string; url: string }>>([]);

  useEffect(() => {
    const created = files
      .filter((f) => f.type.startsWith('image/'))
      .slice(0, 4)
      .map((f) => ({ name: f.name, url: URL.createObjectURL(f) }));
    setImagePreviews(created);
    return () => {
      created.forEach((p) => URL.revokeObjectURL(p.url));
    };
  }, [files]);

  const relatedTools = useMemo(
    () => tool.related_slugs.map((slug) => catalog.find((t) => t.slug === slug)).filter(Boolean) as ToolDefinition[],
    [catalog, tool.related_slugs],
  );

  const isRunning = runner.phase === 'uploading' || runner.phase === 'processing';
  const origBytes = Number(runner.job?.result_metadata?.original_bytes ?? 0);
  const procBytes = Number(runner.job?.result_metadata?.processed_bytes ?? 0);
  const savingsPct =
    origBytes > 0 && procBytes > 0 && procBytes < origBytes
      ? Math.round(((origBytes - procBytes) / origBytes) * 100)
      : null;

  const handleStartOver = () => {
    setFiles([]);
    setValidationError(null);
    runner.reset();
  };

  return (
    <div className="mx-auto max-w-5xl space-y-5 sm:space-y-6">
      {/* 1. Tool header */}
      <div className="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between sm:gap-4">
        <div className="min-w-0">
          <div className="flex flex-wrap items-center gap-2">
            <h1 className="text-xl font-bold tracking-tight text-zinc-950 sm:text-2xl dark:text-white">{tool.name}</h1>
            <Badge tone="indigo">{tool.category.toUpperCase()}</Badge>
            {tool.supports_client_local && <Badge tone="emerald">Browser Instant</Badge>}
            {tool.experimental && <Badge tone="amber">Experimental</Badge>}
          </div>
          <p className="mt-1.5 text-sm text-zinc-600 dark:text-zinc-400">{tool.description}</p>
          {tool.limitation_note && (
            <div className="mt-2 inline-flex items-center gap-1.5 rounded-lg border border-zinc-300 bg-zinc-100 px-3 py-1 text-xs text-zinc-800 dark:border-zinc-700 dark:bg-zinc-900 dark:text-zinc-200">
              <Info className="h-3.5 w-3.5 shrink-0" />
              <span>{tool.limitation_note}</span>
            </div>
          )}
        </div>

        <Button
          variant="secondary"
          size="sm"
          onClick={() => toggleFavorite(tool.slug, authenticated)}
          aria-label={isFav ? 'Remove from favorites' : 'Add to favorites'}
          className="self-start shrink-0"
        >
          <Star className={`h-4 w-4 ${isFav ? 'fill-zinc-950 text-zinc-950 dark:fill-white dark:text-white' : 'text-zinc-400'}`} />
          {isFav ? 'Favorited' : 'Favorite'}
        </Button>
      </div>

      {/* 2, 3, 4. Dropzone + File validation + Selected files */}
      {(requireFiles || optionalFiles) && (
        <Card className="space-y-4">
          <div
            {...getRootProps()}
            className={`flex cursor-pointer flex-col items-center justify-center rounded-2xl border-2 border-dashed px-4 py-8 text-center transition-colors touch-manipulation sm:px-6 sm:py-10 ${
              isDragActive
                ? 'border-zinc-950 bg-zinc-100 dark:border-white dark:bg-zinc-900'
                : 'border-zinc-300 hover:border-zinc-950 dark:border-zinc-700 dark:hover:border-white'
            }`}
          >
            <input {...getInputProps()} accept={acceptObj ? tool.accepted_extensions.join(',') : undefined} />
            <div className="mb-3 rounded-2xl border border-[var(--border-subtle)] bg-zinc-100 p-3 text-zinc-950 dark:bg-zinc-900 dark:text-white">
              <UploadCloud className="h-7 w-7" />
            </div>
            <p className="text-sm font-semibold text-zinc-900 dark:text-white">
              {isDragActive ? 'Drop files here...' : 'Drag & drop files here, or tap to browse'}
            </p>
            <p className="mt-1 text-xs text-zinc-500 dark:text-zinc-400">
              {tool.accepted_extensions.length
                ? `Accepted: ${tool.accepted_extensions.join(', ')}`
                : 'Any supported file format'}
              {' · '}
              {tool.supports_batch ? 'Multiple files supported' : 'Single file'}
              {' · '}Max {tool.max_file_size_mb} MB
            </p>
          </div>

          <div className="flex flex-wrap items-center justify-between gap-2">
            <span className="text-[11px] text-zinc-500">Or pull directly from cloud storage:</span>
            <Button type="button" size="sm" variant="secondary" onClick={() => setDriveOpen(true)}>
              <HardDrive className="h-3.5 w-3.5" />
              Import from Google Drive
            </Button>
          </div>

          <GoogleDriveModal
            open={driveOpen}
            onClose={() => setDriveOpen(false)}
            multiple={tool.supports_batch}
            acceptedExtensions={tool.accepted_extensions}
            onImportComplete={(imported) => {
              if (!imported.length) return;
              setValidationError(null);
              setFiles(tool.supports_batch ? [...files, ...imported] : [imported[0]]);
            }}
          />

          {validationError && (
            <div className="flex items-center gap-2 rounded-xl border border-zinc-950 bg-zinc-100 px-3 py-2 text-xs text-zinc-950 dark:border-white dark:bg-zinc-900 dark:text-white">
              <AlertCircle className="h-4 w-4 shrink-0" />
              <span>{validationError}</span>
            </div>
          )}

          {files.length > 0 && (
            <div className="space-y-2">
              <div className="flex items-center justify-between text-xs font-medium text-zinc-500">
                <span>{files.length} file(s) selected</span>
                <button
                  type="button"
                  onClick={() => setFiles([])}
                  className="min-h-[36px] px-2 font-medium text-zinc-950 underline underline-offset-4 dark:text-white"
                >
                  Clear all
                </button>
              </div>
              <ul className="divide-y divide-[var(--border-subtle)] rounded-xl border border-[var(--border-subtle)]">
                {files.map((file, idx) => (
                  <li key={`${file.name}-${idx}`} className="flex min-h-[44px] items-center justify-between gap-2 px-3 py-2 text-sm">
                    <div className="flex min-w-0 items-center gap-2.5">
                      <FileIcon className="h-4 w-4 shrink-0 text-zinc-950 dark:text-white" />
                      <span className="truncate font-medium text-zinc-900 dark:text-zinc-100">{file.name}</span>
                      <span className="shrink-0 text-xs text-zinc-500">{formatBytes(file.size)}</span>
                    </div>
                    <button
                      type="button"
                      onClick={() => setFiles(files.filter((_, i) => i !== idx))}
                      className="flex min-h-[40px] min-w-[40px] shrink-0 items-center justify-center rounded-lg text-zinc-400 transition-colors hover:bg-zinc-100 hover:text-zinc-950 dark:hover:bg-zinc-900 dark:hover:text-white"
                      aria-label={`Remove ${file.name}`}
                    >
                      <Trash2 className="h-4 w-4" />
                    </button>
                  </li>
                ))}
              </ul>
            </div>
          )}

          {/* 5. File Preview */}
          {previewSlot}
          {!previewSlot && imagePreviews.length > 0 && (
            <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
              {imagePreviews.map((img) => (
                <div key={img.url} className="overflow-hidden rounded-xl border border-[var(--border-subtle)]">
                  <img src={img.url} alt={img.name} className="h-28 w-full object-cover" />
                  <div className="truncate px-2 py-1 text-[11px] text-zinc-500">{img.name}</div>
                </div>
              ))}
            </div>
          )}
        </Card>
      )}

      {/* 6. Custom Processing Options */}
      {children && <Card className="space-y-4">{children}</Card>}

      {/* Action Bar + 7. Real-time Progress + 8. Cancel + 12. Start Over */}
      <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <div className="flex flex-col gap-2.5 sm:flex-row sm:items-center sm:gap-3">
          <Button
            onClick={onExecute}
            disabled={isRunning || disableExecute || (requireFiles && files.length === 0)}
            size="lg"
            className="w-full sm:w-auto"
          >
            {isRunning ? <OfficeHubSpinner size="sm" /> : <Play className="h-4 w-4" />}
            {isRunning ? 'Processing...' : executeLabel}
          </Button>
          {isRunning && runner.job && (
            <Button variant="danger" size="md" onClick={runner.cancel} className="w-full sm:w-auto">
              <XCircle className="h-4 w-4" />
              Cancel
            </Button>
          )}
        </div>
        {(files.length > 0 || runner.phase !== 'idle') && (
          <Button variant="secondary" onClick={handleStartOver} className="w-full sm:w-auto">
            <RotateCcw className="h-4 w-4" />
            Start Over
          </Button>
        )}
      </div>

      {isRunning && (
        <Card className="space-y-2">
          <div className="flex items-center justify-between text-xs font-medium text-zinc-700 dark:text-zinc-300">
            <span>{runner.stageMessage || 'Working...'}</span>
            <span>{runner.phase === 'uploading' ? runner.uploadProgress : runner.jobProgress}%</span>
          </div>
          <ProgressBar value={runner.phase === 'uploading' ? runner.uploadProgress : runner.jobProgress} />
        </Card>
      )}

      {runner.error && (
        <Card className="border-zinc-950 bg-zinc-100 dark:border-white dark:bg-zinc-900">
          <div className="flex items-start gap-2.5 text-sm text-zinc-950 dark:text-white">
            <AlertCircle className="mt-0.5 h-5 w-5 shrink-0" />
            <div>
              <div className="font-semibold">Processing Error</div>
              <p className="mt-0.5 text-xs text-zinc-700 dark:text-zinc-300">{runner.error}</p>
            </div>
          </div>
        </Card>
      )}

      {/* 9, 10, 11. Before/After comparison + Individual & ZIP Downloads */}
      {runner.phase === 'completed' && runner.job && (
        <Card className="space-y-4 border-zinc-950/30 dark:border-white/30">
          <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
            <div className="flex flex-wrap items-center gap-2 text-zinc-950 dark:text-white">
              <CheckCircle2 className="h-5 w-5 shrink-0" />
              <span className="font-semibold">Processing Complete</span>
              <span className="text-xs text-zinc-500">
                ({formatDurationMs(runner.job.duration_ms)} · Engine: {runner.job.engine_used})
              </span>
            </div>

            {runner.job.output_files.length > 1 && (
              <button
                type="button"
                onClick={() =>
                  downloadProtectedFile(runner.getZipDownloadUrl(runner.job!.id), `${tool.slug}_outputs.zip`).catch((err) =>
                    toast.error(extractApiError(err)),
                  )
                }
                className="inline-flex min-h-[42px] items-center justify-center gap-2 rounded-xl bg-zinc-950 px-3.5 py-2 text-xs font-medium text-white hover:bg-zinc-800 dark:bg-white dark:text-zinc-950 dark:hover:bg-zinc-200"
              >
                <Archive className="h-4 w-4" />
                Download All as ZIP
              </button>
            )}
          </div>

          {origBytes > 0 && procBytes > 0 && (
            <div className="grid grid-cols-3 gap-2 rounded-xl bg-[var(--bg-muted)] p-2.5 text-center text-xs sm:gap-3 sm:p-3">
              <div>
                <div className="text-zinc-500">Original Size</div>
                <div className="mt-0.5 font-semibold text-zinc-950 dark:text-white">{formatBytes(origBytes)}</div>
              </div>
              <div>
                <div className="text-zinc-500">Processed Size</div>
                <div className="mt-0.5 font-semibold text-zinc-950 dark:text-white">{formatBytes(procBytes)}</div>
              </div>
              <div>
                <div className="text-zinc-500">Difference</div>
                <div className="mt-0.5 font-semibold text-zinc-950 dark:text-white">
                  {savingsPct !== null ? `-${savingsPct}% smaller` : 'Optimized'}
                </div>
              </div>
            </div>
          )}

          {beforeAfterSlot}

          {runner.job.output_files.length > 0 && (
            <div className="space-y-2">
              {runner.job.output_files.map((out) => (
                <div
                  key={out.id}
                  className="flex flex-col items-stretch justify-between gap-2.5 rounded-xl border border-[var(--border-subtle)] px-3.5 py-3 sm:flex-row sm:items-center"
                >
                  <div className="min-w-0">
                    <div className="truncate text-sm font-medium text-zinc-950 dark:text-white">
                      {out.original_filename}
                    </div>
                    <div className="text-xs text-zinc-500">
                      {formatBytes(out.size_bytes)} · {out.mime_type}
                    </div>
                  </div>
                  <div className="flex flex-wrap items-center gap-2">
                    <GoogleDriveExportButton fileId={out.id} filename={out.original_filename} />
                    <button
                      type="button"
                      onClick={() =>
                        downloadProtectedFile(runner.getDownloadUrl(out.id), out.original_filename).catch((err) =>
                          toast.error(extractApiError(err)),
                        )
                      }
                      className="inline-flex min-h-[42px] items-center justify-center gap-1.5 rounded-xl bg-zinc-950 px-3.5 py-2 text-xs font-medium text-white hover:bg-zinc-800 sm:min-h-[36px] sm:py-1.5 dark:bg-white dark:text-zinc-950 dark:hover:bg-zinc-200"
                    >
                      <Download className="h-3.5 w-3.5" />
                      Download
                    </button>
                  </div>
                </div>
              ))}
            </div>
          )}
        </Card>
      )}

      {/* 13. Related Tools */}
      {relatedTools.length > 0 && (
        <div className="pt-2">
          <h2 className="mb-3 text-sm font-semibold text-zinc-700 dark:text-zinc-300">Related Tools</h2>
          <div className="grid gap-3 sm:grid-cols-3">
            {relatedTools.map((rel) => (
              <Link
                key={rel.slug}
                to={`/tools/${rel.slug}`}
                className="bento-card flex min-h-[56px] items-center justify-between p-3.5 text-sm"
              >
                <div className="min-w-0">
                  <div className="truncate font-medium text-zinc-950 dark:text-white">{rel.name}</div>
                  <div className="truncate text-xs text-zinc-500">{rel.description}</div>
                </div>
                <ArrowRight className="ml-2 h-4 w-4 shrink-0 text-zinc-950 dark:text-white" />
              </Link>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}
