// The table under a chart (DESIGN.md 5.5 and 6; rulings F10, F26 item 5): the rows the chart displays now, all of
// them, sorted by a column when the visitor asks (TanStack Table), then the first 300 listed in that order. The
// sentence above it says how many rows there are, in the words the charts always used. Sorting changes only what
// this table shows: the CSV keeps the chart's own row order (ChartFrame), whatever is chosen here.
// A missing value shows "—" and goes last in both directions; 0 shows 0; a stored true or false shows the word the
// CSV writes for it (rulings F28 item 6). No pages, no hidden columns, no filter of the table's own: it is always
// exactly the displayed rows.
import { useMemo, useState } from 'react'
import { ArrowDown, ArrowUp, ArrowUpDown } from 'lucide-react'
import { createSortedRowModel, rowSortingFeature, tableFeatures, useTable, type ColumnDef, type SortingState } from '@tanstack/react-table'
import type { Cell, ChartView } from './types'

export const LISTED = 300  // rows listed in the table; the CSV has all

const features = tableFeatures({ rowSortingFeature, sortedRowModel: createSortedRowModel() })
type Row = Cell[]

/** Numbers by size, everything else as text (numbers inside a text in their order: "2" before "10"). Missing
 *  values never reach this: the table puts them last itself (sortUndefined). */
export function compareCells(a: Cell, b: Cell): number {
  if (typeof a === 'number' && typeof b === 'number') return a - b
  return String(a).localeCompare(String(b), 'en', { numeric: true })
}

/** How a cell reads: "—" for a missing value, the value itself otherwise (0 is 0, false is "false", as in the CSV). */
export const cellText = (value: Cell | undefined) => String(value ?? '—')

export function DataTable({ view }: { view: ChartView }) {
  const [sorting, setSorting] = useState<SortingState>([])
  const columns = useMemo<ColumnDef<typeof features, Row>[]>(() => view.header.map((name, index) => ({
    id: String(index), header: name,
    accessorFn: (row: Row) => row[index] ?? undefined,  // null (missing) becomes undefined, which sorts last
    sortFn: (left, right, id) => compareCells(left.getValue(id) as Cell, right.getValue(id) as Cell),
    sortUndefined: 'last', sortDescFirst: false,
  })), [view.header])
  const table = useTable({ features, columns, data: view.rows, state: { sorting }, onSortingChange: setSorting })
  const listed = table.getRowModel().rows.slice(0, LISTED)
  const count = `${view.rows.length.toLocaleString('en-US')} displayed row(s)`
  return (
    <>
      <p className="help">{count + (view.rows.length > listed.length
        ? `; the first ${listed.length} are listed here, and the CSV has all of them.` : '.')}</p>
      <table className="ichart-table">
        <thead>
          <tr>
            {table.getHeaderGroups()[0].headers.map((header) => {
              const sorted = header.column.getIsSorted()
              const Icon = sorted === 'asc' ? ArrowUp : sorted === 'desc' ? ArrowDown : ArrowUpDown
              return (
                <th key={header.id} scope="col" aria-sort={sorted === 'asc' ? 'ascending' : sorted === 'desc' ? 'descending' : undefined}>
                  {/* the column's name is the button's name; the arrow only shows the order */}
                  <button type="button" className="ichart-sort" onClick={header.column.getToggleSortingHandler()}>
                    {view.header[Number(header.id)]}<Icon size={12} aria-hidden="true" />
                  </button>
                </th>
              )
            })}
          </tr>
        </thead>
        <tbody>
          {listed.map((row) => (
            <tr key={row.id}>{row.original.map((value, index) => <td key={index}>{cellText(value)}</td>)}</tr>
          ))}
        </tbody>
      </table>
    </>
  )
}
