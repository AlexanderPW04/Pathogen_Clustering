// What the two changes-over-time figures display, as rows for their data tables and CSVs, with notes that say which
// results (original or re-run) and which view filters they come from.
import { shortMutation } from '../plotText'
import type { ChartMeta, ChartView } from '../types'
import { SORTS, courseRows, estimateRows, versionLabel, type CourseState, type EstimateState, type Model, type Version } from './buildFigure'

export function courseView(model: Model, original: Version, course: CourseState, meta: ChartMeta): ChartView {
  const data = courseRows(model, original, course)
  const { version } = model
  const notes = [`Mutation: ${data.row.Variant_Key} (${data.row.Source})`, `Results from: ${versionLabel(version, meta)}`,
                 `Sites shown: ${course.sites ? [...course.sites].join('; ') : 'all'}`,
                 `Dates shown: ${course.start || 'first'} to ${course.end || 'last'}`,
                 'View filters do not change the model; it uses the ' + (version.isRerun ? "re-run's inputs." : 'full analysis.')]
  const title = `Changes over time ${shortMutation(data.row.Variant_Key)}`
  if (data.counts) {
    return { title, notes, header: ['Collection_Date', 'Carriers', 'Callable_Sequences', 'Wilson_Lower', 'Wilson_Upper'],
             rows: data.counts.map((item) => [item.Collection_Date, item.Carriers, item.Callable_Sequences, item.Wilson_Lower, item.Wilson_Upper]) }
  }
  const header = ['Sample_ID', 'Specimen_ID', 'Location_Name', 'Collection_Date', 'Observation_State', 'VAF',
                  'Alt_Reads', 'Usable_Depth', 'Wilson_Lower', 'Wilson_Upper', 'Model_Use']
  return { title, notes, header, rows: [...data.observations, ...data.unknown].map((item) => header.map((name) => item[name] ?? null)) }
}

export function estimateView(model: Model, est: EstimateState, sources: string[], meta: ChartMeta): ChartView {
  const { shown } = estimateRows(model, est, sources)
  const header = ['Variant_Key', 'Source', 'Gene', 'Amino_Acid_Change', 'Slope_Log_Odds_Per_30_Days', 'Slope_CI_Lower',
                  'Slope_CI_Upper', 'P_Value', 'Q_Value_BH', 'Tests_In_Family', 'Change_Category',
                  'Biological_Observations', 'Units', 'Dates']
  return {
    title: 'Estimated change per mutation',
    notes: [`Results from: ${versionLabel(model.version, meta)}`, `Sorted by: ${SORTS.find((item) => item[0] === est.sort)![1]}; shown: ${est.limit}`
            + (est.search ? `; search "${est.search}"` : ''),
            'Adjusted p-values are from the full family of tests (Tests_In_Family), not from the rows shown.'],
    header, rows: shown.map((row) => header.map((name) => row[name] ?? null)),
  }
}

/** The sentence over the time course. */
export function courseScope(course: CourseState, version: Version) {
  const partial = Boolean(course.sites) || Boolean(course.start) || Boolean(course.end)
  const what = `${course.sites ? 'sites' : ''}${course.sites && (course.start || course.end) ? ' and ' : ''}${course.start || course.end ? 'dates' : ''}`
  return {
    text: partial ? `Showing selected ${what}; the model uses the ${version.isRerun ? "re-run's inputs" : 'full analysis'}.`
      : (version.isRerun ? 'Fitted lines come from the re-run; points not used by it are gray.' : 'All sites and dates.'),
    partial,
  }
}
