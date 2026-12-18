// The Settings button of the header and its dialog. One group works: Appearance, the same three choices as the
// header menu, read from and written through the same store (appearance/store.ts), so a choice made in either
// place shows in the other at once. Every other group is a list of planned settings: text only (PlannedRow.tsx,
// planned.ts). There is no Save button: the one working setting applies when it is chosen.
import { useId } from 'react'
import { parsePreference } from '../appearance/core'
import { setPreference, usePreference } from '../appearance/store'
import { Button } from '../components/ui/button'
import { Dialog, DialogContent, DialogTrigger } from '../components/ui/dialog'
import { RadioGroup, RadioGroupItem } from '../components/ui/radio-group'
import { APPEARANCE_LABELS } from './AppearanceMenu'
import { PlannedRow } from './PlannedRow'
import { PLANNED_GROUPS } from './planned'

const GROUP = 'shell-dialog-group tw:pt-3'  // one group of settings; a line parts it from the one above (shell.css)
const HEADING = 'tw:m-0 tw:text-base tw:font-semibold tw:text-heading'
const NOTE = 'tw:m-0 tw:mt-2 tw:text-sm tw:text-ink-muted'

/** savedStudies: whether saved studies are switched on on this server (the header's element says so). */
export function SettingsDialog({ savedStudies }: { savedStudies: boolean }) {
  const preference = usePreference()
  const appearanceId = useId()
  return (
    <Dialog>
      <DialogTrigger asChild>
        <Button size="header" className="tw:w-[4.75rem]">Settings</Button>
      </DialogTrigger>
      {/* "All settings": the name of the part that scrolls (a Tab stop, so the keyboard can scroll it). It names
          what that part holds, and differs from the dialog's own name "Settings". It is not shown. */}
      <DialogContent title="Settings" description="Appearance works now. The settings marked Planned do nothing yet." bodyLabel="All settings">
        <div className={GROUP}>
          <h3 id={appearanceId} className={HEADING}>Appearance</h3>
          <RadioGroup
            aria-labelledby={appearanceId}
            className="tw:mt-2"
            value={preference}
            onValueChange={(value) => setPreference(parsePreference(value))}
          >
            {Object.entries(APPEARANCE_LABELS).map(([value, label]) => (
              <RadioGroupItem key={value} value={value}>{label}</RadioGroupItem>
            ))}
          </RadioGroup>
          <p className={NOTE}>System follows your device's light or dark setting.</p>
          <p className={NOTE}>Saved in this browser only. Other browsers and devices keep their own choice.</p>
        </div>
        {PLANNED_GROUPS.map((group) => (
          <div key={group.title} className={`${GROUP} tw:mt-4`}>
            <h3 className={HEADING}>{group.title}</h3>
            {group.settings.map((setting) => (
              <PlannedRow key={setting.name} setting={setting} savedStudies={savedStudies} />
            ))}
          </div>
        ))}
      </DialogContent>
    </Dialog>
  )
}
