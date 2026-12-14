import { forwardRef, type ButtonHTMLAttributes } from 'react';
import { cva, type VariantProps } from 'class-variance-authority';
import { OfficeHubSpinner } from '@/components/ui/LoadingScreen';
import { cn } from '@/utils/cn';

const buttonVariants = cva(
  'inline-flex items-center justify-center gap-2 rounded-xl text-sm font-medium transition-all duration-150 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-zinc-900 dark:focus-visible:ring-white disabled:pointer-events-none disabled:opacity-45 cursor-pointer active:scale-[0.98] touch-manipulation',
  {
    variants: {
      variant: {
        primary:
          'bg-zinc-950 text-white hover:bg-zinc-800 dark:bg-white dark:text-zinc-950 dark:hover:bg-zinc-200',
        secondary:
          'border border-zinc-300 bg-white text-zinc-900 hover:bg-zinc-100 dark:border-zinc-700 dark:bg-zinc-950 dark:text-zinc-100 dark:hover:bg-zinc-900',
        ghost:
          'text-zinc-600 hover:bg-zinc-100 hover:text-zinc-950 dark:text-zinc-400 dark:hover:bg-zinc-900 dark:hover:text-white',
        danger:
          'border border-zinc-950 bg-zinc-900 text-white hover:bg-black dark:border-white dark:bg-zinc-100 dark:text-black dark:hover:bg-white',
      },
      size: {
        sm: 'min-h-[36px] px-3 text-xs',
        md: 'min-h-[42px] px-4',
        lg: 'min-h-[46px] px-5 text-base sm:text-sm',
        icon: 'h-10 w-10',
      },
    },
    defaultVariants: {
      variant: 'primary',
      size: 'md',
    },
  },
);

export interface ButtonProps
  extends ButtonHTMLAttributes<HTMLButtonElement>,
    VariantProps<typeof buttonVariants> {
  loading?: boolean;
}

export const Button = forwardRef<HTMLButtonElement, ButtonProps>(
  ({ className, variant, size, loading = false, disabled, children, ...props }, ref) => (
    <button
      ref={ref}
      disabled={disabled || loading}
      className={cn(buttonVariants({ variant, size }), className)}
      {...props}
    >
      {loading && <OfficeHubSpinner size="sm" />}
      {children}
    </button>
  ),
);
Button.displayName = 'Button';
