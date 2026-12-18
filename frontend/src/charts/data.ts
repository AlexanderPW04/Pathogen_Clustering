// What the charts ask the server for, and nothing else: the chart files of a result (GET
// /results/<id>/chart-data/<name>.json) and the changes-over-time re-run (POST /results/<id>/longitudinal/rerun),
// both routes that exist, same origin. The files of one result never change, so each is asked for once per page.
import type { Cell, Columns } from './types'

export class ChartDataError extends Error {
  expired: boolean
  constructor(message: string, expired: unknown) {
    super(message)
    this.expired = Boolean(expired)
  }
}

/** The one place that talks to the server. A refusal comes back as an error with the server's own words. */
async function request(url: string, options: RequestInit = {}): Promise<unknown> {
  const response = await fetch(url, { credentials: 'same-origin', ...options })
  let body: { error?: string; expired?: boolean } | null = null
  try { body = await response.json() } catch { body = null }
  if (!response.ok) {
    throw new ChartDataError((body && body.error) || `The server answered ${response.status}.`, body && body.expired)
  }
  return body
}

const cache = new Map<string, Promise<unknown>>()

/** One stored chart file of this result; repeated requests reuse the first answer. `accept` checks its form. */
export function loadChart<T>(results: string, name: string, accept: (value: unknown) => value is T): Promise<T> {
  const url = `/results/${encodeURIComponent(results)}/chart-data/${name}.json`
  if (!cache.has(url)) {
    cache.set(url, request(url).catch((error) => {
      cache.delete(url)  // a failed request can be tried again
      throw error
    }))
  }
  return cache.get(url)!.then((value) => {
    if (!accept(value)) throw new Error('the chart data has an unexpected form')
    return value
  })
}

/** Sends `body` as JSON (the re-run's settings) and returns the server's answer, checked by `accept`. */
export async function postJSON<T>(url: string, body: unknown, accept: (value: unknown) => value is T): Promise<T> {
  const answer = await request(url, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) })
  if (!accept(answer)) throw new Error("The server's answer has an unexpected form.")
  return answer
}

/** Column arrays -> one object per row. */
export function rowsOf<K extends string>(columns: Columns<K>): Record<K, Cell>[] {
  const names = Object.keys(columns) as K[]
  const length = names.length ? columns[names[0]].length : 0
  const rows: Record<K, Cell>[] = []
  for (let index = 0; index < length; index += 1) {
    const row = {} as Record<K, Cell>
    for (const name of names) row[name] = columns[name][index]
    rows.push(row)
  }
  return rows
}
