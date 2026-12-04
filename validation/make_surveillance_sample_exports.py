"""Run the bundled synthetic surveillance example through the ordinary one-off route and save its exports.

Usage (from the repository root, MAFFT on PATH):

    python validation/make_surveillance_sample_exports.py docs/surveillance_evidence/sample_exports

Saves the compact overview for stakeholders (PDF, PNG, CSV) and the full analysis report (PDF) of the synthetic
example, each under the name the browser would get. Simulated runs are served with a SIMULATED_ prefix, so the
saved names carry it. No network request is made: the AI enrichment and GeoNames settings are cleared first.
"""

import os
import re
import sys
from pathlib import Path

os.environ.update({"ANTHROPIC_API_KEY": "", "GEONAMES_USERNAME": "", "AI_ENRICHMENT_ENABLED": "false"})
for name in ("STUDY_DATABASE_URL", "STUDY_ARTIFACT_DIR", "STUDIES_ENABLED", "RENDER", "NEXTSTRAIN_DATASET_URL"):
    os.environ.pop(name, None)
sys.path.insert(0, os.getcwd())

import app as web  # noqa: E402

WANTED = ["surveillance_overview.pdf", "surveillance_overview.png", "surveillance_overview.csv", "analysis_report.pdf"]


def main(folder):
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    client = web.app.test_client()
    # The same two steps a person takes: choose the example on the upload page, then run it from the review page.
    review = client.post("/", data={"run_surveillance_example": "1"}).get_data(as_text=True)
    token = re.search(r'name="token" value="([^"]+)"', review).group(1)
    page = client.post("/run", data={"token": token, "intended_mode": "auto"}).get_data(as_text=True)
    links = sorted(set(re.findall(r'href="(/results/[^"/]+/[^"]+)"', page)))
    download_id = re.search(r"/results/([^/]+)/", links[0]).group(1)
    print("result files linked on the page:", len(links))
    for name in WANTED:
        response = client.get(f"/results/{download_id}/{name}")
        print(name, response.status_code, len(response.data), "bytes")
        if response.status_code == 200:
            header = response.headers.get("Content-Disposition", "")
            served = re.search(r'filename="?([^";]+)"?', header)
            saved = served.group(1) if served else name
            print("   saved as", saved)
            (folder / saved).write_bytes(response.data)


if __name__ == "__main__":
    main(sys.argv[1])
