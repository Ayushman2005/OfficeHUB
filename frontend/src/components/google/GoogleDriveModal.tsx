import { useCallback, useEffect, useState } from 'react';
import { Check, ExternalLink, FileText, FolderOpen, HardDrive, RefreshCw, Search, X } from 'lucide-react';
import { toast } from 'sonner';
import { api, extractApiError } from '@/services/api';
import { useGoogleWorkspaceStore } from '@/stores/useGoogleWorkspaceStore';
import type { UploadedFileItem } from '@/types';
import { formatBytes } from '@/utils/format';
import { Button } from '@/components/ui/Button';
import { OfficeHubSpinner } from '@/components/ui/LoadingScreen';
import { Badge } from '@/components/ui/Primitives';

interface DriveFileRow {
  id: string;
  name: string;
  mime_type: string;
  size: number | null;
  modified_time?: string | null;
  web_view_link?: string | null;
  is_google_doc: boolean;
  export_extension?: string | null;
}

interface GoogleDriveModalProps {
  open: boolean;
  onClose: () => void;
  multiple?: boolean;
  acceptedExtensions?: string[];
  onImportComplete: (files: File[], uploadedRecords: UploadedFileItem[]) => void | Promise<void>;
}

export function GoogleDriveModal({
  open,
  onClose,
  multiple = false,
  acceptedExtensions = [],
  onImportComplete,
}: GoogleDriveModalProps) {
  const accessToken = useGoogleWorkspaceStore((s) => s.accessToken);
  const expiresAt = useGoogleWorkspaceStore((s) => s.expiresAt);
  const email = useGoogleWorkspaceStore((s) => s.email);
  const connecting = useGoogleWorkspaceStore((s) => s.connecting);
  const connect = useGoogleWorkspaceStore((s) => s.connect);
  const disconnect = useGoogleWorkspaceStore((s) => s.disconnect);

  const connected = Boolean(accessToken && expiresAt > Date.now() + 15_000);

  const [query, setQuery] = useState('');
  const [loadingList, setLoadingList] = useState(false);
  const [importing, setImporting] = useState(false);
  const [files, setFiles] = useState<DriveFileRow[]>([]);
  const [selectedIds, setSelectedIds] = useState<string[]>([]);

  const fetchFiles = useCallback(async (search = '') => {
    setLoadingList(true);
    try {
      const res = await api.get<{ files: DriveFileRow[] }>('/google/drive/files', {
        params: { q: search, page_size: 30 },
      });
      setFiles(res.data.files);
    } catch (err) {
      toast.error(extractApiError(err));
    } finally {
      setLoadingList(false);
    }
  }, []);

  useEffect(() => {
    if (!open) return;
    setSelectedIds([]);
    if (connected) {
      fetchFiles(query);
    }
  }, [open, connected, fetchFiles]);

  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') onClose();
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [open, onClose]);

  if (!open) return null;

  const isExtensionCompatible = (f: DriveFileRow) => {
    if (!acceptedExtensions.length) return true;
    const ext = (f.export_extension || (f.name.includes('.') ? `.${f.name.split('.').pop()}` : '')).toLowerCase();
    return acceptedExtensions.map((x) => x.toLowerCase()).includes(ext);
  };

  const toggleSelect = (id: string) => {
    if (!multiple) {
      setSelectedIds((prev) => (prev[0] === id ? [] : [id]));
      return;
    }
    setSelectedIds((prev) => (prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id]));
  };

  const handleConnect = async () => {
    try {
      await connect();
      toast.success('Connected Google Drive & Calendar');
    } catch (err) {
      toast.error(extractApiError(err));
    }
  };

  const handleImport = async () => {
    if (!selectedIds.length) return;
    setImporting(true);
    try {
      const browserFiles: File[] = [];
      const uploadedRecords: UploadedFileItem[] = [];

      for (const gid of selectedIds) {
        const res = await api.post<UploadedFileItem>('/google/drive/import', {
          google_file_id: gid,
        });
        const rec = res.data;
        uploadedRecords.push(rec);

        const blobRes = await api.get<Blob>(`/jobs/files/${rec.id}/download`, {
          responseType: 'blob',
        });
        browserFiles.push(new File([blobRes.data], rec.original_filename, { type: rec.mime_type }));
      }

      await onImportComplete(browserFiles, uploadedRecords);
      toast.success(`Imported ${browserFiles.length} file(s) from Google Drive`);
      onClose();
    } catch (err) {
      toast.error(extractApiError(err));
    } finally {
      setImporting(false);
    }
  };

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 p-3 backdrop-blur-xs sm:p-4"
      onClick={onClose}
    >
      <div
        role="dialog"
        aria-modal="true"
        aria-label="Import from Google Drive"
        className="flex max-h-[88vh] w-full max-w-2xl flex-col overflow-hidden rounded-2xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] text-[var(--text-primary)] shadow-2xl"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex items-center justify-between border-b border-[var(--border-subtle)] px-4 py-3.5 sm:px-5">
          <div className="flex items-center gap-2.5">
            <HardDrive className="h-4 w-4 shrink-0" />
            <div>
              <h2 className="text-sm font-semibold">Import from Google Drive</h2>
              {connected && email && <p className="text-[11px] text-zinc-500">{email}</p>}
            </div>
          </div>
          <div className="flex items-center gap-2">
            {connected && (
              <button
                type="button"
                onClick={disconnect}
                className="text-xs text-zinc-500 hover:text-zinc-950 hover:underline dark:hover:text-white"
              >
                Disconnect
              </button>
            )}
            <button
              type="button"
              onClick={onClose}
              className="flex h-8 w-8 items-center justify-center rounded-lg text-zinc-500 hover:bg-[var(--bg-muted)] hover:text-[var(--text-primary)]"
              aria-label="Close Google Drive picker"
            >
              <X className="h-4 w-4" />
            </button>
          </div>
        </div>

        {!connected ? (
          <div className="flex flex-col items-center justify-center gap-4 px-6 py-12 text-center">
            <div className="flex h-14 w-14 items-center justify-center rounded-2xl border border-[var(--border-subtle)] bg-[var(--bg-muted)]">
              <FolderOpen className="h-6 w-6" />
            </div>
            <div className="max-w-sm space-y-1">
              <h3 className="text-base font-semibold">Connect Google Workspace</h3>
              <p className="text-xs text-zinc-500">
                Sign in with Google to browse your Google Drive files, import Google Docs/Sheets/Slides, and save processed outputs back to Drive.
              </p>
            </div>
            <Button onClick={handleConnect} loading={connecting}>
              Connect Google Drive &amp; Calendar
            </Button>
          </div>
        ) : (
          <>
            <form
              onSubmit={(e) => {
                e.preventDefault();
                fetchFiles(query);
              }}
              className="flex items-center gap-2 border-b border-[var(--border-subtle)] px-4 py-3"
            >
              <div className="relative flex-1">
                <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-zinc-400" />
                <input
                  value={query}
                  onChange={(e) => setQuery(e.target.value)}
                  placeholder="Search your Google Drive files..."
                  className="h-9 w-full rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-canvas)] pl-9 pr-3 text-sm outline-none focus:border-zinc-950 dark:focus:border-white"
                />
              </div>
              <Button type="submit" size="sm" variant="secondary" disabled={loadingList}>
                Search
              </Button>
              <Button
                type="button"
                size="sm"
                variant="ghost"
                onClick={() => fetchFiles(query)}
                disabled={loadingList}
                aria-label="Refresh Drive files"
              >
                <RefreshCw className={`h-4 w-4 ${loadingList ? 'animate-spin' : ''}`} />
              </Button>
            </form>

            <div className="flex-1 overflow-y-auto px-3 py-2 sm:px-4">
              {loadingList ? (
                <div className="flex flex-col items-center justify-center gap-2 py-12 text-xs text-zinc-500">
                  <OfficeHubSpinner size="md" />
                  <span>Loading your Google Drive files...</span>
                </div>
              ) : files.length === 0 ? (
                <div className="py-12 text-center text-xs text-zinc-500">
                  No matching files found in your Google Drive.
                </div>
              ) : (
                <ul className="divide-y divide-[var(--border-subtle)]">
                  {files.map((f) => {
                    const selected = selectedIds.includes(f.id);
                    const compatible = isExtensionCompatible(f);
                    return (
                      <li key={f.id}>
                        <button
                          type="button"
                          disabled={!compatible}
                          onClick={() => toggleSelect(f.id)}
                          className={`flex w-full items-center justify-between gap-3 rounded-xl px-3 py-2.5 text-left text-sm transition-colors ${
                            selected
                              ? 'bg-zinc-950 text-white dark:bg-white dark:text-zinc-950'
                              : compatible
                                ? 'hover:bg-[var(--bg-muted)]'
                                : 'cursor-not-allowed opacity-45'
                          }`}
                        >
                          <div className="flex min-w-0 items-center gap-2.5">
                            <span
                              className={`flex h-5 w-5 shrink-0 items-center justify-center rounded-md border ${
                                selected
                                  ? 'border-current bg-white/15'
                                  : 'border-[var(--border-subtle)]'
                              }`}
                            >
                              {selected ? <Check className="h-3.5 w-3.5" /> : <FileText className="h-3 w-3 opacity-60" />}
                            </span>
                            <div className="min-w-0">
                              <div className="truncate font-medium">{f.name}</div>
                              <div className={`truncate text-[11px] ${selected ? 'opacity-80' : 'text-zinc-500'}`}>
                                {f.size ? formatBytes(f.size) : f.is_google_doc ? `Exports as ${f.export_extension}` : 'Google Workspace'}
                                {f.modified_time ? ` · ${new Date(f.modified_time).toLocaleDateString()}` : ''}
                              </div>
                            </div>
                          </div>
                          <div className="flex shrink-0 items-center gap-2">
                            {f.is_google_doc && (
                              <Badge tone={selected ? 'solid' : 'default'}>
                                {f.export_extension || 'Doc'}
                              </Badge>
                            )}
                            {f.web_view_link && (
                              <a
                                href={f.web_view_link}
                                target="_blank"
                                rel="noreferrer"
                                onClick={(e) => e.stopPropagation()}
                                className="rounded p-1 opacity-70 hover:opacity-100"
                                title="Open in Google Drive"
                              >
                                <ExternalLink className="h-3.5 w-3.5" />
                              </a>
                            )}
                          </div>
                        </button>
                      </li>
                    );
                  })}
                </ul>
              )}
            </div>

            <div className="flex items-center justify-between gap-3 border-t border-[var(--border-subtle)] px-4 py-3">
              <span className="text-xs text-zinc-500">
                {selectedIds.length} file(s) selected
                {acceptedExtensions.length ? ` · Tool accepts ${acceptedExtensions.join(', ')}` : ''}
              </span>
              <div className="flex items-center gap-2">
                <Button size="sm" variant="secondary" onClick={onClose}>
                  Cancel
                </Button>
                <Button
                  size="sm"
                  disabled={selectedIds.length === 0 || importing}
                  loading={importing}
                  onClick={handleImport}
                >
                  {importing ? 'Importing...' : 'Import to OfficeHub'}
                </Button>
              </div>
            </div>
          </>
        )}
      </div>
    </div>
  );
}
