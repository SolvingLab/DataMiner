import * as React from 'react'
import { cva, type VariantProps } from 'class-variance-authority'
import { cn } from '@/lib/utils'

const buttonVariants = cva(
  'inline-flex shrink-0 items-center justify-center gap-2 rounded-xl text-sm font-medium whitespace-nowrap transition-all outline-none focus-visible:ring-2 focus-visible:ring-brand-500/40 focus-visible:ring-offset-2 disabled:pointer-events-none disabled:opacity-50 [&_svg]:pointer-events-none [&_svg]:shrink-0',
  {
    variants: {
      variant: {
        default: 'bg-brand-600 text-white hover:bg-brand-700 shadow-sm',
        destructive: 'bg-red-500 text-white hover:bg-red-600 shadow-sm',
        outline:
          'border border-surface-200 dark:border-surface-700 bg-white dark:bg-surface-900 shadow-xs hover:bg-surface-50 dark:hover:bg-surface-800 text-surface-700 dark:text-surface-300',
        secondary:
          'bg-surface-100 dark:bg-surface-800 text-surface-700 dark:text-surface-300 hover:bg-surface-200/80 dark:hover:bg-surface-700',
        ghost:
          'text-surface-400 hover:text-surface-700 hover:bg-surface-100/80 dark:hover:bg-surface-800/60 dark:hover:text-surface-300',
        link: 'text-brand-600 dark:text-brand-400 underline-offset-4 hover:underline',
        dashed:
          'border border-dashed border-surface-300 dark:border-surface-700 text-surface-500 dark:text-surface-400 hover:text-brand-600 hover:border-brand-300 dark:hover:border-brand-700 dark:hover:text-brand-400',
      },
      size: {
        default: 'h-9 px-4 py-2',
        xs: 'h-6 gap-1 rounded-lg px-2 text-xs',
        sm: 'h-8 gap-1.5 rounded-lg px-3 text-xs',
        lg: 'h-10 px-6',
        icon: 'size-9',
        'icon-xs': 'size-6 rounded-lg',
        'icon-sm': 'size-8 rounded-lg',
        'icon-lg': 'size-10',
      },
    },
    defaultVariants: {
      variant: 'default',
      size: 'default',
    },
  },
)

function Button({
  className,
  variant,
  size,
  ...props
}: React.ComponentProps<'button'> &
  VariantProps<typeof buttonVariants>) {
  return (
    <button
      data-slot="button"
      data-variant={variant ?? 'default'}
      className={cn(buttonVariants({ variant, size, className }))}
      {...props}
    />
  )
}

export { Button, buttonVariants }
