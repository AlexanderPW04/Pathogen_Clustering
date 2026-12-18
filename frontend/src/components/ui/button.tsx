// The button of the React islands, in the shadcn style: a plain <button> whose looks are chosen by name.
// The page rule for every <button> (components.css: accent fill, white text, 2.5rem tall, wide padding) reaches
// this one too, so every property that rule sets is set again here, on purpose.
import type { ComponentProps } from 'react'
import { cva, type VariantProps } from 'class-variance-authority'
import { cn } from '../../lib/cn'

const buttonLooks = cva(
  'tw:inline-flex tw:cursor-pointer tw:items-center tw:justify-center tw:rounded-sm tw:border tw:border-solid tw:font-semibold tw:whitespace-nowrap',
  {
    variants: {
      // One look and two sizes so far; an island that needs another adds a line here.
      variant: {
        // like the page's secondary buttons, with their edge (--control-border, 3:1 or more in light and dark)
        secondary: 'tw:border-control-border tw:bg-surface tw:text-heading tw:hover:border-accent tw:hover:bg-surface-alt tw:hover:text-accent-strong tw:data-[state=open]:bg-surface-alt',
      },
      size: {
        small: 'tw:min-h-7 tw:px-3 tw:py-0 tw:text-sm',
        // the header's two buttons: the height of the page's own small secondary button ("Sign out ..."),
        // components.css button.small, so a header never shows two button sizes side by side
        header: 'tw:min-h-[2.2rem] tw:px-2.5 tw:py-0 tw:text-sm',
      },
    },
    defaultVariants: { variant: 'secondary', size: 'small' },
  },
)

type ButtonProps = Omit<ComponentProps<'button'>, 'type'> & VariantProps<typeof buttonLooks>

/** Always type="button" (written last, so nothing passed in can change it): a button of an island must never
 *  submit a form of the page. */
export function Button({ className, variant, size, ...props }: ButtonProps) {
  return <button {...props} type="button" className={cn(buttonLooks({ variant, size }), className)} />
}
