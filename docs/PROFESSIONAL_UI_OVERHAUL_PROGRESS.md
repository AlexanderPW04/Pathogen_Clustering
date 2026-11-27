# Professional UI overhaul — progress log

**Branch:** `feature/professional-ui-overhaul` (local only), created from `f4521ca`.

**Recovery checkpoint:**
- `backup/sprint5-ui-reviewed-20261126` → `f4521ca`, the same commit as `sprint5-finalization` on GitHub.
- Earlier recovery branches are untouched: `backup/sprint5-staging-validated-20261115` → `24f81fe`, and `backup/sprint4-before-integration`.

**What was not done:**
- Nothing was pushed, merged, or deployed.
- No paid API call was made; `AI_ENRICHMENT_ENABLED=false` was used throughout, and Claude was only ever represented by the offline mock provider.

## 2026-11-26

### 0. Checkpoint
- Working tree was clean at `f4521ca` (homepage + Sprint 4, results dashboard, Dockerfile fix, README).
- `.env`, keys, uploads, real datasets, and caches are ignored by `.gitignore`; none is tracked.
- Created the recovery branch above and switched to `feature/professional-ui-overhaul`.

### 1. Audit (before screenshots in `docs/professional_ui_screenshots/before/`)
- **Homepage:**
  - sprint labels on every card ("Sprint 2", "Sprint 3 + 5") and in the step pills ("4 · Run · Metadata enrichment (Sprint 4, optional)");
  - system status table and "How this works" on every page;
  - required/optional only, with no "recommended".
- **Review page (about 4,000 px at 1280 wide):**
  - long validation tables before the action;
  - the Run button only at the very end;
  - the analysis list as a 7-row table including every unavailable analysis;
  - "Position numbering: 1-based / 0-based" jargon.
- **Publication review:**
  - "Sprint 4 — AI Metadata Enrichment";
  - Yes/No answers ("Geographic information found? Yes") without the place;
  - a proposal table with a status word but no indication of how strong the evidence is;
  - the H5N1-like headline was long.
- **Results:**
  - "Sprint 3 + 5" in titles;
  - findings starting with "Sprint 5 Phase 2: technical overdispersion…";
  - nine stat cards for annotation;
  - a 13-link horizontal bar;
  - repeated synthetic notices.
- **Figures:** grey-on-cream backgrounds, centered titles of mixed sizes, fractions on frequency axes, 110 dpi.

### 2. Design system
- **New `templates/_styles.html`:**
  - tokens (one teal accent `#0d6b75`, navy headings, neutral surfaces, reserved status colors);
  - base typography;
  - buttons, inputs, chips (Required / Recommended / Optional; Available / Limited / Not available / Experimental);
  - tables, disclosure, cards, metric tiles;
  - the progress bar, the results sidebar, the evidence score meter;
  - responsive rules at 1050, 860, and 640 px;
  - reduced motion;
  - print.
- **`templates/index.html`:** includes `_styles.html` instead of 300 lines of inline CSS.
- **Header:** full-width, with a brand mark, the requested description, and a four-stage progress bar (Upload, Review, Analyze, Results). The publication review shows as "Review · sample information".

### 3. Homepage (`templates/_upload.html`, `app.py` MODES and UPLOAD_FIELDS)
- **"What data would you like to analyze?"** with three data-type cards (Individual pathogen sequences / Pooled sequencing data / Individual and pooled data). Each card has:
  - an icon and the requested description;
  - its inputs with Required/Recommended/Optional;
  - a workflow strip of what the app actually does (no raw-read alignment for pooled data).
- **Automatic detection:** "Not sure? Detect my data automatically." stays the default.
- **Field levels:** reference genome and gene annotation are now *Recommended* for pooled data. This is a label only: the backend rules (MODE_NEEDS, the review) are unchanged.
- **Help text:** each field has "X — what is this?" with the requested sentence, a typical file name, an example download, and nested technical details.
- **Below the upload:** examples, file formats, "How this works", and system status (collapsed).

### 4. Review page
- **Order:**
  1. "Ready to analyze" or "Some information needs your attention";
  2. the recognized counts (files, sequences or pooled samples, variant records, reference, dates);
  3. the action buttons;
  4. a compact files table (evidence behind "Why");
  5. "What can be analyzed" as a chip list, with Not available collapsed;
  6. table-reading options, collapsed unless a choice is actually needed;
  7. column mapping;
  8. the metadata check, reference details, previews, and the plan;
  9. "Improve sample information (optional)";
  10. advanced settings and the sticky action bar.
- **Plain question:** "Do positions in this file start at 1 or 0?" (exact terms kept beside it).
- **New `plain` template filter** (`app.py`): drops project-sprint numbers from analysis names shown to users (kept in provenance and downloads).

### 5. Publication review and evidence scores
- **Wording:** renamed to **Improve Sample Information**; steps: Find publications → Review findings → Apply supported improvements and continue.
- **Outcome first (`literature/review.py`):**
  - "No supported location improvements. The article was published before these samples were collected. Original metadata unchanged." (H5N1-like);
  - "Article text unavailable — information could not be checked."
  - "AI review not performed: …"
  - card AI status: Not performed / Performed / Offline demonstration (no AI call).
- **Publication cards:**
  - the actual places ("Location mentioned: Kingsbury County, South Dakota");
  - Linked to this sample / General study information only / Not yet tied to a sample;
  - supported improvement;
  - AI review.
  - An article that names a sample but contradicts its record is now labelled "Linked — Contradicts the original metadata" (display only).
- **New `literature/evidence_score.py`:** a documented 0–100 evidence support score per proposed field and sample, built from recorded checks only (rubric in the report). It never changes `Approvable`. Contradicting evidence is labelled "Contradicted" whatever the total.
- **Proposal cards:**
  - original → proposed;
  - the score meter and band;
  - blocking reasons;
  - the quotation and the component table under "Supporting evidence and the reason for the score";
  - Approve / Reject / Leave unresolved (unchanged form names).

### 6. Results
- **Titles name the data:** Pooled Pathogen Sequencing / Individual Pathogen Sequences / Individual and Pooled Data. The project sprints appear on a small "Methods from project Sprints 3 + 5" line.
- **Header:**
  - status, dataset file names, and one Download results button;
  - metric tiles from calculated values: pooled samples, observed variants, records passing QC, predicted protein-changing variants, mutation-site series; for individual data, sequences, pairs, related pairs, clusters; in combined runs, a shorter set.
- **Sections:** Overview, Shared variants, Sample relationships, Genetic variation, Trends and geography, Sequencing quality, Advanced analysis, Downloads.
  - A sticky sidebar on wide screens (current section highlighted); a scrolling bar on narrow ones.
  - "Analyses not available for this dataset" is one collapsed list.
- **Plain findings and limitations**, for example "Additional sequencing variation could not be estimated because repeated sequencing measurements (technical replicates) were not provided."
- **Mutation consequences:** a proportional bar with a legend (neutral colors) instead of nine tiles; the full counts are under "All annotation counts".
- **Sequence screening:** "Similar and close in time, but location too broad"; counts are under "Screening counts and files".

### 7. Figures (`genomics/figures.py`, drawing only)
- **Shared style:** one matplotlib style (white background matching the site, website ink colors, left-aligned bold titles, consistent label sizes, frameless legends) at 130 dpi.
- **Percent axes:** frequency axes on the trajectory, change, and per-site VAF plots (values and downloads unchanged).
- **Source tags:** origin tags are shown without sprint numbers ("Reference annotation…", "Project addition").

### 8. PDF report (`genomics/report_exports.py`)
- **Every page:** a header band and page numbers.
- **Opening:** the dataset and methods line, then metric boxes (the same values as the website).
- **Headings:** section headings with rules.
- **Content:** unchanged, with the same numbers.

### 9. Preview (`validation/local_ui_preview.py`)
- **New states:**
  - the review page (individual, pooled, combined, auto);
  - the waiting banner;
  - a conflicting-evidence publication case;
  - the proposal screen with evidence scores reached in one click (offline mock).

### 10. Tests
- **Changed assertions:** 78 old assertions failed on wording or layout after the redesign; all were updated to the new wording, and no calculated expected value was changed.
- **Dockerfile test:** now runs its import check in a fresh interpreter (it had counted modules imported by other tests).
- **New `tests/test_professional_ui.py`:** 14 tests on the evidence score, the publication page, and the page wording.

### 11. Browser inspection fixes
- **Header width:** moved outside the main column so it spans the window.
- **Phones:**
  - compact header and progress;
  - the "· sample information" progress label (35 px overflow) is hidden;
  - floating action bars are static so they never cover content.
- **Repetition:** the duplicate synthetic notice was removed; the "not estimated" uncertainty finding is stated once (under limitations).
- **Evidence-score labels:**
  - a contradicting proposal is labelled "Contradicted", not "Moderate";
  - the contradiction is no longer counted twice;
  - a card that names a sample but contradicts its record is labelled linked and contradicting.
- **Source tags:** read without sprint numbers.
- **Consequence bar:** uses the same colors as the consequence figure.
- **Plain sentence:** the uncertainty panel leads with one; the technical sentence follows.

### 12. Verification
- **Full suite** (real MAFFT, the Fontenele workbook): 753 tests OK, 7 optional skips.
- **CSV outputs:** 120 of 120 identical to the staging-validated baseline.
- **Performance:** figure resolution reduced from 130 to 120 dpi after measuring the page and PDF size (see the report, §19).
- **Layouts:** inspected at 1920×1080, 1280×800, 1024×768 (headless Chrome) and 375×812 (built-in browser). Ten states at 375 px have no horizontal overflow.
