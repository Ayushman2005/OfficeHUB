import { useQuery, useQueryClient } from '@tanstack/react-query';
import { toast } from 'sonner';
import { Bar, BarChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import { api, extractApiError } from '@/services/api';
import { useThemeStore } from '@/stores/useThemeStore';
import { Button } from '@/components/ui/Button';
import { Badge, Card } from '@/components/ui/Primitives';
import { LoadingScreen } from '@/components/ui/LoadingScreen';
import { formatBytes } from '@/utils/format';

interface AdminOverview {
  total_users: number;
  active_users: number;
  total_processed_files: number;
  storage_consumption_bytes: number;
  total_jobs: number;
  success_rate_percent: number;
  failed_jobs: number;
  api_jobs_24h: number;
  popular_tools: Array<{ tool_slug: string; count: number }>;
  ai_usage: { prompt_tokens: number; completion_tokens: number; messages_count: number };
  server_health: { cpu_percent: number; memory_percent: number; disk_percent: number };
}

export function AdminPage() {
  const qc = useQueryClient();
  const resolvedTheme = useThemeStore((s) => s.resolved);
  const monochromeInk = resolvedTheme === 'dark' ? '#fafafa' : '#09090b';

  const { data: overview, isError, isLoading } = useQuery({
    queryKey: ['admin', 'overview'],
    queryFn: async () => (await api.get<AdminOverview>('/admin/overview')).data,
  });

  const { data: users = [] } = useQuery({
    queryKey: ['admin', 'users'],
    enabled: Boolean(overview),
    queryFn: async () => (await api.get<Array<Record<string, unknown>>>('/admin/users')).data,
  });

  const { data: tools = [] } = useQuery({
    queryKey: ['admin', 'tools'],
    enabled: Boolean(overview),
    queryFn: async () => (await api.get<Array<Record<string, unknown>>>('/admin/tools')).data,
  });

  const { data: feedback = [] } = useQuery({
    queryKey: ['admin', 'feedback'],
    enabled: Boolean(overview),
    queryFn: async () => (await api.get<Array<Record<string, unknown>>>('/admin/feedback')).data,
  });

  if (isLoading) {
    return <LoadingScreen title="Loading admin telemetry..." subtitle="Fetching system metrics & job statistics" />;
  }

  if (isError) {
    return (
      <Card className="mx-auto max-w-lg py-12 text-center">
        <h1 className="text-lg font-bold text-zinc-950 dark:text-white">Administrator Access Required</h1>
        <p className="mt-1 text-sm text-zinc-500">Sign in with an administrator account to inspect system telemetry.</p>
      </Card>
    );
  }

  const toggleTool = async (slug: string, current: boolean) => {
    try {
      await api.patch(`/admin/tools/${slug}`, { is_enabled: !current });
      qc.invalidateQueries({ queryKey: ['admin', 'tools'] });
      toast.success('Tool configuration updated');
    } catch (err) {
      toast.error(extractApiError(err));
    }
  };

  return (
    <div className="mx-auto max-w-7xl space-y-5 sm:space-y-6">
      <div>
        <h1 className="text-xl font-bold tracking-tight sm:text-2xl">Admin Operations Console</h1>
        <p className="text-sm text-zinc-500">
          System health, tool availability controls, and telemetry. Private user document contents remain strictly inaccessible.
        </p>
      </div>

      {overview && (
        <>
          <div className="grid gap-3 sm:grid-cols-2 sm:gap-4 lg:grid-cols-4">
            <Card>
              <div className="text-xs text-zinc-500">Users (Active / Total)</div>
              <div className="mt-1 text-2xl font-bold">{overview.active_users} / {overview.total_users}</div>
            </Card>
            <Card>
              <div className="text-xs text-zinc-500">Success Rate ({overview.total_jobs} jobs)</div>
              <div className="mt-1 text-2xl font-bold">{overview.success_rate_percent}%</div>
            </Card>
            <Card>
              <div className="text-xs text-zinc-500">Active Storage Footprint</div>
              <div className="mt-1 text-2xl font-bold">{formatBytes(overview.storage_consumption_bytes)}</div>
            </Card>
            <Card>
              <div className="text-xs text-zinc-500">Server Health (CPU / RAM / Disk)</div>
              <div className="mt-1 text-sm font-semibold">
                {overview.server_health.cpu_percent}% · {overview.server_health.memory_percent}% · {overview.server_health.disk_percent}%
              </div>
            </Card>
          </div>

          <Card className="h-72 min-w-0">
            <h2 className="mb-2 text-sm font-semibold">Most Popular Tools</h2>
            <ResponsiveContainer width="100%" height="90%">
              <BarChart data={overview.popular_tools}>
                <XAxis dataKey="tool_slug" tick={{ fontSize: 11 }} stroke="#71717a" />
                <YAxis tick={{ fontSize: 11 }} stroke="#71717a" width={30} />
                <Tooltip />
                <Bar dataKey="count" fill={monochromeInk} radius={[6, 6, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </Card>
        </>
      )}

      <div className="grid gap-5 lg:grid-cols-2">
        <Card className="min-w-0 space-y-3">
          <h2 className="text-sm font-semibold">Users ({users.length})</h2>
          <div className="max-h-72 space-y-2 overflow-y-auto text-xs">
            {users.map((u) => (
              <div key={String(u.id)} className="flex items-center justify-between gap-2 rounded-xl bg-[var(--bg-muted)] p-2.5">
                <div className="min-w-0">
                  <div className="truncate font-semibold">{String(u.email)}</div>
                  <div className="text-zinc-500">Role: {String(u.role)}</div>
                </div>
                <Badge tone={u.is_active ? 'emerald' : 'rose'}>{u.is_active ? 'Active' : 'Disabled'}</Badge>
              </div>
            ))}
          </div>
        </Card>

        <Card className="min-w-0 space-y-3">
          <h2 className="text-sm font-semibold">Tool Availability Controls</h2>
          <div className="max-h-72 space-y-2 overflow-y-auto text-xs">
            {tools.map((t) => (
              <div key={String(t.tool_slug)} className="flex items-center justify-between gap-2 rounded-xl bg-[var(--bg-muted)] p-2.5">
                <div className="min-w-0">
                  <div className="truncate font-semibold">{String(t.display_name)}</div>
                  <div className="truncate text-zinc-500">{String(t.tool_slug)} · Max {String(t.max_file_size_mb)} MB</div>
                </div>
                <Button
                  size="sm"
                  variant={t.is_enabled ? 'secondary' : 'danger'}
                  onClick={() => toggleTool(String(t.tool_slug), Boolean(t.is_enabled))}
                  className="shrink-0"
                >
                  {t.is_enabled ? 'Enabled' : 'Disabled'}
                </Button>
              </div>
            ))}
          </div>
        </Card>
      </div>

      {feedback.length > 0 && (
        <Card className="space-y-3">
          <h2 className="text-sm font-semibold">User Feedback</h2>
          <div className="space-y-2 text-xs">
            {feedback.map((f) => (
              <div key={String(f.id)} className="flex items-center justify-between gap-2 rounded-xl bg-[var(--bg-muted)] p-3">
                <div className="min-w-0">
                  <div className="font-semibold">Rating {String(f.rating)}/5 · {String(f.category)}</div>
                  <div className="truncate">{String(f.message)}</div>
                </div>
                <Badge tone="indigo">{String(f.status)}</Badge>
              </div>
            ))}
          </div>
        </Card>
      )}
    </div>
  );
}
