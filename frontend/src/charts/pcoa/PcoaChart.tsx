// Population structure (PCoA): choose already-calculated axes, colour by site or collection date, find and select
// samples, and zoom. No cluster or significance test is added. A sample chosen here is announced to the other
// charts (ichart:sample) and one chosen elsewhere is marked here.
import { useEffect, useMemo, useRef, useState } from 'react'
import type * as PlotlyTypes from 'plotly.js'
import { ChartFrame } from '../ChartFrame'
import { useViewKey } from '../Plot'
import { SearchField, SelectField, ToolButton } from '../controls'
import { loadChart } from '../data'
import type { DrawChart } from '../mount'
import { emit, listen } from '../selection'
import { LIGHT, useChartTheme } from '../theme'
import { isChartMeta, isPcoa, type ChartMeta, type Pcoa } from '../types'
import { NO_AXES, buildFigure, pcoaSamples, share, startState, type PcoaState, type Sample } from './buildFigure'
import { methodNote, pcoaScope, pcoaView, sampleFacts } from './rows'

export async function load(results: string): Promise<DrawChart> {
  const [meta, data] = await Promise.all([loadChart(results, 'meta', isChartMeta), loadChart(results, 'pcoa', isPcoa)])
  if (!data.axes.length) throw Object.assign(new Error(NO_AXES), { unavailable: true })
  return (done) => <PcoaChart meta={meta} data={data} {...done} />
}

type Props = { meta: ChartMeta; data: Pcoa; onDrawn: () => void; onError: (error: unknown) => void }

export function PcoaChart({ meta, data, onDrawn, onError }: Props) {
  const samples = useMemo(() => pcoaSamples(data), [data])
  const [state, setState] = useState<PcoaState>(() => startState(data))
  // The panel keeps the last sample chosen while it is hidden, as before.
  const [panel, setPanel] = useState<{ sample: Sample | null; shown: boolean }>({ sample: null, shown: false })
  const find = useRef<HTMLInputElement>(null)
  const theme = useChartTheme()
  const figure = useMemo(() => buildFigure(data, samples, state, meta, theme), [data, samples, state, meta, theme])
  const viewKey = useViewKey([data, samples, state, meta])

  const choose = (sample: Sample, announce: boolean) => {
    setState((current) => ({ ...current, selected: sample }))
    setPanel({ sample, shown: true })
    if (announce) emit('sample', { id: sample.id, from: 'pcoa' })
  }
  const onClick = (event: PlotlyTypes.PlotMouseEvent) => {
    const hit = event.points && event.points.find((item) => Number.isInteger(item.customdata))
    if (hit) choose(samples[hit.customdata as number], true)
  }
  // A sample chosen in another chart (the sampling timeline, ...): marked here, not announced again.
  useEffect(() => listen('sample', (detail) => {
    if (detail.from === 'pcoa') return
    const sample = samples.find((item) => String(item.id) === String(detail.id))
    if (sample) choose(sample, false)
  }), [samples])

  const options = data.axes.map((_, index): [string, string] => [String(index), `Axis ${index + 1} (${share(data, index)}%)`])
  const toolbar = (
    <>
      <SelectField label="X axis" options={options} value={String(state.x)} onChange={(value) => setState({ ...state, x: Number(value) })} />
      <SelectField label="Y axis" options={options} value={String(state.y)} onChange={(value) => setState({ ...state, y: Number(value) })} />
      <SelectField label="Color by" options={[['site', 'Sampling site'], ['date', 'Collection date']]} value={state.color}
                   onChange={(value) => setState({ ...state, color: value })} />
      <SearchField label="Find sample" items={samples.map((sample) => ({ label: String(sample.id), sample }))} placeholder="Sample ID"
                   inputRef={find} onPick={(item) => choose(item.sample, true)} />
      <ToolButton onClick={() => {
        find.current!.value = ''
        setState(startState(data))
        setPanel((current) => ({ ...current, shown: false }))
      }}>Reset view</ToolButton>
    </>
  )
  const after = (
    <div className="ichart-selection" hidden={!panel.shown} aria-live="polite">
      {panel.sample && (
        <>
          <strong>{`Selected sample: ${panel.sample.id}`}</strong>
          <dl>{sampleFacts(data, panel.sample).map(([name, value]) => [<dt key={`t${name}`}>{name}</dt>, <dd key={`d${name}`}>{value}</dd>])}</dl>
          <div className="ichart-actions">
            <ToolButton onClick={() => {
              setState((current) => ({ ...current, selected: null }))
              setPanel((current) => ({ ...current, shown: false }))
            }}>Clear selection</ToolButton>
          </div>
        </>
      )}
    </div>
  )
  return (
    <ChartFrame label="Population structure, principal coordinates" toolbar={toolbar} figure={figure} viewKey={viewKey} onClick={onClick}
                lightFigure={() => buildFigure(data, samples, state, meta, LIGHT)}
                before={<p className={data.exploratory ? 'ichart-notice' : 'help'}>{methodNote(data)}</p>} after={after}
                scope={pcoaScope(data, samples, state)}
                empty={samples.length ? null : { message: 'No samples have coordinates.' }}
                view={() => pcoaView(data, samples, state)} onDrawn={onDrawn} onError={onError} />
  )
}
