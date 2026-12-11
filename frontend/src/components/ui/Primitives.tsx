import type { HTMLAttributes } from 'react';
import { cn } from '@/utils/cn';

export function Card({ className, ...props }: HTMLAttributes<HTMLDivElement>) {
  return <div className={cn('bento-card p-4 sm:p-5', className)} {...props} />;
}

export function Badge({
  children,
  tone = 'default',
  className,
}: {
  children: React.ReactNode;
  tone?: 'default' | 'solid' | 'outline' | 'indigo' | 'emerald' | 'amber' | 'rose' | 'slate';
  className?: string;
}) {
  const isSolid = tone === 'solid' || tone === 'emerald';
  const isOutline = tone === 'outline' || tone === 'amber' || tone === 'rose';

  const style = isSolid
    ? 'bg-zinc-950 text-white border-zinc-950 dark:bg-white dark:text-zinc-950 dark:border-white'
    : isOutline
      ? 'bg-transparent text-zinc-900 border-zinc-400 dark:text-zinc-100 dark:border-zinc-600'
      : 'bg-zinc-100 text-zinc-800 border-zinc-200 dark:bg-zinc-900 dark:text-zinc-200 dark:border-zinc-800';

  return (
    <span className={cn('inline-flex items-center gap-1 rounded-full border px-2.5 py-0.5 text-xs font-medium', style, className)}>
      {children}
    </span>
  );
}

export function ProgressBar({ value, className }: { value: number; className?: string }) {
  const clamped = Math.max(0, Math.min(100, value));
  return (
    <div className={cn('h-2 w-full overflow-hidden rounded-full bg-zinc-200 dark:bg-zinc-800', className)}>
      <div
        className="h-full rounded-full bg-zinc-950 transition-all duration-300 dark:bg-white"
        style={{ width: `${clamped}%` }}
      />
    </div>
  );
}

export function Skeleton({ className }: { className?: string }) {
  return <div className={cn('animate-pulse rounded-xl bg-zinc-200/80 dark:bg-zinc-800/80', className)} />;
}
