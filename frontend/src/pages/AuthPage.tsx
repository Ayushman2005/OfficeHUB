import { useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { toast } from 'sonner';
import { Lock, Mail, User as UserIcon } from 'lucide-react';
import { OfficeHubLogo } from '@/components/OfficeHubLogo';
import { api, extractApiError } from '@/services/api';
import { getEnvFirebaseConfig } from '@/services/firebase';
import { useRuntimeCapabilities } from '@/hooks/useCatalog';
import { useAuthStore } from '@/stores/useAuthStore';
import { Button } from '@/components/ui/Button';
import { Card } from '@/components/ui/Primitives';

export function AuthPage() {
  const [mode, setMode] = useState<'login' | 'register' | 'forgot'>('login');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [fullName, setFullName] = useState('');
  const [resetNote, setResetNote] = useState<string | null>(null);
  const { login, register, loginWithFirebaseGoogle, loading } = useAuthStore();
  const { data: caps } = useRuntimeCapabilities();
  const navigate = useNavigate();
  const firebaseReady = Boolean(getEnvFirebaseConfig() || caps?.firebase_auth_enabled);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setResetNote(null);
    try {
      if (mode === 'login') {
        await login(email, password);
        toast.success('Signed in to OfficeHub');
        navigate('/dashboard');
      } else if (mode === 'register') {
        const previewToken = await register(email, password, fullName);
        toast.success('Account created!');
        if (previewToken) {
          await api.post('/auth/verify-email', { token: previewToken });
        }
        navigate('/dashboard');
      } else {
        const res = await api.post('/auth/forgot-password', { email });
        setResetNote(res.data.message);
        toast.success('Password reset instructions generated.');
      }
    } catch (err) {
      toast.error(extractApiError(err));
    }
  };

  const handleGoogleLogin = async () => {
    try {
      if (firebaseReady) {
        const { isNewUser } = await loginWithFirebaseGoogle(
          mode === 'register' ? 'register' : 'login',
          caps?.firebase_web_config,
        );
        toast.success(isNewUser ? 'Account created with Google!' : 'Signed in with Google');
        navigate('/dashboard');
        return;
      }
      if (caps?.google_oauth_enabled) {
        const res = await api.get<{ authorization_url: string }>('/auth/google/login');
        window.location.href = res.data.authorization_url;
        return;
      }
      toast.error('Configure FIREBASE_PROJECT_ID and FIREBASE_API_KEY in .env to enable Google Sign-In.');
    } catch (err) {
      toast.error(extractApiError(err));
    }
  };

  return (
    <div className="mx-auto flex min-h-[75vh] max-w-md items-center justify-center px-1">
      <Card className="w-full space-y-6 p-5 sm:p-8">
        <div className="text-center">
          <div className="mx-auto mb-4 inline-flex rounded-2xl border border-[var(--border-subtle)] bg-zinc-100 px-6 py-4 dark:bg-zinc-900">
            <OfficeHubLogo variant="stacked" size="sm" />
          </div>
          <h1 className="text-xl font-bold text-zinc-950 dark:text-white">
            {mode === 'login' ? 'Sign in to OfficeHub' : mode === 'register' ? 'Create your account' : 'Reset password'}
          </h1>
          <p className="mt-1 text-xs text-zinc-500">
            Save favorites, sync workflows, notes, tasks, and processing history.
          </p>
        </div>

        <form onSubmit={handleSubmit} className="space-y-4">
          {mode === 'register' && (
            <div>
              <label className="mb-1 block text-xs font-medium">Full Name</label>
              <div className="relative">
                <UserIcon className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-zinc-400" />
                <input
                  type="text"
                  value={fullName}
                  onChange={(e) => setFullName(e.target.value)}
                  placeholder="Alex Morgan"
                  className="h-11 w-full rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-canvas)] pl-9 pr-3 text-base outline-none transition-colors focus:border-zinc-950 sm:h-10 sm:text-sm dark:focus:border-white"
                />
              </div>
            </div>
          )}

          <div>
            <label className="mb-1 block text-xs font-medium">Email</label>
            <div className="relative">
              <Mail className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-zinc-400" />
              <input
                type="email"
                required
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                placeholder="you@company.com"
                className="h-11 w-full rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-canvas)] pl-9 pr-3 text-base outline-none transition-colors focus:border-zinc-950 sm:h-10 sm:text-sm dark:focus:border-white"
              />
            </div>
          </div>

          {mode !== 'forgot' && (
            <div>
              <label className="mb-1 block text-xs font-medium">Password</label>
              <div className="relative">
                <Lock className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-zinc-400" />
                <input
                  type="password"
                  required
                  minLength={8}
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  placeholder="At least 8 characters"
                  className="h-11 w-full rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-canvas)] pl-9 pr-3 text-base outline-none transition-colors focus:border-zinc-950 sm:h-10 sm:text-sm dark:focus:border-white"
                />
              </div>
            </div>
          )}

          {resetNote && (
            <p className="rounded-xl border border-[var(--border-subtle)] bg-zinc-100 p-3 text-xs text-zinc-900 dark:bg-zinc-900 dark:text-zinc-100">
              {resetNote}
            </p>
          )}

          <Button type="submit" disabled={loading} className="w-full">
            {mode === 'login' ? 'Sign In' : mode === 'register' ? 'Create Account' : 'Send Reset Link'}
          </Button>
        </form>

        {mode !== 'forgot' && (
          <div className="space-y-3">
            <div className="flex items-center gap-3">
              <div className="h-px flex-1 bg-[var(--border-subtle)]" />
              <span className="text-[11px] uppercase tracking-wider text-zinc-400">or</span>
              <div className="h-px flex-1 bg-[var(--border-subtle)]" />
            </div>
            <Button
              type="button"
              variant="secondary"
              disabled={loading}
              onClick={handleGoogleLogin}
              className="w-full"
            >
              <svg viewBox="0 0 24 24" className="h-4 w-4 shrink-0" aria-hidden="true">
                <path
                  fill="currentColor"
                  d="M12.24 10.285V14.4h6.806c-.275 1.765-2.056 5.174-6.806 5.174-4.095 0-7.439-3.389-7.439-7.574s3.345-7.574 7.439-7.574c2.33 0 3.891.989 4.785 1.849l3.254-3.138C18.189 1.186 15.479 0 12.24 0c-6.635 0-12 5.365-12 12s5.365 12 12 12c6.926 0 11.52-4.869 11.52-11.726 0-.788-.085-1.39-.189-1.989H12.24z"
                />
              </svg>
              {mode === 'register' ? 'Sign up with Google' : 'Sign in with Google'}
            </Button>
            {!firebaseReady && !caps?.google_oauth_enabled && (
              <p className="text-center text-[11px] text-zinc-500">
                Set <code className="font-mono">FIREBASE_PROJECT_ID</code> &amp;{' '}
                <code className="font-mono">FIREBASE_API_KEY</code> in <code className="font-mono">.env</code> to enable Google Sign-In.
              </p>
            )}
          </div>
        )}

        <div className="flex flex-wrap justify-between gap-2 text-xs text-zinc-500">
          {mode !== 'login' && (
            <button
              type="button"
              onClick={() => setMode('login')}
              className="min-h-[36px] hover:text-zinc-950 dark:hover:text-white"
            >
              Back to Sign In
            </button>
          )}
          {mode === 'login' && (
            <>
              <button
                type="button"
                onClick={() => setMode('register')}
                className="min-h-[36px] hover:text-zinc-950 dark:hover:text-white"
              >
                Create an account
              </button>
              <button
                type="button"
                onClick={() => setMode('forgot')}
                className="min-h-[36px] hover:text-zinc-950 dark:hover:text-white"
              >
                Forgot password?
              </button>
            </>
          )}
        </div>
      </Card>
    </div>
  );
}
