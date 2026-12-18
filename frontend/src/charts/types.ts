// The chart files the server stores with a result (genomics/chart_data.py), as the browser receives them.
// A cell can be missing: null means "not available" and is never read as 0.
import type * as PlotlyTypes from 'plotly.js'

export type Cell = string | number | boolean | null
/** A table sent column by column: every array has one value per row. */
export type Columns<K extends string> = Record<K, Cell[]>

export type ChartMeta = { charts: string[]; sites: string[]; categorical: string[]; other_gray?: string }

/** Each stored depth value with how often it occurs. */
export type ValueCounts = { value: number[]; count: number[] }

export type DepthDistribution = {
  records: { retained: ValueCounts; excluded: ValueCounts; without_depth: number; total: number }
  minimum: number
  positions?: { depths: ValueCounts; zero: number; total: number; line: number }
}

export type SamplingColumn = 'Sample_ID' | 'Sample_Type' | 'Collection_Date' | 'Location_Name' | 'Geographic_Precision'
  | 'Analysis_Included' | 'Collection_Date_Original' | 'Collection_Date_Status'
export type SamplingTimeline = { samples: Columns<SamplingColumn> }

export type Pcoa = {
  samples: Columns<'Sample_ID' | 'Collection_Date' | 'Location_Name'>
  axes: (number | null)[][]
  explained: number[]
  negative_eigenvalues: number
  method: string
  exploratory: boolean
}

/** What a chart puts into Plotly. */
export type Figure = { data: Partial<PlotlyTypes.PlotData>[]; layout: Partial<PlotlyTypes.Layout> }

/** What the table under a chart and its CSV hold: the displayed rows, raw values. */
export type ChartView = { title: string; notes: string[]; header: string[]; rows: Cell[][] }

// Guards: a chart file of an unexpected form fails at once with one clear reason instead of somewhere in a drawing.
const isObject = (value: unknown): value is Record<string, unknown> =>
  typeof value === 'object' && value !== null && !Array.isArray(value)
const isList = Array.isArray
const isCounts = (value: unknown): value is ValueCounts =>
  isObject(value) && isList(value.value) && isList(value.count) && value.value.length === value.count.length

function hasColumns(value: unknown, names: string[]): boolean {
  if (!isObject(value)) return false
  const lengths = names.map((name) => (isList(value[name]) ? (value[name] as unknown[]).length : -1))
  return lengths.every((length) => length >= 0 && length === lengths[0])
}

export const isChartMeta = (value: unknown): value is ChartMeta =>
  isObject(value) && isList(value.sites) && isList(value.categorical) && value.categorical.length > 0

export const isDepthDistribution = (value: unknown): value is DepthDistribution =>
  isObject(value) && isObject(value.records) && isCounts(value.records.retained) && isCounts(value.records.excluded)
  && (value.positions === undefined || (isObject(value.positions) && isCounts(value.positions.depths)))

export const isSamplingTimeline = (value: unknown): value is SamplingTimeline =>
  isObject(value) && hasColumns(value.samples, ['Sample_ID', 'Sample_Type', 'Collection_Date', 'Location_Name'])

export const isPcoa = (value: unknown): value is Pcoa =>
  isObject(value) && hasColumns(value.samples, ['Sample_ID', 'Collection_Date', 'Location_Name'])
  && isList(value.axes) && value.axes.every(isList) && isList(value.explained) && typeof value.method === 'string'

export type VafDepthColumn = 'Sample_ID' | 'Variant_Key' | 'Location_Name' | 'Collection_Date' | 'Total_Depth'
  | 'Alt_Read_Count' | 'VAF' | 'Wilson_Lower' | 'Wilson_Upper' | 'Interval_Width' | 'Alt_Count_Source'
  | 'Count_Reconstruction' | 'Interval_Status'
/** The expected 95% interval widths at a few frequencies, computed by the server (the same as the static chart). */
export type ExpectedWidth = { vaf: number; depth: number[]; width: number[] }
export type VafDepth = {
  points: Columns<VafDepthColumn>
  expected: ExpectedWidth[]
  width_classes: [number, number]
  minimum: number
}

export const isVafDepth = (value: unknown): value is VafDepth =>
  isObject(value) && hasColumns(value.points, ['Sample_ID', 'Variant_Key', 'Total_Depth', 'VAF', 'Interval_Width'])
  && isList(value.expected) && value.expected.every((curve) => isObject(curve) && isList(curve.depth) && isList(curve.width))
  && isList(value.width_classes) && value.width_classes.length === 2

export type GenomeColumn = 'Variant_Key' | 'Position' | 'Ref' | 'Alt' | 'Pooled_Samples' | 'Individual_Carriers'
  | 'Median_Reported_Frequency' | 'Gene_Or_Annotation' | 'Genes' | 'Amino_Acid_Changes' | 'Published_Novelty'
  | 'Published_Amino_Acid_Change' | 'Consequence_Category' | 'Multiple_Alt_At_Position' | 'Time_Course'
/** Variant positions along the reference; `bands` are annotated regions [name, start, end]; `base_colors` are fixed
 *  by the server for each alternative base. */
export type GenomePositions = {
  positions: Columns<GenomeColumn>
  bands: [string, number, number][]
  base_colors: Record<string, string>
}

export const isGenomePositions = (value: unknown): value is GenomePositions =>
  isObject(value) && hasColumns(value.positions, ['Variant_Key', 'Position', 'Ref', 'Alt', 'Pooled_Samples'])
  && isList(value.bands) && value.bands.every((band) => isList(band) && band.length === 3) && isObject(value.base_colors)

/** The index of the frequency-over-time chart: which mutation has dated values at which site, the first one to
 *  show, and which chunk file (vaf_series/<n>.json) holds each mutation's values. */
export type VafSeries = {
  series: Columns<'Variant_Key' | 'Location_Name' | 'Known_Dated_Time_Points' | 'Series_Status'>
  default: [string, string][]
  chunks: Record<string, number>
}
export type SeriesPointColumn = 'Sample_ID' | 'Location_Name' | 'Collection_Date' | 'VAF' | 'Alt_Read_Count' | 'Total_Depth'
  | 'Wilson_Lower' | 'Wilson_Upper' | 'Interval_Status' | 'State' | 'BetaBinomial_Lower' | 'BetaBinomial_Upper'
/** One mutation's observed values (`points`) and its values that are not known (`unknown`, never read as 0). */
export type SeriesEntry = {
  points: Columns<SeriesPointColumn>
  unknown: Partial<Columns<'Sample_ID' | 'Location_Name' | 'Collection_Date' | 'Status'>>
}
export type SeriesChunk = Record<string, SeriesEntry>

export const isVafSeries = (value: unknown): value is VafSeries =>
  isObject(value) && hasColumns(value.series, ['Variant_Key', 'Location_Name']) && isList(value.default) && isObject(value.chunks)

export const isSeriesChunk = (value: unknown): value is SeriesChunk =>
  isObject(value) && Object.values(value).every((entry) => isObject(entry) && isObject(entry.points) && isObject(entry.unknown))

/** The changes-over-time index: one row per modelled mutation and source (model results computed by the server),
 *  which chunk file (longitudinal/<n>.json) holds its observations, the test families, the first mutation to show,
 *  and the server's words and colours for the change categories. `rerun` is set when the server kept the inputs
 *  for a re-run. */
export type Longitudinal = {
  results: Columns<string>
  chunks: Record<string, number>
  families: Record<string, number | { tests: number }>
  default: string[]
  estimate_limit?: number
  band_note?: string
  takeaways: Record<string, string>
  category_colors: Record<string, string>
  rerun?: string | null
}
/** The mixed-effects mean over all sites with its site-bootstrap band (server-computed). */
export type MixedBand = Columns<'Date' | 'Mean_Percent' | 'Lower_Percent' | 'Upper_Percent'> & { rounds: number; failures: number }
/** One mutation's observations (pooled) or carrier counts per date (individual), and its fitted curves. */
export type LongitudinalEntry = {
  observations?: Partial<Columns<string>>
  counts?: Partial<Columns<string>>
  curves: Partial<Columns<string>>
  band: MixedBand | null
  band_status?: string
}
export type LongitudinalChunk = Record<string, LongitudinalEntry>
/** The settings of a re-run, as the page sends them and the server answers them. */
export type RerunSettings = { sites: string[] | null; start: string | null; end: string | null; min_depth: number | null }
export type RerunAnswer = {
  settings: RerunSettings; results: Columns<string>; curves: Record<string, Partial<Columns<string>>>
  families: Record<string, number>; elapsed_seconds: number
}

export const isLongitudinal = (value: unknown): value is Longitudinal =>
  isObject(value) && hasColumns(value.results, ['Id', 'Source', 'Variant_Key', 'Status']) && isObject(value.chunks)
  && isObject(value.families) && isList(value.default) && isObject(value.takeaways) && isObject(value.category_colors)

export const isLongitudinalChunk = (value: unknown): value is LongitudinalChunk =>
  isObject(value) && Object.values(value).every((entry) => isObject(entry) && 'curves' in entry)

export const isRerunAnswer = (value: unknown): value is RerunAnswer =>
  isObject(value) && isObject(value.settings) && hasColumns(value.results, ['Id', 'Source', 'Variant_Key', 'Status'])
  && isObject(value.families) && isObject(value.curves)
