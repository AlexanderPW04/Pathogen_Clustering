// The header control: a button that names the current choice and opens a menu with the three choices.
// Choosing calls setPreference and nothing else: no request, no form, no reload.
import { useId } from 'react'
import { parsePreference, type Preference } from '../appearance/core'
import { setPreference, usePreference } from '../appearance/store'
import { Button } from '../components/ui/button'
import {
  DropdownMenu, DropdownMenuContent, DropdownMenuRadioGroup, DropdownMenuRadioItem, DropdownMenuTrigger,
} from '../components/ui/dropdown-menu'

const LABELS: Record<Preference, string> = { light: 'Light', dark: 'Dark', system: 'System' }  // in menu order

export function AppearanceMenu() {
  const preference = usePreference()
  const noteId = useId()
  return (
    // modal={false}: the page behind the open menu stays as it is (it scrolls, and nothing is hidden from a
    // screen reader); a click outside closes the menu.
    <DropdownMenu modal={false}>
      <DropdownMenuTrigger asChild>
        <Button>Appearance: {LABELS[preference]}</Button>
      </DropdownMenuTrigger>
      <DropdownMenuContent align="end" aria-describedby={noteId}>
        <DropdownMenuRadioGroup value={preference} onValueChange={(value) => setPreference(parsePreference(value))}>
          {Object.entries(LABELS).map(([value, label]) => (
            <DropdownMenuRadioItem key={value} value={value}>{label}</DropdownMenuRadioItem>
          ))}
        </DropdownMenuRadioGroup>
        <p id={noteId} className="tw:m-0 tw:px-2 tw:py-1 tw:text-xs tw:text-ink-muted">Saved in this browser.</p>
      </DropdownMenuContent>
    </DropdownMenu>
  )
}
