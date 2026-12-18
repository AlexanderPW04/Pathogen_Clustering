// The planned settings: the one list of them, as text. Nothing here does anything; the Settings dialog shows
// each as a row with the word "Planned" (PlannedRow.tsx). The wording is DESIGN.md section 3.4, word for word.
// A setting moves out of this list in the task that makes it work (each needs something the server does not
// have yet: a place to keep a person's settings).

export type PlannedSetting = {
  name: string
  /** one sentence: what the setting will be for */
  purpose: string
  /** a second sentence, shown only on a server where saved studies are switched on */
  withSavedStudies?: string
}

export type PlannedGroup = { title: string; settings: PlannedSetting[] }

export const PLANNED_GROUPS: PlannedGroup[] = [
  {
    title: 'Display defaults',
    settings: [
      { name: 'Default study or landing view', purpose: 'Open a chosen study or page first, instead of the upload page.' },
      { name: 'Default reporting period', purpose: 'Start every overview with the same date range.' },
      { name: 'Preferred date format', purpose: 'Choose how dates are written on pages and in tables.' },
      { name: 'Display timezone', purpose: 'Show times in a chosen time zone instead of UTC.' },
      { name: 'Table density and default columns', purpose: 'Choose compact or regular table rows and which columns show first.' },
    ],
  },
  {
    title: 'Reports and exports',
    settings: [
      { name: 'Preferred export format', purpose: 'Pick the format offered first when you download a chart or table.' },
      { name: 'Default figure size', purpose: 'Set the width and height of downloaded chart images.' },
      { name: 'Report heading and branding', purpose: "Add your organization's name to downloaded reports." },
    ],
  },
  {
    title: 'Updates and notifications',
    settings: [
      { name: 'Refresh interval', purpose: "Reload a study's overview automatically at a chosen interval." },
      { name: 'Analysis-completion notifications', purpose: 'Tell you when a long analysis has finished.' },
      { name: 'Reporting digest', purpose: 'Send a regular summary of new results.' },
    ],
  },
  {
    title: 'External analysis',
    settings: [
      {
        name: 'Preferred Nextstrain dataset',
        purpose: 'Choose one Nextstrain dataset to open from one-off analyses.',
        // The link of a saved study exists only where saved studies do, so the sentence about it is shown only there.
        withSavedStudies: "A saved study's owner can add an optional Nextstrain link in Study settings.",
      },
    ],
  },
]
