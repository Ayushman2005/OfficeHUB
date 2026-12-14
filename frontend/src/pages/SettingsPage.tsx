import { useEffect, useState } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { toast } from 'sonner';
import { Calendar, HardDrive, Trash2 } from 'lucide-react';
import { api, extractApiError } from '@/services/api';
import { useAuthStore } from '@/stores/useAuthStore';
import { useGoogleWorkspaceStore } from '@/stores/useGoogleWorkspaceStore';
import { useThemeStore, type ThemeMode } from '@/stores/useThemeStore';
import { Button } from '@/components/ui/Button';
import { Badge, Card } from '@/components/ui/Primitives';

interface SessionRow {
  id: string;
  user_agent: string;
  ip_address: string;
  revoked: boolean;
  last_used_at: string;
}

export function SettingsPage() {
  const { user, authenticated, setUser, logout } = useAuthStore();
  const { mode, setMode } = useThemeStore();
  const gAccessToken = useGoogleWorkspaceStore((s) => s.accessToken);
  const gExpiresAt = useGoogleWorkspaceStore((s) => s.expiresAt);
  const gEmail = useGoogleWorkspaceStore((s) => s.email);
  const gConnecting = useGoogleWorkspaceStore((s) => s.connecting);
  const gConnect = useGoogleWorkspaceStore((s) => s.connect);
  const gDisconnect = useGoogleWorkspaceStore((s) => s.disconnect);
  const gConnected = Boolean(gAccessToken && gExpiresAt > Date.now() + 15_000);
  const qc = useQueryClient();

  const [fullName, setFullName] = useState(user?.full_name || '');
  const [retention, setRetention] = useState(user?.preferences?.retention_minutes || 60);
  const [currentPassword, setCurrentPassword] = useState('');
  const [newPassword, setNewPassword] = useState('');

  useEffect(() => {
    if (user) {
      setFullName(user.full_name || '');
      setRetention(user.preferences?.retention_minutes || 60);
    }
  }, [user]);

  const { data: sessions = [] } = useQuery({
    queryKey: ['auth', 'sessions'],
    enabled: authenticated,
    queryFn: async () => (await api.get<SessionRow[]>('/auth/sessions')).data,
  });

  const saveProfile = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      const res = await api.patch('/users/profile', { full_name: fullName });
      setUser(res.data);
      toast.success('Profile updated');
    } catch (err) {
      toast.error(extractApiError(err));
    }
  };

  const savePrefs = async (nextTheme?: ThemeMode) => {
    const themeToSave = nextTheme || mode;
    setMode(themeToSave);
    if (!authenticated) return;
    try {
      await api.patch('/users/preferences', {
        theme: themeToSave,
        retention_minutes: retention,
      });
      toast.success('Preferences saved');
    } catch (err) {
      toast.error(extractApiError(err));
    }
  };

  const changePwd = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      await api.post('/auth/change-password', {
        current_password: currentPassword,
        new_password: newPassword,
      });
      setCurrentPassword('');
      setNewPassword('');
      toast.success('Password updated');
    } catch (err) {
      toast.error(extractApiError(err));
    }
  };

  const revokeSession = async (id: string) => {
    try {
      await api.delete(`/auth/sessions/${id}`);
      qc.invalidateQueries({ queryKey: ['auth', 'sessions'] });
      toast.success('Session revoked');
    } catch (err) {
      toast.error(extractApiError(err));
    }
  };

  const deleteAccount = async () => {
    if (!window.confirm('Permanently delete your OfficeHub account and all personal workspace data?')) return;
    try {
      await api.delete('/auth/account');
      await logout();
      toast.success('Account deleted');
    } catch (err) {
      toast.error(extractApiError(err));
    }
  };

  return (
    <div className="mx-auto max-w-4xl space-y-5 sm:space-y-6">
      <div>
        <h1 className="text-xl font-bold tracking-tight sm:text-2xl">Settings</h1>
        <p className="mt-1 text-sm text-zinc-500">Manage appearance, privacy retention, sessions, and profile.</p>
      </div>

      <Card className="space-y-4">
        <h2 className="text-base font-semibold">Appearance & Retention</h2>
        <div className="flex flex-wrap gap-2">
          {(['light', 'dark', 'system'] as ThemeMode[]).map((t) => (
            <Button
              key={t}
              size="sm"
              variant={mode === t ? 'primary' : 'secondary'}
              onClick={() => savePrefs(t)}
            >
              {t.charAt(0).toUpperCase() + t.slice(1)}
            </Button>
          ))}
        </div>

        {authenticated && (
          <div className="flex flex-wrap items-center gap-3 pt-2">
            <label className="text-xs font-medium text-zinc-600 dark:text-zinc-300">
              Auto-delete temporary files after (minutes):
            </label>
            <input
              type="number"
              min={5}
              max={1440}
              value={retention}
              onChange={(e) => setRetention(Number(e.target.value))}
              className="h-10 w-24 rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 text-base sm:h-9 sm:text-sm"
            />
            <Button size="sm" variant="secondary" onClick={() => savePrefs()}>
              Save Retention
            </Button>
          </div>
        )}
      </Card>

      <Card className="space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h2 className="text-base font-semibold">Google Drive &amp; Google Calendar</h2>
            <p className="text-xs text-zinc-500">
              Import files from Google Drive into any tool, export processed outputs back to Drive, and sync tasks with Google Calendar.
            </p>
          </div>
          <Badge tone={gConnected ? 'solid' : 'default'}>
            {gConnected ? 'Connected' : 'Not Connected'}
          </Badge>
        </div>

        {gConnected ? (
          <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl bg-[var(--bg-muted)] px-3.5 py-2.5 text-xs">
            <div className="flex items-center gap-2">
              <HardDrive className="h-4 w-4" />
              <Calendar className="h-4 w-4" />
              <span>Connected as <strong>{gEmail || 'Google Account'}</strong></span>
            </div>
            <Button size="sm" variant="secondary" onClick={gDisconnect}>
              Disconnect Google
            </Button>
          </div>
        ) : (
          <Button
            size="sm"
            loading={gConnecting}
            onClick={() =>
              gConnect()
                .then(() => toast.success('Google Drive & Calendar connected'))
                .catch((err) => toast.error(extractApiError(err)))
            }
          >
            Connect Google Drive &amp; Calendar
          </Button>
        )}
      </Card>

      {authenticated && user && (
        <>
          <Card>
            <form onSubmit={saveProfile} className="space-y-4">
              <div className="flex items-center justify-between">
                <h2 className="text-base font-semibold">Profile</h2>
                <Badge tone={user.email_verified ? 'emerald' : 'amber'}>
                  {user.email_verified ? 'Verified' : 'Unverified'}
                </Badge>
              </div>
              <div className="grid gap-4 sm:grid-cols-2">
                <div>
                  <label className="mb-1 block text-xs font-medium">Full Name</label>
                  <input
                    value={fullName}
                    onChange={(e) => setFullName(e.target.value)}
                    className="h-11 w-full rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 text-base sm:h-10 sm:text-sm"
                  />
                </div>
                <div>
                  <label className="mb-1 block text-xs font-medium">Email</label>
                  <input
                    disabled
                    value={user.email}
                    className="h-11 w-full rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-muted)] px-3 text-base text-zinc-500 sm:h-10 sm:text-sm"
                  />
                </div>
              </div>
              <Button type="submit" size="sm">
                Save Profile
              </Button>
            </form>
          </Card>

          <Card>
            <form onSubmit={changePwd} className="space-y-4">
              <h2 className="text-base font-semibold">Change Password</h2>
              <div className="grid gap-4 sm:grid-cols-2">
                <input
                  type="password"
                  placeholder="Current password"
                  value={currentPassword}
                  onChange={(e) => setCurrentPassword(e.target.value)}
                  className="h-11 rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 text-base sm:h-10 sm:text-sm"
                />
                <input
                  type="password"
                  minLength={8}
                  placeholder="New password (min 8 chars)"
                  value={newPassword}
                  onChange={(e) => setNewPassword(e.target.value)}
                  className="h-11 rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 text-base sm:h-10 sm:text-sm"
                />
              </div>
              <Button type="submit" size="sm" variant="secondary">
                Update Password
              </Button>
            </form>
          </Card>

          <Card className="space-y-3">
            <h2 className="text-base font-semibold">Active Sessions</h2>
            <div className="space-y-2">
              {sessions.map((s) => (
                <div
                  key={s.id}
                  className="flex items-center justify-between gap-2 rounded-xl border border-[var(--border-subtle)] px-3 py-2 text-xs"
                >
                  <div className="min-w-0">
                    <div className="truncate font-medium">{s.user_agent}</div>
                    <div className="text-zinc-500">
                      IP {s.ip_address} · {s.revoked ? 'Revoked' : 'Active'}
                    </div>
                  </div>
                  {!s.revoked && (
                    <Button size="sm" variant="ghost" onClick={() => revokeSession(s.id)} className="shrink-0">
                      Revoke
                    </Button>
                  )}
                </div>
              ))}
            </div>
          </Card>

          <Card className="border-zinc-950/30 dark:border-white/30">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div>
                <h2 className="text-base font-semibold text-zinc-950 dark:text-white">Danger Zone</h2>
                <p className="text-xs text-zinc-500">Permanently remove your account and stored data.</p>
              </div>
              <Button variant="danger" size="sm" onClick={deleteAccount}>
                <Trash2 className="h-4 w-4" />
                Delete Account
              </Button>
            </div>
          </Card>
        </>
      )}
    </div>
  );
}
