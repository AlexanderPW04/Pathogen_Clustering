// Changes over time: the estimated change per mutation and one mutation's time course, linked, with the model
// summary. View controls only choose what is drawn; "Re-run analysis" (under "Analysis settings") asks the server to
// fit the models again with other inputs, and the page then says which settings produced the results it shows.
// A mutation chosen here is announced to the other charts (ichart:mutation), a sample clicked here too
// (ichart:sample); one chosen elsewhere is shown here.
import { useEffect, useMemo, useRef, useState } from 'react'
import type * as PlotlyTypes from 'plotly.js'
import { ChartFrame } from '../ChartFrame'
import { useViewKey } from '../Plot'
import { CheckField, DateRange, NumberField, Picker, SearchField, SelectField, ToolButton } from '../controls'
import { loadChart, postJSON } from '../data'
import type { DrawChart } from '../mount'
import { formatInt, shortMutation } from '../plotText'
import { emit, listen } from '../selection'
import { LIGHT, siteStyles, useChartTheme } from '../theme'
import {
  isChartMeta, isLongitudinal, isLongitudinalChunk, isRerunAnswer, type ChartMeta, type Longitudinal, type RerunSettings,
} from '../types'
import {
  LIMITS, SORTS, START_COURSE, courseFigure, describeSettings, estimateFigure, label, makeVersion, modelSummary,
  sameSettings, versionLabel, type CourseState, type EstimateState, type Model, type Version,
} from './buildFigure'
import { courseScope, courseView, estimateView } from './rows'

const loadEntries = (results: string, index: Longitudinal, id: string) =>
  loadChart(results, `longitudinal/${index.chunks[id]}`, isLongitudinalChunk).then((chunk) => chunk[id])

export async function load(results: string): Promise<DrawChart> {
  const [meta, index] = await Promise.all([loadChart(results, 'meta', isChartMeta), loadChart(results, 'longitudinal', isLongitudinal)])
  const original = makeVersion(index.results, index.families, null, null)
  // The first view: the server's first mutation, else the first fitted one, else the first one.
  const first = String(index.default[0] || original.list.find((row) => row.Status === 'Fitted')?.Id || original.list[0].Id)
  const entry = await loadEntries(results, index, first)
  const start: Model = { selected: first, source: String(original.rows.get(first)!.Source), entry, version: original }
  return (done) => <LongitudinalChart results={results} meta={meta} index={index} original={original} start={start} {...done} />
}

type Props = {
  results: string; meta: ChartMeta; index: Longitudinal; original: Version; start: Model
  onDrawn: () => void; onError: (error: unknown) => void
}
const NO_SETTINGS: RerunSettings = { sites: null, start: null, end: null, min_depth: null }

export function LongitudinalChart({ results, meta, index, original, start, onDrawn, onError }: Props) {
  const sources = useMemo(() => [...new Set(index.results.Source.map(String))], [index])
  const siteStyle = useMemo(() => siteStyles(meta, LIGHT), [meta])
  const startEstimates: EstimateState = { search: '', sort: 'data', limit: String(index.estimate_limit || 30) }
  // A change of `model` redraws both figures and the summary; `course` and `est` redraw only their own figure.
  const [model, setModel] = useState<Model>(start)
  const [course, setCourse] = useState<CourseState>(START_COURSE)
  const [est, setEst] = useState<EstimateState>(startEstimates)
  const now = useRef(model)  // the model now, for a selection that arrives from another chart
  now.current = model
  const wanted = useRef(start.selected)  // the last mutation asked for: a later choice wins over an earlier one
  const mutationSearch = useRef<HTMLInputElement>(null)
  const estimateFind = useRef<HTMLInputElement>(null)
  const courseFrom = useRef<HTMLInputElement>(null)
  const courseTo = useRef<HTMLInputElement>(null)
  const top = useRef<HTMLDivElement>(null)

  // Re-run: the settings asked for, the answer, and what the panel and the notice say.
  const [pending, setPending] = useState<RerunSettings>(NO_SETTINGS)
  const [marked, setMarked] = useState(false)  // the "Settings changed" sentence is written once something changed
  const [status, setStatus] = useState('')
  const [running, setRunning] = useState(false)
  const [rerunVersion, setRerunVersion] = useState<Version | null>(null)
  const [noteVersion, setNoteVersion] = useState<Version | null>(null)  // the re-run the notice describes (kept while hidden)
  const ticking = useRef<ReturnType<typeof setInterval> | undefined>(undefined)
  useEffect(() => () => clearInterval(ticking.current), [])

  const theme = useChartTheme()
  const courseDrawn = useMemo(() => courseFigure(model, original, course, index, meta, siteStyle, theme), [model, course, theme])
  const estimateDrawn = useMemo(() => estimateFigure(model, est, index, sources, theme), [model, est, theme])
  const courseKey = useViewKey([model, course])
  const estimateKey = useViewKey([model, est])
  const summary = modelSummary(model, original, index, sources, meta)

  // Ready once both figures are drawn.
  const firstDrawn = useRef(new Set<string>())
  const drawn = (which: string) => () => {
    firstDrawn.current.add(which)
    if (firstDrawn.current.size === 2) onDrawn()
  }

  const select = (id: unknown, quiet = false, before?: () => void) => {
    const row = original.rows.get(id as string)
    if (!row) return
    wanted.current = id as string
    mutationSearch.current!.value = label(row, sources)
    loadEntries(results, index, String(id)).then((entry) => {
      if (wanted.current !== id) return  // a later selection won
      before?.()
      setModel((current) => ({ ...current, selected: String(id), source: String(row.Source), entry }))
      if (!quiet) emit('mutation', { key: row.Variant_Key, from: 'longitudinal' })
    }, onError)
  }
  useEffect(() => { mutationSearch.current!.value = label(original.rows.get(start.selected)!, sources) }, [])

  const resetView = () => {
    estimateFind.current!.value = ''
    courseFrom.current!.value = ''
    courseTo.current!.value = ''
    select(start.selected, true, () => {
      setCourse(START_COURSE)
      setEst(startEstimates)
    })
  }
  const clearCourseFilters = () => {
    courseFrom.current!.value = ''
    courseTo.current!.value = ''
    setCourse((current) => ({ ...current, sites: null, start: null, end: null }))
  }
  const showVersion = (next: Version) => {
    setModel((current) => ({ ...current, version: next }))
    if (next.isRerun) setNoteVersion(next)
    setMarked(true)
  }

  const onCourseClick = (event: PlotlyTypes.PlotMouseEvent) => {
    const point = event.points && event.points[0]
    const picked = point && (point.customdata as unknown as { sample?: unknown } | undefined)
    if (picked && picked.sample) {
      setCourse((current) => ({ ...current, sample: picked.sample as string }))
      emit('sample', { id: picked.sample, from: 'longitudinal' })
    }
  }
  const onEstimateClick = (event: PlotlyTypes.PlotMouseEvent) => {
    const point = event.points && event.points[0]
    if (point && point.customdata) select(point.customdata)
  }
  useEffect(() => {
    const stopMutation = listen('mutation', (detail) => {
      if (detail.from === 'longitudinal') return
      const { list } = now.current.version
      const row = list.find((item) => item.Variant_Key === detail.key && item.Source === 'Pooled samples')
        || list.find((item) => item.Variant_Key === detail.key)
      if (!row) return
      select(row.Id, true)
      // No behavior given: the page's scroll-behavior decides (smooth, or a jump with reduced motion).
      if (detail.open) top.current!.closest('.ichart')!.scrollIntoView({ block: 'start' })
    })
    const stopSample = listen('sample', (detail) => {
      if (detail.from !== 'longitudinal') setCourse((current) => ({ ...current, sample: detail.id as string }))
    })
    return () => { stopMutation(); stopSample() }
  }, [])

  async function rerun() {
    setRunning(true)
    const began = Date.now()
    const tick = () => setStatus(`Re-running the models on the server… ${Math.round((Date.now() - began) / 1000)} s. The current results stay visible.`)
    tick()
    ticking.current = setInterval(tick, 1000)
    try {
      const answer = await postJSON(`/results/${encodeURIComponent(results)}/longitudinal/rerun`, pending, isRerunAnswer)
      const next = makeVersion(answer.results, answer.families, answer.curves, answer.settings)
      setRerunVersion(next)
      setStatus(`Re-run finished in ${answer.elapsed_seconds} s with ${describeSettings(answer.settings, meta)}.`)
      showVersion(next)
    } catch (error) {
      setStatus(`${(error as Error).message} The results shown are unchanged.`)
    } finally {
      clearInterval(ticking.current)
      setRunning(false)
    }
  }

  const { version } = model
  const rerunTests = noteVersion
    ? Object.entries(noteVersion.families).map(([source, count]) => `${formatInt(count)} tests (${source.toLowerCase()})`).join(' and ') : ''
  const unchanged = sameSettings(pending, version.isRerun ? version.settings! : NO_SETTINGS)
  return (
    <>
      <div className="ichart-toolbar" ref={top}>
        <SearchField label="Mutation" placeholder="Type a mutation, gene, or change" inputRef={mutationSearch}
                     items={original.list.map((row) => ({ id: row.Id, label: label(row, sources),
                                                          aliases: [String(row.Variant_Key), shortMutation(row.Variant_Key)] }))}
                     onPick={(item) => select(item.id)} />
        {sources.length > 1 && (
          <SelectField label="Source" options={sources.map((name) => [name, name])} value={model.source} onChange={(value) => {
            const first = version.list.find((row) => row.Source === value && row.Status === 'Fitted') || version.list.find((row) => row.Source === value)
            if (first) select(first.Id)
            else setModel((current) => ({ ...current, source: value }))
          }} />
        )}
        <ToolButton onClick={resetView}>Reset view</ToolButton>
      </div>
      <div className="ichart-notice rerun" hidden={!version.isRerun}>
        {noteVersion && (
          <>
            <strong>{'Showing re-run results. '}</strong>
            {`Settings: ${describeSettings(noteVersion.settings!, meta)}. Benjamini-Hochberg adjusted p-values use this re-run's ${rerunTests || 'tests'}. `
              + 'The report, the workbook, and the other charts still describe the original analysis. '}
            <ToolButton onClick={() => showVersion(original)}>Show original analysis</ToolButton>
          </>
        )}
      </div>
      <div className="model-summary" aria-live="polite">
        <p className="takeaway">{summary.takeaway}</p>
        {summary.pairs && <dl>{summary.pairs.map(([name, value]) => [<dt key={`t${name}`}>{name}</dt>, <dd key={`d${name}`}>{value}</dd>])}</dl>}
        {summary.help && <p className="help">{summary.help}</p>}
      </div>
      <div className="ichart-grid">
        <div className="ichart-block">
          <ChartFrame label="Mutation frequency over time" figure={courseDrawn.figure} viewKey={courseKey} onClick={onCourseClick}
                      lightFigure={() => courseFigure(model, original, course, index, meta, siteStyle, LIGHT).figure}
                      before={<h4>{`Mutation changes over time: ${label(courseDrawn.data.row, sources)}`}</h4>}
                      toolbar={<>
                        <Picker label="Sites" items={(meta.sites || []).map((site) => ({ value: site, label: site, color: siteStyle(site).color }))}
                                value={course.sites} onChange={(sites) => setCourse((current) => ({ ...current, sites }))} />
                        <DateRange label="Date range" fromRef={courseFrom} toRef={courseTo}
                                   onChange={(from, to) => setCourse((current) => ({ ...current, start: from, end: to }))} />
                        <CheckField label="Observations" checked={course.showObs} onChange={(on) => setCourse((current) => ({ ...current, showObs: on }))} />
                        <CheckField label="Fitted lines" checked={course.showFit} onChange={(on) => setCourse((current) => ({ ...current, showFit: on }))} />
                        <CheckField label="Show uncertainty" checked={course.showUnc} onChange={(on) => setCourse((current) => ({ ...current, showUnc: on }))} />
                      </>}
                      scope={courseScope(course, version)}
                      empty={courseDrawn.empty ? { message: 'No observations match these filters.', actionText: 'Clear filters', onAction: clearCourseFilters } : null}
                      after={<p className="help">{courseDrawn.notes}</p>}
                      view={() => courseView(model, original, course, meta)} onDrawn={drawn('course')} onError={onError} />
        </div>
        <div className="ichart-block">
          <ChartFrame label="Estimated change per mutation" figure={estimateDrawn.figure} viewKey={estimateKey} onClick={onEstimateClick}
                      lightFigure={() => estimateFigure(model, est, index, sources, LIGHT).figure}
                      plotClass="ichart-plot compact" scrollLabel="Estimated change per mutation (scrolls)"
                      before={<><h4>Estimated change per mutation</h4><p className="help">Click a mutation to open its time course.</p></>}
                      toolbar={<>
                        <div className="ichart-field">
                          <span>Search</span>
                          <input ref={estimateFind} type="search" placeholder="Filter by mutation or gene" aria-label="Search mutations"
                                 onChange={(event) => { const search = event.target.value.trim().toLowerCase(); setEst((current) => ({ ...current, search })) }} />
                        </div>
                        <SelectField label="Sort by" options={SORTS} value={est.sort} onChange={(sort) => setEst((current) => ({ ...current, sort }))} />
                        <SelectField label="Show" options={LIMITS} value={est.limit} onChange={(limit) => setEst((current) => ({ ...current, limit }))} />
                      </>}
                      scope={estimateDrawn.scope}
                      empty={estimateDrawn.shown ? null : est.search
                        ? { message: 'No fitted mutation matches this search.', actionText: 'Clear search', onAction: () => {
                          estimateFind.current!.value = ''
                          setEst((current) => ({ ...current, search: '' }))
                        } }
                        : { message: 'No fitted mutation in this family.' }}
                      view={() => estimateView(model, est, sources, meta)} onDrawn={drawn('estimate')} onError={onError} />
        </div>
      </div>
      {index.rerun && (
        <details className="ichart-settings">
          <summary>Analysis settings</summary>
          <p className="help">These change what the models use, so they need a re-run on the server (the view controls above never do). Sites and the minimum read depth apply to pooled samples; the date range also applies to individual sequences. Quality-control and import settings apply to the whole analysis: change them by running a new analysis, because uploads are deleted after each run.</p>
          <div className="settings-grid">
            <Picker label="Sites" items={(meta.sites || []).map((site) => ({ value: site, label: site, color: siteStyle(site).color }))}
                    value={pending.sites ? new Set(pending.sites) : null}
                    onChange={(sites) => { setPending((current) => ({ ...current, sites: sites ? [...sites] : null })); setMarked(true) }} />
            <RerunDates onChange={(from, to) => { setPending((current) => ({ ...current, start: from, end: to })); setMarked(true) }} />
            <RerunDepth onChange={(depth) => { setPending((current) => ({ ...current, min_depth: depth })); setMarked(true) }} />
          </div>
          <p className="ichart-notice" hidden={!marked || unchanged}>
            {marked ? `Settings changed. Press "Re-run analysis" to fit the models with them; the results shown still come from: ${versionLabel(version, meta)}.` : ''}
          </p>
          <div className="ichart-actions">
            <button type="button" className="small" disabled={running} onClick={rerun}>Re-run analysis</button>
            <button type="button" className="secondary small" hidden={!version.isRerun} onClick={() => showVersion(original)}>Show original analysis</button>
            <button type="button" className="secondary small" hidden={version.isRerun || !rerunVersion} onClick={() => showVersion(rerunVersion!)}>Show re-run results</button>
          </div>
          <p className="help" role="status">{status}</p>
        </details>
      )}
    </>
  )
}

/** The re-run's date range (its own fields, apart from the view's). */
function RerunDates({ onChange }: { onChange: (from: string | null, to: string | null) => void }) {
  const from = useRef<HTMLInputElement>(null)
  const to = useRef<HTMLInputElement>(null)
  return <DateRange label="Date range" fromRef={from} toRef={to} onChange={onChange} />
}

function RerunDepth({ onChange }: { onChange: (depth: number | null) => void }) {
  const input = useRef<HTMLInputElement>(null)
  return <NumberField label="Minimum read depth" placeholder="none" inputRef={input} onChange={onChange} />
}

