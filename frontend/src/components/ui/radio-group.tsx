// One choice out of a few, drawn as a row of segments, in the shadcn style. Radix does the behaviour: one
// segment is chosen, the arrow keys move to the next one and choose it, Tab reaches the group once, and the
// aria attributes (radiogroup, radio, aria-checked). This file adds the looks. Each segment is a <button>, so
// every property the page's own button rule sets (components.css) is set again here, as in button.tsx.
import type { ComponentProps } from 'react'
import { RadioGroup as Radio } from 'radix-ui'
import { cn } from '../../lib/cn'

/** The row of segments. "shell-segments" stacks them on a very narrow screen (styles/shell.css). */
export function RadioGroup({ className, ...props }: ComponentProps<typeof Radio.Root>) {
  return <Radio.Root className={cn('shell-segments tw:flex tw:gap-2', className)} {...props} />
}

/** One segment, 40px high. The chosen one has the accent fill; the others look like the quiet buttons. */
export function RadioGroupItem({ className, ...props }: ComponentProps<typeof Radio.Item>) {
  return (
    <Radio.Item
      className={cn('tw:min-h-10 tw:flex-1 tw:cursor-pointer tw:rounded-sm tw:border tw:border-solid tw:border-control-border tw:bg-surface tw:px-3 tw:py-0 tw:text-sm tw:font-semibold tw:text-heading tw:data-[state=unchecked]:hover:bg-surface-alt tw:data-[state=checked]:border-accent tw:data-[state=checked]:bg-accent tw:data-[state=checked]:text-on-accent', className)}
      {...props}
    />
  )
}
