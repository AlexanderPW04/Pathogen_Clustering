"""The Docker image must contain every top-level module the web app imports.

The Dockerfile copies top-level files one by one, so a new module (such as
results_layout.py) is easy to forget; the hosted worker then fails to boot
with ModuleNotFoundError (found on Render, 2026-11-16). The import is checked
in a fresh interpreter, so modules that other tests import are not counted.
"""

import json
import os
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LIST_MODULES = """
import json, sys
from pathlib import Path
root = Path.cwd().resolve()
import app  # noqa: F401  (imports everything the web app needs)
needed = set()
for module in list(sys.modules.values()):
    path = getattr(module, "__file__", None)
    if not path:
        continue
    path = Path(path).resolve()
    if root not in path.parents or ".venv" in path.parts:
        continue
    relative = path.relative_to(root)
    needed.add(relative.parts[0] if len(relative.parts) > 1 else relative.name)
print(json.dumps(sorted(needed)))
"""


def copied_by_dockerfile():
    names = set()
    for line in (ROOT / "Dockerfile").read_text(encoding="utf-8").splitlines():
        if line.startswith("COPY "):
            parts = line.split()[1:-1]  # the last part is the destination
            names.update(part.rstrip("/") for part in parts)
    return names


class DockerfileTest(unittest.TestCase):
    def test_every_module_the_app_imports_is_copied_into_the_image(self):
        result = subprocess.run([sys.executable, "-c", LIST_MODULES], capture_output=True, text=True, cwd=ROOT,
                                timeout=120, env={**os.environ, "AI_ENRICHMENT_ENABLED": "false"})
        self.assertEqual(result.returncode, 0, result.stderr[-2000:])
        needed = json.loads(result.stdout.strip().splitlines()[-1])
        missing = sorted(set(needed) - copied_by_dockerfile())
        self.assertEqual(missing, [], f"add these to a COPY line in the Dockerfile: {missing}")
        self.assertIn("results_layout.py", needed)

    def test_files_the_app_reads_but_does_not_import_are_copied_into_the_image(self):
        # Templates, static files, examples, the study database migrations and the study command line are
        # read or run, never imported by "import app", so the check above cannot see them (FIX_PLAN_2 F10).
        needed = {"migrations", "alembic.ini", "templates", "static", "examples", "studies", "manage_studies.py"}
        missing = sorted(needed - copied_by_dockerfile())
        self.assertEqual(missing, [], f"add these to a COPY line in the Dockerfile: {missing}")


if __name__ == "__main__":
    unittest.main()
