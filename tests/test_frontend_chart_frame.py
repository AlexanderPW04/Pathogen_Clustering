"""The chart theme and the chart frame (build step 4, increments 10 and 11; DESIGN.md 5.2, 5.3, 5.5; RULINGS F3, F9,
F18, F21, F25 item 13, F26, F28 items 2 and 7).

Source checks that hold without a browser: the one package this step adds, at its exact version, and no Plotly
package; the picture downloads moved into the chart menu with their words (and nowhere else); the table under a chart
sorted by TanStack Table; the expanded view kept off paper; the focus kept in view while charts are drawn. What a
person sees and does is proved in Chrome by frontend/checks/chart_theme.mjs, chart_frame.mjs and
focus_while_charts_load.mjs, and in frontend/src/charts/theme.test.tsx and chartframe.test.tsx.
"""

import json
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FRONTEND = ROOT / "frontend"
CHARTS = FRONTEND / "src" / "charts"


def source(name):
    return (CHARTS / name).read_text(encoding="utf-8")


class PackagesTest(unittest.TestCase):
    def test_the_table_package_at_its_exact_version_and_no_plotly_package(self):
        package = json.loads((FRONTEND / "package.json").read_text(encoding="utf-8"))
        self.assertEqual(package["dependencies"]["@tanstack/react-table"], "9.3.1")  # RULINGS F26 item 6
        self.assertEqual(package["devDependencies"]["@types/plotly.js"], "2.35.18")  # types only
        everything = {**package["dependencies"], **package["devDependencies"]}
        for name in ("plotly.js", "plotly.js-dist", "plotly.js-basic-dist", "plotly.js-dist-min", "react-plotly.js",
                     "@tanstack/react-query"):
            self.assertNotIn(name, everything)
        lock = json.loads((FRONTEND / "package-lock.json").read_text(encoding="utf-8"))
        self.assertEqual(lock["packages"]["node_modules/@tanstack/react-table"]["version"], "9.3.1")
        self.assertFalse([path for path in lock["packages"] if re.search(r"node_modules/(react-)?plotly", path)])


class ChartFrameTest(unittest.TestCase):
    def test_the_picture_downloads_are_items_of_the_chart_menu_with_their_words(self):
        menu = source("ChartMenu.tsx")
        for words in (">Expand<", ">Download current chart (PNG)<", ">Download current chart (SVG)<", "Chart menu"):
            self.assertIn(words, menu)
        # the only place with these words: no second set of buttons under the chart
        sources = {path.name: path.read_text(encoding="utf-8") for path in CHARTS.rglob("*.tsx") if ".test." not in path.name}
        self.assertEqual([name for name, text in sources.items() if "Download current chart (" in text], ["ChartMenu.tsx"])
        frame = source("ChartFrame.tsx")
        self.assertIn(">Download displayed data (CSV)</button>", frame)  # the CSV stays under the chart
        self.assertIn("<ChartMenu ", frame)

    def test_the_menus_zoom_items_press_the_plots_own_toolbar_buttons(self):
        menu = source("ChartMenu.tsx")
        self.assertIn("[['in', 'Zoom in'], ['out', 'Zoom out'], ['reset', 'Reset zoom']]", menu)
        self.assertIn('`.modebar-btn[data-attr="zoom"][data-val="${zoom}"]`', source("Plot.tsx"))
        # the names the menu relies on are those of the one Plotly file the site serves, and no button it needs is removed
        plotly = (ROOT / "static" / "vendor" / "plotly-basic-2.35.2.min.js").read_text(encoding="utf-8")
        for button, value in (("zoomIn2d", "in"), ("zoomOut2d", "out"), ("resetScale2d", "reset")):
            self.assertRegex(plotly, r'\.%s=\{name:"%s",[^{}]*\{[^{}]*\},attr:"zoom",val:"%s",' % (button, button, value))
            self.assertNotIn(button, source("Plot.tsx"))
        for field in ("_rangeInitial0", "_rangeInitial1", "_autorangeInitial"):  # what a reset goes back to
            self.assertIn(field, plotly)

    def test_every_dialog_says_it_is_modal_in_one_place(self):
        files = {path.name for path in (FRONTEND / "src").rglob("*.tsx")
                 if ".test." not in path.name and 'aria-modal="true"' in path.read_text(encoding="utf-8")}
        self.assertEqual(files, {"dialog.tsx"})

    def test_the_data_table_sorts_with_tanstack_table_and_the_csv_does_not_follow_it(self):
        table = source("DataTable.tsx")
        self.assertIn("from '@tanstack/react-table'", table)
        self.assertIn("sortUndefined: 'last'", table)  # a missing value last in both directions
        self.assertIn("table.getRowModel().rows.slice(0, LISTED)", table)  # sorted first, then the first 300
        frame = source("ChartFrame.tsx")
        self.assertIn("downloadCSV(current.title, current.notes, current.header, current.rows)", frame)  # the chart's order
        self.assertNotIn("getRowModel", frame)

    def test_the_expanded_view_is_kept_off_paper_and_gives_the_focus_back(self):
        dialog = source("ExpandDialog.tsx")
        self.assertIn('<div className="no-print">', dialog)
        self.assertIn("menuButton.current?.focus()", dialog)

    def test_the_keyboards_focus_is_kept_in_view_while_the_charts_are_drawn(self):
        mount = source("mount.ts")
        self.assertIn("export function keepFocusSteady(page: Document, containers: HTMLElement[]): void {", mount)
        self.assertIn("if ('ResizeObserver' in window) keepFocusSteady(page, containers)", mount)


if __name__ == "__main__":
    unittest.main()
