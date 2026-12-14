import { useMemo, useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { useDropzone } from 'react-dropzone';
import { useQuery } from '@tanstack/react-query';
import { toast } from 'sonner';
import { motion } from 'framer-motion';
import {
  ArrowRight,
  Clock,
  FileText,
  HardDrive,
  Star,
  TrendingUp,
  UploadCloud,
  Zap,
} from 'lucide-react';
import { Area, AreaChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import { api, extractApiError } from '@/services/api';
import { useRuntimeCapabilities, useToolCatalog } from '@/hooks/useCatalog';
import { useAuthStore } from '@/stores/useAuthStore';
import { useThemeStore } from '@/stores/useThemeStore';
import { useWorkspaceStore } from '@/stores/useWorkspaceStore';
import type { DashboardSummary, ToolDefinition } from '@/types';
import { formatBytes } from '@/utils/format';
import { Badge, Card, Skeleton } from '@/components/ui/Primitives';
import { Button } from '@/components/ui/Button';
import { OfficeHubLogo, OfficeHubMonogram } from '@/components/OfficeHubLogo';
import { GoogleCalendarPanel } from '@/components/google/GoogleCalendarPanel';
import { GoogleDriveModal } from '@/components/google/GoogleDriveModal';

export function DashboardPage() {
  const { user, authenticated } = useAuthStore();
  const resolvedTheme = useThemeStore((s) => s.resolved);
  const monochromeStroke = resolvedTheme === 'dark' ? '#fafafa' : '#09090b';
  const { data: tools = [], isLoading: catalogLoading } = useToolCatalog();
  const { data: caps } = useRuntimeCapabilities();
  const favorites = useWorkspaceStore((s) => s.favorites);
  const recentTools = useWorkspaceStore((s) => s.recentTools);
  const navigate = useNavigate();

  const [recommended, setRecommended] = useState<Array<{ slug: string; name: string; category: string; description: string }>>([]);
  const [droppedName, setDroppedName] = useState<string | null>(null);
  const [driveOpen, setDriveOpen] = useState(false);

  const { data: summary } = useQuery({
    queryKey: ['users', 'dashboard-summary', authenticated],
    queryFn: async () => (await api.get<DashboardSummary>('/users/dashboard-summary')).data,
  });

  const { getRootProps, getInputProps, isDragActive } = useDropzone({
    multiple: false,
    onDrop: async (accepted) => {
      const f = accepted[0];
      if (!f) return;
      setDroppedName(f.name);
      try {
        const res = await api.get<{ recommended: Array<{ slug: string; name: string; category: string; description: string }> }>(
          '/system/recommend',
          { params: { filename: f.name } },
        );
        setRecommended(res.data.recommended);
      } catch (err) {
        setRecommended([]);
        toast.error(extractApiError(err));
      }
    },
  });

  const toolMap = useMemo(() => new Map(tools.map((t) => [t.slug, t])), [tools]);

  const favoriteToolObjs = useMemo(
    () => favorites.map((slug) => toolMap.get(slug)).filter(Boolean) as ToolDefinition[],
    [favorites, toolMap],
  );

  const recentToolObjs = useMemo(
    () => recentTools.map((slug) => toolMap.get(slug)).filter(Boolean) as ToolDefinition[],
    [recentTools, toolMap],
  );

  const quickAccess = useMemo(
    () =>
      ['pdf-merge', 'pdf-compress', 'image-compress', 'image-bg-remove', 'spreadsheet-studio', 'media-extract-audio']
        .map((s) => toolMap.get(s))
        .filter(Boolean) as ToolDefinition[],
    [toolMap],
  );

  const chartData = summary?.activity_chart?.length
    ? summary.activity_chart
    : [
        { day: 'Mon', jobs: 0 },
        { day: 'Tue', jobs: 0 },
        { day: 'Wed', jobs: 0 },
        { day: 'Thu', jobs: 0 },
        { day: 'Fri', jobs: 0 },
      ];

  return (
    <motion.div
      initial={{ opacity: 0, y: 8 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ duration: 0.2 }}
      className="mx-auto max-w-7xl space-y-5 sm:space-y-6"
    >
      {/* Welcome Banner */}
      <div className="relative overflow-hidden rounded-3xl border border-zinc-800 bg-zinc-950 p-5 text-white shadow-sm sm:p-8 dark:bg-zinc-900">
        <OfficeHubMonogram className="pointer-events-none absolute -right-8 -bottom-6 h-48 w-96 text-white/10" />
        <div className="relative z-10 flex flex-col justify-between gap-4 sm:flex-row sm:flex-wrap sm:items-center">
          <div>
            <div className="inline-flex items-center gap-2 rounded-full border border-white/15 bg-white/10 px-3 py-1 text-xs font-medium">
              <OfficeHubLogo variant="mark" inverted size="sm" className="bg-transparent px-0 py-0" />
              All-in-One Workspace
            </div>
            <h1 className="mt-3 text-xl font-bold tracking-tight sm:text-3xl">
              {user ? `Welcome back, ${user.full_name || user.email.split('@')[0]}` : 'Welcome to OfficeHub'}
            </h1>
            <p className="mt-1 max-w-xl text-sm text-zinc-300">
              Process PDFs, images, Office documents, spreadsheets, media, and daily tasks seamlessly in one place.
            </p>
          </div>
          <div className="flex flex-col gap-2 sm:flex-row sm:flex-wrap">
            <Link
              to="/tools"
              className="inline-flex min-h-[44px] w-full items-center justify-center gap-2 rounded-xl bg-white px-4 py-2.5 text-sm font-semibold text-zinc-950 hover:bg-zinc-200 sm:w-auto"
            >
              Explore All {tools.length || '60+'} Tools
              <ArrowRight className="h-4 w-4" />
            </Link>
            <Link
              to="/workspace"
              className="inline-flex min-h-[44px] w-full items-center justify-center gap-2 rounded-xl border border-white/25 bg-white/10 px-4 py-2.5 text-sm font-semibold text-white hover:bg-white/20 sm:w-auto"
            >
              My Workspace
            </Link>
          </div>
        </div>
      </div>

      {/* Bento Grid Top Row: Quick Upload Recommender + Stats */}
      <div className="grid gap-4 sm:gap-5 lg:grid-cols-12">
        <Card className="min-w-0 space-y-4 lg:col-span-5">
          <div className="flex items-center justify-between">
            <h2 className="text-sm font-semibold">Smart Quick Upload</h2>
            <Badge tone="indigo">Auto-Suggest</Badge>
          </div>
          <div
            {...getRootProps()}
            className={`flex cursor-pointer flex-col items-center justify-center rounded-2xl border-2 border-dashed px-4 py-7 text-center transition-colors touch-manipulation ${
              isDragActive
                ? 'border-zinc-950 bg-zinc-100 dark:border-white dark:bg-zinc-900'
                : 'border-zinc-300 hover:border-zinc-950 dark:border-zinc-700 dark:hover:border-white'
            }`}
          >
            <input {...getInputProps()} />
            <UploadCloud className="mb-2 h-6 w-6 text-zinc-950 dark:text-white" />
            <p className="text-sm font-medium">Drop any file for instant tool recommendations</p>
            <p className="mt-0.5 text-xs text-zinc-500">PDF, DOCX, XLSX, PNG, HEIC, MP4, ZIP &amp; more</p>
          </div>

          <div className="flex flex-wrap items-center justify-between gap-2">
            <span className="text-[11px] text-zinc-500">Or analyze a file from Google Drive:</span>
            <Button type="button" size="sm" variant="secondary" onClick={() => setDriveOpen(true)}>
              <HardDrive className="h-3.5 w-3.5" />
              Import from Drive
            </Button>
          </div>

          <GoogleDriveModal
            open={driveOpen}
            onClose={() => setDriveOpen(false)}
            onImportComplete={async (imported) => {
              const f = imported[0];
              if (!f) return;
              setDroppedName(f.name);
              try {
                const res = await api.get<{ recommended: Array<{ slug: string; name: string; category: string; description: string }> }>(
                  '/system/recommend',
                  { params: { filename: f.name } },
                );
                setRecommended(res.data.recommended);
              } catch (err) {
                toast.error(extractApiError(err));
              }
            }}
          />

          {droppedName && (
            <div className="space-y-2">
              <div className="text-xs font-medium text-zinc-500">Recommended for {droppedName}:</div>
              <div className="flex flex-wrap gap-2">
                {recommended.map((item) => (
                  <button
                    key={item.slug}
                    type="button"
                    onClick={() => navigate(`/tools/${item.slug}`)}
                    className="inline-flex min-h-[38px] items-center gap-1.5 rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-muted)] px-3 py-1.5 text-xs font-medium text-zinc-950 hover:bg-zinc-200 dark:text-white dark:hover:bg-zinc-800"
                  >
                    <Zap className="h-3.5 w-3.5" />
                    {item.name}
                  </button>
                ))}
              </div>
            </div>
          )}
        </Card>

        {/* Activity Chart + Storage + Capabilities */}
        <Card className="flex min-w-0 flex-col justify-between space-y-4 lg:col-span-7">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <h2 className="text-sm font-semibold">Processing Activity (7 Days)</h2>
              <p className="text-xs text-zinc-500">Jobs completed &amp; temporary storage footprint</p>
            </div>
            <div className="flex items-center gap-4 text-xs">
              <div className="flex items-center gap-1.5">
                <TrendingUp className="h-4 w-4 text-zinc-950 dark:text-white" />
                <span className="font-semibold">{summary?.total_jobs ?? 0}</span> jobs
              </div>
              <div className="flex items-center gap-1.5">
                <HardDrive className="h-4 w-4 text-zinc-700 dark:text-zinc-300" />
                <span className="font-semibold">{formatBytes(summary?.active_storage_bytes ?? 0)}</span> active
              </div>
            </div>
          </div>

          <div className="h-44 w-full min-w-0">
            <ResponsiveContainer width="100%" height="100%">
              <AreaChart data={chartData}>
                <defs>
                  <linearGradient id="officehubMonoArea" x1="0" y1="0" x2="0" y2="1">
                    <stop offset="5%" stopColor={monochromeStroke} stopOpacity={0.25} />
                    <stop offset="95%" stopColor={monochromeStroke} stopOpacity={0} />
                  </linearGradient>
                </defs>
                <XAxis dataKey="day" tick={{ fontSize: 11 }} stroke="#71717a" />
                <YAxis allowDecimals={false} tick={{ fontSize: 11 }} stroke="#71717a" width={28} />
                <Tooltip />
                <Area type="monotone" dataKey="jobs" stroke={monochromeStroke} strokeWidth={2} fill="url(#officehubMonoArea)" />
              </AreaChart>
            </ResponsiveContainer>
          </div>

          {caps && (
            <div className="flex flex-wrap gap-2 pt-1 text-[11px] text-zinc-500">
              <Badge tone="slate">OCR: {caps.ocr_engine}</Badge>
              <Badge tone="slate">FFmpeg: {caps.ffmpeg_source}</Badge>
              <Badge tone="slate">Office→PDF: {caps.office_pdf_engine}</Badge>
              <Badge tone="slate">Retention: {caps.retention_minutes}m</Badge>
            </div>
          )}
        </Card>
      </div>

      {/* Google Calendar & Quick Schedule */}
      <GoogleCalendarPanel compact />

      {/* Quick Access */}
      <div>
        <div className="mb-3 flex items-center justify-between">
          <h2 className="text-base font-semibold">Quick-Access Tools</h2>
          <Link to="/tools" className="text-xs font-medium text-zinc-950 hover:underline dark:text-white">
            View all tools
          </Link>
        </div>
        {catalogLoading ? (
          <div className="grid gap-3 sm:grid-cols-2 sm:gap-4 lg:grid-cols-3">
            {[1, 2, 3].map((i) => (
              <Skeleton key={i} className="h-24" />
            ))}
          </div>
        ) : (
          <div className="grid gap-3 sm:grid-cols-2 sm:gap-4 lg:grid-cols-3">
            {quickAccess.map((tool) => (
              <Link key={tool.slug} to={`/tools/${tool.slug}`} className="bento-card flex flex-col justify-between p-4">
                <div className="flex items-start justify-between gap-2">
                  <div className="font-semibold text-zinc-950 dark:text-white">{tool.name}</div>
                  <Badge tone="indigo">{tool.category}</Badge>
                </div>
                <p className="mt-2 line-clamp-2 text-xs text-zinc-500 dark:text-zinc-400">{tool.description}</p>
              </Link>
            ))}
          </div>
        )}
      </div>

      {/* Favorites, Recent Tools & Recent Files */}
      <div className="grid gap-4 sm:gap-5 lg:grid-cols-3">
        <Card className="min-w-0 space-y-3">
          <div className="flex items-center justify-between">
            <h3 className="flex items-center gap-2 text-sm font-semibold">
              <Star className="h-4 w-4 text-zinc-950 dark:text-white" />
              Favorite Tools
            </h3>
            <Link to="/favorites" className="text-xs text-zinc-950 hover:underline dark:text-white">
              Manage
            </Link>
          </div>
          {favoriteToolObjs.length === 0 ? (
            <p className="text-xs text-zinc-500">Star any tool to pin it here.</p>
          ) : (
            <ul className="space-y-1.5">
              {favoriteToolObjs.slice(0, 5).map((t) => (
                <li key={t.slug}>
                  <Link
                    to={`/tools/${t.slug}`}
                    className="flex min-h-[40px] items-center justify-between rounded-xl px-2.5 py-2 text-sm hover:bg-[var(--bg-muted)]"
                  >
                    <span className="truncate">{t.name}</span>
                    <ArrowRight className="h-3.5 w-3.5 shrink-0 text-zinc-400" />
                  </Link>
                </li>
              ))}
            </ul>
          )}
        </Card>

        <Card className="min-w-0 space-y-3">
          <h3 className="flex items-center gap-2 text-sm font-semibold">
            <Clock className="h-4 w-4 text-zinc-950 dark:text-white" />
            Recently Used Tools
          </h3>
          {recentToolObjs.length === 0 ? (
            <p className="text-xs text-zinc-500">Tools you open appear here automatically.</p>
          ) : (
            <ul className="space-y-1.5">
              {recentToolObjs.slice(0, 5).map((t) => (
                <li key={t.slug}>
                  <Link
                    to={`/tools/${t.slug}`}
                    className="flex min-h-[40px] items-center justify-between rounded-xl px-2.5 py-2 text-sm hover:bg-[var(--bg-muted)]"
                  >
                    <span className="truncate">{t.name}</span>
                    <span className="ml-2 shrink-0 text-[10px] uppercase text-zinc-400">{t.category}</span>
                  </Link>
                </li>
              ))}
            </ul>
          )}
        </Card>

        <Card className="min-w-0 space-y-3">
          <div className="flex items-center justify-between">
            <h3 className="flex items-center gap-2 text-sm font-semibold">
              <FileText className="h-4 w-4 text-zinc-950 dark:text-white" />
              Recent Processed Files
            </h3>
            <Link to="/recent-files" className="text-xs text-zinc-950 hover:underline dark:text-white">
              See all
            </Link>
          </div>
          {!summary?.recent_files?.length ? (
            <p className="text-xs text-zinc-500">
              {authenticated ? 'No active temporary files right now.' : 'Sign in to sync recent file history across sessions.'}
            </p>
          ) : (
            <ul className="space-y-1.5">
              {summary.recent_files.slice(0, 5).map((f) => (
                <li key={f.id} className="flex items-center justify-between rounded-xl px-2.5 py-1.5 text-xs">
                  <span className="truncate font-medium">{f.original_filename}</span>
                  <span className="ml-2 shrink-0 text-zinc-400">{formatBytes(f.size_bytes)}</span>
                </li>
              ))}
            </ul>
          )}
        </Card>
      </div>
    </motion.div>
  );
}
