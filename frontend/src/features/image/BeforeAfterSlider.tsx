import { useState } from 'react';

interface BeforeAfterSliderProps {
  beforeUrl: string;
  afterUrl: string;
  beforeLabel?: string;
  afterLabel?: string;
}

export function BeforeAfterSlider({
  beforeUrl,
  afterUrl,
  beforeLabel = 'Original',
  afterLabel = 'Processed',
}: BeforeAfterSliderProps) {
  const [split, setSplit] = useState(50);

  return (
    <div className="space-y-2">
      <div className="relative h-60 w-full overflow-hidden rounded-2xl border border-[var(--border-subtle)] bg-zinc-100 select-none sm:h-72 dark:bg-zinc-950">
        <img
          src={afterUrl}
          alt={afterLabel}
          className="absolute inset-0 h-full w-full object-contain"
        />
        <div
          className="absolute inset-0 overflow-hidden"
          style={{ clipPath: `inset(0 ${100 - split}% 0 0)` }}
        >
          <img
            src={beforeUrl}
            alt={beforeLabel}
            className="h-full w-full object-contain"
          />
        </div>
        <div
          className="pointer-events-none absolute inset-y-0 w-0.5 bg-zinc-950 shadow dark:bg-white"
          style={{ left: `${split}%` }}
        />
        <span className="absolute left-3 top-3 rounded-lg bg-zinc-900/85 px-2 py-0.5 text-[11px] font-medium text-white">
          {beforeLabel}
        </span>
        <span className="absolute right-3 top-3 rounded-lg bg-zinc-950/90 px-2 py-0.5 text-[11px] font-medium text-white dark:bg-white dark:text-zinc-950">
          {afterLabel}
        </span>
      </div>
      <div className="flex items-center gap-3 text-xs text-zinc-500">
        <span>{beforeLabel}</span>
        <input
          type="range"
          min={5}
          max={95}
          value={split}
          onChange={(e) => setSplit(Number(e.target.value))}
          className="flex-1 accent-zinc-950 dark:accent-white"
          aria-label="Before and after comparison slider"
        />
        <span>{afterLabel}</span>
      </div>
    </div>
  );
}
