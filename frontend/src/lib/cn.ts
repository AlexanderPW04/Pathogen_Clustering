// Joins the class names of a component. clsx drops the empty ones; tailwind-merge lets a later "tw:" class
// replace an earlier one of the same kind, so a caller can change, say, the padding a component comes with.
// (Do not write example class names in comments under src/: Tailwind reads them and would build the class.)
import { clsx, type ClassValue } from 'clsx'
import { extendTailwindMerge } from 'tailwind-merge'

const merge = extendTailwindMerge({ prefix: 'tw' })  // our utilities are written tw:... (see styles/app.css)

export function cn(...classes: ClassValue[]): string {
  return merge(clsx(classes))
}
