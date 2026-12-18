// Read-depth distribution: zoom the depth range, change the bins, switch log/linear.
import { useMemo, useRef, useState } from 'react'
import { ChartFrame } from '../ChartFrame'
import { useViewKey } from '../Plot'
import { NumberField, SelectField, ToolButton } from '../controls'
import { loadChart } from '../data'
import type { DrawChart } from '../mount'
import { LIGHT, useChartTheme } from '../theme'
import { isChartMeta, isDepthDistribution, type ChartMeta, type DepthDistribution } from '../types'
import { START, buildFigure, depthSets, type DepthState } from './buildFigure'
import { depthScope, depthView } from './rows'

export async function load(results: string): Promise<DrawChart> {
  const [meta, data] = await Promise.all([loadChart(results, 'meta', isChartMeta),
                                          loadChart(results, 'depth_distribution', isDepthDistribution)])
  return (done) => <DepthChart meta={meta} data={data} {...done} />
}

type Props = { meta: ChartMeta; data: DepthDistribution; onDrawn: () => void; onError: (error: unknown) => void }

export function DepthChart({ meta, data, onDrawn, onError }: Props) {
  const theme = useChartTheme()
  const sets = useMemo(() => depthSets(data, meta, theme), [data, meta, theme])
  const [state, setState] = useState<DepthState>(START)
  const fromInput = useRef<HTMLInputElement>(null)
  const toInput = useRef<HTMLInputElement>(null)
  const set = sets[state.set]
  // A new figure is made exactly when a control changes (that redraws the chart and resets its zoom).
  const shown = useMemo(() => buildFigure(set, state, theme), [set, state])
  const viewKey = useViewKey([data, state])

  const clearRange = () => { fromInput.current!.value = ''; toInput.current!.value = '' }
  const rangeChanged = () => {
    const from = fromInput.current!.value, to = toInput.current!.value
    setState({ ...state, from: from ? Number(from) : null, to: to ? Number(to) : null })
  }
  const toolbar = (
    <>
      {data.positions && (
        <SelectField label="Data" options={Object.entries(sets).map(([key, item]) => [key, item.name])} value={state.set}
                     onChange={(value) => { clearRange(); setState({ ...state, set: value, from: null, to: null }) }} />
      )}
      <SelectField label="Scale" options={[['log', 'Log'], ['linear', 'Linear']]} value={state.log ? 'log' : 'linear'}
                   onChange={(value) => setState({ ...state, log: value === 'log' })} />
      <div className="ichart-field">
        <span>Bins</span>
        <span>
          <input type="range" min="10" max="80" step="5" value={String(state.bins)} aria-label="Number of bins"
                 onChange={(event) => setState({ ...state, bins: Number(event.target.value) })} />
          {' '}<span>{`${state.bins} bins`}</span>
        </span>
      </div>
      <NumberField label="Depth from" placeholder="lowest" inputRef={fromInput} onChange={rangeChanged} />
      <NumberField label="Depth to" placeholder="highest" inputRef={toInput} onChange={rangeChanged} />
      <ToolButton onClick={() => { clearRange(); setState({ ...START, set: state.set }) }}>Reset view</ToolButton>
    </>
  )
  return (
    <ChartFrame label="Read-depth distribution" toolbar={toolbar} scope={depthScope(set, state, shown.total)}
                figure={shown.figure} viewKey={viewKey} onDrawn={onDrawn} onError={onError}
                lightFigure={() => buildFigure(depthSets(data, meta, LIGHT)[state.set], state, LIGHT).figure}
                empty={shown.empty ? { message: 'No depths fall in this range.', actionText: 'Clear range',
                                       onAction: () => { clearRange(); setState({ ...state, from: null, to: null }) } } : null}
                view={() => depthView(set, state, shown.bounds, shown.totals)} />
  )
}
