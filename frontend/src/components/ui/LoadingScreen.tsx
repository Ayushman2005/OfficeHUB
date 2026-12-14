import { useEffect, useState } from 'react';
import { useIsFetching, useIsMutating } from '@tanstack/react-query';
import { OfficeHubMonogram } from '@/components/OfficeHubLogo';
import { useLoadingStore } from '@/stores/useLoadingStore';
import { cn } from '@/utils/cn';

interface OfficeHubSpinnerProps {
  size?: 'sm' | 'md' | 'lg';
  className?: string;
}

/** Branded monochrome rotating orbital loading icon for OfficeHub. */
export function OfficeHubSpinner({ size = 'md', className }: OfficeHubSpinnerProps) {
  if (size === 'sm') {
    return (
      <svg
        viewBox="0 0 24 24"
        fill="none"
        xmlns="http://www.w3.org/2000/svg"
        className={cn('officehub-spin h-4 w-4 shrink-0', className)}
        aria-hidden="true"
      >
        <circle cx="12" cy="12" r="9.5" stroke="currentColor" strokeOpacity="0.2" strokeWidth="2.4" />
        <path
          d="M12 2.5A9.5 9.5 0 0 1 21.5 12"
          stroke="currentColor"
          strokeWidth="2.4"
          strokeLinecap="round"
        />
      </svg>
    );
  }

  const boxSize = size === 'lg' ? 'h-16 w-16' : 'h-11 w-11';
  const markSize = size === 'lg' ? 'h-5 w-9' : 'h-3.5 w-6';

  return (
    <div
      className={cn('relative inline-flex shrink-0 items-center justify-center', boxSize, className)}
      aria-hidden="true"
    >
      <svg viewBox="0 0 64 64" fill="none" className="officehub-spin h-full w-full">
        <circle cx="32" cy="32" r="28" stroke="currentColor" strokeOpacity="0.14" strokeWidth="2.5" />
        <path
          d="M32 4A28 28 0 0 1 60 32"
          stroke="currentColor"
          strokeWidth="2.75"
          strokeLinecap="round"
        />
        <path
          d="M32 60A28 28 0 0 1 6.7 44"
          stroke="currentColor"
          strokeOpacity="0.45"
          strokeWidth="2"
          strokeLinecap="round"
        />
      </svg>
      <OfficeHubMonogram className={cn('absolute', markSize)} />
    </div>
  );
}

interface LoadingScreenProps {
  title?: string;
  subtitle?: string;
  fullScreen?: boolean;
  className?: string;
}

/** Monochrome OfficeHub loading screen for page transitions and async workspace views. */
export function LoadingScreen({
  title = 'Loading workspace...',
  subtitle = 'Preparing tools and data',
  fullScreen = false,
  className,
}: LoadingScreenProps) {
  return (
    <div
      role="status"
      aria-live="polite"
      aria-busy="true"
      className={cn(
        'flex flex-col items-center justify-center px-4 text-center text-[var(--text-primary)] select-none',
        fullScreen
          ? 'fixed inset-0 z-[80] bg-[var(--bg-canvas)]/92 backdrop-blur-md'
          : 'min-h-[52vh] w-full py-12',
        className,
      )}
    >
      <div className="flex flex-col items-center gap-4">
        <div className="flex h-20 w-20 items-center justify-center rounded-2xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] shadow-sm">
          <OfficeHubSpinner size="lg" />
        </div>

        <div className="space-y-1">
          <div
            className="text-lg font-bold tracking-[-0.02em]"
            style={{ fontFamily: "'Fraunces', Georgia, serif" }}
          >
            Officehub
          </div>
          <p className="text-sm font-medium text-[var(--text-primary)]">{title}</p>
          {subtitle && <p className="text-xs text-[var(--text-secondary)]">{subtitle}</p>}
        </div>

        <div className="h-1 w-40 overflow-hidden rounded-full bg-zinc-200 dark:bg-zinc-800">
          <div className="officehub-sweep-bar h-full w-1/2 rounded-full bg-zinc-950 dark:bg-white" />
        </div>
      </div>
    </div>
  );
}

/** Non-blocking global progress bar + branded loading pill whenever any request or task is active. */
export function GlobalLoadingIndicator() {
  const apiRequests = useLoadingStore((s) => s.apiRequests);
  const manualTasks = useLoadingStore((s) => s.manualTasks);
  const activeLabel = useLoadingStore((s) => s.activeLabel);
  const isFetching = useIsFetching();
  const isMutating = useIsMutating();

  const isLoading = apiRequests > 0 || manualTasks > 0 || isFetching > 0 || isMutating > 0;
  const [visible, setVisible] = useState(false);

  useEffect(() => {
    if (!isLoading) {
      setVisible(false);
      return;
    }
    const timer = window.setTimeout(() => setVisible(true), 120);
    return () => window.clearTimeout(timer);
  }, [isLoading]);

  const statusText = activeLabel || (isMutating > 0 ? 'Processing...' : 'Loading...');

  if (!visible) return null;

  return (
    <>
      <div
        aria-hidden="true"
        className="pointer-events-none fixed inset-x-0 top-0 z-[70] h-[2.5px] overflow-hidden bg-zinc-200/70 dark:bg-zinc-800/70"
      >
        <div className="officehub-sweep-bar h-full w-2/5 rounded-full bg-zinc-950 dark:bg-white" />
      </div>

      <div
        role="status"
        aria-live="polite"
        className="glass-panel officehub-pill-enter pointer-events-none fixed right-3 bottom-[calc(4.25rem+env(safe-area-inset-bottom))] z-[60] flex max-w-[calc(100vw-1.5rem)] items-center gap-2 rounded-full border border-[var(--border-subtle)] px-3 py-1.5 text-xs font-medium text-[var(--text-primary)] shadow-lg lg:right-5 lg:bottom-5"
      >
        <OfficeHubSpinner size="sm" />
        <span className="truncate">{statusText}</span>
      </div>
    </>
  );
}
