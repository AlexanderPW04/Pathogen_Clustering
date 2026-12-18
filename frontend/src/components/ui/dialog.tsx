// A dialog that opens from a button, in the shadcn style. Radix does the behaviour: the focus moves into the
// dialog and stays there while it is open, Escape and the close button close it, the focus goes back to the
// button that opened it, the page behind cannot be scrolled or clicked, and the aria attributes. This file adds
// the looks; the box itself (place, size, the full-window sheet on a narrow screen) is in styles/shell.css.
//
// No portal: the dialog is drawn where it is written. Today that is inside the header's own element for React
// (.shell-mount), which nothing clips or stacks, so the dialog still covers the whole window. Staying there
// means print leaves it out with the rest of that element, and the page's "busy" script, which leaves that
// element's buttons alone, leaves the dialog's alone too. A dialog opened from inside the page's content (the
// expanded chart) is put at the end of <body> by its own component (charts/ExpandDialog.tsx): inside a section,
// the page's sticky bar of section links would be drawn over it.
import type { ReactNode } from 'react'
import { X } from 'lucide-react'
import { Dialog as RadixDialog } from 'radix-ui'
import { Button } from './button'

export const Dialog = RadixDialog.Root
export const DialogTrigger = RadixDialog.Trigger

type DialogContentProps = {
  title: string
  /** One sentence under the title. Without it the dialog is described by describedBy (an id inside the body). */
  description?: string
  describedBy?: string
  bodyLabel: string
  /** A class added to the box (the figure dialog is wider: components.css). */
  className?: string
  /** Where the focus goes when the dialog closes, for a dialog opened from a menu item rather than a trigger. */
  onCloseAutoFocus?: (event: Event) => void
  children: ReactNode
}

/** The dimmed layer and the box: a title row that stays in view (title, one sentence, the close button), then
 *  the content, which scrolls when the box is taller than the window. The content is a region with a name of
 *  its own (bodyLabel) and a Tab stop (tabIndex 0, no handler): with the focus on it, the browser's own arrow,
 *  Page, Home and End keys scroll it. Controls inside it keep their own keys. */
export function DialogContent({ title, description, describedBy, bodyLabel, className, onCloseAutoFocus, children }: DialogContentProps) {
  // Radix names the description itself when there is one; otherwise the given id (or none) is passed on.
  const described = description === undefined ? { 'aria-describedby': describedBy } : {}
  return (
    <>
      <RadixDialog.Overlay className="shell-scrim" />
      {/* aria-modal: Radix hides the page behind from assistive technology itself and leaves this word out */}
      <RadixDialog.Content aria-modal="true" className={className ? `shell-dialog ${className}` : 'shell-dialog'} onCloseAutoFocus={onCloseAutoFocus} {...described}>
        <div className="shell-dialog-head tw:flex tw:items-start tw:justify-between tw:gap-3 tw:px-4 tw:py-3">
          <div>
            <RadixDialog.Title className="tw:m-0 tw:text-xl tw:font-semibold tw:text-heading">{title}</RadixDialog.Title>
            {description !== undefined && <RadixDialog.Description className="tw:m-0 tw:text-sm tw:text-ink-muted">{description}</RadixDialog.Description>}
          </div>
          <RadixDialog.Close asChild>
            {/* an icon alone, so the button carries its name itself */}
            <Button aria-label="Close" className="tw:px-1.5"><X size={16} aria-hidden="true" /></Button>
          </RadixDialog.Close>
        </div>
        <div className="shell-dialog-body tw:px-4 tw:pb-4" role="region" aria-label={bodyLabel} tabIndex={0}>{children}</div>
      </RadixDialog.Content>
    </>
  )
}
