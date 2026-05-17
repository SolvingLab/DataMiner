import * as React from 'react'
import { cva, type VariantProps } from 'class-variance-authority'
import { cn } from '@/lib/utils'

const badgeVariants = cva(
  'inline-flex items-center rounded-md px-2 py-0.5 text-xs font-medium transition-colors',
  {
    variants: {
      variant: {
        default:
          'bg-brand-500/[0.08] text-brand-700 dark:text-brand-300 border border-brand-500/[0.12]',
        secondary:
          'bg-surface-100 dark:bg-surface-800 text-surface-600 dark:text-surface-400',
        destructive:
          'bg-red-500/10 text-red-600 dark:text-red-400 border border-red-500/15',
        outline:
          'border border-surface-200 dark:border-surface-700 text-surface-600 dark:text-surface-400',
        success:
          'bg-emerald-500/10 text-emerald-600 dark:text-emerald-400 border border-emerald-500/15',
        warning:
          'bg-amber-500/10 text-amber-600 dark:text-amber-400 border border-amber-500/15',
      },
    },
    defaultVariants: {
      variant: 'default',
    },
  },
)

function Badge({
  className,
  variant,
  ...props
}: React.ComponentProps<'span'> &
  VariantProps<typeof badgeVariants>) {
  return (
    <span
      data-slot="badge"
      className={cn(badgeVariants({ variant, className }))}
      {...props}
    />
  )
}

export { Badge, badgeVariants }
