"""render.yaml (the Render Blueprint of the trial with saved studies and sign-in) stays free and holds no secret.

The file is read as text, line by line: the project installs no YAML library. A Blueprint that leaves a plan out
gets one of Render's paid default plans, and a variable name the application does not read would switch nothing
on, so both are checked here. Nothing in this test contacts Render.
"""

import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BLUEPRINT = ROOT / "render.yaml"
# Values the owner types on the service's Environment page: they must never be given a value in the file.
TYPED_BY_THE_OWNER = ["SSO_GOOGLE_CLIENT_ID", "SSO_GOOGLE_CLIENT_SECRET", "SSO_REDIRECT_BASE", "SSO_INVITED_EMAILS",
                      "GEONAMES_USERNAME"]


def settings_lines():
    """The lines of the file without their comments, as (indentation, text) pairs; blank lines are left out."""

    lines = []
    for line in BLUEPRINT.read_text(encoding="utf-8").splitlines():
        text = line.split(" #")[0].rstrip()
        if text.strip() and not text.lstrip().startswith("#"):
            lines.append((len(text) - len(text.lstrip()), text.strip()))
    return lines


def values_of(name):
    return [text.split(":", 1)[1].strip() for _, text in settings_lines() if text.lstrip("- ").startswith(f"{name}:")]


class RenderBlueprintTest(unittest.TestCase):
    def test_the_file_is_plain_text_within_the_project_line_length(self):
        raw = BLUEPRINT.read_bytes()
        self.assertTrue(raw.endswith(b"\n"))
        self.assertNotIn(b"\t", raw)
        for number, line in enumerate(raw.decode("utf-8").splitlines(), 1):
            self.assertLessEqual(len(line), 115, f"line {number}")
            self.assertEqual(line, line.rstrip(), f"line {number} ends with a space")

    def test_both_plans_are_free(self):
        """One web service and one database, each with the free plan written out (Render's default is a paid one)."""

        self.assertEqual(values_of("type"), ["web"])
        self.assertEqual(values_of("plan"), ["free", "free"])
        self.assertEqual(values_of("runtime"), ["docker"])
        text = BLUEPRINT.read_text(encoding="utf-8")
        self.assertEqual(text.count("\n        services:\n"), 1)
        self.assertEqual(text.count("\n        databases:\n"), 1)
        self.assertNotIn("disk:", [line for _, line in settings_lines()])  # a free service cannot have one

    def test_every_variable_is_one_the_application_reads(self):
        code = "".join((ROOT / name).read_text(encoding="utf-8")
                       for name in ["app.py", "studies/config.py", "geocode_locations.py"])
        keys = values_of("key")
        self.assertEqual(keys, ["STUDY_DATABASE_URL", "SECRET_KEY", "STUDY_ARTIFACT_DIR", "PASSWORD_SIGN_IN"])
        for key in keys + TYPED_BY_THE_OWNER:
            self.assertTrue(re.search(rf'(os\.environ\.get|getenv)\("{key}"', code), key)

    def test_no_secret_and_no_address_of_a_person_is_written_in_the_file(self):
        """The database address is linked by Render, the secret key is made by Render, and the values the owner
        types are named in comments only."""

        text = BLUEPRINT.read_text(encoding="utf-8")
        self.assertNotIn("@", text)
        self.assertEqual(values_of("value"), ["/tmp/study-files", '"off"'])
        for name in TYPED_BY_THE_OWNER:
            self.assertNotIn(name, values_of("key"))
            self.assertIn(name, text)  # named in the comment that tells the owner where to type it
        lines = [line for _, line in settings_lines()]
        linked = lines.index("- key: STUDY_DATABASE_URL")
        self.assertEqual(lines[linked + 1:linked + 4],
                         ["fromDatabase:", "name: genomic-surveillance-db", "property: connectionString"])
        self.assertEqual(lines[lines.index("- key: SECRET_KEY") + 1], "generateValue: true")
        self.assertIn("- name: genomic-surveillance-db", lines)
        self.assertNotRegex(text, re.compile(r"postgres(ql)?://", re.IGNORECASE))

    def test_the_health_check_is_a_page_of_the_application(self):
        import app as web

        self.assertEqual(values_of("healthCheckPath"), ["/health"])
        self.assertEqual(web.app.test_client().get("/health").status_code, 200)

    def test_the_database_takes_no_connection_from_outside(self):
        self.assertEqual(values_of("ipAllowList"), ["[]"])
        self.assertEqual(values_of("postgresMajorVersion"), ['"18"'])


if __name__ == "__main__":
    unittest.main()
