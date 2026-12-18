// Linked selection between the charts of one result: a sample (or a mutation) chosen in one chart is marked in the
// others that show it. The charts talk through two window events, "ichart:sample" and "ichart:mutation", with
// { id, from } as detail; the name of the chart that chose it lets that chart ignore its own message.

export type SelectionKind = 'sample' | 'mutation'
// A sample is named by `id`, a mutation by `key` (its Variant_Key); a mutation event may also ask the time-course charts
// to open it (`open`, `series`).
export type Selection = { from: string; id?: unknown; key?: unknown; open?: boolean; series?: boolean }

export function emit(kind: SelectionKind, detail: Selection): void {
  window.dispatchEvent(new CustomEvent(`ichart:${kind}`, { detail }))
}

/** Calls `handler` for every selection of this kind; returns the function that stops listening. */
export function listen(kind: SelectionKind, handler: (detail: Selection) => void): () => void {
  const listener = (event: Event) => handler((event as CustomEvent<Selection>).detail)
  window.addEventListener(`ichart:${kind}`, listener)
  return () => window.removeEventListener(`ichart:${kind}`, listener)
}
