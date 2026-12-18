// A menu that opens from a button, in the shadcn style. Radix does the behaviour: opening, the arrow keys, Enter,
// Escape, focus going back to the button, and the aria attributes. This file adds the looks. Only the parts in
// use are here; add the next one (a separator, ...) when an island needs it.
import type { ComponentProps } from 'react'
import { Check } from 'lucide-react'
import { DropdownMenu as Menu } from 'radix-ui'
import { cn } from '../../lib/cn'

export const DropdownMenu = Menu.Root
export const DropdownMenuTrigger = Menu.Trigger
export const DropdownMenuRadioGroup = Menu.RadioGroup

/** The menu box. Radix draws it at the end of <body> (a portal), so no header rule can clip it; it is kept
 *  8px inside the window. "shell-menu" carries its shadow and focus rule (styles/shell.css); "no-print" keeps an
 *  open menu off paper. */
export function DropdownMenuContent({ className, ...props }: ComponentProps<typeof Menu.Content>) {
  return (
    <Menu.Portal>
      <Menu.Content
        sideOffset={4}
        collisionPadding={8}
        className={cn('shell-menu no-print tw:z-50 tw:min-w-44 tw:rounded-sm tw:border tw:border-solid tw:border-ink-muted tw:bg-surface-raised tw:p-1 tw:text-sm tw:text-ink', className)}
        {...props}
      />
    </Menu.Portal>
  )
}

/** One choice of a radio group: a 36px row with a check mark in front of the chosen one. */
export function DropdownMenuRadioItem({ className, children, ...props }: ComponentProps<typeof Menu.RadioItem>) {
  return (
    <Menu.RadioItem
      className={cn('tw:flex tw:min-h-9 tw:cursor-default tw:items-center tw:gap-2 tw:rounded-sm tw:px-2 tw:select-none tw:data-[highlighted]:bg-accent-soft tw:data-[state=checked]:font-semibold', className)}
      {...props}
    >
      <span className="tw:flex tw:w-4 tw:text-accent">
        <Menu.ItemIndicator><Check size={16} aria-hidden="true" /></Menu.ItemIndicator>
      </span>
      {children}
    </Menu.RadioItem>
  )
}

/** One action of a menu (the chart menu): a 36px row, highlighted while pointed at or reached by the keyboard. */
export function DropdownMenuItem({ className, ...props }: ComponentProps<typeof Menu.Item>) {
  return (
    <Menu.Item
      className={cn('tw:flex tw:min-h-9 tw:cursor-default tw:items-center tw:rounded-sm tw:px-2 tw:select-none tw:data-[highlighted]:bg-accent-soft', className)}
      {...props}
    />
  )
}
