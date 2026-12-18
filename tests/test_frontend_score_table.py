"""The score components table of the publication review (build step 5, ruling F28 item 8).

Each row of table.score-components names one part of a proposal's score. That name is now the row's header cell
(<th scope="row">), so a screen reader reads it with the row's points, state and finding. No word changed and no
header row was added (it would add words). The cell is drawn as before: normal weight, left, no fill, and the same
padding and line as the other cells (computed styles compared in Chrome, .claude/specs/frontend/build_6/progress.md).
Standard library only.
"""

import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TEMPLATE = (ROOT / "templates" / "_literature.html").read_text(encoding="utf-8")
RULES = re.sub(r"/\*.*?\*/", "", (ROOT / "frontend" / "src" / "styles" / "components.css").read_text(encoding="utf-8"),
               flags=re.S)


class ScoreTableTest(unittest.TestCase):
    def test_each_rows_name_is_its_header_cell(self):
        table = re.search(r'<table class="score-components">(.*?)</table>', TEMPLATE, flags=re.S).group(1)
        self.assertIn('<tr><th scope="row">{{ item.name }}</th><td class="score-value">', table)
        self.assertNotIn("<thead", table)  # no header row: it would add words
        self.assertEqual(table.count("<th"), 1)
        self.assertEqual(table.count("<td"), 3)

    def test_the_header_cell_is_drawn_as_the_other_cells(self):
        self.assertIn("\n  .score-components td, .score-components th { border-bottom: 1px solid var(--surface-sunken); "
                      "padding: 0.3rem 0.5rem; }", RULES)
        # what the shared th rule gives a column heading is taken back
        self.assertIn("\n  .score-components th { background: none; color: inherit; font-weight: 400; "
                      "position: static; top: auto; }", RULES)
        shared = re.search(r"\n  th \{([^}]*)\}", RULES).group(1)
        for given in ("background:", "color:", "font-weight: 600", "position: sticky", "top: 0"):
            self.assertIn(given, shared)
        self.assertIn("text-align: left;", re.search(r"\n  th, td \{([^}]*)\}", RULES).group(1))


if __name__ == "__main__":
    unittest.main()
