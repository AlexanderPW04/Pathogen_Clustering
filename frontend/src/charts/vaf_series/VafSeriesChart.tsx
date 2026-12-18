// Descriptive mutation frequencies over time: choose up to four mutations and their sites, change the date range,
// and show or hide the read-sampling intervals. Observed values only: no model and no p-value. "Show its
// frequencies over time" in the genome chart opens a mutation here.
import { useEffect, useMemo, useRef, useState } from 'react'
import { ChartFrame } from '../ChartFrame'
import { useViewKey } from '../Plot'
import { CheckField, DateRange, Picker, SearchField, ToolButton } from '../controls'
import { loadChart, rowsOf } from '../data'
import type { DrawChart } from '../mount'
import { shortMutation } from '../plotText'
import { listen } from '../selection'
import { LIGHT, siteStyles, useChartTheme } from '../theme'
import { isChartMeta, isSeriesChunk, isVafSeries, type ChartMeta, type SeriesEntry, type VafSeries } from '../types'
import { DASHES, MAX_MUTATIONS, buildFigure, sitesFor, type SeriesState } from './buildFigure'
import { seriesScope, seriesView } from './rows'

/** One mutation's values, from the chunk file that holds it (each file is fetched once per page). */
async function loadEntry(results: string, index: VafSeries, key: string): Promise<SeriesEntry> {
  return (await loadChart(results, `vaf_series/${index.chunks[key]}`, isSeriesChunk))[key]
}

/** The first view: the mutation with the most dated known values (the static chart's first panel), all its sites. */
function firstKeys(index: VafSeries): string[] {
  const keys = [...new Set(index.series.Variant_Key.map(String))]
  return index.default.length ? [index.default[0][0]] : keys.slice(0, 1)
}

export async function load(results: string): Promise<DrawChart> {
  const [meta, index] = await Promise.all([loadChart(results, 'meta', isChartMeta), loadChart(results, 'vaf_series', isVafSeries)])
  const first = firstKeys(index)
  const entries = new Map(await Promise.all(first.map(async (key) => [key, await loadEntry(results, index, key)] as const)))
  return (done) => <VafSeriesChart results={results} meta={meta} index={index} entries={entries} {...done} />
}

type Props = {
  results: string; meta: ChartMeta; index: VafSeries; entries: Map<string, SeriesEntry>
  onDrawn: () => void; onError: (error: unknown) => void
}
type Drawn = ReturnType<typeof buildFigure>

export function VafSeriesChart({ results, meta, index, entries: firstEntries, onDrawn, onError }: Props) {
  const series = useMemo(() => rowsOf(index.series), [index])
  const keys = useMemo(() => [...new Set(series.map((row) => String(row.Variant_Key)))], [series])
  const siteStyle = useMemo(() => siteStyles(meta, LIGHT), [meta])
  const start = (): SeriesState => ({ keys: firstKeys(index), sites: null, start: null, end: null, showUnc: true })
  const [state, setState] = useState<SeriesState>(start)
  const [entries, setEntries] = useState(firstEntries)
  // The Sites checklist is made again (closed, its search empty) whenever the mutations change or the view is reset.
  const [pickerMade, setPickerMade] = useState(0)
  const find = useRef<HTMLInputElement>(null)
  const dateFrom = useRef<HTMLInputElement>(null)
  const dateTo = useRef<HTMLInputElement>(null)
  const chips = useRef<HTMLDivElement>(null)  // to bring the chart into view when another chart opens a mutation here

  // A mutation added later: its values are fetched first; until they arrive the plot keeps what it shows.
  const missing = state.keys.filter((key) => !entries.has(key))
  useEffect(() => {
    if (!missing.length) return
    Promise.all(missing.map(async (key) => [key, await loadEntry(results, index, key)] as const))
      .then((loaded) => setEntries((now) => new Map([...now, ...loaded])), onError)
  }, [missing.join('\n')])
  const theme = useChartTheme()
  const last = useRef<Drawn | null>(null)
  const drawn = useMemo(() => (missing.length ? last.current
    : buildFigure(state.keys.map((key) => entries.get(key)!), series, state, siteStyle, theme)), [entries, state, missing.length, theme])
  last.current = drawn
  const viewKey = useViewKey([entries, state])

  const chooseKeys = (next: string[]) => {
    setState((now) => ({ ...now, keys: next, sites: null }))
    setPickerMade((made) => made + 1)
  }
  const addMutation = (key: string) => {
    if (!state.keys.includes(key)) chooseKeys([...state.keys, key].slice(-MAX_MUTATIONS))
  }
  const reset = () => {
    dateFrom.current!.value = ''
    dateTo.current!.value = ''
    setState(start())
    setPickerMade((made) => made + 1)
  }
  useEffect(() => listen('mutation', (detail) => {
    if (detail.series && keys.includes(String(detail.key))) {
      chooseKeys([String(detail.key)])
      chips.current!.closest('.ichart')!.scrollIntoView({ block: 'start' })  // smooth unless reduced motion is asked for
    }
  }), [keys])

  const sites = sitesFor(series, state.keys)
  const toolbar = (
    <>
      <SearchField label="Add mutation" items={keys.map((key) => ({ label: shortMutation(key), key, aliases: [key] }))}
                   placeholder="Position:Ref>Alt" inputRef={find} onPick={(item) => { addMutation(item.key); find.current!.value = '' }} />
      <div className="ichart-field" ref={chips}>
        <span>Mutations</span>
        <span className="chips">
          {state.keys.map((key, position) => (
            <button key={key} type="button" className="secondary small" title="Remove" aria-label={`Remove ${shortMutation(key)}`}
                    onClick={() => chooseKeys(state.keys.filter((item) => item !== key))}>
              {`${shortMutation(key)} (${DASHES[position]}) ×`}
            </button>
          ))}
        </span>
      </div>
      <span>
        <Picker key={pickerMade} label="Sites" value={state.sites as Set<string> | null}
                items={sites.map((site) => ({ value: site as string, label: String(site || '(no site)'), color: siteStyle(site as string).color }))}
                onChange={(value) => setState((now) => ({ ...now, sites: value }))} />
      </span>
      <DateRange label="Date range" fromRef={dateFrom} toRef={dateTo}
                 onChange={(from, to) => setState((now) => ({ ...now, start: from, end: to }))} />
      <CheckField label="Show uncertainty" checked={state.showUnc} onChange={(on) => setState((now) => ({ ...now, showUnc: on }))} />
      <ToolButton onClick={reset}>Reset view</ToolButton>
    </>
  )
  const shown = drawn!
  return (
    <ChartFrame label="Mutation frequencies over time" toolbar={toolbar} figure={shown.figure} viewKey={viewKey}
                lightFigure={() => buildFigure(state.keys.map((key) => entries.get(key)!), series, state, siteStyle, LIGHT).figure}
                scope={seriesScope(state, keys.length, shown.undated)}
                empty={!shown.empty ? null : state.keys.length
                  ? { message: 'No observations match these filters.', actionText: 'Clear filters', onAction: () => {
                    dateFrom.current!.value = ''
                    dateTo.current!.value = ''
                    setState((now) => ({ ...now, sites: null, start: null, end: null }))
                  } }
                  : { message: 'Choose a mutation with Add mutation.' }}
                after={<p className="help">Observed values only (no model). Filled markers: detected; open markers: supported non-detection or alternative reads in base counts. Bars: 95% read-sampling intervals; pale wide bars: calibrated beta-binomial intervals where technical replicates exist. Gray crosses: frequency unknown (not 0%). Line style tells mutations apart; color and marker tell sites apart.</p>}
                view={() => seriesView(state, shown.shownRows)} onDrawn={onDrawn} onError={onError} />
  )
}
