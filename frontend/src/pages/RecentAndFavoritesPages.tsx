import { useQuery } from '@tanstack/react-query';
import { Link } from 'react-router-dom';
import { Clock, Download, Star } from 'lucide-react';
import { toast } from 'sonner';
import { api, extractApiError } from '@/services/api';
import { downloadProtectedFile } from '@/utils/download';
import { useToolCatalog } from '@/hooks/useCatalog';
import { useAuthStore } from '@/stores/useAuthStore';
import { useWorkspaceStore } from '@/stores/useWorkspaceStore';
import type { DashboardSummary, ProcessingJob } from '@/types';
import { formatBytes } from '@/utils/format';
import { Badge, Card } from '@/components/ui/Primitives';
import { GoogleDriveExportButton } from '@/components/google/GoogleDriveExportButton';

export function RecentFilesPage() {
  const authenticated = useAuthStore((s) => s.authenticated);
  const { data: jobs = [] } = useQuery({
    queryKey: ['jobs', 'recent'],
    queryFn: async () => (await api.get<ProcessingJob[]>('/jobs/?limit=30')).data,
  });
  const { data: summary } = useQuery({
    queryKey: ['users', 'dashboard-summary', authenticated],
    queryFn: async () => (await api.get<DashboardSummary>('/users/dashboard-summary')).data,
  });

  return (
    <div className="mx-auto max-w-5xl space-y-5 sm:space-y-6">
      <div>
        <h1 className="text-xl font-bold tracking-tight sm:text-2xl">Recent Files & Jobs</h1>
        <p className="mt-1 text-sm text-zinc-500">
          Temporary uploaded and processed files automatically expire after 60 minutes.
        </p>
      </div>

      {summary?.recent_files?.length ? (
        <Card className="space-y-3">
          <h2 className="text-sm font-semibold">Active Temporary Files</h2>
          <div className="divide-y divide-[var(--border-subtle)]">
            {summary.recent_files.map((f) => (
              <div key={f.id} className="flex flex-col items-stretch justify-between gap-2 py-2.5 text-sm sm:flex-row sm:items-center">
                <div className="min-w-0">
                  <div className="truncate font-medium">{f.original_filename}</div>
                  <div className="text-xs text-zinc-500">
                    {formatBytes(f.size_bytes)} · {f.is_output ? 'Processed Output' : 'Upload'}
                  </div>
                </div>
                <div className="flex flex-wrap items-center gap-2">
                  <GoogleDriveExportButton fileId={f.id} filename={f.original_filename} />
                  <button
                    type="button"
                    onClick={() =>
                      downloadProtectedFile(`/jobs/files/${f.id}/download`, f.original_filename).catch((err) =>
                        toast.error(extractApiError(err)),
                      )
                    }
                    className="inline-flex min-h-[40px] items-center justify-center gap-1.5 rounded-xl bg-zinc-950 px-3 py-1.5 text-xs font-medium text-white hover:bg-zinc-800 sm:min-h-[34px] dark:bg-white dark:text-zinc-950 dark:hover:bg-zinc-200"
                  >
                    <Download className="h-3.5 w-3.5" />
                    Download
                  </button>
                </div>
              </div>
            ))}
          </div>
        </Card>
      ) : null}

      <Card className="space-y-3">
        <h2 className="flex items-center gap-2 text-sm font-semibold">
          <Clock className="h-4 w-4 text-zinc-950 dark:text-white" />
          Recent Processing Jobs
        </h2>
        {jobs.length === 0 ? (
          <p className="text-sm text-zinc-500">No processing jobs yet in this session.</p>
        ) : (
          <div className="divide-y divide-[var(--border-subtle)]">
            {jobs.map((job) => (
              <div key={job.id} className="flex flex-wrap items-center justify-between gap-2 py-3 text-sm">
                <div>
                  <div className="font-medium">{job.tool_slug}</div>
                  <div className="text-xs text-zinc-500">{new Date(job.created_at).toLocaleString()}</div>
                </div>
                <div className="flex items-center gap-2">
                  <Badge
                    tone={
                      job.status === 'completed'
                        ? 'emerald'
                        : job.status === 'failed'
                          ? 'rose'
                          : 'indigo'
                    }
                  >
                    {job.status}
                  </Badge>
                  {job.output_files[0] && (
                    <div className="flex items-center gap-2">
                      <GoogleDriveExportButton
                        fileId={job.output_files[0].id}
                        filename={job.output_files[0].original_filename}
                        variant="ghost"
                      />
                      <button
                        type="button"
                        onClick={() =>
                          downloadProtectedFile(
                            `/jobs/files/${job.output_files[0].id}/download`,
                            job.output_files[0].original_filename,
                          ).catch((err) => toast.error(extractApiError(err)))
                        }
                        className="text-xs font-semibold text-zinc-950 underline dark:text-white"
                      >
                        Download
                      </button>
                    </div>
                  )}
                </div>
              </div>
            ))}
          </div>
        )}
      </Card>
    </div>
  );
}

export function FavoritesPage() {
  const { data: tools = [] } = useToolCatalog();
  const favorites = useWorkspaceStore((s) => s.favorites);
  const toggleFavorite = useWorkspaceStore((s) => s.toggleFavorite);
  const authenticated = useAuthStore((s) => s.authenticated);

  const favTools = tools.filter((t) => favorites.includes(t.slug));

  return (
    <div className="mx-auto max-w-5xl space-y-5 sm:space-y-6">
      <div>
        <h1 className="text-xl font-bold tracking-tight sm:text-2xl">Favorite Tools</h1>
        <p className="mt-1 text-sm text-zinc-500">Quick shortcuts to your pinned productivity tools.</p>
      </div>

      {favTools.length === 0 ? (
        <Card className="py-12 text-center text-sm text-zinc-500">
          No favorites yet. Click the star icon on any tool to pin it here.
        </Card>
      ) : (
        <div className="grid gap-3 sm:grid-cols-2 sm:gap-4 lg:grid-cols-3">
          {favTools.map((tool) => (
            <Card key={tool.slug} className="flex flex-col justify-between space-y-3">
              <div>
                <div className="flex items-start justify-between gap-2">
                  <Link to={`/tools/${tool.slug}`} className="font-semibold hover:underline">
                    {tool.name}
                  </Link>
                  <button
                    type="button"
                    onClick={() => toggleFavorite(tool.slug, authenticated)}
                    className="flex min-h-[36px] min-w-[36px] items-center justify-center rounded-lg"
                    aria-label={`Remove ${tool.name} from favorites`}
                  >
                    <Star className="h-4 w-4 fill-zinc-950 text-zinc-950 dark:fill-white dark:text-white" />
                  </button>
                </div>
                <p className="mt-1 text-xs text-zinc-500">{tool.description}</p>
              </div>
              <Link to={`/tools/${tool.slug}`} className="text-xs font-semibold text-zinc-950 hover:underline dark:text-white">
                Launch Tool →
              </Link>
            </Card>
          ))}
        </div>
      )}
    </div>
  );
}
