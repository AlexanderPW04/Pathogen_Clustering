// The expanded view of a chart (DESIGN.md 5.5, increment 11): the app's one dialog (components/ui/dialog.tsx),
// min(96vw, 1400px) wide and 85% of the window high (a sheet filling the window at 640px and below), holding a
// second plot of the same figure, opened at the view the chart shows now (its axis ranges, a box selection, series
// hidden in the legend) and with the same view key, so the expanded plot can be zoomed on its own. The chart on the
// page keeps its own zoom. Escape and the close button close it, and the focus goes back to "Chart menu".
import { useMemo } from 'react'
import { Dialog as RadixDialog } from 'radix-ui'
import { Dialog, DialogContent } from '../components/ui/dialog'
import { exportFigure } from './export'
import { Plot, type PlotElement } from './Plot'
import type { Figure } from './types'

type Props = {
  open: boolean
  onClose: () => void
  label: string
  describedBy: string            // the chart's scope sentence on the page: what the plot shows now
  figure: Figure                 // in the page's theme
  viewKey: number
  plot: { current: PlotElement | null }  // the chart on the page, for its present view
  menuButton: { current: HTMLButtonElement | null }
}

export function ExpandDialog({ open, onClose, label, describedBy, figure, viewKey, plot, menuButton }: Props) {
  return (
    <Dialog open={open} onOpenChange={(next) => { if (!next) onClose() }}>
      {/* At the end of <body>: inside the page's section the sticky bar of section links would be drawn over the
          dialog. "no-print" keeps an open one off paper, as the chart itself is. */}
      {open && (
        <RadixDialog.Portal>
          <div className="no-print">
            <DialogContent title={label} describedBy={describedBy} bodyLabel={`Expanded chart: ${label}`} className="chart-dialog"
              onCloseAutoFocus={(event) => { event.preventDefault(); menuButton.current?.focus() }}>
              <Expanded label={label} describedBy={describedBy} figure={figure} viewKey={viewKey} plot={plot} />
            </DialogContent>
          </div>
        </RadixDialog.Portal>
      )}
    </Dialog>
  )
}

function Expanded({ label, describedBy, figure, viewKey, plot }: Pick<Props, 'label' | 'describedBy' | 'figure' | 'viewKey' | 'plot'>) {
  // Taken once, when the dialog opens (and again if the theme changes the figure while it is open).
  const shown = useMemo<Figure>(() => {
    const { data, layout } = plot.current ? exportFigure(plot.current, figure) : figure
    // as high as the box allows: 85% of the window (all of it on a narrow window), less its title row and the
    // padding of its body (measured at 360 px: 81 + 16 + 2 px of the plot's own border)
    const high = window.innerWidth <= 640 ? window.innerHeight : window.innerHeight * 0.85
    return { data, layout: { ...layout, height: Math.max(300, Math.round(high - 104)) } } as Figure
  }, [figure])
  // fixedHeight: the legend's rows (under the plot on a narrow sheet) are taken from this height, not added to it, so
  // the whole chart stays inside the sheet
  return <Plot figure={shown} viewKey={viewKey} fixedHeight label={label} describedBy={describedBy} className="ichart-plot expanded" />
}
