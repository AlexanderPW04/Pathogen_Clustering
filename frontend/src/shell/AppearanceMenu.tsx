// The header control: a button that names the current choice and opens a menu with the three choices.
// Choosing calls setPreference and nothing else: no request, no form, no reload.
import { useId } from 'react'
import { parsePreference, type Preference } from '../appearance/core'
import { setPreference, usePreference } from '../appearance/store'
import { Button } from '../components/ui/button'
import {
  DropdownMenu, DropdownMenuContent, DropdownMenuRadioGroup, DropdownMenuRadioItem, DropdownMenuTrigger,
} from '../components/ui/dropdown-menu'

/** The three choices and their words, in the order shown. The Settings dialog shows the same list. */
export const APPEARANCE_LABELS: Record<Preference, string> = { light: 'Light', dark: 'Dark', system: 'System' }

export function AppearanceMenu() {
  const preference = usePreference()
  const noteId = useId()
  return (
    // modal={false}: the page behind the open menu stays as it is (it scrolls, and nothing is hidden from a
    // screen reader); a click outside closes the menu.
    <DropdownMenu modal={false}>
      <DropdownMenuTrigger asChild>
        {/* One width for all three words, so a choice does not change the button's size (shell.css keeps the
            same room for it before it is drawn). */}
        <Button size="header" className="tw:w-[10rem]">Appearance: {APPEARANCE_LABELS[preference]}</Button>
      </DropdownMenuTrigger>
      <DropdownMenuContent align="end" aria-describedby={noteId}>
        <DropdownMenuRadioGroup value={preference} onValueChange={(value) => setPreference(parsePreference(value))}>
          {Object.entries(APPEARANCE_LABELS).map(([value, label]) => (
            <DropdownMenuRadioItem key={value} value={value}>{label}</DropdownMenuRadioItem>
          ))}
        </DropdownMenuRadioGroup>
        <p id={noteId} className="tw:m-0 tw:px-2 tw:py-1 tw:text-xs tw:text-ink-muted">Saved in this browser.</p>
      </DropdownMenuContent>
    </DropdownMenu>
  )
}
