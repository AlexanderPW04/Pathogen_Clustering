// Sampling dates and sites: zoom dates, choose sites, find a sample and inspect its details. A sample found or
// clicked here is announced to the other charts (ichart:sample); one chosen elsewhere is shown here too.
import { useEffect, useMemo, useRef, useState } from 'react'
import type * as PlotlyTypes from 'plotly.js'
import { ChartFrame } from '../ChartFrame'
import { useViewKey } from '../Plot'
import { DateRange, Picker, SearchField, ToolButton } from '../controls'
import { loadChart, rowsOf } from '../data'
import type { DrawChart } from '../mount'
import { emit, listen } from '../selection'
import { LIGHT, useChartTheme } from '../theme'
import { isChartMeta, isSamplingTimeline, type ChartMeta, type SamplingTimeline } from '../types'
import { START, buildFigure, sampleFacts, sampleRows, siteOrder, type SampleRow, type SamplingState } from './buildFigure'
import { samplingScope, samplingView } from './rows'

export async function load(results: string): Promise<DrawChart> {
  const [meta, data] = await Promise.all([loadChart(results, 'meta', isChartMeta),
                                          loadChart(results, 'sampling_timeline', isSamplingTimeline)])
  return (done) => <SamplingChart meta={meta} data={data} {...done} />
}

type Props = { meta: ChartMeta; data: SamplingTimeline; onDrawn: () => void; onError: (error: unknown) => void }

export function SamplingChart({ meta, data, onDrawn, onError }: Props) {
  const rows = useMemo(() => sampleRows(rowsOf(data.samples)), [data])
  const dated = useMemo(() => rows.filter((row) => row.Collection_Date), [rows])
  const sites = useMemo(() => siteOrder(dated), [dated])
  const [state, setState] = useState<SamplingState>(START)
  // The panel keeps the last sample chosen while it is hidden, as before.
  const [panel, setPanel] = useState<{ row: SampleRow | null; shown: boolean }>({ row: null, shown: false })
  const find = useRef<HTMLInputElement>(null)
  const dateFrom = useRef<HTMLInputElement>(null)
  const dateTo = useRef<HTMLInputElement>(null)
  const theme = useChartTheme()
  const shown = useMemo(() => buildFigure(dated, sites, state, meta, theme), [dated, sites, state, meta, theme])
  const viewKey = useViewKey([dated, sites, state, meta])

  const choose = (row: SampleRow, announce: boolean) => {
    setState((current) => ({ ...current, selected: row.Sample_ID ?? null }))
    setPanel({ row, shown: true })
    if (announce) emit('sample', { id: row.Sample_ID, from: 'sampling' })
  }
  const reset = () => {
    find.current!.value = ''
    dateFrom.current!.value = ''
    dateTo.current!.value = ''
    setState(START)
    setPanel((current) => ({ ...current, shown: false }))
  }
  const clearSelection = () => {
    setState((current) => ({ ...current, selected: null }))
    setPanel((current) => ({ ...current, shown: false }))
  }
  const onClick = (event: PlotlyTypes.PlotMouseEvent) => {
    const point = event.points && event.points.find((item) => item.customdata !== undefined)
    const row = point && rows.find((item) => item.Sample_ID === point.customdata)
    if (row) choose(row, true)
  }
  // A sample chosen in another chart (the PCoA, ...): shown here, not announced again.
  useEffect(() => listen('sample', (detail) => {
    if (detail.from === 'sampling') return
    const row = rows.find((item) => String(item.Sample_ID) === String(detail.id))
    if (row) choose(row, false)
  }), [rows])

  const undated = rows.length - dated.length
  const toolbar = (
    <>
      <Picker label="Sites" items={sites.map((site) => ({ value: site, label: site }))} value={state.sites}
              onChange={(value) => setState({ ...state, sites: value })} />
      <DateRange label="Date range" fromRef={dateFrom} toRef={dateTo}
                 onChange={(start, end) => setState({ ...state, start, end })} />
      <SearchField label="Find sample" items={rows.map((row) => ({ label: String(row.Sample_ID), row }))} placeholder="Sample ID"
                   inputRef={find} onPick={(item) => choose(item.row, true)} />
      <ToolButton onClick={reset}>Reset view</ToolButton>
    </>
  )
  const after = (
    <>
      <div className="ichart-selection" hidden={!panel.shown} aria-live="polite">
        {panel.row && (
          <>
            <strong>{`Selected sample: ${panel.row.Sample_ID}`}</strong>
            <dl>{sampleFacts(panel.row).map(([name, value]) => [<dt key={`t${name}`}>{name}</dt>, <dd key={`d${name}`}>{value}</dd>])}</dl>
            <div className="ichart-actions"><ToolButton onClick={clearSelection}>Clear selection</ToolButton></div>
          </>
        )}
      </div>
      <p className="help">{'Triangles: individual sequences; circles: pooled samples; open markers: excluded by quality control. Points sit at the actual, irregular collection dates.'
        + (undated ? ` ${undated} sample(s) without a date are not drawn and not listed in the data table.` : '')}</p>
    </>
  )
  return (
    <ChartFrame label="Sampling dates and sites" toolbar={toolbar} after={after} figure={shown.figure} viewKey={viewKey} onClick={onClick}
                lightFigure={() => buildFigure(dated, sites, state, meta, LIGHT).figure}
                scope={samplingScope(shown.shown.length, dated.length, shown.shownSites.length)}
                empty={shown.shown.length ? null : { message: 'No samples match these filters.', actionText: 'Clear filters', onAction: reset }}
                view={() => samplingView(state, shown.shown)} onDrawn={onDrawn} onError={onError} />
  )
}
