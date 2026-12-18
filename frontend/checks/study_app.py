"""Run the real application with a throwaway study database, for checks/study_roles.mjs (test tooling only).

Usage (Git Bash; MAFFT is not needed, the analysis uses the tests' fake MAFFT):
    .venv/Scripts/python.exe -B frontend/checks/study_app.py <repository folder> <scratch folder> <port>

It imports the application of <repository folder> read-only (so the same script serves the tree before a change
and after it), makes in <scratch folder> (which must not exist yet) a SQLite database with four test accounts
(owner, viewer, uploader of one synthetic study, and "newcomer" without a study; the password is the one of
render_pages.py, a test word for a throwaway database), stages and commits one batch of the synthetic harbor
cohort through the real web forms, runs its detailed analysis, stages a second batch without committing it, and
then serves the application on 127.0.0.1:<port>
until it is stopped. The environment is set as in .claude/specs/run_tests.sh; a local .env is never read, and
nothing outside the computer is contacted (no GeoNames, NCBI, PubTator or Claude).
"""
import io
import os
import re
import sys
import tempfile
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

REPO = Path(sys.argv[1]).resolve()
OUT = Path(sys.argv[2]).resolve()
PORT = int(sys.argv[3])
OUT.mkdir(parents=True)
TMP = OUT / "tmp"
TMP.mkdir()
os.environ.update(TEMP=str(TMP), TMP=str(TMP), TMPDIR=str(TMP), ANTHROPIC_API_KEY="", GEONAMES_USERNAME="",
                  AI_ENRICHMENT_ENABLED="false")
for name in ("STUDY_DATABASE_URL", "STUDY_ARTIFACT_DIR", "STUDIES_ENABLED", "RENDER", "NEXTSTRAIN_DATASET_URL",
             "SSO_GOOGLE_CLIENT_ID", "SSO_GOOGLE_CLIENT_SECRET", "SSO_REDIRECT_BASE", "SSO_INVITED_EMAILS",
             "PASSWORD_SIGN_IN", "SECRET_KEY"):
    os.environ.pop(name, None)
tempfile.tempdir = None
sys.path[:0] = [str(REPO), str(REPO / "tests")]

import literature.config  # noqa: E402

literature.config.ENV_FILE = TMP / "no-local-settings.env"  # a developer's settings never reach these pages

import app as web  # noqa: E402
import study_views  # noqa: E402
from fake_mafft import make_fake_mafft  # noqa: E402
from studies import auth  # noqa: E402
from studies.models import Membership, Study, User  # noqa: E402
from surveillance_fixtures import COHORT, GENOMES, POOLED_CALLS, REFERENCE, REFERENCE_FASTA, SHEET  # noqa: E402

PASSWORD = "render-check-password"  # the same test word as render_pages.py
study_views.configure(f"sqlite:///{(OUT / 'studies.db').as_posix()}", OUT / "artifacts")
with study_views.database().session() as session:
    study = Study(name="Harbor surveillance (synthetic)")
    session.add(study)
    session.flush()
    study_id = study.id
    for name, role in (("owner", "owner"), ("viewer", "viewer"), ("uploader", "uploader"), ("newcomer", None)):
        user = User(username=name, password_hash=auth.hash_password(PASSWORD))
        session.add(user)
        session.flush()
        if role:
            session.add(Membership(study_id=study_id, user_id=user.id, role=role))

client = web.app.test_client()
token = re.search(r'name="_csrf" value="([^"]+)"', client.get("/studies/login").get_data(as_text=True)).group(1)
client.post("/studies/login", data={"username": "owner", "password": PASSWORD, "_csrf": token})
token = re.search(r'name="_csrf" value="([^"]+)"', client.get("/studies/").get_data(as_text=True)).group(1)
base = f"/studies/{study_id}"
with redirect_stdout(io.StringIO()), patch("align_sequences.shutil.which", return_value="mafft"), \
        patch("align_sequences.subprocess.run", side_effect=make_fake_mafft(REFERENCE)):
    form = {"_csrf": token, "source_namespace": "HARBOR-LIMS", "batch_key": "accessions-feb",
            "source_snapshot": "2027-03-01", "mode": "delta",
            "register": (io.BytesIO(COHORT.encode()), "lab_accessions_feb.csv"),
            "file_fasta": (io.BytesIO(GENOMES.encode()), "isolate_genomes.fasta"),
            "file_metadata": (io.BytesIO(SHEET.encode()), "isolate_sheet.csv"),
            "file_reference": (io.BytesIO(REFERENCE_FASTA.encode()), "ref_backbone.fasta"),
            "file_snv": (io.BytesIO(POOLED_CALLS.encode()), "pool_calls.csv")}
    location = client.post(f"{base}/batches/new", data=form, content_type="multipart/form-data").headers["Location"]
    batch = int(location.rsplit("/", 1)[1])
    client.post(f"{base}/batches/{batch}/commit", data={"_csrf": token})
    client.post(f"{base}/analysis", data={"_csrf": token})
    client.get(base)
    # A second batch, staged and not committed, so its page has "Commit this batch" and "Discard".
    form.update({"batch_key": "accessions-mar", "register": (io.BytesIO(COHORT.encode()), "lab_accessions_mar.csv")})
    for name in ("file_fasta", "file_metadata", "file_reference", "file_snv"):
        form.pop(name)
    location = client.post(f"{base}/batches/new", data=form, content_type="multipart/form-data").headers["Location"]
    staged = int(location.rsplit("/", 1)[1])
(OUT / "study.txt").write_text(f"study {study_id}\nbatch {batch}\nstaged {staged}\n", encoding="utf-8")
print(f"study {study_id}, batch {batch}; serving on http://127.0.0.1:{PORT}", flush=True)
web.app.run(host="127.0.0.1", port=PORT, threaded=True, use_reloader=False)
