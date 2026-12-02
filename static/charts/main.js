// Mounts the interactive results charts. Each chart loads its data only when it comes into view.
// If the chart library or the data cannot be loaded, the static chart stays on the page with a note.

import { ChartDataError, el, loadChart } from "./core.js";

const MODULES = {
  longitudinal: () => import("./longitudinal.js"),
  genome_positions: () => import("./genome.js"),
  sampling_timeline: () => import("./sampling.js"),
  depth_distribution: () => import("./depth.js"),
  vaf_depth: () => import("./vaf_depth.js"),
  vaf_series: () => import("./vaf_series.js"),
  pcoa: () => import("./pcoa.js"),
};

// Measured load and draw times (milliseconds) for each chart, for performance checks.
window.ichartTimings = window.ichartTimings || {};

function staticPart(container) {
  return container.parentElement.querySelector(":scope > .static-figure");
}

function keepStatic(container, message) {
  container.hidden = false;
  container.replaceChildren(el("p", { className: "ichart-notice", role: "status", text: message }));
  const fallback = staticPart(container);
  if (fallback) fallback.hidden = false;
}

async function mount(container) {
  if (container.dataset.state) return;
  container.dataset.state = "loading";
  const name = container.dataset.chart;
  const started = performance.now();
  try {
    if (!window.Plotly) throw new Error("the chart library did not load");
    const [module, meta] = await Promise.all([MODULES[name](), loadChart(container.dataset.results, "meta")]);
    const loaded = performance.now();
    container.hidden = false;
    await module.mount(container, { results: container.dataset.results, meta, title: container.dataset.title });
    const fallback = staticPart(container);
    if (fallback) fallback.hidden = true;
    const link = container.parentElement.querySelector(":scope > figcaption a.static-png");
    if (link) link.textContent = "Download report version of this chart (PNG, full analysis)";
    container.dataset.state = "ready";
    window.ichartTimings[name] = { load: Math.round(loaded - started), draw: Math.round(performance.now() - loaded) };
  } catch (error) {
    container.dataset.state = "failed";
    const expired = error instanceof ChartDataError && error.expired;
    keepStatic(container, expired
      ? `${error.message} The static chart below still shows the original result.`
      : `The interactive chart could not be shown (${error.message}). The static chart below shows the same result.`);
  }
}

function begin() {
  const containers = [...document.querySelectorAll(".ichart[data-chart]")];
  if (!("IntersectionObserver" in window)) {
    containers.forEach(mount);
    return;
  }
  // A hidden container has no size, so its figure (or panel) is observed instead.
  const owner = new Map(containers.map((container) => [container.parentElement, container]));
  const observer = new IntersectionObserver((entries) => {
    for (const entry of entries) {
      if (entry.isIntersecting) {
        observer.unobserve(entry.target);
        mount(owner.get(entry.target));
      }
    }
  }, { rootMargin: "400px 0px" });
  owner.forEach((container, target) => observer.observe(target));
}

// The library script is deferred like this module; wait for the page's load event if it has not run yet.
if (window.Plotly) begin();
else window.addEventListener("load", begin, { once: true });
