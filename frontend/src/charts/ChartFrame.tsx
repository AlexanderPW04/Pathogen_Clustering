// The frame every interactive chart shares, top to bottom (DESIGN.md 5.2): what the chart puts first (a method
// note), its toolbar ending with the chart menu (Expand, the zoom, the PNG and SVG downloads), the sentence that says what
// the plot shows now (also the plot's description for screen readers), the plot with its "nothing to show" overlay,
// what the chart puts after it (a selection panel, a note), the CSV download with its status line, and the
// "Data table" disclosure with the displayed rows. The expanded view (a dialog) is drawn last, when it is open.
import { useId, useRef, useState, type ReactNode } from 'react'
import type * as PlotlyTypes from 'plotly.js'
import { ChartMenu } from './ChartMenu'
import { DataTable } from './DataTable'
import { ExpandDialog } from './ExpandDialog'
import { Plot, pressZoom, type PlotElement } from './Plot'
import { downloadCSV, exportImage } from './export'
import type { ChartView, Figure } from './types'

export type Empty = { message: string; actionText?: string; onAction?: () => void }

type FrameProps = {
  label: string
  before?: ReactNode
  toolbar: ReactNode
  scope: { text: string; partial: boolean }
  figure: Figure        // in the page's theme
  lightFigure: () => Figure  // the same view in the light theme, for a saved picture (rulings F9)
  viewKey: number       // see useViewKey in Plot.tsx
  empty?: Empty | null
  after?: ReactNode
  view: () => ChartView  // what is displayed now: the table, the CSV and the notes of a saved picture
  onClick?: (event: PlotlyTypes.PlotMouseEvent) => void
  onSelected?: (event: PlotlyTypes.PlotSelectionEvent | undefined) => void
  onRelayout?: (event: PlotlyTypes.PlotRelayoutEvent) => void
  plotClass?: string    // 'ichart-plot compact' for a chart that is a long list of rows
  scrollLabel?: string  // that plot then sits in its own named box, which the keyboard can reach and scroll
  onDrawn?: () => void
  onError?: (error: unknown) => void
}

export function ChartFrame({ label, before, toolbar, scope, figure, lightFigure, viewKey, empty, after, view, onClick,
                             onSelected, onRelayout, plotClass, scrollLabel, onDrawn, onError }: FrameProps) {
  const scopeId = useId()
  const plot = useRef<PlotElement | null>(null)
  const [status, setStatus] = useState('')
  const [tableOpen, setTableOpen] = useState(false)
  const [expanded, setExpanded] = useState(false)
  const menuButton = useRef<HTMLButtonElement | null>(null)
  const expanding = useRef(false)

  const saveImage = async (format: 'png' | 'svg') => {
    setStatus('Preparing…')
    try {
      const current = view()
      await exportImage(plot.current!, lightFigure(), format, current.title, current.notes)
      setStatus('')
    } catch (error) {
      setStatus(`The chart could not be saved: ${(error as Error).message}`)
    }
  }
  const saveCSV = () => {
    const current = view()
    downloadCSV(current.title, current.notes, current.header, current.rows)
  }

  const plotted = (
    <Plot figure={figure} viewKey={viewKey} label={label} describedBy={scopeId} plotRef={plot} onClick={onClick} onSelected={onSelected}
          onRelayout={onRelayout} onDrawn={onDrawn} onError={onError} className={plotClass}>
      {empty && (
        <div className="ichart-empty" role="status">
          <p>{empty.message}</p>
          {empty.actionText && <button type="button" className="small" onClick={empty.onAction}>{empty.actionText}</button>}
        </div>
      )}
    </Plot>
  )
  return (
    <>
      {before}
      <div className="ichart-toolbar">
        {toolbar}
        <ChartMenu label={label} onExpand={() => setExpanded(true)} onZoom={(zoom) => pressZoom(plot.current, zoom)} onSave={saveImage}
                   buttonRef={menuButton} expanding={expanding} />
      </div>
      <p className={scope.partial ? 'ichart-scope partial' : 'ichart-scope'} id={scopeId}>{scope.text}</p>
      {scrollLabel
        ? <div className="ichart-scroll" role="region" tabIndex={0} aria-label={scrollLabel}>{plotted}</div>
        : plotted}
      {after}
      <div className="ichart-actions">
        <button type="button" className="linklike" onClick={saveCSV}>Download displayed data (CSV)</button>
        <span className="help" role="status">{status}</span>
      </div>
      <details className="more" onToggle={(event) => setTableOpen(event.currentTarget.open)}>
        <summary>Data table</summary>
        {/* A wide table scrolls inside its own named box, which the keyboard can reach and scroll. */}
        <div className="scroll" role="region" tabIndex={0} aria-label={`Data table: ${label}`}>
          {tableOpen && <DataTable view={view()} />}
        </div>
      </details>
      <ExpandDialog open={expanded} onClose={() => { setExpanded(false); expanding.current = false }} label={label}
                    describedBy={scopeId} figure={figure} viewKey={viewKey} plot={plot} menuButton={menuButton} />
    </>
  )
}
