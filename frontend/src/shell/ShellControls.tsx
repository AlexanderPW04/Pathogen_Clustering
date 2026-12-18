// The header island: everything React draws into the header's empty <div class="shell-mount">.
// Two controls side by side: the Appearance menu and the Settings button with its dialog. The server-written
// page gains no word from them.
import { AppearanceMenu } from './AppearanceMenu'
import { SettingsDialog } from './SettingsDialog'

/** savedStudies: what the server wrote on the element (main.ts reads it): are saved studies switched on? */
export function ShellControls({ savedStudies = false }: { savedStudies?: boolean }) {
  return (
    // One row: the two buttons have fixed widths, and their place in the header has exactly that width
    // (styles/shell.css), so it is the same box before and after they are drawn.
    <div className="tw:flex tw:flex-wrap tw:justify-end tw:gap-2">
      <AppearanceMenu />
      <SettingsDialog savedStudies={savedStudies} />
    </div>
  )
}
