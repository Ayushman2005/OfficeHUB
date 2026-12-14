import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { toast } from 'sonner';
import {
  CalendarDays,
  CalendarPlus,
  CheckCircle2,
  Circle,
  Download,
  HardDrive,
  Play,
  Plus,
  StickyNote,
  Trash2,
  Wallet,
  Workflow,
} from 'lucide-react';
import { Bar, BarChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import { useDropzone } from 'react-dropzone';
import { api, extractApiError } from '@/services/api';
import { downloadProtectedFile } from '@/utils/download';
import { useAuthStore } from '@/stores/useAuthStore';
import { useGoogleWorkspaceStore } from '@/stores/useGoogleWorkspaceStore';
import { useThemeStore } from '@/stores/useThemeStore';
import { Button } from '@/components/ui/Button';
import { Badge, Card } from '@/components/ui/Primitives';
import { GoogleCalendarPanel } from '@/components/google/GoogleCalendarPanel';
import { GoogleDriveModal } from '@/components/google/GoogleDriveModal';
import { GoogleDriveExportButton } from '@/components/google/GoogleDriveExportButton';
import type { ProcessingJob, UploadedFileItem } from '@/types';

interface TaskRow {
  id: string;
  title: string;
  status: 'todo' | 'in_progress' | 'done';
  priority: string;
  planner_date?: string | null;
  planner_slot?: string | null;
}

interface NoteRow {
  id: string;
  title: string;
  content: string;
  kind: 'note' | 'sticky';
  color: string;
  is_pinned: boolean;
}

interface ExpenseSummary {
  items: Array<{ id: string; title: string; category: string; amount: number; currency: string; expense_date: string }>;
  total: number;
  by_category: Array<{ category: string; total: number }>;
}

interface SavedWorkflowRow {
  id: string;
  name: string;
  description: string;
  steps: Array<{ tool_slug: string; parameters: Record<string, unknown> }>;
  run_count: number;
}

const STICKY_COLORS: Record<string, string> = {
  amber: 'bg-zinc-100 border-zinc-300 dark:bg-zinc-900 dark:border-zinc-700',
  indigo: 'bg-zinc-50 border-zinc-400 dark:bg-zinc-950 dark:border-zinc-600',
  emerald: 'bg-[var(--bg-surface)] border-2 border-zinc-950 dark:border-white',
  rose: 'bg-zinc-200/70 border-zinc-400 dark:bg-zinc-800/80 dark:border-zinc-600',
  default: 'bg-[var(--bg-surface)] border-[var(--border-subtle)]',
};

interface WorkflowStepState {
  tool_slug: string;
  parameters: Record<string, unknown>;
  paramText: string;
  jsonError: boolean;
}

const DEFAULT_WORKFLOW_STEPS: WorkflowStepState[] = [
  { tool_slug: 'pdf-compress', parameters: { level: 'medium' }, paramText: '{"level":"medium"}', jsonError: false },
  { tool_slug: 'pdf-watermark', parameters: { text: 'CONFIDENTIAL', opacity: 0.25 }, paramText: '{"text":"CONFIDENTIAL","opacity":0.25}', jsonError: false },
  { tool_slug: 'pdf-protect', parameters: { password: 'officehub123' }, paramText: '{"password":"officehub123"}', jsonError: false },
];

export function WorkspacePage({ initialTab = 'tasks' }: { initialTab?: 'tasks' | 'notes' | 'expenses' | 'workflows' }) {
  const authenticated = useAuthStore((s) => s.authenticated);
  const resolvedTheme = useThemeStore((s) => s.resolved);
  const monochromeInk = resolvedTheme === 'dark' ? '#fafafa' : '#09090b';
  const qc = useQueryClient();
  const [tab, setTab] = useState<'tasks' | 'notes' | 'expenses' | 'workflows'>(initialTab);

  useEffect(() => {
    setTab(initialTab);
  }, [initialTab]);

  // Tasks state
  const [taskTitle, setTaskTitle] = useState('');
  const [taskPriority, setTaskPriority] = useState<'low' | 'medium' | 'high'>('medium');
  const [plannerDate, setPlannerDate] = useState(new Date().toISOString().slice(0, 10));
  const [plannerSlot, setPlannerSlot] = useState('09:00 AM');

  // Notes state
  const [noteTitle, setNoteTitle] = useState('');
  const [noteContent, setNoteContent] = useState('');
  const [noteKind, setNoteKind] = useState<'note' | 'sticky'>('sticky');
  const [noteColor, setNoteColor] = useState('amber');

  // Expenses state
  const [expTitle, setExpTitle] = useState('');
  const [expCategory, setExpCategory] = useState('Software');
  const [expAmount, setExpAmount] = useState('');
  const [expDate, setExpDate] = useState(new Date().toISOString().slice(0, 10));

  // Workflows state
  const [wfName, setWfName] = useState('Secure PDF Pipeline');
  const [wfSteps, setWfSteps] = useState<WorkflowStepState[]>(DEFAULT_WORKFLOW_STEPS);
  const [wfFile, setWfFile] = useState<File | null>(null);
  const [wfJob, setWfJob] = useState<ProcessingJob | null>(null);
  const [wfDriveOpen, setWfDriveOpen] = useState(false);
  const ensureGoogleConnected = useGoogleWorkspaceStore((s) => s.ensureConnected);

  const { data: tasks = [] } = useQuery({
    queryKey: ['productivity', 'tasks'],
    enabled: authenticated,
    queryFn: async () => (await api.get<TaskRow[]>('/productivity/tasks')).data,
  });

  const { data: notes = [] } = useQuery({
    queryKey: ['productivity', 'notes'],
    enabled: authenticated,
    queryFn: async () => (await api.get<NoteRow[]>('/productivity/notes')).data,
  });

  const { data: expenses } = useQuery({
    queryKey: ['productivity', 'expenses'],
    enabled: authenticated,
    queryFn: async () => (await api.get<ExpenseSummary>('/productivity/expenses')).data,
  });

  const { data: workflows = [] } = useQuery({
    queryKey: ['workflows', 'list'],
    enabled: authenticated,
    queryFn: async () => (await api.get<SavedWorkflowRow[]>('/workflows/')).data,
  });

  const { getRootProps, getInputProps } = useDropzone({
    multiple: false,
    onDrop: (accepted) => setWfFile(accepted[0] || null),
  });

  if (!authenticated) {
    return (
      <Card className="mx-auto max-w-xl py-12 text-center space-y-4">
        <h1 className="text-xl font-bold">Personal Productivity Workspace</h1>
        <p className="text-sm text-zinc-500">
          Sign in to securely persist your tasks, daily planner, calendar, sticky notes, expenses, and reusable workflows.
        </p>
        <div className="flex flex-wrap justify-center gap-3">
          <Link to="/auth" className="inline-flex min-h-[42px] items-center rounded-xl bg-zinc-950 px-4 py-2 text-sm font-semibold text-white hover:bg-zinc-800 dark:bg-white dark:text-zinc-950 dark:hover:bg-zinc-200">
            Sign In / Create Account
          </Link>
          <Link to="/tools/pomodoro" className="inline-flex min-h-[42px] items-center rounded-xl border border-[var(--border-subtle)] px-4 py-2 text-sm font-medium hover:bg-[var(--bg-muted)]">
            Open Instant Tools
          </Link>
        </div>
      </Card>
    );
  }

  const addTask = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!taskTitle.trim()) return;
    try {
      await api.post('/productivity/tasks', {
        title: taskTitle,
        priority: taskPriority,
        planner_date: plannerDate,
        planner_slot: plannerSlot,
      });
      setTaskTitle('');
      qc.invalidateQueries({ queryKey: ['productivity', 'tasks'] });
    } catch (err) {
      toast.error(extractApiError(err));
    }
  };

  const toggleTask = async (t: TaskRow) => {
    try {
      await api.patch(`/productivity/tasks/${t.id}`, { status: t.status === 'done' ? 'todo' : 'done' });
      qc.invalidateQueries({ queryKey: ['productivity', 'tasks'] });
    } catch (err) {
      toast.error(extractApiError(err));
    }
  };

  const syncTaskToGoogleCalendar = async (t: TaskRow) => {
    try {
      await ensureGoogleConnected();
      await api.post(`/google/calendar/sync-task/${t.id}`, {
        duration_minutes: 60,
        timezone_offset_minutes: -new Date().getTimezoneOffset(),
      });
      qc.invalidateQueries({ queryKey: ['google', 'calendar', 'events'] });
      toast.success(`Synced "${t.title}" to Google Calendar`);
    } catch (err) {
      toast.error(extractApiError(err));
    }
  };

  const addNote = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!noteContent.trim() && !noteTitle.trim()) return;
    try {
      await api.post('/productivity/notes', {
        title: noteTitle || 'Note',
        content: noteContent,
        kind: noteKind,
        color: noteKind === 'sticky' ? noteColor : 'default',
      });
      setNoteTitle('');
      setNoteContent('');
      qc.invalidateQueries({ queryKey: ['productivity', 'notes'] });
    } catch (err) {
      toast.error(extractApiError(err));
    }
  };

  const addExpense = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!expTitle.trim() || !expAmount) return;
    const amt = Number(expAmount);
    if (!Number.isFinite(amt) || amt <= 0) {
      toast.error('Enter a valid positive expense amount.');
      return;
    }
    try {
      await api.post('/productivity/expenses', {
        title: expTitle,
        category: expCategory,
        amount: amt,
        expense_date: expDate,
      });
      setExpTitle('');
      setExpAmount('');
      qc.invalidateQueries({ queryKey: ['productivity', 'expenses'] });
    } catch (err) {
      toast.error(extractApiError(err));
    }
  };

  const serializeSteps = (steps: Array<{ tool_slug: string; parameters: Record<string, unknown>; jsonError?: boolean }>) => {
    const bad = steps.findIndex((s) => s.jsonError);
    if (bad !== -1) {
      throw new Error(`Workflow step ${bad + 1} has invalid JSON parameters.`);
    }
    return steps.map((s) => ({ tool_slug: s.tool_slug, parameters: s.parameters }));
  };

  const saveWorkflow = async () => {
    try {
      await api.post('/workflows/', { name: wfName, steps: serializeSteps(wfSteps) });
      qc.invalidateQueries({ queryKey: ['workflows', 'list'] });
      toast.success('Workflow saved');
    } catch (err) {
      toast.error(extractApiError(err));
    }
  };

  const runWorkflow = async (stepsToRun?: Array<{ tool_slug: string; parameters: Record<string, unknown> }>, savedId?: string) => {
    if (!wfFile) {
      toast.error('Drop a file above first to run the workflow.');
      return;
    }
    try {
      const cleanSteps = stepsToRun ?? serializeSteps(wfSteps);
      const form = new FormData();
      form.append('files', wfFile);
      const up = await api.post<UploadedFileItem[]>('/jobs/upload', form, {
        headers: { 'Content-Type': 'multipart/form-data' },
      });
      const res = savedId
        ? await api.post<ProcessingJob>(`/workflows/${savedId}/run`, { file_ids: [up.data[0].id] })
        : await api.post<ProcessingJob>('/workflows/execute', { file_ids: [up.data[0].id], steps: cleanSteps });
      setWfJob(res.data);
      qc.invalidateQueries({ queryKey: ['workflows', 'list'] });
      toast.success('Workflow completed');
    } catch (err) {
      toast.error(extractApiError(err));
    }
  };

  return (
    <div className="mx-auto max-w-6xl space-y-5 sm:space-y-6">
      <div className="flex flex-col gap-3 sm:flex-row sm:flex-wrap sm:items-center sm:justify-between">
        <div>
          <h1 className="text-xl font-bold tracking-tight sm:text-2xl">My Productivity Workspace</h1>
          <p className="text-sm text-zinc-500">Tasks, Daily Planner, Notes &amp; Stickies, Expense Tracker, and Reusable Workflows.</p>
        </div>
        <div className="flex gap-2 overflow-x-auto no-scrollbar pb-1">
          {(
            [
              ['tasks', 'Tasks & Planner', CalendarDays],
              ['notes', 'Notes & Stickies', StickyNote],
              ['expenses', 'Expenses', Wallet],
              ['workflows', 'Workflows', Workflow],
            ] as const
          ).map(([k, label, Icon]) => (
            <Button key={k} size="sm" variant={tab === k ? 'primary' : 'secondary'} onClick={() => setTab(k)} className="shrink-0">
              <Icon className="h-4 w-4" /> {label}
            </Button>
          ))}
        </div>
      </div>

      {tab === 'tasks' && (
        <div className="grid gap-5 lg:grid-cols-3">
          <Card className="min-w-0 space-y-4 lg:col-span-2">
            <form onSubmit={addTask} className="flex flex-col gap-2 sm:flex-row sm:flex-wrap">
              <input
                value={taskTitle}
                onChange={(e) => setTaskTitle(e.target.value)}
                placeholder="Add a task or planner item..."
                className="h-11 flex-1 rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 text-base sm:h-10 sm:text-sm"
              />
              <div className="flex flex-wrap gap-2">
                <input
                  type="date"
                  value={plannerDate}
                  onChange={(e) => setPlannerDate(e.target.value)}
                  className="h-10 flex-1 rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2 text-xs sm:flex-none"
                />
                <input
                  value={plannerSlot}
                  onChange={(e) => setPlannerSlot(e.target.value)}
                  className="h-10 w-24 rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2 text-xs"
                />
                <select
                  value={taskPriority}
                  onChange={(e) => setTaskPriority(e.target.value as 'low' | 'medium' | 'high')}
                  className="h-10 rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2 text-xs"
                >
                  <option value="low">Low</option>
                  <option value="medium">Medium</option>
                  <option value="high">High</option>
                </select>
                <Button type="submit" size="md" className="flex-1 sm:flex-none">
                  <Plus className="h-4 w-4" /> Add
                </Button>
              </div>
            </form>

            <ul className="divide-y divide-[var(--border-subtle)]">
              {tasks.map((t) => (
                <li key={t.id} className="flex min-h-[44px] items-center justify-between gap-2 py-2.5 text-sm">
                  <button type="button" onClick={() => toggleTask(t)} className="flex min-w-0 items-center gap-2.5 text-left">
                    {t.status === 'done' ? (
                      <CheckCircle2 className="h-4 w-4 shrink-0 text-zinc-950 dark:text-white" />
                    ) : (
                      <Circle className="h-4 w-4 shrink-0 text-zinc-400" />
                    )}
                    <span className={`truncate ${t.status === 'done' ? 'line-through text-zinc-400' : ''}`}>{t.title}</span>
                  </button>
                  <div className="flex shrink-0 items-center gap-1.5 text-xs">
                    {t.planner_date && <Badge tone="slate">{t.planner_date} {t.planner_slot}</Badge>}
                    <Badge tone={t.priority === 'high' ? 'rose' : 'indigo'}>{t.priority}</Badge>
                    <button
                      type="button"
                      onClick={() => syncTaskToGoogleCalendar(t)}
                      className="flex min-h-[36px] min-w-[36px] items-center justify-center rounded-lg text-zinc-500 hover:bg-[var(--bg-muted)] hover:text-zinc-950 dark:hover:text-white"
                      title="Sync task to Google Calendar"
                      aria-label={`Sync ${t.title} to Google Calendar`}
                    >
                      <CalendarPlus className="h-4 w-4" />
                    </button>
                    <button
                      type="button"
                      onClick={async () => {
                        try {
                          await api.delete(`/productivity/tasks/${t.id}`);
                          qc.invalidateQueries({ queryKey: ['productivity', 'tasks'] });
                        } catch (err) {
                          toast.error(extractApiError(err));
                        }
                      }}
                      className="flex min-h-[36px] min-w-[36px] items-center justify-center text-zinc-400 hover:text-zinc-950 dark:hover:text-white"
                      aria-label="Delete task"
                    >
                      <Trash2 className="h-4 w-4" />
                    </button>
                  </div>
                </li>
              ))}
            </ul>
          </Card>

          <div className="min-w-0 space-y-5">
            <Card className="min-w-0 space-y-3">
              <h2 className="text-sm font-semibold">Daily Schedule ({plannerDate})</h2>
              <div className="space-y-2 text-xs">
                {tasks
                  .filter((t) => t.planner_date === plannerDate)
                  .map((t) => (
                    <div key={t.id} className="rounded-xl bg-[var(--bg-muted)] p-2.5">
                      <div className="font-semibold text-zinc-950 dark:text-white">{t.planner_slot || 'Anytime'}</div>
                      <div>{t.title}</div>
                    </div>
                  ))}
              </div>
            </Card>

            <GoogleCalendarPanel />
          </div>
        </div>
      )}

      {tab === 'notes' && (
        <div className="space-y-5">
          <Card>
            <form onSubmit={addNote} className="space-y-3">
              <div className="flex flex-wrap gap-2">
                <input
                  value={noteTitle}
                  onChange={(e) => setNoteTitle(e.target.value)}
                  placeholder="Note title..."
                  className="h-10 flex-1 rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 text-base sm:text-sm"
                />
                <select
                  value={noteKind}
                  onChange={(e) => setNoteKind(e.target.value as 'note' | 'sticky')}
                  className="h-10 rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 text-xs"
                >
                  <option value="sticky">Sticky Note</option>
                  <option value="note">Full Note</option>
                </select>
                {noteKind === 'sticky' && (
                  <select
                    value={noteColor}
                    onChange={(e) => setNoteColor(e.target.value)}
                    className="h-10 rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 text-xs"
                  >
                    <option value="amber">Soft Gray</option>
                    <option value="indigo">Contrast</option>
                    <option value="emerald">Outlined</option>
                    <option value="rose">Charcoal</option>
                  </select>
                )}
              </div>
              <textarea
                rows={3}
                value={noteContent}
                onChange={(e) => setNoteContent(e.target.value)}
                placeholder="Write note..."
                className="w-full rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-3 text-base sm:text-sm"
              />
              <Button type="submit" size="sm">Save Note</Button>
            </form>
          </Card>

          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
            {notes.map((n) => (
              <div key={n.id} className={`rounded-2xl border p-4 shadow-xs ${STICKY_COLORS[n.color] || STICKY_COLORS.default}`}>
                <div className="flex items-start justify-between">
                  <h3 className="text-sm font-semibold">{n.title}</h3>
                  <button
                    type="button"
                    onClick={async () => {
                      try {
                        await api.delete(`/productivity/notes/${n.id}`);
                        qc.invalidateQueries({ queryKey: ['productivity', 'notes'] });
                      } catch (err) {
                        toast.error(extractApiError(err));
                      }
                    }}
                    className="text-zinc-400 hover:text-zinc-950 dark:hover:text-white"
                  >
                    <Trash2 className="h-4 w-4" />
                  </button>
                </div>
                <p className="mt-2 whitespace-pre-wrap text-xs text-zinc-700 dark:text-zinc-300">{n.content}</p>
              </div>
            ))}
          </div>
        </div>
      )}

      {tab === 'expenses' && (
        <div className="grid gap-5 lg:grid-cols-2">
          <Card className="space-y-4">
            <form onSubmit={addExpense} className="grid gap-2 sm:grid-cols-2">
              <input
                value={expTitle}
                onChange={(e) => setExpTitle(e.target.value)}
                placeholder="Expense title"
                className="h-10 rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 text-sm"
              />
              <input
                type="number"
                step="0.01"
                value={expAmount}
                onChange={(e) => setExpAmount(e.target.value)}
                placeholder="Amount"
                className="h-10 rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 text-sm"
              />
              <input
                value={expCategory}
                onChange={(e) => setExpCategory(e.target.value)}
                placeholder="Category"
                className="h-10 rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 text-sm"
              />
              <input
                type="date"
                value={expDate}
                onChange={(e) => setExpDate(e.target.value)}
                className="h-10 rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 text-sm"
              />
              <Button type="submit" size="sm" className="sm:col-span-2">Log Expense</Button>
            </form>
            <div className="text-sm font-semibold">Total Tracked: ${expenses?.total ?? 0}</div>
            <ul className="divide-y divide-[var(--border-subtle)] text-xs">
              {expenses?.items.map((e) => (
                <li key={e.id} className="flex items-center justify-between py-2">
                  <span>{e.title} ({e.category} · {e.expense_date})</span>
                  <span className="font-semibold">${e.amount.toFixed(2)}</span>
                </li>
              ))}
            </ul>
          </Card>

          <Card className="h-80 min-w-0">
            <h3 className="mb-2 text-sm font-semibold">Spend by Category</h3>
            <ResponsiveContainer width="100%" height="90%">
              <BarChart data={expenses?.by_category || []}>
                <XAxis dataKey="category" tick={{ fontSize: 11 }} stroke="#71717a" />
                <YAxis tick={{ fontSize: 11 }} stroke="#71717a" width={32} />
                <Tooltip />
                <Bar dataKey="total" fill={monochromeInk} radius={[6, 6, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </Card>
        </div>
      )}

      {tab === 'workflows' && (
        <div className="space-y-5">
          <Card className="space-y-4">
            <div className="flex flex-wrap items-center gap-3">
              <input
                value={wfName}
                onChange={(e) => setWfName(e.target.value)}
                className="h-10 flex-1 rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 text-sm font-medium"
              />
              <Button size="sm" variant="secondary" onClick={saveWorkflow}>
                Save Workflow
              </Button>
              <Button size="sm" onClick={() => runWorkflow()}>
                <Play className="h-4 w-4" /> Run Pipeline
              </Button>
            </div>

            <div {...getRootProps()} className="cursor-pointer rounded-xl border-2 border-dashed border-zinc-300 p-4 text-center text-xs hover:border-zinc-950 dark:border-zinc-700 dark:hover:border-white">
              <input {...getInputProps()} />
              {wfFile ? `Selected input: ${wfFile.name}` : 'Drop a file here to execute the multi-step workflow'}
            </div>
            <div className="flex justify-end">
              <Button type="button" size="sm" variant="secondary" onClick={() => setWfDriveOpen(true)}>
                <HardDrive className="h-3.5 w-3.5" />
                Pick Input from Google Drive
              </Button>
            </div>
            <GoogleDriveModal
              open={wfDriveOpen}
              onClose={() => setWfDriveOpen(false)}
              onImportComplete={(imported) => {
                if (imported[0]) setWfFile(imported[0]);
              }}
            />

            <div className="space-y-2">
              {wfSteps.map((st, idx) => (
                <div key={idx} className="flex flex-wrap items-center gap-2 rounded-xl bg-[var(--bg-muted)] p-2.5 text-xs sm:flex-nowrap">
                  <Badge tone="indigo">Step {idx + 1}</Badge>
                  <select
                    value={st.tool_slug}
                    onChange={(e) => {
                      const next = [...wfSteps];
                      next[idx].tool_slug = e.target.value;
                      setWfSteps(next);
                    }}
                    className="h-9 rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-2"
                  >
                    <option value="pdf-compress">Compress PDF</option>
                    <option value="pdf-watermark">Watermark PDF</option>
                    <option value="pdf-protect">Password Protect PDF</option>
                    <option value="pdf-page-numbers">Add Page Numbers</option>
                    <option value="image-resize">Resize Image</option>
                    <option value="image-compress">Compress Image</option>
                    <option value="image-watermark">Watermark Image</option>
                  </select>
                  <input
                    value={st.paramText}
                    onChange={(e) => {
                      const val = e.target.value;
                      setWfSteps((prev) =>
                        prev.map((step, i) => {
                          if (i !== idx) return step;
                          try {
                            const parsed = JSON.parse(val);
                            if (typeof parsed !== 'object' || parsed === null || Array.isArray(parsed)) {
                              return { ...step, paramText: val, jsonError: true };
                            }
                            return { ...step, paramText: val, parameters: parsed as Record<string, unknown>, jsonError: false };
                          } catch {
                            return { ...step, paramText: val, jsonError: true };
                          }
                        }),
                      );
                    }}
                    className={`h-9 min-w-[140px] flex-1 rounded-lg border bg-[var(--bg-surface)] px-2 font-mono ${
                      st.jsonError ? 'border-red-500' : 'border-[var(--border-subtle)]'
                    }`}
                  />
                  <button
                    type="button"
                    onClick={() => setWfSteps(wfSteps.filter((_, i) => i !== idx))}
                    className="flex min-h-[36px] min-w-[36px] items-center justify-center text-zinc-500 hover:text-zinc-950 dark:hover:text-white"
                    aria-label="Remove step"
                  >
                    <Trash2 className="h-4 w-4" />
                  </button>
                </div>
              ))}
              <Button
                size="sm"
                variant="ghost"
                onClick={() =>
                  setWfSteps([
                    ...wfSteps,
                    { tool_slug: 'pdf-watermark', parameters: { text: 'COPY' }, paramText: '{"text":"COPY"}', jsonError: false },
                  ])
                }
              >
                <Plus className="h-3.5 w-3.5" /> Add Step
              </Button>
            </div>

            {wfJob?.output_files?.[0] && (
              <div className="flex flex-wrap items-center gap-2">
                <button
                  type="button"
                  onClick={() =>
                    downloadProtectedFile(
                      `/jobs/files/${wfJob.output_files[0].id}/download`,
                      wfJob.output_files[0].original_filename,
                    ).catch((err) => toast.error(extractApiError(err)))
                  }
                  className="inline-flex min-h-[42px] items-center gap-2 rounded-xl bg-zinc-950 px-4 py-2 text-xs font-semibold text-white hover:bg-zinc-800 dark:bg-white dark:text-zinc-950 dark:hover:bg-zinc-200"
                >
                  <Download className="h-4 w-4" /> Download Workflow Result ({wfJob.output_files[0].original_filename})
                </button>
                <GoogleDriveExportButton
                  fileId={wfJob.output_files[0].id}
                  filename={wfJob.output_files[0].original_filename}
                  size="md"
                />
              </div>
            )}
          </Card>

          <Card className="space-y-3">
            <h3 className="text-sm font-semibold">Saved Workflows</h3>
            {workflows.map((w) => (
              <div key={w.id} className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-[var(--border-subtle)] p-3 text-xs">
                <div className="min-w-0">
                  <div className="font-semibold">{w.name}</div>
                  <div className="text-zinc-500">
                    {w.steps.map((s) => s.tool_slug).join(' → ')} · Ran {w.run_count} time(s)
                  </div>
                </div>
                <div className="flex gap-2">
                  <Button size="sm" onClick={() => runWorkflow(w.steps, w.id)}>Run</Button>
                  <Button
                    size="sm"
                    variant="ghost"
                    onClick={async () => {
                      try {
                        await api.delete(`/workflows/${w.id}`);
                        qc.invalidateQueries({ queryKey: ['workflows', 'list'] });
                      } catch (err) {
                        toast.error(extractApiError(err));
                      }
                    }}
                  >
                    Delete
                  </Button>
                </div>
              </div>
            ))}
          </Card>
        </div>
      )}
    </div>
  );
}
