// One planned setting in the Settings dialog: its name, the word "Planned", and what it will be for.
// It is text only, on purpose: no control, no handler of any event, nothing the keyboard can stop on, no state,
// no effect. So it cannot make a request, store anything, start a timer or change how the application behaves.
// SettingsDialog.test.tsx clicks and presses keys on every part of every row and fails if anything happens.
import { useId } from 'react'
import type { PlannedSetting } from './planned'

type PlannedRowProps = { setting: PlannedSetting; savedStudies: boolean }

export function PlannedRow({ setting, savedStudies }: PlannedRowProps) {
  const nameId = useId()
  const purposeId = useId()
  return (
    // A group that is named by the setting and described by its purpose; aria-disabled says "not available".
    <div role="group" aria-labelledby={nameId} aria-describedby={purposeId} aria-disabled="true" className="tw:mt-3">
      <p className="tw:m-0 tw:flex tw:flex-wrap tw:items-center tw:gap-2 tw:text-sm">
        <span id={nameId} className="tw:font-semibold tw:text-ink">{setting.name}</span>
        {/* dashed edge in the neutral edge colour: "not an active result or control", as on the page's own
            "experimental" badge */}
        <span className="tw:rounded-full tw:border tw:border-dashed tw:border-neutral-border tw:px-2 tw:text-xs tw:font-semibold tw:whitespace-nowrap tw:text-ink-muted">Planned</span>
      </p>
      <p id={purposeId} className="tw:m-0 tw:text-sm tw:text-ink-muted">{setting.purpose}</p>
      {savedStudies && setting.withSavedStudies && (
        <p className="tw:m-0 tw:text-sm tw:text-ink-muted">{setting.withSavedStudies}</p>
      )}
    </div>
  )
}
