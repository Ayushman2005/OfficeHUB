import { useEffect, useState } from 'react';
import {
  Bar,
  BarChart,
  CartesianGrid,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { toast } from 'sonner';
import { api, extractApiError } from '@/services/api';
import { ToolWorkspace } from '@/components/ToolWorkspace';
import { Card } from '@/components/ui/Primitives';
import { useJobRunner } from '@/hooks/useJobRunner';
import { useThemeStore } from '@/stores/useThemeStore';
import type { ToolDefinition, UploadedFileItem } from '@/types';

interface InspectionData {
  sheets: string[];
  row_count: number;
  column_count: number;
  columns: string[];
  numeric_columns: string[];
  stats: Array<Record<string, unknown>>;
  preview_rows: Array<Record<string, string>>;
  chart_rows: Array<Record<string, unknown>>;
}

export function SpreadsheetToolStudio({ tool }: { tool: ToolDefinition }) {
  const runner = useJobRunner();
  const resolvedTheme = useThemeStore((s) => s.resolved);
  const monochromeInk = resolvedTheme === 'dark' ? '#fafafa' : '#09090b';
  const [files, setFiles] = useState<File[]>([]);
  const [inspected, setInspected] = useState<InspectionData | null>(null);
  const [tab, setTab] = useState<'preview' | 'stats' | 'chart'>('preview');
  const [chartType, setChartType] = useState<'bar' | 'line'>('bar');
  const [xCol, setXCol] = useState('');
  const [yCol, setYCol] = useState('');

  const [params, setParams] = useState<Record<string, unknown>>({
    output_format: 'xlsx',
    remove_duplicates: false,
    missing_strategy: 'none',
    sort_by: '',
    sort_asc: true,
    filter_column: '',
    filter_op: 'contains',
    filter_value: '',
    mode: 'append',
  });

  useEffect(() => {
    setFiles([]);
    setInspected(null);
    runner.reset();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [tool.slug]);

  useEffect(() => {
    if (tool.slug !== 'spreadsheet-studio' || files.length === 0) {
      setInspected(null);
      return;
    }
    let active = true;
    const form = new FormData();
    form.append('files', files[0]);
    api
      .post<UploadedFileItem[]>('/jobs/upload', form, { headers: { 'Content-Type': 'multipart/form-data' } })
      .then((up) => api.get<InspectionData>(`/spreadsheet/inspect/${up.data[0].id}`))
      .then((res) => {
        if (!active) return;
        setInspected(res.data);
        setXCol(res.data.columns[0] || '');
        setYCol(res.data.numeric_columns[0] || res.data.columns[1] || '');
      })
      .catch((err) => {
        if (!active) return;
        setInspected(null);
        toast.error(extractApiError(err));
      });
    return () => {
      active = false;
    };
  }, [files, tool.slug]);

  const setField = (k: string, v: unknown) => setParams((prev) => ({ ...prev, [k]: v }));

  return (
    <ToolWorkspace
      tool={tool}
      runner={runner}
      files={files}
      setFiles={setFiles}
      onExecute={() =>
        runner.runJob({
          endpoint: `/spreadsheet/run/${tool.slug}`,
          files,
          parameters: params,
          toolName: tool.name,
        })
      }
      previewSlot={
        inspected ? (
          <Card className="space-y-4 bg-[var(--bg-muted)]">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="text-xs font-medium">
                {inspected.row_count} rows × {inspected.column_count} columns ({inspected.sheets.join(', ')})
              </div>
              <div className="flex gap-1.5 overflow-x-auto no-scrollbar">
                {(['preview', 'stats', 'chart'] as const).map((t) => (
                  <button
                    key={t}
                    type="button"
                    onClick={() => setTab(t)}
                    className={`min-h-[36px] shrink-0 rounded-lg px-3 py-1 text-xs font-semibold capitalize transition-colors ${
                      tab === t
                        ? 'bg-zinc-950 text-white dark:bg-white dark:text-zinc-950'
                        : 'border border-[var(--border-subtle)] bg-[var(--bg-surface)] text-zinc-600 dark:text-zinc-300'
                    }`}
                  >
                    {t}
                  </button>
                ))}
              </div>
            </div>

            {tab === 'preview' && (
              <div className="max-h-72 overflow-auto rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-surface)]">
                <table className="w-full text-left text-xs">
                  <thead className="sticky top-0 bg-zinc-100 dark:bg-zinc-900">
                    <tr>
                      {inspected.columns.map((c) => (
                        <th key={c} className="px-3 py-2 font-semibold">
                          {c}
                        </th>
                      ))}
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-[var(--border-subtle)]">
                    {inspected.preview_rows.slice(0, 50).map((row, idx) => (
                      <tr key={idx}>
                        {inspected.columns.map((c) => (
                          <td key={c} className="whitespace-nowrap px-3 py-1.5">
                            {row[c]}
                          </td>
                        ))}
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}

            {tab === 'stats' && (
              <div className="max-h-72 overflow-auto rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-surface)]">
                <table className="w-full text-left text-xs">
                  <thead className="bg-zinc-100 dark:bg-zinc-900">
                    <tr>
                      {['Column', 'Type', 'Non-Null', 'Nulls', 'Unique', 'Mean', 'Median', 'Min', 'Max'].map((h) => (
                        <th key={h} className="px-3 py-2 font-semibold">
                          {h}
                        </th>
                      ))}
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-[var(--border-subtle)]">
                    {inspected.stats.map((st, idx) => (
                      <tr key={idx}>
                        <td className="px-3 py-1.5 font-medium">{String(st.column)}</td>
                        <td className="px-3 py-1.5 text-zinc-500">{String(st.dtype)}</td>
                        <td className="px-3 py-1.5">{String(st.non_null)}</td>
                        <td className="px-3 py-1.5">{String(st.nulls)}</td>
                        <td className="px-3 py-1.5">{String(st.unique)}</td>
                        <td className="px-3 py-1.5">{st.mean !== undefined ? String(st.mean) : '—'}</td>
                        <td className="px-3 py-1.5">{st.median !== undefined ? String(st.median) : '—'}</td>
                        <td className="px-3 py-1.5">{st.min !== undefined ? String(st.min) : '—'}</td>
                        <td className="px-3 py-1.5">{st.max !== undefined ? String(st.max) : '—'}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}

            {tab === 'chart' && (
              <div className="space-y-3">
                <div className="flex flex-wrap gap-3 text-xs">
                  <select
                    value={chartType}
                    onChange={(e) => setChartType(e.target.value as 'bar' | 'line')}
                    className="h-8 rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-2"
                  >
                    <option value="bar">Bar Chart</option>
                    <option value="line">Line Chart</option>
                  </select>
                  <select
                    value={xCol}
                    onChange={(e) => setXCol(e.target.value)}
                    className="h-8 rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-2"
                  >
                    {inspected.columns.map((c) => (
                      <option key={c} value={c}>
                        X: {c}
                      </option>
                    ))}
                  </select>
                  <select
                    value={yCol}
                    onChange={(e) => setYCol(e.target.value)}
                    className="h-8 rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-2"
                  >
                    {inspected.columns.map((c) => (
                      <option key={c} value={c}>
                        Y: {c}
                      </option>
                    ))}
                  </select>
                </div>
                <div className="h-60 w-full min-w-0 rounded-xl bg-[var(--bg-surface)] p-2">
                  <ResponsiveContainer width="100%" height="100%">
                    {chartType === 'bar' ? (
                      <BarChart data={inspected.chart_rows}>
                        <CartesianGrid strokeDasharray="3 3" opacity={0.2} />
                        <XAxis dataKey={xCol} tick={{ fontSize: 10 }} stroke="#71717a" />
                        <YAxis tick={{ fontSize: 10 }} stroke="#71717a" width={32} />
                        <Tooltip />
                        <Bar dataKey={yCol} fill={monochromeInk} radius={[6, 6, 0, 0]} />
                      </BarChart>
                    ) : (
                      <LineChart data={inspected.chart_rows}>
                        <CartesianGrid strokeDasharray="3 3" opacity={0.2} />
                        <XAxis dataKey={xCol} tick={{ fontSize: 10 }} stroke="#71717a" />
                        <YAxis tick={{ fontSize: 10 }} stroke="#71717a" width={32} />
                        <Tooltip />
                        <Line type="monotone" dataKey={yCol} stroke={monochromeInk} strokeWidth={2} />
                      </LineChart>
                    )}
                  </ResponsiveContainer>
                </div>
              </div>
            )}
          </Card>
        ) : undefined
      }
    >
      {tool.slug === 'spreadsheet-studio' && (
        <div className="grid gap-3 sm:grid-cols-3">
          <div>
            <label className="mb-1 block text-xs font-medium">Export Format</label>
            <select
              value={String(params.output_format)}
              onChange={(e) => setField('output_format', e.target.value)}
              className="h-10 w-full rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 text-sm"
            >
              <option value="xlsx">Excel (.xlsx)</option>
              <option value="csv">CSV (.csv)</option>
              <option value="json">JSON (.json)</option>
            </select>
          </div>
          <div>
            <label className="mb-1 block text-xs font-medium">Missing Data Handling</label>
            <select
              value={String(params.missing_strategy)}
              onChange={(e) => setField('missing_strategy', e.target.value)}
              className="h-10 w-full rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 text-sm"
            >
              <option value="none">Keep as-is</option>
              <option value="drop_rows">Drop rows with missing values</option>
              <option value="fill_mean">Fill numeric nulls with mean</option>
              <option value="fill_median">Fill numeric nulls with median</option>
              <option value="fill_zero">Fill nulls with 0</option>
            </select>
          </div>
          <label className="flex items-center gap-2 pt-6 text-xs font-medium">
            <input
              type="checkbox"
              checked={Boolean(params.remove_duplicates)}
              onChange={(e) => setField('remove_duplicates', e.target.checked)}
            />
            Remove Duplicate Rows
          </label>
          <div>
            <label className="mb-1 block text-xs font-medium">Sort By Column</label>
            <input
              value={String(params.sort_by)}
              onChange={(e) => setField('sort_by', e.target.value)}
              placeholder="Optional column name"
              className="h-10 w-full rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 text-sm"
            />
          </div>
          <div>
            <label className="mb-1 block text-xs font-medium">Filter Column</label>
            <input
              value={String(params.filter_column)}
              onChange={(e) => setField('filter_column', e.target.value)}
              placeholder="Column name"
              className="h-10 w-full rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 text-sm"
            />
          </div>
          <div>
            <label className="mb-1 block text-xs font-medium">Filter Contains Value</label>
            <input
              value={String(params.filter_value)}
              onChange={(e) => setField('filter_value', e.target.value)}
              placeholder="Value..."
              className="h-10 w-full rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 text-sm"
            />
          </div>
        </div>
      )}

      {tool.slug === 'excel-merge' && (
        <div>
          <label className="mb-1 block text-xs font-medium">Merge Mode</label>
          <select
            value={String(params.mode)}
            onChange={(e) => setField('mode', e.target.value)}
            className="h-10 rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 text-sm"
          >
            <option value="append">Append rows into single sheet</option>
            <option value="sheets">Keep each file as separate sheet</option>
          </select>
        </div>
      )}

      {tool.slug === 'excel-split' && (
        <div>
          <label className="mb-1 block text-xs font-medium">Split Output Format</label>
          <select
            value={String(params.output_format)}
            onChange={(e) => setField('output_format', e.target.value)}
            className="h-10 rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 text-sm"
          >
            <option value="xlsx">Separate XLSX Workbooks</option>
            <option value="csv">Separate CSV Files</option>
          </select>
        </div>
      )}
    </ToolWorkspace>
  );
}
