import { useId } from 'react';
import { cn } from '@/utils/cn';

interface MonogramProps {
  className?: string;
}

/** Crisp vector OH monogram matching the official OfficeHub emblem in pure monochrome. */
export function OfficeHubMonogram({ className }: MonogramProps) {
  const uid = useId().replace(/:/g, '');
  const oMaskId = `oh-o-${uid}`;
  const hMaskId = `oh-h-${uid}`;

  return (
    <svg
      viewBox="0 0 356 190"
      fill="none"
      xmlns="http://www.w3.org/2000/svg"
      className={cn('shrink-0', className)}
      aria-hidden="true"
    >
      <defs>
        <mask id={oMaskId}>
          <rect x="0" y="0" width="356" height="190" fill="white" />
          <rect
            x="73"
            y="12"
            width="46"
            height="166"
            rx="23"
            fill="black"
            transform="rotate(-22 96 95)"
          />
        </mask>
        <mask id={hMaskId}>
          <rect x="0" y="0" width="356" height="190" fill="white" />
          <circle cx="96" cy="95" r="102" fill="black" />
        </mask>
      </defs>

      <ellipse cx="96" cy="95" rx="88" ry="88" fill="currentColor" mask={`url(#${oMaskId})`} />
      <rect x="138" y="7" width="90" height="176" fill="currentColor" mask={`url(#${hMaskId})`} />
      <rect x="224" y="91" width="72" height="9" fill="currentColor" />
      <rect x="292" y="7" width="55" height="176" fill="currentColor" />
    </svg>
  );
}

interface OfficeHubLogoProps {
  variant?: 'horizontal' | 'stacked' | 'mark';
  inverted?: boolean;
  showSubtitle?: boolean;
  className?: string;
  size?: 'sm' | 'md' | 'lg';
}

export function OfficeHubLogo({
  variant = 'horizontal',
  inverted = false,
  showSubtitle = false,
  className,
  size = 'md',
}: OfficeHubLogoProps) {
  const colorClass = inverted
    ? 'text-white dark:text-zinc-950'
    : 'text-zinc-950 dark:text-white';

  if (variant === 'mark') {
    const dim = size === 'sm' ? 'h-5 w-9' : size === 'lg' ? 'h-9 w-16' : 'h-7 w-12';
    return (
      <span
        className={cn(
          'inline-flex items-center justify-center rounded-xl px-1.5 py-1',
          inverted
            ? 'bg-white/15 text-white dark:bg-zinc-900/15 dark:text-zinc-950'
            : 'border border-zinc-200 bg-zinc-100 text-zinc-950 dark:border-zinc-800 dark:bg-zinc-900 dark:text-white',
          className,
        )}
      >
        <OfficeHubMonogram className={dim} />
      </span>
    );
  }

  if (variant === 'stacked') {
    const markSize = size === 'lg' ? 'h-16 w-28' : size === 'sm' ? 'h-9 w-16' : 'h-12 w-22';
    const textSize = size === 'lg' ? 'text-3xl' : size === 'sm' ? 'text-lg' : 'text-2xl';
    return (
      <div className={cn('inline-flex flex-col items-center select-none', colorClass, className)}>
        <OfficeHubMonogram className={markSize} />
        <span
          className={cn('mt-1 font-bold leading-none tracking-[-0.025em]', textSize)}
          style={{ fontFamily: "'Fraunces', Georgia, serif" }}
        >
          Officehub
        </span>
        {showSubtitle && (
          <span className="mt-1.5 text-[10px] font-medium uppercase tracking-[0.2em] opacity-70">
            Productivity Suite
          </span>
        )}
      </div>
    );
  }

  const markDim = size === 'lg' ? 'h-8 w-14' : size === 'sm' ? 'h-5 w-9' : 'h-6 w-11';
  const wordSize = size === 'lg' ? 'text-2xl' : size === 'sm' ? 'text-base' : 'text-xl';

  return (
    <div className={cn('inline-flex items-center gap-2.5 select-none', colorClass, className)}>
      <span
        className={cn(
          'inline-flex items-center justify-center rounded-xl px-2 py-1.5',
          inverted
            ? 'bg-white/15 text-white dark:bg-zinc-900/15 dark:text-zinc-950'
            : 'border border-zinc-200 bg-zinc-100 text-zinc-950 dark:border-zinc-800 dark:bg-zinc-900 dark:text-white',
        )}
      >
        <OfficeHubMonogram className={markDim} />
      </span>
      <div className="min-w-0">
        <div
          className={cn('font-bold leading-none tracking-[-0.025em]', wordSize)}
          style={{ fontFamily: "'Fraunces', Georgia, serif" }}
        >
          Officehub
        </div>
        {showSubtitle && (
          <div className="mt-0.5 text-[10px] font-medium uppercase tracking-wider opacity-65">
            Productivity Suite
          </div>
        )}
      </div>
    </div>
  );
}
