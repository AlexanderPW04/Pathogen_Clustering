// Increment 11 (DESIGN.md 5.2, 5.5 and 5.8): the chart menu, the expanded view and the data table under a chart,
// in a jsdom page with a stand-in for Plotly. Proved: the menu holds "Expand" and the two picture downloads (moved
// there with their words, rulings F18) and opens from the keyboard; the dialog takes the focus, Escape closes it and
// the focus is back on "Chart menu"; no form, every button type="button". The table sorts ALL displayed rows before
// listing the first 300, in three states with aria-sort, "—" last both ways, 0 as 0, the count sentence word for
// word; its rows are the CSV's rows; the CSV keeps its bytes and order whatever the table's sort (rulings F26 item 5).
import { act, createElement } from 'react'
import { createRoot } from 'react-dom/client'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { ChartFrame } from './ChartFrame'
import { DataTable, LISTED, cellText, compareCells } from './DataTable'
import { csvText } from './export'
import type { Cell, ChartView } from './types'
import chartStrings from './__fixtures__/chart_strings.json'

Object.assign(globalThis, { IS_REACT_ACT_ENVIRONMENT: true })

function fakePlotly() {
  return {
    react: vi.fn((element: HTMLElement & Record<string, unknown>, data: unknown, layout: Record<string, unknown>) => {
      Object.assign(element, { data, layout: { ...layout, xaxis: { range: [1, 2] }, yaxis: { range: [3, 4] } }, _fullLayout: { margin: {} } })
      element.on ??= vi.fn()
      element.removeAllListeners ??= vi.fn()
      return Promise.resolve(element)
    }),
    relayout: vi.fn(() => Promise.resolve()), purge: vi.fn(), toImage: vi.fn(() => Promise.resolve('data:,')),
  }
}
let plotly: ReturnType<typeof fakePlotly>
beforeEach(() => {
  plotly = fakePlotly()
  vi.stubGlobal('Plotly', plotly)
  vi.stubGlobal('ResizeObserver', class { observe() {} unobserve() {} disconnect() {} })
  document.body.innerHTML = '<div id="island"></div>'
})
afterEach(() => { vi.unstubAllGlobals(); vi.restoreAllMocks() })

async function step(action: () => void) {
  await act(async () => { action() })
  for (let i = 0; i < 3; i += 1) await act(async () => { await new Promise((resolve) => setTimeout(resolve, 0)) })
}
const key = (name: string) => document.activeElement!.dispatchEvent(new KeyboardEvent('keydown', { key: name, bubbles: true, cancelable: true }))

// A view as the charts make them: a number column with a missing value and a 0, a text column, a stored false.
const ROWS: Cell[][] = [[5, 'b', true], [null, 'a', false], [0, 'c', true], [12, null, true], [2, 'a10', true], [2, 'a9', true]]
const VIEW: ChartView = { title: 'A chart', notes: ['Scale: log'], header: ['Depth', 'Name', 'Kept'], rows: ROWS }

async function frame(view: ChartView = VIEW) {
  const root = createRoot(document.getElementById('island')!)
  await step(() => root.render(createElement(ChartFrame, {
    label: 'A chart', toolbar: createElement('button', { type: 'button' }, 'Reset view'), scope: { text: 'All rows.', partial: false },
    figure: { data: [{ type: 'bar' as const, x: [1], y: [2] }], layout: { height: 300 } },
    lightFigure: () => ({ data: [{ type: 'bar' as const, x: [1], y: [2] }], layout: { height: 300 } }), viewKey: 4, view: () => view,
  })))
  return root
}
const table = () => document.querySelector('details.more table')!
const column = (index: number) => [...table().querySelectorAll('tbody tr')].map((row) => row.children[index].textContent)
const sortButton = (index: number) => table().querySelectorAll<HTMLButtonElement>('thead th button')[index]
const ariaSort = () => [...table().querySelectorAll('thead th')].map((th) => th.getAttribute('aria-sort'))
async function openTable() {
  const details = document.querySelector<HTMLDetailsElement>('details.more')!
  await step(() => { details.open = true; details.dispatchEvent(new Event('toggle')) })
}

describe('the data table', () => {
  it('sorts by a column in three states with aria-sort; "—" last both ways; 0 as 0; false as an empty cell', async () => {
    const root = await frame()
    await openTable()
    expect(column(0)).toEqual(['5', '—', '0', '12', '2', '2'])  // the chart's own order first
    expect(column(2)).toEqual(['true', '', 'true', 'true', 'true', 'true'])
    await step(() => sortButton(0).click())
    expect(ariaSort()).toEqual(['ascending', null, null])
    expect(column(0)).toEqual(['0', '2', '2', '5', '12', '—'])
    await step(() => sortButton(0).click())
    expect(ariaSort()).toEqual(['descending', null, null])
    expect(column(0)).toEqual(['12', '5', '2', '2', '0', '—'])
    await step(() => sortButton(0).click())
    expect(ariaSort()).toEqual([null, null, null])
    expect(column(0)).toEqual(['5', '—', '0', '12', '2', '2'])
    await step(() => sortButton(1).click())  // text in its natural order: a, a9, a10, b, c, then the missing one
    expect(column(1)).toEqual(['a', 'a9', 'a10', 'b', 'c', '—'])
    await step(() => sortButton(1).click())
    expect(column(1)).toEqual(['c', 'b', 'a10', 'a9', 'a', '—'])
    for (const button of table().querySelectorAll('button')) expect(button.getAttribute('type')).toBe('button')
    expect([...table().querySelectorAll('thead th')].map((th) => th.textContent)).toEqual(['Depth', 'Name', 'Kept'])
    await act(async () => root.unmount())
  })

  it('sorts all displayed rows before it lists the first 300, and keeps the sentence word for word', async () => {
    const rows: Cell[][] = Array.from({ length: 301 }, (_, i) => [i === 0 ? null : i, i % 7])
    const root = await frame({ ...VIEW, header: ['Depth', 'Bin'], rows })
    await openTable()
    expect(document.querySelector('details.more p.help')!.textContent).toBe(chartStrings.sentences[0])
    expect(table().querySelectorAll('tbody tr').length).toBe(LISTED)
    await step(() => sortButton(0).click())
    await step(() => sortButton(0).click())  // descending: the largest value, row 301, is beyond the first 300 unsorted
    expect(column(0).slice(0, 2)).toEqual(['300', '299'])
    expect(column(0)).not.toContain('—')  // the missing one is last, after the cut
    expect(document.querySelector('details.more p.help')!.textContent).toBe(chartStrings.sentences[0])
    await act(async () => root.unmount())
  })

  it('lists the same rows as the CSV (as a set), and the CSV keeps its bytes and order after any sort', async () => {
    const saved: string[] = []
    vi.spyOn(URL, 'createObjectURL').mockImplementation((blob) => { (blob as Blob).text().then((text) => saved.push(text)); return 'blob:x' })
    vi.spyOn(URL, 'revokeObjectURL').mockImplementation(() => {})
    vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(() => {})
    const root = await frame()
    const csvButton = () => [...document.querySelectorAll<HTMLButtonElement>('.ichart-actions button')].find((b) => b.textContent === 'Download displayed data (CSV)')!
    await step(() => csvButton().click())
    await openTable()
    await step(() => sortButton(1).click())
    await step(() => sortButton(1).click())
    await step(() => csvButton().click())
    expect(saved).toHaveLength(2)
    expect(saved[1]).toBe(saved[0])
    expect(saved[0]).toBe(csvText(VIEW.notes, VIEW.header, VIEW.rows))  // the chart's own order
    const listed = [...table().querySelectorAll('tbody tr')].map((row) => [...row.children].map((cell) => cell.textContent).join('|')).sort()
    expect(listed).toEqual(ROWS.map((row) => row.map(cellText).join('|')).sort())
    await act(async () => root.unmount())
  })

  it('compares numbers by size and text in its natural order', () => {
    expect([10, 9, 0, 2].sort(compareCells)).toEqual([0, 2, 9, 10])
    expect(['a10', 'a9', 'b'].sort(compareCells)).toEqual(['a9', 'a10', 'b'])
    expect([cellText(null), cellText(0), cellText(false), cellText('x')]).toEqual(['—', '0', '', 'x'])
    expect(DataTable).toBeTypeOf('function')
  })
})

describe('the chart menu and the expanded view', () => {
  it('opens from the keyboard with Expand and the two downloads; Expand opens the dialog; Escape gives the focus back', async () => {
    const root = await frame()
    const island = document.getElementById('island')!
    expect(island.querySelector('form')).toBeNull()
    const menuButton = island.querySelector<HTMLButtonElement>('button.ichart-menu')!
    expect(menuButton.textContent).toBe('Chart menu')
    expect(menuButton.getAttribute('aria-label')).toBe('Chart menu: A chart')
    expect(menuButton.closest('.ichart-toolbar')).not.toBeNull()  // at the end of the toolbar
    // the downloads are no longer buttons under the chart: only the CSV is
    expect([...island.querySelectorAll('.ichart-actions button')].map((b) => b.textContent)).toEqual(['Download displayed data (CSV)'])
    menuButton.focus()
    await step(() => key('Enter'))
    const menu = document.querySelector('[role="menu"]')!
    expect([...menu.querySelectorAll('[role="menuitem"]')].map((item) => item.textContent))
      .toEqual(['Expand', 'Download current chart (PNG)', 'Download current chart (SVG)'])
    expect(menu.querySelector('form, input, a')).toBeNull()
    await step(() => key('Escape'))
    expect(document.querySelector('[role="menu"]')).toBeNull()
    expect(document.activeElement).toBe(menuButton)

    menuButton.focus()
    await step(() => key('Enter'))
    const expand = [...document.querySelectorAll<HTMLElement>('[role="menuitem"]')].find((item) => item.textContent === 'Expand')!
    await step(() => expand.click())
    const dialog = document.querySelector<HTMLElement>('[role="dialog"]')!
    expect(dialog).not.toBeNull()
    expect(dialog.querySelector('h2')!.textContent).toBe('A chart')
    expect(dialog.contains(document.activeElement)).toBe(true)
    expect(dialog.closest('.no-print')).not.toBeNull()  // never on paper
    expect(island.contains(dialog)).toBe(false)  // at the end of <body>, above the page's sticky bar
    // a second plot of the same figure, at the chart's present view and with its view key
    const drawn = plotly.react.mock.calls.at(-1)!
    expect(drawn[0].classList.contains('expanded')).toBe(true)
    expect(drawn[2]).toMatchObject({ uirevision: 4, xaxis: { range: [1, 2], autorange: false }, yaxis: { range: [3, 4], autorange: false } })
    for (const button of dialog.querySelectorAll('button')) expect(button.getAttribute('type')).toBe('button')
    await step(() => key('Escape'))
    expect(document.querySelector('[role="dialog"]')).toBeNull()
    expect(document.activeElement).toBe(menuButton)
    await act(async () => root.unmount())
  })

  it('saves the picture from the menu in the light theme, with the words of the status line as before', async () => {
    vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(() => {})
    const root = await frame()
    const menuButton = document.querySelector<HTMLButtonElement>('button.ichart-menu')!
    menuButton.focus()
    await step(() => key('Enter'))
    const png = [...document.querySelectorAll<HTMLElement>('[role="menuitem"]')].find((item) => item.textContent === 'Download current chart (PNG)')!
    await step(() => png.click())
    expect(plotly.toImage).toHaveBeenCalledTimes(1)
    const [figure, options] = plotly.toImage.mock.calls[0] as unknown as [{ layout: Record<string, unknown> }, { format: string }]
    expect(options.format).toBe('png')
    expect(figure.layout).toMatchObject({ xaxis: { range: [1, 2] } })
    expect(document.querySelector('.ichart-actions [role="status"]')!.textContent).toBe('')
    await act(async () => root.unmount())
  })
})
