// The header island: everything React draws into the header's empty <div class="shell-mount">.
// So far that is one control; the server-written page gains no word from it.
import { AppearanceMenu } from './AppearanceMenu'

export function ShellControls() {
  return <AppearanceMenu />
}
