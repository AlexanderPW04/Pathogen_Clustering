// Variants along the reference genome: zoom to a region (a region, two positions, or a box drawn on the plot),
// filter alternative bases and sources, select a variant, and open its changes over time or its frequencies over
// time in the charts that show them. A variant found here is announced to the other charts (ichart:mutation); one
// chosen elsewhere is selected here.
import { useEffect, useMemo, useRef, useState } from 'react'
import type * as PlotlyTypes from 'plotly.js'
import { ChartFrame } from '../ChartFrame'
import { useViewKey } from '../Plot'
import { CheckField, NumberField, SearchField, SelectField, ToolButton } from '../controls'
import { loadChart, rowsOf } from '../data'
import type { DrawChart } from '../mount'
import { formatInt, shortMutation } from '../plotText'
import { emit, listen } from '../selection'
import { LIGHT, useChartTheme } from '../theme'
import { isGenomePositions, type GenomePositions } from '../types'
import {
  baseList, buildFigure, extentOf, startState, variantFacts, variantLabel, visibleRows, type GenomeRow, type GenomeState,
} from './buildFigure'
import { genomeScope, genomeView } from './rows'

export async function load(results: string): Promise<DrawChart> {
  const data = await loadChart(results, 'genome_positions', isGenomePositions)
  return (done) => <GenomeChart data={data} {...done} />
}

type Props = { data: GenomePositions; onDrawn: () => void; onError: (error: unknown) => void }

export function GenomeChart({ data, onDrawn, onError }: Props) {
  const rows = useMemo(() => rowsOf(data.positions) as GenomeRow[], [data])
  const bases = useMemo(() => baseList(rows), [rows])
  const extent = useMemo(() => extentOf(rows, data), [rows, data])
  const hasPooled = rows.some((row) => (row.Pooled_Samples as number) > 0)
  const hasIndividual = rows.some((row) => (row.Individual_Carriers as number) > 0)
  const [state, setState] = useState<GenomeState>(() => startState(bases))
  const [region, setRegion] = useState('')
  // The panel keeps the last variant chosen while it is hidden, as before.
  const [panel, setPanel] = useState<{ row: GenomeRow | null; shown: boolean }>({ row: null, shown: false })
  const fromInput = useRef<HTMLInputElement>(null)
  const toInput = useRef<HTMLInputElement>(null)
  const find = useRef<HTMLInputElement>(null)
  const current = useRef(state)  // the state now, for a selection that arrives from another chart
  current.current = state
  const theme = useChartTheme()
  const shown = useMemo(() => buildFigure(data, rows, bases, extent, state, theme), [data, rows, bases, extent, state, theme])
  const viewKey = useViewKey([data, rows, bases, extent, state])

  const writeRange = (from: number | null, to: number | null) => {
    fromInput.current!.value = from === null ? '' : String(from)
    toInput.current!.value = to === null ? '' : String(to)
  }
  const setRange = (from: number | null, to: number | null) => {
    writeRange(from, to)
    setState((now) => ({ ...now, from, to }))
  }
  const reset = () => {
    setRegion('')
    find.current!.value = ''
    writeRange(null, null)
    setState(startState(bases))
    setPanel((now) => ({ ...now, shown: false }))
  }
  const choose = (row: GenomeRow, announce: boolean) => {
    const { from, to } = current.current
    const outside = Boolean((from && (row.Position as number) < from) || (to && (row.Position as number) > to))
    if (outside) writeRange(null, null)  // the whole genome again, so that the chosen variant is in view
    setState((now) => ({ ...now, selected: row.Variant_Key, ...(outside ? { from: null, to: null } : {}) }))
    setPanel({ row, shown: true })
    if (announce) emit('mutation', { key: row.Variant_Key, from: 'genome' })
  }
  const onClick = (event: PlotlyTypes.PlotMouseEvent) => {
    const point = event.points && event.points.find((item) => typeof item.customdata === 'string')
    const row = point && rows.find((item) => item.Variant_Key === point.customdata)
    if (row) choose(row, true)
  }
  // A box drawn on the plot, or a zoom in or out, writes its positions into From and To. A reset (the toolbar, the
  // chart menu or a double click: Plotly names the whole range at once, or "autorange") shows the whole genome.
  const onRelayout = (event: PlotlyTypes.PlotRelayoutEvent) => {
    const zoom = event as Record<string, unknown>
    if (zoom['xaxis.range[0]'] !== undefined) {
      const from = Math.max(1, Math.round(zoom['xaxis.range[0]'] as number))
      const to = Math.round(zoom['xaxis.range[1]'] as number)
      setRange(from, to)
    } else if (zoom['xaxis.range'] || zoom['xaxis.autorange']) {
      setRegion('')
      setRange(null, null)
    }
  }
  useEffect(() => listen('mutation', (detail) => {
    if (detail.from === 'genome') return
    const row = rows.find((item) => item.Variant_Key === detail.key)
    if (row) choose(row, false)
  }), [rows])

  const setFlag = (name: 'pooled' | 'individual') => (on: boolean) => setState((now) => ({ ...now, [name]: on }))
  const toolbar = (
    <>
      <SelectField label="Region" value={region}
                   options={[['', 'Whole genome'], ...data.bands.map((band, position): [string, string] => [String(position),
                     `${band[0]} (${formatInt(band[1])}–${formatInt(band[2])})`])]}
                   onChange={(value) => {
                     setRegion(value)
                     if (value === '') setRange(null, null)
                     else setRange(data.bands[Number(value)][1], data.bands[Number(value)][2])
                   }} />
      <NumberField label="From position" placeholder={formatInt(extent[0])} inputRef={fromInput} onChange={() => setRange(
        fromInput.current!.value ? Number(fromInput.current!.value) : null, toInput.current!.value ? Number(toInput.current!.value) : null)} />
      <NumberField label="To position" placeholder={formatInt(extent[1])} inputRef={toInput} onChange={() => setRange(
        fromInput.current!.value ? Number(fromInput.current!.value) : null, toInput.current!.value ? Number(toInput.current!.value) : null)} />
      <div className="ichart-field">
        <span>Alternative base</span>
        <span className="ichart-checks">
          {bases.map((base) => (
            <CheckField key={base} label={base} checked={state.bases.has(base)} onChange={(on) => setState((now) => {
              const next = new Set(now.bases)  // a base switched on again goes to the end of the list, as before
              if (on) next.add(base); else next.delete(base)
              return { ...now, bases: next }
            })} />
          ))}
        </span>
      </div>
      {hasPooled && hasIndividual && <CheckField label="Pooled samples" checked={state.pooled} onChange={setFlag('pooled')} />}
      {hasPooled && hasIndividual && <CheckField label="Individual sequences" checked={state.individual} onChange={setFlag('individual')} />}
      <SearchField label="Find variant" placeholder="Position, change, or gene" inputRef={find}
                   items={rows.map((row) => ({ label: variantLabel(row), row,
                                               aliases: [String(row.Variant_Key), shortMutation(row.Variant_Key), String(row.Position)] }))}
                   onPick={(item) => choose(item.row, true)} />
      <ToolButton onClick={reset}>Reset view</ToolButton>
    </>
  )
  const row = panel.row
  const after = (
    <>
      <div className="ichart-selection" hidden={!panel.shown} aria-live="polite">
        {row && (
          <>
            <strong>{`Selected: ${variantLabel(row)}`}</strong>
            <dl>{variantFacts(row).map(([name, value]) => [<dt key={`t${name}`}>{name}</dt>, <dd key={`d${name}`}>{value}</dd>])}</dl>
            <div className="ichart-actions">
              {Boolean(row.Time_Course) && <ToolButton onClick={() => emit('mutation', { key: row.Variant_Key, open: true, from: 'genome' })}>
                Open its changes over time</ToolButton>}
              <ToolButton onClick={() => emit('mutation', { key: row.Variant_Key, series: true, from: 'genome' })}>
                Show its frequencies over time</ToolButton>
              <ToolButton onClick={() => {
                setState((now) => ({ ...now, selected: null }))
                setPanel((now) => ({ ...now, shown: false }))
              }}>Clear selection</ToolButton>
            </div>
          </>
        )}
      </div>
      <p className="help">Filled circles: pooled samples reporting the variant; open diamonds: individual sequences carrying it. Rings: positions where pooled samples report more than one alternative base. Gray bands below: annotated regions.</p>
    </>
  )
  return (
    <ChartFrame label="Variants along the reference genome" toolbar={toolbar} after={after} figure={shown.figure} viewKey={viewKey}
                lightFigure={() => buildFigure(data, rows, bases, extent, state, LIGHT).figure}
                scope={genomeScope(state, shown.shown.length, rows.length, extent)}
                empty={shown.shown.length ? null : { message: 'No variants match these filters.', actionText: 'Clear filters', onAction: reset }}
                view={() => genomeView(state, visibleRows(rows, state))} onClick={onClick} onRelayout={onRelayout}
                onDrawn={onDrawn} onError={onError} />
  )
}
