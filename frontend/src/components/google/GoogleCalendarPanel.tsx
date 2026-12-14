import { useState } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { Calendar, Download, ExternalLink, MapPin, Plus, RefreshCw, Trash2, Unlink } from 'lucide-react';
import { toast } from 'sonner';
import { api, extractApiError } from '@/services/api';
import { downloadProtectedFile } from '@/utils/download';
import { useAuthStore } from '@/stores/useAuthStore';
import { useGoogleWorkspaceStore } from '@/stores/useGoogleWorkspaceStore';
import { Button } from '@/components/ui/Button';
import { OfficeHubSpinner } from '@/components/ui/LoadingScreen';
import { Badge, Card } from '@/components/ui/Primitives';

export interface GoogleCalendarEvent {
  id: string;
  summary: string;
  description: string;
  location: string;
  start: string;
  end: string;
  all_day: boolean;
  html_link?: string | null;
  status: string;
}

export function GoogleCalendarPanel({ compact = false }: { compact?: boolean }) {
  const authenticated = useAuthStore((s) => s.authenticated);
  const accessToken = useGoogleWorkspaceStore((s) => s.accessToken);
  const expiresAt = useGoogleWorkspaceStore((s) => s.expiresAt);
  const email = useGoogleWorkspaceStore((s) => s.email);
  const connecting = useGoogleWorkspaceStore((s) => s.connecting);
  const connect = useGoogleWorkspaceStore((s) => s.connect);
  const disconnect = useGoogleWorkspaceStore((s) => s.disconnect);
  const qc = useQueryClient();

  const connected = Boolean(accessToken && expiresAt > Date.now() + 15_000);

  const [showCreate, setShowCreate] = useState(false);
  const [summary, setSummary] = useState('');
  const [eventDate, setEventDate] = useState(new Date().toISOString().slice(0, 10));
  const [startTime, setStartTime] = useState('10:00');
  const [allDay, setAllDay] = useState(false);
  const [creating, setCreating] = useState(false);

  const {
    data: events = [],
    isLoading,
    refetch,
    isFetching,
  } = useQuery({
    queryKey: ['google', 'calendar', 'events', connected],
    enabled: connected,
    queryFn: async () =>
      (await api.get<{ events: GoogleCalendarEvent[] }>('/google/calendar/events', {
        params: { days_ahead: compact ? 7 : 21, max_results: compact ? 5 : 20 },
      })).data.events,
  });

  const handleConnect = async () => {
    try {
      await connect();
      toast.success('Connected Google Calendar & Drive');
    } catch (err) {
      toast.error(extractApiError(err));
    }
  };

  const handleCreate = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!summary.trim()) return;
    setCreating(true);
    try {
      let startIso = eventDate;
      let endIso = eventDate;
      if (allDay) {
        const nextDay = new Date(`${eventDate}T00:00:00Z`);
        nextDay.setUTCDate(nextDay.getUTCDate() + 1);
        endIso = nextDay.toISOString().slice(0, 10);
      } else {
        const localStart = new Date(`${eventDate}T${startTime || '09:00'}:00`);
        const localEnd = new Date(localStart.getTime() + 60 * 60 * 1000);
        startIso = localStart.toISOString();
        endIso = localEnd.toISOString();
      }

      await api.post('/google/calendar/events', {
        summary: summary.trim(),
        start_iso: startIso,
        end_iso: endIso,
        all_day: allDay,
      });
      setSummary('');
      setShowCreate(false);
      qc.invalidateQueries({ queryKey: ['google', 'calendar', 'events'] });
      toast.success('Event added to Google Calendar');
    } catch (err) {
      toast.error(extractApiError(err));
    } finally {
      setCreating(false);
    }
  };

  const handleDelete = async (eventId: string) => {
    try {
      await api.delete(`/google/calendar/events/${eventId}`);
      qc.invalidateQueries({ queryKey: ['google', 'calendar', 'events'] });
      toast.success('Event removed from Google Calendar');
    } catch (err) {
      toast.error(extractApiError(err));
    }
  };

  const formatStart = (ev: GoogleCalendarEvent) => {
    if (!ev.start) return '';
    if (ev.all_day) return `${ev.start} (All day)`;
    return new Date(ev.start).toLocaleString([], {
      month: 'short',
      day: 'numeric',
      hour: '2-digit',
      minute: '2-digit',
    });
  };

  return (
    <Card className="min-w-0 space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <Calendar className="h-4 w-4 text-zinc-950 dark:text-white" />
          <h2 className="text-sm font-semibold">Google Calendar</h2>
          {connected && <Badge tone="solid">Live Sync</Badge>}
        </div>

        <div className="flex items-center gap-1.5">
          {authenticated && (
            <Button
              type="button"
              size="sm"
              variant="ghost"
              onClick={() =>
                downloadProtectedFile('/google/calendar/tasks.ics', 'officehub_schedule.ics').catch((err) =>
                  toast.error(extractApiError(err)),
                )
              }
              title="Download OfficeHub planner tasks as .ics calendar file"
            >
              <Download className="h-3.5 w-3.5" />
              <span className="hidden sm:inline">.ics</span>
            </Button>
          )}
          {connected && (
            <>
              <Button
                type="button"
                size="sm"
                variant="ghost"
                onClick={() => refetch()}
                disabled={isFetching}
                aria-label="Refresh Google Calendar"
              >
                <RefreshCw className={`h-3.5 w-3.5 ${isFetching ? 'animate-spin' : ''}`} />
              </Button>
              {!compact && (
                <Button
                  type="button"
                  size="sm"
                  variant="secondary"
                  onClick={() => setShowCreate((v) => !v)}
                >
                  <Plus className="h-3.5 w-3.5" />
                  Event
                </Button>
              )}
              <Button
                type="button"
                size="sm"
                variant="ghost"
                onClick={disconnect}
                title="Disconnect Google Workspace"
                aria-label="Disconnect Google Calendar"
              >
                <Unlink className="h-3.5 w-3.5" />
              </Button>
            </>
          )}
        </div>
      </div>

      {!connected ? (
        <div className="space-y-3 rounded-xl border border-dashed border-[var(--border-subtle)] p-4 text-center">
          <p className="text-xs text-zinc-500">
            Connect Google Workspace to view upcoming events, create calendar blocks, and sync OfficeHub tasks with Google Calendar.
          </p>
          <Button size="sm" onClick={handleConnect} loading={connecting}>
            Connect Google Calendar &amp; Drive
          </Button>
        </div>
      ) : (
        <>
          {email && <div className="text-[11px] text-zinc-500">Connected as {email}</div>}

          {showCreate && (
            <form onSubmit={handleCreate} className="space-y-2 rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-muted)] p-3">
              <input
                value={summary}
                onChange={(e) => setSummary(e.target.value)}
                placeholder="Event title..."
                className="h-9 w-full rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2.5 text-xs"
              />
              <div className="flex flex-wrap items-center gap-2">
                <input
                  type="date"
                  value={eventDate}
                  onChange={(e) => setEventDate(e.target.value)}
                  className="h-9 rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2 text-xs"
                />
                {!allDay && (
                  <input
                    type="time"
                    value={startTime}
                    onChange={(e) => setStartTime(e.target.value)}
                    className="h-9 rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2 text-xs"
                  />
                )}
                <label className="flex items-center gap-1.5 text-xs">
                  <input
                    type="checkbox"
                    checked={allDay}
                    onChange={(e) => setAllDay(e.target.checked)}
                    className="accent-zinc-950"
                  />
                  All day
                </label>
                <Button type="submit" size="sm" loading={creating} className="ml-auto">
                  Add
                </Button>
              </div>
            </form>
          )}

          {isLoading ? (
            <div className="flex items-center justify-center gap-2 py-6 text-xs text-zinc-500">
              <OfficeHubSpinner size="sm" />
              <span>Syncing calendar events...</span>
            </div>
          ) : events.length === 0 ? (
            <p className="py-4 text-center text-xs text-zinc-500">
              No upcoming events in the next {compact ? '7' : '21'} days.
            </p>
          ) : (
            <div className="space-y-2">
              {events.map((ev) => (
                <div
                  key={ev.id}
                  className="flex items-start justify-between gap-2 rounded-xl bg-[var(--bg-muted)] p-2.5 text-xs"
                >
                  <div className="min-w-0">
                    <div className="truncate font-semibold text-zinc-950 dark:text-white">{ev.summary}</div>
                    <div className="mt-0.5 text-[11px] text-zinc-500">{formatStart(ev)}</div>
                    {ev.location && (
                      <div className="mt-0.5 flex items-center gap-1 truncate text-[11px] text-zinc-500">
                        <MapPin className="h-3 w-3 shrink-0" />
                        {ev.location}
                      </div>
                    )}
                  </div>
                  <div className="flex shrink-0 items-center gap-1">
                    {ev.html_link && (
                      <a
                        href={ev.html_link}
                        target="_blank"
                        rel="noreferrer"
                        className="rounded p-1 text-zinc-500 hover:text-zinc-950 dark:hover:text-white"
                        title="Open in Google Calendar"
                      >
                        <ExternalLink className="h-3.5 w-3.5" />
                      </a>
                    )}
                    {!compact && (
                      <button
                        type="button"
                        onClick={() => handleDelete(ev.id)}
                        className="rounded p-1 text-zinc-400 hover:text-zinc-950 dark:hover:text-white"
                        aria-label="Delete Google Calendar event"
                      >
                        <Trash2 className="h-3.5 w-3.5" />
                      </button>
                    )}
                  </div>
                </div>
              ))}
            </div>
          )}
        </>
      )}
    </Card>
  );
}
