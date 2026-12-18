// The chart menu (DESIGN.md 5.2 item 1, increment 11): a quiet "Chart menu" button at the end of a chart's toolbar
// with "Expand", the zoom (rulings F28 item 2: the keyboard's way to the toolbar's zoom buttons) and the two picture
// downloads, which keep their words (rulings F18; they were buttons under the chart before). Radix does the
// behaviour: the arrow keys, Enter, Escape, and the focus back on the button.
import type { Ref } from 'react'
import { ChevronDown } from 'lucide-react'
import { Button } from '../components/ui/button'
import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuTrigger } from '../components/ui/dropdown-menu'
import type { Zoom } from './Plot'

type Props = {
  label: string                       // the chart's name, so that each chart's button has a name of its own
  onExpand: () => void
  onZoom: (zoom: Zoom) => void
  onSave: (format: 'png' | 'svg') => void
  buttonRef: Ref<HTMLButtonElement>   // the expanded view gives the focus back to this button when it closes
  expanding: { current: boolean }     // set while "Expand" opens the dialog: the menu then leaves the focus alone
}

// "Reset zoom", not "Reset view": that is already the name of a chart's own button, which also clears its filters.
const ZOOMS: [Zoom, string][] = [['in', 'Zoom in'], ['out', 'Zoom out'], ['reset', 'Reset zoom']]

export function ChartMenu({ label, onExpand, onZoom, onSave, buttonRef, expanding }: Props) {
  return (
    // modal={false}: the page behind stays as it is, and the dialog that "Expand" opens is not held back by it
    <DropdownMenu modal={false}>
      <DropdownMenuTrigger asChild>
        <Button ref={buttonRef} className="ichart-menu tw:min-h-[2.1rem] tw:gap-1" aria-label={`Chart menu: ${label}`}>
          Chart menu<ChevronDown size={14} aria-hidden="true" />
        </Button>
      </DropdownMenuTrigger>
      <DropdownMenuContent align="end"
        onCloseAutoFocus={(event) => { if (expanding.current) event.preventDefault() }}>
        <DropdownMenuItem onSelect={() => { expanding.current = true; onExpand() }}>Expand</DropdownMenuItem>
        {ZOOMS.map(([zoom, words]) => (
          // preventDefault: the menu stays open with the focus on this item, so it can be used again at once
          <DropdownMenuItem key={zoom} onSelect={(event) => { event.preventDefault(); onZoom(zoom) }}>{words}</DropdownMenuItem>
        ))}
        <DropdownMenuItem onSelect={() => onSave('png')}>Download current chart (PNG)</DropdownMenuItem>
        <DropdownMenuItem onSelect={() => onSave('svg')}>Download current chart (SVG)</DropdownMenuItem>
      </DropdownMenuContent>
    </DropdownMenu>
  )
}
