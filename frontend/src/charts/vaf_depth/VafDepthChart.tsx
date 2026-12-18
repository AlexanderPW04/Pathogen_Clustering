// Sequencing depth and frequency uncertainty: switch the view, zoom the depth range, select observations (box
// select or click) and highlight one sample or mutation. A sample or mutation highlighted from the selection panel
// is announced to the other charts; one chosen elsewhere is highlighted here.
import { useEffect, useMemo, useRef, useState } from 'react'
import type * as PlotlyTypes from 'plotly.js'
import { ChartFrame } from '../ChartFrame'
import { useViewKey } from '../Plot'
import { NumberField, SearchField, SelectField, ToolButton } from '../controls'
import { loadChart, rowsOf } from '../data'
import type { DrawChart } from '../mount'
import { shortMutation } from '../plotText'
import { emit, listen } from '../selection'
import { LIGHT, useChartTheme } from '../theme'
import { isChartMeta, isVafDepth, type ChartMeta, type VafDepth } from '../types'
import { START, buildFigure, depthRows, observationFacts, visibleRows, type DepthRow, type VafDepthState } from './buildFigure'
import { vafDepthScope, vafDepthView } from './rows'

export async function load(results: string): Promise<DrawChart> {
  const [meta, data] = await Promise.all([loadChart(results, 'meta', isChartMeta), loadChart(results, 'vaf_depth', isVafDepth)])
  return (done) => <VafDepthChart meta={meta} data={data} {...done} />
}

type Props = { meta: ChartMeta; data: VafDepth; onDrawn: () => void; onError: (error: unknown) => void }

export function VafDepthChart({ meta, data, onDrawn, onError }: Props) {
  const rows = useMemo(() => depthRows(rowsOf(data.points) as DepthRow[]), [data])
  const samples = useMemo(() => [...new Set(rows.map((row) => String(row.Sample_ID)))].sort(), [rows])
  const mutations = useMemo(() => [...new Set(rows.map((row) => String(row.Variant_Key)))].sort(), [rows])
  const [state, setState] = useState<VafDepthState>(START)
  // The observations picked with the box-select tool or a click: they fill the table and the CSV. Picking does not
  // redraw the plot (the selection box stays), as before.
  const [chosen, setChosen] = useState<DepthRow[] | null>(null)
  // The panel keeps the last observations shown while it is hidden, as before.
  const [panel, setPanel] = useState<{ rows: DepthRow[]; shown: boolean }>({ rows: [], shown: false })
  const sampleFind = useRef<HTMLInputElement>(null)
  const mutationFind = useRef<HTMLInputElement>(null)
  const fromInput = useRef<HTMLInputElement>(null)
  const toInput = useRef<HTMLInputElement>(null)
  const theme = useChartTheme()
  const shown = useMemo(() => buildFigure(data, rows, state, meta, theme), [data, rows, state, meta, theme])
  const viewKey = useViewKey([data, rows, state, meta])

  const showSelection = (selected: DepthRow[]) => {
    setChosen(selected)
    setPanel((current) => (selected.length ? { rows: selected, shown: true } : { ...current, shown: false }))
  }
  const clearRange = () => { fromInput.current!.value = ''; toInput.current!.value = '' }
  const reset = () => {
    for (const input of [sampleFind, mutationFind, fromInput, toInput]) input.current!.value = ''
    setState((current) => ({ ...START, view: current.view }))  // the view stays as it was
    setChosen(null)
    setPanel((current) => ({ ...current, shown: false }))
  }
  const rangeChanged = () => {
    const from = fromInput.current!.value, to = toInput.current!.value
    setState((current) => ({ ...current, from: from ? Number(from) : null, to: to ? Number(to) : null }))
  }
  const onClick = (event: PlotlyTypes.PlotMouseEvent) => {
    const point = event.points && event.points.find((item) => Number.isInteger(item.customdata))
    if (point) showSelection([rows[point.customdata as number]])
  }
  const onSelected = (event: PlotlyTypes.PlotSelectionEvent | undefined) => {
    showSelection(event && event.points
      ? event.points.filter((item) => Number.isInteger(item.customdata)).map((item) => rows[item.customdata as number]) : [])
  }
  // A sample or a mutation chosen in another chart is highlighted here (not announced again).
  useEffect(() => {
    const stopSample = listen('sample', (detail) => {
      if (detail.from !== 'vaf_depth') setState((current) => ({ ...current, sample: String(detail.id), mutation: null }))
    })
    const stopMutation = listen('mutation', (detail) => {
      if (detail.from !== 'vaf_depth' && mutations.includes(String(detail.key))) {
        setState((current) => ({ ...current, mutation: String(detail.key), sample: null }))
      }
    })
    return () => { stopSample(); stopMutation() }
  }, [mutations])

  const toolbar = (
    <>
      <SelectField label="View" options={[['width', 'Interval width by depth'], ['vaf', 'Frequency by depth']]} value={state.view}
                   onChange={(view) => setState((current) => ({ ...current, view }))} />
      <SearchField label="Highlight sample" items={samples.map((id) => ({ label: id }))} placeholder="Sample ID" inputRef={sampleFind}
                   onPick={(item) => setState((current) => ({ ...current, sample: item.label }))} />
      <SearchField label="Highlight mutation" items={mutations.map((key) => ({ label: shortMutation(key), key, aliases: [key] }))}
                   placeholder="Position:Ref>Alt" inputRef={mutationFind}
                   onPick={(item) => setState((current) => ({ ...current, mutation: item.key }))} />
      <NumberField label="Depth from" placeholder="lowest" inputRef={fromInput} onChange={rangeChanged} />
      <NumberField label="Depth to" placeholder="highest" inputRef={toInput} onChange={rangeChanged} />
      <ToolButton onClick={reset}>Reset view</ToolButton>
    </>
  )
  const one = panel.rows.length === 1 ? panel.rows[0] : null
  const after = (
    <>
      <div className="ichart-selection" hidden={!panel.shown} aria-live="polite">
        {panel.rows.length > 0 && (
          <>
            <strong>{one ? `Selected: ${one.Sample_ID} · ${shortMutation(one.Variant_Key)}` : `${panel.rows.length} observations selected`}</strong>
            {one
              ? <dl>{observationFacts(one).map(([name, value]) => [<dt key={`t${name}`}>{name}</dt>, <dd key={`d${name}`}>{value}</dd>])}</dl>
              : <p className="help">The data table and CSV now list the selected observations.</p>}
            <div className="ichart-actions">
              {one && <ToolButton onClick={() => {
                sampleFind.current!.value = String(one.Sample_ID)
                setState((current) => ({ ...current, sample: String(one.Sample_ID), mutation: null }))
                emit('sample', { id: one.Sample_ID, from: 'vaf_depth' })
              }}>Highlight this sample</ToolButton>}
              {one && <ToolButton onClick={() => {
                mutationFind.current!.value = shortMutation(one.Variant_Key)
                setState((current) => ({ ...current, mutation: String(one.Variant_Key), sample: null }))
                emit('mutation', { key: one.Variant_Key, from: 'vaf_depth' })
              }}>Highlight this mutation</ToolButton>}
              <ToolButton onClick={() => showSelection([])}>Clear selection</ToolButton>
            </div>
          </>
        )}
      </div>
      <p className="help">Each point is one observation's 95% Wilson read-sampling interval. Depth sets how precise a frequency is, not whether the call is correct. Use the box-select tool to select observations.</p>
    </>
  )
  return (
    <ChartFrame label="Sequencing depth and frequency uncertainty" toolbar={toolbar} after={after} figure={shown.figure} viewKey={viewKey}
                lightFigure={() => buildFigure(data, rows, state, meta, LIGHT).figure}
                scope={vafDepthScope(state, shown.shown.length, rows.length, shown.marked.length)}
                empty={shown.shown.length ? null : { message: 'No observations fall in this depth range.', actionText: 'Clear range',
                                                     onAction: () => { clearRange(); setState((current) => ({ ...current, from: null, to: null })) } }}
                view={() => vafDepthView(state, chosen, visibleRows(rows, state))} onClick={onClick} onSelected={onSelected}
                onDrawn={onDrawn} onError={onError} />
  )
}
