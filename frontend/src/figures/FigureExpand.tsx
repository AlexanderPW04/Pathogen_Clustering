// Increment 8 (DESIGN.md 5.7, rulings F17 items 3 and 4): an "Expand" button under each image-only figure of a
// results page, opening a dialog with the same image, larger, and the figure's caption.
//
// The server page does not change: app.js makes an empty <div class="figure-tools no-print"> after the figure's
// image box and draws the button there (an island draws only into an empty element). Without JavaScript, on
// paper, or when app.js does not arrive, the figure is exactly the server's.
//
// Which figures: those of the results figure macro (a <figure> with a .static-figure image box) that have no
// interactive chart. A figure gets no button when a chart (.ichart[data-chart]) stands beside its image box or beside
// a box the figure sits in, whatever that chart's state: the image is then the chart's fallback (F17 item 4). The overview's
// charts (.sv-chart) have no .static-figure box, so they never get one (F17 item 3).
import { useId } from 'react'
import { createRoot } from 'react-dom/client'
import { Button } from '../components/ui/button'
import { Dialog, DialogContent, DialogTrigger } from '../components/ui/dialog'

/** The figures that get the button, in page order. */
export function imageOnlyFigures(page: ParentNode): HTMLElement[] {
  return [...page.querySelectorAll<HTMLElement>('figure')].filter((figure) => {
    const box = figure.querySelector(':scope > .static-figure')
    return box !== null && box.querySelector('img') !== null && !hasChartBeside(box)
  })
}

/** Whether an interactive chart is a sibling of the image box or of any element the box sits in. */
function hasChartBeside(box: Element): boolean {
  for (let element: Element | null = box; element?.parentElement; element = element.parentElement) {
    if (element.parentElement.querySelector(':scope > .ichart[data-chart]')) return true
  }
  return false
}

type FigureView = { title: string; src: string; alt: string; caption: string[] }

/** What the dialog shows, read from the server's figure: its title, its first image (the same address and alt
 *  text) and the paragraphs of its caption, as text. */
export function readFigure(figure: HTMLElement): FigureView {
  const image = figure.querySelector<HTMLImageElement>(':scope > .static-figure img')!
  const title = figure.querySelector(':scope > .figure-title')?.textContent?.trim() ?? ''
  const caption = [...figure.querySelectorAll(':scope > figcaption > p')]
    .map((paragraph) => paragraph.textContent?.trim() ?? '')
    .filter((text) => text !== '')
  return { title, src: image.getAttribute('src') ?? '', alt: image.getAttribute('alt') ?? '', caption }
}

/** The button and its dialog. Escape, the close button and a click beside the box close it, and the focus goes
 *  back to the button (Radix). */
export function FigureExpand({ figure }: { figure: FigureView }) {
  const captionId = useId()
  return (
    <Dialog>
      <DialogTrigger asChild>
        {/* the visible word starts the name; the title says which of the page's figures it is */}
        <Button size="header" aria-label={figure.title ? `Expand: ${figure.title}` : 'Expand'}>Expand</Button>
      </DialogTrigger>
      <DialogContent title={figure.title || 'Figure'} describedBy={figure.caption.length ? captionId : undefined}
        bodyLabel="Figure" className="figure-dialog">
        <img className="figure-dialog-image" src={figure.src} alt={figure.alt} />
        {figure.caption.length > 0 && (
          <div id={captionId} className="figure-dialog-caption">
            {figure.caption.map((text, index) => <p key={index}>{text}</p>)}
          </div>
        )}
      </DialogContent>
    </Dialog>
  )
}

/** Makes the empty element after each image-only figure's image box and draws the button into it. */
export function mountFigureExpand(page: Document): void {
  for (const figure of imageOnlyFigures(page)) {
    const box = figure.querySelector(':scope > .static-figure')!
    const tools = page.createElement('div')
    tools.className = 'figure-tools no-print'
    box.after(tools)
    createRoot(tools).render(<FigureExpand figure={readFigure(figure)} />)
  }
}
