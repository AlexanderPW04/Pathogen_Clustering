// The toolbar controls of the charts: plain labelled form fields with the class names the stylesheet already has
// (ichart-field, ichart-picker ...). They are never inside a form element (pressing Enter in a form would send it, and the
// page treats every sent form as a running analysis), and every button is type="button".
// Fields whose value a person types (numbers, dates, search) act on the browser's "change" event, as before: when
// the person leaves the field or presses Enter, not at every key.
import { useEffect, useId, useRef, useState, type ReactNode, type RefObject } from 'react'

/** Calls `handler` on the element's own "change" event (React's onChange would fire at every key). */
function useNativeChange(ref: RefObject<HTMLInputElement | null>, handler: (input: HTMLInputElement) => void) {
  const latest = useRef(handler)
  latest.current = handler
  useEffect(() => {
    const input = ref.current!
    const changed = () => latest.current(input)
    input.addEventListener('change', changed)
    return () => input.removeEventListener('change', changed)
  }, [ref])
}

export function ToolButton({ children, onClick, className = 'secondary small' }:
  { children: ReactNode; onClick: () => void; className?: string }) {
  return <button type="button" className={className} onClick={onClick}>{children}</button>
}

/** A label above its control. */
export function Field({ label, id, children }: { label: string; id: string; children: ReactNode }) {
  return <div className="ichart-field"><label htmlFor={id}>{label}</label>{children}</div>
}

export function SelectField({ label, options, value, onChange }:
  { label: string; options: [string, string][]; value: string; onChange: (value: string) => void }) {
  const id = useId()
  return (
    <Field label={label} id={id}>
      <select id={id} value={value} onChange={(event) => onChange(event.target.value)}>
        {options.map(([optionValue, text]) => <option key={optionValue} value={optionValue}>{text}</option>)}
      </select>
    </Field>
  )
}

/** A number typed by a person (empty means no limit). The chart clears it through `inputRef`. */
export function NumberField({ label, placeholder, inputRef, onChange }:
  { label: string; placeholder: string; inputRef: RefObject<HTMLInputElement | null>; onChange: (value: number | null) => void }) {
  const id = useId()
  useNativeChange(inputRef, (input) => onChange(input.value ? Number(input.value) : null))
  return (
    <Field label={label} id={id}>
      <input id={id} ref={inputRef} type="number" min="1" step="1" placeholder={placeholder} />
    </Field>
  )
}

export type SearchItem = { label: string; aliases?: string[] }

/** A search box over named items (a list the browser offers as suggestions); `onPick` gets an exact match, by
 *  its words or by an alias, upper or lower case alike. */
export function SearchField<T extends SearchItem>({ label, items, placeholder, inputRef, onPick }:
  { label: string; items: T[]; placeholder: string; inputRef: RefObject<HTMLInputElement | null>; onPick: (item: T) => void }) {
  const id = useId()
  const listId = useId()
  // the "change" event that follows Enter when the box is left picks the same item again, as before
  const pick = (input: HTMLInputElement) => {
    const byLabel = new Map(items.map((item) => [item.label, item]))  // of two equal labels, the later one
    const words = input.value.trim().toLowerCase()
    const item = byLabel.get(input.value) || [...byLabel.values()].find((entry) =>
      entry.label.toLowerCase() === words || (entry.aliases || []).some((alias) => alias.toLowerCase() === words))
    if (item) onPick(item)
  }
  useNativeChange(inputRef, pick)
  return (
    <Field label={label} id={id}>
      <span>
        <input id={id} ref={inputRef} type="search" list={listId} placeholder={placeholder} autoComplete="off"
               spellCheck="false"
               onKeyDown={(event) => { if (event.key === 'Enter') { event.preventDefault(); pick(event.currentTarget) } }} />
        <datalist id={listId}>{items.map((item, index) => <option key={index} value={item.label} />)}</datalist>
      </span>
    </Field>
  )
}

/** Two dates, "from" and "to"; empty means open. The chart clears them through `fromRef` and `toRef`. */
export function DateRange({ label, fromRef, toRef, onChange }: {
  label: string; fromRef: RefObject<HTMLInputElement | null>; toRef: RefObject<HTMLInputElement | null>
  onChange: (from: string | null, to: string | null) => void }) {
  const changed = () => onChange(fromRef.current!.value || null, toRef.current!.value || null)
  useNativeChange(fromRef, changed)
  useNativeChange(toRef, changed)
  return (
    <div className="ichart-field">
      <span>{label}</span>
      <span className="ichart-dates">
        <input ref={fromRef} type="date" aria-label={`${label}: from`} />{' to '}
        <input ref={toRef} type="date" aria-label={`${label}: to`} />
      </span>
    </div>
  )
}

export type PickerItem = { value: string; label: string; color?: string }

/** A drop-down checklist ("Sites") with All and None, and a search box when there are more than eight items.
 *  `value` null means all items. */
export function Picker({ label, items, value, onChange }:
  { label: string; items: PickerItem[]; value: Set<string> | null; onChange: (value: Set<string> | null) => void }) {
  const [find, setFind] = useState('')
  const selected = value || new Set(items.map((item) => item.value))
  const report = (next: Set<string>) => onChange(next.size === items.length ? null : next)
  const toggle = (item: string, on: boolean) => {
    const next = new Set(selected)
    if (on) next.add(item); else next.delete(item)
    report(next)
  }
  const words = find.trim().toLowerCase()
  return (
    <details className="ichart-picker">
      <summary>{selected.size === items.length ? `${label}: all` : `${label}: ${selected.size} of ${items.length}`}</summary>
      <div className="picker-list">
        {items.length > 8 && <input type="search" placeholder="Find" aria-label={`Find ${label.toLowerCase()}`}
                                    value={find} onChange={(event) => setFind(event.target.value)} />}
        <div className="picker-tools">
          <ToolButton onClick={() => report(new Set(items.map((item) => item.value)))}>All</ToolButton>
          <ToolButton onClick={() => report(new Set())}>None</ToolButton>
        </div>
        <div className="picker-items">
          {items.map((item) => (
            <label key={item.value} className="ichart-check" data-name={item.label.toLowerCase()}
                   hidden={Boolean(words) && !item.label.toLowerCase().includes(words)}>
              <input type="checkbox" value={item.value} checked={selected.has(item.value)}
                     onChange={(event) => toggle(item.value, event.target.checked)} />
              {item.color && <span className="ichart-swatch" style={{ background: item.color }} />}
              {item.label}
            </label>
          ))}
        </div>
      </div>
    </details>
  )
}

/** A checkbox with its words beside it ("Show uncertainty", an alternative base ...). */
export function CheckField({ label, checked, onChange }: { label: string; checked: boolean; onChange: (on: boolean) => void }) {
  return (
    <label className="ichart-check">
      <input type="checkbox" checked={checked} onChange={(event) => onChange(event.target.checked)} />{label}
    </label>
  )
}
