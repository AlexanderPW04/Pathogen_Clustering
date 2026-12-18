"""The interactive results charts after their move to the frontend's chart layer (build step 4, increments 9a to 9h).

The charts move one by one from the old modules in static/charts/ onto one shared frame in frontend/src/charts/
(DESIGN.md section 5, RULINGS F3, F9, F26); increment 9h deleted static/charts/. These source checks pin what the old
core.js promised, now said of the new files, and that no chart is ever drawn by two engines at once. What a chart shows is proved in Chrome
(frontend/checks/chart_numbers.mjs: every number, word, control and CSV equal to the old charts'); the frame's
behaviour in frontend/src/charts/*.test.ts(x).
"""

import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CHARTS = ROOT / "frontend" / "src" / "charts"
ALL_CHARTS = {"longitudinal", "genome_positions", "sampling_timeline", "depth_distribution", "vaf_depth", "vaf_series",
              "pcoa"}


def source(name):
    return (CHARTS / name).read_text(encoding="utf-8")


def new_engine_charts():
    """The charts that frontend/src/charts/mount.ts draws (the keys of its CHARTS table)."""
    table = re.search(r"const CHARTS[^{]*\{(.*?)\n\}", source("mount.ts"), re.S).group(1)
    return set(re.findall(r"^\s*(\w+): \(\) => import\('\./", table, re.M))


def old_engine_charts():
    """The charts that static/charts/main.js still draws (its MODULES table); none once that folder is gone."""
    main = ROOT / "static" / "charts" / "main.js"
    if not main.exists():
        return set()
    table = re.search(r"const MODULES = \{(.*?)\n\};", main.read_text(encoding="utf-8"), re.S).group(1)
    return set(re.findall(r"^\s*(\w+): \(\) => import\(", table, re.M))


class ChartsFollowTheirContainerTest(unittest.TestCase):
    """What tests/test_results_layout.py pins in static/charts/core.js, said of the new plot wrapper."""

    def test_the_plot_follows_its_box_with_its_own_watcher_and_never_plotlys_resize_handler(self):
        plot = source("Plot.tsx")
        self.assertIn("new ResizeObserver", plot)
        self.assertIn("sizeWatcher.observe(plot)", plot)  # the watcher watches the plot element itself
        self.assertIn("responsive: false", plot)
        self.assertNotIn("Plots.resize(", plot)
        self.assertIn("sizeWatcher.disconnect()", plot)  # and stops when the chart goes
        self.assertIn("Plotly.purge(plot)", plot)

    def test_the_plot_is_described_by_the_sentence_that_says_what_it_shows(self):
        self.assertIn("aria-describedby={describedBy}", source("Plot.tsx"))
        frame = source("ChartFrame.tsx")
        self.assertIn("id={scopeId}>{scope.text}</p>", frame)
        self.assertIn("describedBy={scopeId}", frame)

    def test_plotlys_own_image_button_stays_removed(self):
        self.assertRegex(source("Plot.tsx"), r"modeBarButtonsToRemove: \['toImage',")

    def test_a_chart_of_simulated_records_is_saved_under_a_simulated_name(self):
        self.assertIn("document.querySelector('.ichart[data-simulated]') ? 'SIMULATED_' : ''", source("export.ts"))


class OneEnginePerChartTest(unittest.TestCase):
    def test_every_chart_is_drawn_by_exactly_one_engine(self):
        new, old = new_engine_charts(), old_engine_charts()
        self.assertTrue(new, "mount.ts draws no chart")
        self.assertEqual(new & old, set())
        self.assertEqual(new | old, ALL_CHARTS)

    def test_the_old_chart_modules_are_gone(self):
        # Increment 9h: all seven charts are drawn by the new code (mount.ts), so static/charts/ was deleted.
        self.assertFalse((ROOT / "static" / "charts").exists())
        self.assertEqual(new_engine_charts(), ALL_CHARTS)

    def test_the_charts_are_looked_for_in_the_one_wait_for_the_page(self):
        main = (ROOT / "frontend" / "src" / "main.ts").read_text(encoding="utf-8")
        self.assertEqual(main.count("whenPageIsRead("), 1)  # one wait (checks/header.mjs, group E, counts them)
        callback = main.split("whenPageIsRead(document, () => {", 1)[1]
        self.assertIn("mountCharts(document)", callback)

    def test_each_chart_loads_its_own_code_only_when_needed(self):
        mount = source("mount.ts")
        for name in new_engine_charts():
            self.assertRegex(mount, rf"{name}: \(\) => import\('\./\w+/\w+Chart'\)")
        built = (ROOT / "static" / "app" / "app.js").read_text(encoding="utf-8")
        for call in re.findall(r"import\(([^)]*)\)", built):
            self.assertRegex(call, r"^`\./chunks/[\w-]+\.js`$")  # a file of this application, never another host
        chunks = sorted((ROOT / "static" / "app" / "chunks").glob("*.js"))
        self.assertTrue(chunks)
        self.assertNotIn("fetch(", built)  # the chart files are fetched by the chart code only


class ChartIslandsSendNoFormTest(unittest.TestCase):
    def test_no_chart_source_writes_a_form_and_every_button_is_a_plain_button(self):
        for path in sorted(CHARTS.rglob("*.tsx")):
            if ".test." in path.name:
                continue
            text = path.read_text(encoding="utf-8")
            with self.subTest(file=path.name):
                self.assertNotIn("<form", text)
                for button in re.findall(r"<button\b[^>]*>", text):
                    self.assertIn('type="button"', button)

    def test_the_charts_ask_only_for_the_chart_files_of_the_existing_route(self):
        sources = {path.name: path.read_text(encoding="utf-8") for path in CHARTS.rglob("*.ts*")
                   if ".test." not in path.name}
        callers = [name for name, text in sources.items() if "fetch(" in text]
        self.assertEqual(callers, ["data.ts"])
        self.assertIn("const url = `/results/${encodeURIComponent(results)}/chart-data/${name}.json`", sources["data.ts"])
        for text in sources.values():
            self.assertNotIn("http://", text)
            self.assertNotIn("https://", text)
            self.assertNotIn("localStorage", text)


if __name__ == "__main__":
    unittest.main()
