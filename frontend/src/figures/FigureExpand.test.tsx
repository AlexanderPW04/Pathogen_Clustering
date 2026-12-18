// The "Expand" button of image-only figures (FigureExpand.tsx) in a jsdom page made of the server's figure markup
// (templates/index.html, macro show_figure; templates/_surveillance_overview.html). Three things are proved:
//   1. which figures get the button and which do not (rulings F17 items 3 and 4);
//   2. the dialog: focus in, Escape, focus back on the button, the same image and alt text, the caption as text;
//   3. the island's rules: the server's markup stays, the button is type="button", no form, no request, nothing stored.
// Where the dialog stands and what a person sees are checked in Chrome (checks/figure_expand.mjs).
import { act } from 'react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import source from './FigureExpand.tsx?raw'
import { imageOnlyFigures, mountFigureExpand, readFigure } from './FigureExpand'

Object.assign(globalThis, { IS_REACT_ACT_ENVIRONMENT: true })
vi.stubGlobal('ResizeObserver', class { observe() {} unobserve() {} disconnect() {} })

const PNG = 'data:image/png;base64,iVBORw0KGgo='
/** One figure as show_figure writes it; `chart` adds the interactive chart's container beside the image box. */
function figure(id: string, { chart = '', wide = false } = {}) {
  const image = `<img src="${PNG}#${id}" alt="Title ${id}. Caption ${id}.">`
  return `<figure id="${id}"${chart ? ' class="has-ichart"' : ''}><p class="figure-title"><strong>Title ${id}</strong></p>` +
    (chart ? `<div class="ichart no-print" data-chart="${chart}" data-results="x" data-title="Title ${id}" hidden></div>` : '') +
    `<div class="static-figure">${wide ? `<div class="scroll wide-figure" role="region" aria-label="Wide figure: Title ${id}" tabindex="0">${image}</div><p class="help no-print">Wide figure: scroll sideways, or download the PNG.</p>` : image}</div>` +
    `<figcaption><p class="finding">Finding ${id}.</p><p>Caption ${id}.</p><details class="guide"><summary>About this chart</summary><dl class="facts"><dt>What it shows</dt><dd>x</dd></dl></details>` +
    `<a class="no-print static-png" href="/results/x/${id}.png">Download chart (PNG)</a></figcaption></figure>`
}
const PAGE = '<main id="main">' +
  '<section id="overview"><figure class="sv-panel"><p class="sv-kicker">Sequencing outcomes</p><p class="figure-title"><strong>Outcomes</strong></p>' +
  `<div class="sv-chart" role="region" aria-label="Chart: Outcomes" tabindex="0"><img src="${PNG}#sv" alt="Outcomes. c"></div><figcaption class="help"><p>c</p></figcaption></figure></section>` +
  `<section id="quality">${figure('plain')}${figure('wide', { wide: true })}${figure('charted', { chart: 'depth' })}<figure id="empty"><p class="figure-title"><strong>No image</strong></p><div class="static-figure"></div></figure></section>` +
  // Longitudinal monitoring: the chart stands beside the box that holds the figures of its fallback.
  `<section id="temporal"><div class="longitudinal-panel"><div class="ichart ichart-longitudinal no-print" data-chart="longitudinal" data-results="x" hidden></div>` +
  `<div class="static-figure"><div id="longitudinal-figures"><div class="longitudinal-figure">${figure('mutation')}</div></div>${figure('estimates')}</div></div></section>` +
  '<form method="post" action="/run"><input type="hidden" name="_csrf" value="t"><button type="submit">Run</button></form></main>'

async function step(action: () => void) {
  await act(async () => { action() })
  await act(async () => { await new Promise((resolve) => setTimeout(resolve, 0)) })
}
const ids = (figures: HTMLElement[]) => figures.map((element) => element.id)
const expandButtons = () => [...document.querySelectorAll<HTMLButtonElement>('.figure-tools button')]
const dialog = () => document.querySelector<HTMLElement>('[role="dialog"]')

beforeEach(() => { document.body.innerHTML = PAGE })
afterEach(async () => {
  await step(() => { document.body.innerHTML = '' })
  vi.restoreAllMocks()
})

describe('which figures get the Expand button', () => {
  it('the image-only figures of the results macro, a wide one included', () => {
    expect(ids(imageOnlyFigures(document))).toEqual(['plain', 'wide'])
  })

  it('never an overview chart (.sv-chart), a figure with a chart beside it, one inside a chart\'s fallback, or one without an image', () => {
    const chosen = ids(imageOnlyFigures(document))
    for (const id of ['charted', 'mutation', 'estimates', 'empty']) expect(chosen).not.toContain(id)
    expect(imageOnlyFigures(document).some((element) => element.querySelector('.sv-chart'))).toBe(false)
  })

  it('whatever the state of the chart beside it: hidden, ready or failed', () => {
    for (const state of ['loading', 'ready', 'failed']) {
      for (const chart of document.querySelectorAll<HTMLElement>('.ichart')) { chart.hidden = state !== 'loading'; chart.dataset.state = state }
      expect(ids(imageOnlyFigures(document))).toEqual(['plain', 'wide'])
    }
  })

  it('reads the title, the image (address and alt) and the caption paragraphs as text', () => {
    const view = readFigure(document.getElementById('plain')!)
    expect(view).toEqual({ title: 'Title plain', src: `${PNG}#plain`, alt: 'Title plain. Caption plain.', caption: ['Finding plain.', 'Caption plain.'] })
  })
})

describe('the button and its dialog', () => {
  beforeEach(async () => { await step(() => mountFigureExpand(document)) })

  it('draws one row after the image box of each chosen figure, and leaves the server markup as it was', () => {
    const rows = [...document.querySelectorAll<HTMLElement>('.figure-tools')]
    expect(rows.map((row) => row.closest('figure')!.id)).toEqual(['plain', 'wide'])
    for (const row of rows) {
      expect(row.className).toBe('figure-tools no-print')
      expect(row.previousElementSibling!.className).toBe('static-figure')
      expect(row.nextElementSibling!.tagName).toBe('FIGCAPTION')
    }
    // Every image of the page is still there, in its place, with its address and alt.
    expect(document.querySelectorAll('main img').length).toBe(6)
    expect(document.querySelector('#plain .static-figure img')!.getAttribute('alt')).toBe('Title plain. Caption plain.')
    expect(document.querySelector('#wide .static-figure .wide-figure img')).not.toBeNull()
    // What is left once the rows are taken out is the page as the server wrote it.
    const copy = document.querySelector('main')!.cloneNode(true) as HTMLElement
    copy.querySelectorAll('.figure-tools').forEach((row) => row.remove())
    const server = document.createElement('div'); server.innerHTML = PAGE
    expect(copy.outerHTML).toBe(server.firstElementChild!.outerHTML)
  })

  it('a button of type "button" named after its figure, with the word Expand', () => {
    const [first, second] = expandButtons()
    expect(expandButtons().length).toBe(2)
    expect(first.getAttribute('type')).toBe('button')
    expect(first.textContent).toBe('Expand')
    expect(first.getAttribute('aria-label')).toBe('Expand: Title plain')
    expect(second.getAttribute('aria-label')).toBe('Expand: Title wide')
    expect(first.closest('form')).toBeNull()
  })

  it('opens with the focus inside, shows the same image and the caption, and Escape gives the focus back', async () => {
    const button = expandButtons()[0]
    button.focus()
    await step(() => button.click())
    const box = dialog()!
    expect(box).not.toBeNull()
    expect(box.contains(document.activeElement)).toBe(true)
    expect(box.getAttribute('aria-modal') ?? 'true').toBe('true')
    expect(box.querySelector('h2')!.textContent).toBe('Title plain')
    const image = box.querySelector('img')!
    expect(image.getAttribute('src')).toBe(`${PNG}#plain`)
    expect(image.getAttribute('alt')).toBe('Title plain. Caption plain.')
    const caption = [...box.querySelectorAll('.figure-dialog-caption p')].map((p) => p.textContent)
    expect(caption).toEqual(['Finding plain.', 'Caption plain.'])
    // The caption describes the dialog; the caption is text, not a copy of the server's markup (no link, no disclosure).
    expect(document.getElementById(box.getAttribute('aria-describedby')!)!.className).toBe('figure-dialog-caption')
    expect(box.querySelector('a, details, form, input, select, textarea')).toBeNull()
    expect(document.querySelector('#plain .static-figure img')).not.toBeNull()  // the page's image stays where it was

    await step(() => document.activeElement!.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true })))
    expect(dialog()).toBeNull()
    expect(document.activeElement).toBe(button)
  })

  it('the close button closes it too, with the focus back on the button', async () => {
    const button = expandButtons()[1]
    await step(() => button.click())
    await step(() => dialog()!.querySelector<HTMLButtonElement>('button[aria-label="Close"]')!.click())
    expect(dialog()).toBeNull()
    expect(document.activeElement).toBe(button)
  })

  it('sends nothing, stores nothing and submits nothing', async () => {
    const fetchSpy = vi.fn(); vi.stubGlobal('fetch', fetchSpy)
    const open = vi.spyOn(XMLHttpRequest.prototype, 'open')
    const setItem = vi.spyOn(Storage.prototype, 'setItem')
    const submitted = vi.fn(); document.addEventListener('submit', submitted)
    for (const button of expandButtons()) {
      await step(() => button.click())
      await step(() => document.activeElement!.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true })))
    }
    expect(fetchSpy).not.toHaveBeenCalled()
    expect(open).not.toHaveBeenCalled()
    expect(setItem).not.toHaveBeenCalled()
    expect(submitted).not.toHaveBeenCalled()
    document.removeEventListener('submit', submitted)
    vi.unstubAllGlobals()
    vi.stubGlobal('ResizeObserver', class { observe() {} unobserve() {} disconnect() {} })
  })
})

describe('the island\'s source', () => {
  it('has no form, no field, no request and no storage', () => {
    expect(source).not.toMatch(/<(form|input|select|textarea|a)\b/)
    for (const word of ['fetch(', 'XMLHttpRequest', 'localStorage', 'sessionStorage', 'sendBeacon', 'cookie', 'innerHTML', 'dangerouslySetInnerHTML']) {
      expect(source).not.toContain(word)
    }
    expect(source).not.toMatch(/\bon[A-Z]\w*=/)  // no handler of its own: Radix opens and closes the dialog
  })
})
