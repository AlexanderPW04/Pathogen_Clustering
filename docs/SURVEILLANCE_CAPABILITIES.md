# Surveillance capabilities: inputs, outputs, and fallbacks (2026-12-03)

Branch `feat/surveillance-continuity` (commit `6c5fdfa` on top of commit `108a410`, including the five review fix
rounds of December 3 and a closing correction of two findings; pushed to GitHub under the same branch name, not merged into `main`, on the hosted staging site since December 6, 2026 through the branch `Nextstrain`; the label-spelling rules of December 4 are a later commit on the branch, made after that push; the visitor-upload rules V-A1 and V-A2, the example button and the limits line are a later change on this branch, made on December 7, 2026 after commit `add09ce` and committed as `4f10b42` on December 18, 2026; the hosted staging site runs `8e7173d` since then and has them; only the home page, the built files and the saved-studies notice were observed there; no analysis was run on it). This page lists what the application does with each
combination of inputs, what it shows, and what it says when an input is missing. The same rules apply to a one-off
upload and to a saved study: both use the same validation, the same overview object, the same scientific analysis,
and the same exports. Nothing depends on an example button, a file name, a specimen ID, a genotype or site name, or
the size of a fixture.

Results are screening and monitoring signals. They do not confirm an outbreak, transmission, a lineage, or
prevalence. Every check listed here used synthetic data (two independently calculated cohorts plus the input
contract's batches); no real laboratory export was available. One exception (2026-12-18): the reader of a
Nextstrain build was tried once on a public example dataset, with no study data (see "What was verified, and how").

Details: metric rules in `docs/SURVEILLANCE_OVERVIEW.md`; saved studies in `docs/PERSISTENT_STUDIES.md`;
before/after screenshots and sample exports of the synthetic example in
[`docs/surveillance_evidence/`](surveillance_evidence/README.md).

## Capability matrix

| Situation | Inputs provided | Outputs shown | Truthful fallback when an input is missing |
|---|---|---|---|
| Individual analysis without a register | FASTA + metadata (optionally reference and annotation) | The existing individual analysis (alignment, distances, related-sample screening, mutations when a reference is given); the run's own counts as the primary numbers ("This run analyzed 6 individual sequences.") | No laboratory metric is shown. "What would complete this overview" names the register and what it would add (received, sequenced, usable genomes, recovery, genotypes). |
| Pooled analysis without a register | Pooled variant table (optionally depth/counts, pooled metadata, reference, annotation) | Frequencies with intervals, coverage QC, trends, mutation analyses; run counts ("4 pooled libraries with variant data; 2 pooled specimens in the variant files") | No claim that variant rows list every collected specimen. Without per-position coverage an unreported variant stays "coverage unknown", never zero. |
| Register only (saved study) | Register | Registered / received / sequenced counts, QC and genotype outcomes as reported, recovery and composition when the outcomes support them; overview CSV, PNG, PDF per revision | One note: "The overview covers the specimen register alone: …" plus the sentence naming the files that enable the detailed analysis. No run button; pressing it through the address starts nothing and records no failure. |
| Register only (one-off upload; rule V-A1, December 7, 2026) | Register, in the Auto-detect box or the register field | Ready to analyze. The review says "1 file recognized as surveillance sample register only.", lists "Surveillance overview from the sample register" under "Analyses that will run", and notes "This register alone gives the Surveillance overview only (specimen cards and charts). Add individual sequences with their metadata, or a pooled variant table, for the detailed analyses."; with saved studies switched on it adds "To keep these specimen records between visits, use a saved study: Open saved studies." The run gives a page titled "Surveillance sample register" with the badge "Overview only": the cards, the plain sentence, both charts, the notes, the overview exports, and "Data and methods"; no run-count line, no findings, no "Unavailable analyses" block, no detailed section | The usable-genome card says "linkage to sequences appears after a detailed analysis" (no "0 linked"); the existing note "No detailed analysis has run for these data yet …" is shown once; the analysis plan and the report PDF mark sample matching "Not applicable" ("No sample metadata or variant table was supplied."); the report PDF has no "Executive summary" and no "Main findings" headings and keeps "Important limitations". Before December 7, 2026 this upload was refused with a message naming the files to add. |
| Register + reference FASTA only (one-off upload; rule V-A1) | Register + one-sequence reference | The same "Overview only" page; "Counts and their definitions" stays because it names the reference genome. The review note adds "The reference genome <file> is checked but not used by any analysis without individual sequences or a pooled variant table." | Before December 7, 2026 this upload ran and gave a page headed "Individual Pathogen Sequences" with "0 linked" and no detailed section. |
| Register + a file that needs a partner (one-off upload; rule V-A1) | Register + sample metadata, a per-position table, pooled-sample metadata, an annotation, variant profiles, or masked sites, without sequences and without a pooled variant table | Not ready; Run is disabled. The review names each such file, for example "<file> (Individual-sequence metadata) is not used without individual sequences (FASTA). Upload individual sequences (FASTA) with it, or choose 'Not used' for this file; the register alone gives the Surveillance overview only." | These mixes were not ready before either (the problem was the register-alone refusal); register + reference + such a file, which ran before with that file unused, is now also not ready. A file set to "Not used" does not count. A file the app does not recognize or cannot read is listed in the files table with its reason and does not stop the register alone (the same as beside sequences). |
| Register + individual inputs | Register + FASTA + metadata | Laboratory totals beside analyzed records; exact representative-ID linkage (matched, unmatched, analyzed but not registered, also as "linkage" rows in the overview CSV); usable genomes, recovery, genotype composition per typing context, typing coverage, composition over time | Recovery is unavailable with its reason when nothing is sequenced or outcomes are pending or unknown (a labeled known-outcomes figure is shown; its CSV row then has no numerator or denominator). Missing is not zero: a Sequenced or QC column absent or blank for everyone gives "Not available … was not provided", never 0, in the cards, the composition ("Genotype composition is not shown because the sequencing status was not provided …"), the typing note, and the card notes. In the overview CSV, with no sequencing status for any specimen, the status rows "Not yet sequenced", "Sequenced without a usable genome (QC fail)", and "Sequenced with QC pending or unknown" and the exclusion rows "QC pass without a representative sequence" and "Sequenced with QC pending or unknown" read "Not available" with "Not shown because …"; with only the QC outcome missing for every sequenced specimen, "QC fail" and "QC pass without a representative sequence" do. In both cases the "Sequencing outcomes by week received" panel, its data table, its figure, and its CSV rows are not produced; the panel says once "Not shown because <reason>." Still shown as numbers: specimens registered and received, sequencing status unknown, and (when only QC is missing) specimens sequenced and those with QC pending or unknown. Composition is unavailable without usable genomes or labels. Linkage never uses row order or similar IDs: `Representative_Sequence_ID` must equal the FASTA record ID exactly, version included (FASTA-to-metadata matching ignores one trailing `.digits` version; documented rule, see `docs/SURVEILLANCE_OVERVIEW.md`, "Linkage"). |
| Register + pooled inputs | Register with pooled rows + pooled variant files with a `Specimen_ID` column | Pooled specimens counted apart from individual ones; libraries linked to pooled specimens; pooled frequencies and coverage in their own units | Missing is not zero for pooled specimens either: when no pooled specimen in scope has a sequencing status, the page says "N registered; sequencing status not provided" (no "0 sequenced"), the summary "Pooled specimens in the register: N (sequencing status not provided).", and the CSV row "Pooled specimens sequenced" reads "Not available" ("Not shown because the sequencing status was not provided (unknown for all N pooled specimens)."). "This scope holds pooled specimens only: sequencing outcomes and genotype composition need individual specimen rows (pooled data never give individual genotypes)." A library whose Specimen_ID matches several pooled specimens is not linked and is named as ambiguous. Placeholder entries for a run that did not record its library IDs are not counted as libraries: the pooled specimens behind an ID that several sources registered, for which the run recorded no library or source, are counted as not linked, so registered = linked + not linked ("Not linked: the 2 pooled specimens with the ID X (A, B), for which this run recorded no library or source."), and an ID that is not a pooled specimen of the study is named as such ("The pooled files name N Specimen_ID(s) that are not pooled specimens of this study."). When the run recorded no library IDs and nothing links, the note says "this run did not record its library IDs" (no "0 libraries"). After a specimen ID correction committed later than the newest detailed analysis, and named by one of its libraries, no linked count is given (not a zero) until the detailed analysis of the shown revision is run ("Pooled linkage is not shown: …"); a correction made by another source system does not hide the links of a library whose own source has its own pooled specimen with that ID. |
| Combined individual and pooled evidence | Both, on one verified reference | Cross-source comparison: shared, individual only, pooled only, unresolved (coverage unknown), incomparable; carrier percentages and VAF side by side, never averaged | Without a shared verified reference, or with a reference verified as mismatched, the comparison is not made and the page says why. |
| Different pathogens, references, regions, QC rules, or typing schemes | Inputs with several contexts | Typing: one composition per (scheme, version) context, chosen explicitly (saved study: "Typing context" filter, named in the scope line and exports). Declared context (partial region, segmented, QC origin) relabels the cards, and every overview output then says "representative sequence(s)" instead of "genome(s)". Several QC rules in one scope are stated beside recovery. | Several typing contexts and none chosen: "not combined". A chosen context absent from the selection is never replaced: "No accepted genome in this scope declares the chosen typing context …". A genome enters a scheme's denominator only when its row states the scheme or the saved study declares its typing scheme; otherwise it is outside every denominator, also with only one context, and the page gives the count, the line "Typed under any scheme: a of all N accepted genomes; k state no scheme.", and how to include them (also when a declaration conflicts with the rows). A different reference in a study must be declared (`retire` or `keep`); a reference correction replaces every active reference (when it sends one of them again with `retire`, that one stays, and every coordinate file that cannot be shown to hold only positions on it is retired whole and named with its reason: called against another reference, also holds rows on another reference, or records no reference name, on the batch page and also in the History input lists, the retained report page, and the results page's input list ("retired with the earlier reference EARLIER: records no reference name", "retired with the earlier reference EARLIER: also holds rows on EARLIER", or "called against the earlier reference EARLIER"; records written before this change keep their earlier text); a variant profile table or masked-site list is judged by its Reference_ID column, so one that names only the kept reference stays; a file naming a reference that is neither the kept one nor an earlier active one also stays, see "Known limits"); two references side by side need two studies. Different schemes, versions, and coordinates are never merged (spellings of one label that differ only in letter case or spaces are counted together since 2026-12-04, with a note naming the spellings; the overview CSV lists every one). |
| New batches and corrections (saved study) | Further batches; corrections or replacements of scientific files; explicit specimen ID corrections (`OLD_ID -> NEW_ID`) | A new revision per commit; immutable specimen versions; record-level correction of sequences, metadata rows, libraries, depth tables, and the reference; an explicit specimen ID correction keeps the specimen and its history (one new version, counts unchanged); the inputs manifest of each analysis; earlier reports unchanged; per-source "Register columns" in the provenance when a register was read under other headers | A repeat is a no-op; a reused key with other content is a conflict; an older snapshot cannot overwrite newer data; missing rows never delete; the same ID with other content is refused as new data with the way out; a correction of something that does not exist is refused; a new specimen ID without an explicit correction is a new specimen, and two registered specimens are never merged; a correction of a pooled specimen's ID is refused while a pooled library would still name the earlier ID (send the corrected pooled file in the same batch or withdraw it); an earlier revision is shown, exported, and re-analyzed with the IDs it had then; one library in two variant files of a batch (one usable only whole) is refused; a depth table under a relabeled reference name is refused with "replace that file"; a batch whose upload could not be stored cannot be staged again and names the file to upload again. A new overview with an older detailed analysis carries one freshness sentence and per-section revision lines, also on "Reports and downloads". An archived study refuses imports, commits of staged batches (the batch stays staged), analyses, discards, and member changes (web and command line); archiving is final. |
| Missing optional information | Register without dates, sites, outcomes, genotypes, or representatives | Only the dependent numbers are withheld | "Specimens registered" instead of "received" without receipt dates; unknown sequencing status listed apart; no Sequenced column at all gives "Not available" with "the sequencing status was not provided"; undated genomes counted as left out of time charts; "What would complete this overview" lists each missing field and what it unlocks. Nextstrain unset: "not configured" (owners get a link to settings); a configured or saved address with a user name or password, longer than 500 characters, with a space, a backslash, or a control character, or that cannot be read is not shown, and the overview says why. |
| Empty, invalid, or larger data | Empty selections, invalid registers, large files | A legitimate empty result says so once ("No specimens match this selection; widen or clear the filter …") and offers no overview exports when there are neither registered specimens in scope nor run counts; an invalid register blocks Run or the batch and names the rows; a register with headings and no rows: "Nothing was imported." (beside other files: stage the batch again without it, or with its rows); the CSV, PDF, and figure of an empty overview state the empty state once; a 1,000-row register was staged in 0.1 s and committed with the study page in 1.1–1.3 s (SQLite, one computer) | Stated limits, never silent truncation: 20 files and 10 MB per batch on the web form (the command line counts neither); a study analysis reads at most 200 files and 60 MB after combining (a recorded, explained failure beyond that); all gzip files of one study batch share one 60 MB decompression budget, and the refusal says to split the batch; in a one-off upload every file, compressed or not, counts against one 60 MB budget (not a per-file limit in either case; details in `docs/PERSISTENT_STUDIES.md`); `MAX_OBSERVATION_CELLS` (700,000 in the Docker image) refuses oversized pooled analyses. Lists of IDs on the page stop at 50 entries with complete counts; the overview CSV lists every entry. Rates that are not exactly 0 or 100 show as "<0.1%" or ">99.9%". |

### Filters and exports (saved studies)

| Input | Output | Fallback |
|---|---|---|
| Collection dates, one site, one source system, one typing context (form) or several sites/sources (address) | Overview, charts, and on-demand CSV/PNG/PDF of the selection, labeled "Filtered view"; excluded counts by reason; whole-revision totals beside them; the register snapshot of the sources in view (per source when they differ) | An unknown value or an invalid date is ignored and the page says so; a reversed range drops both dates. A site or typing context written in another letter case or spacing selects the revision's own (shown in its shown spelling); a source system must be written exactly. Detailed sections say they are not filtered. |
| No filter | The retained report of the whole revision (frozen at commit) | After a settings change, or when the page uses a detailed analysis other than the one the retained report was made with (for example an earlier revision analyzed after the commit), or when the retained report was made before label spellings were counted together (2026-12-04), the buttons build the current view from the same overview as the page and say the retained report predates the change, that analysis, or the counting rule (one timing exception under "Known limits": a commit made while an analysis is being saved). |

### Simulated records in downloads

| Run | Download name | Statement inside the file |
|---|---|---|
| A bundled synthetic example run through the results page (integrated, surveillance, individual-sequence, longitudinal, and publication-review examples) | Every result file is saved as `SIMULATED_<name>`: the files behind the run's result links, the PDF report and workbook built on demand, the publication-review (enrichment) downloads `literature_*.csv` and `.json` (also after a run of a bundled example other than the publication-review example), and the PNG, SVG, and "displayed data" CSV saved from the interactive charts | Where the run produces them (checked on the surveillance example): the overview CSV, the overview figure (title ends "SYNTHETIC EXAMPLE", footer "Simulated records for demonstration only."), the compact overview PDF, the full PDF report, and the workbook say "Synthetic example (simulated records, not real surveillance data)" in the provenance and "Synthetic example (simulated data)." in the summary; `analysis_summary.json` records the source label "Synthetic example (simulated data)" with `"synthetic": true`. `provenance.csv` has no such row for the bundled examples; other result tables and chart images carry only the name prefix. |
| A saved study labeled as simulated | Every result and report file, the on-demand overview exports (also filtered views), the files behind its runs' `/results/…` links (from the moment the label is set, also for links already open), and the PNG, SVG, and CSV saved from the interactive charts of its results page are saved as `SIMULATED_<name>` | The overview CSV, figure (title ends "SIMULATED STUDY RECORDS"), compact PDF, full PDF report, and workbook say "Simulated study records (not real surveillance data)", and `analysis_summary.json` records it as its source label with `"synthetic": true`; `provenance.csv` and the workbook's Provenance sheet start with the row "Data source, Simulated records, Simulated study records (not real surveillance data)". Other result tables and chart images carry only the name prefix. |
| The bundled synthetic example on the legacy pages (`/environmental`, `/wastewater-data`) | The organized CSV is saved as `SIMULATED_environmental_measurements_organized.csv` or `SIMULATED_wastewater_measurements_organized.csv` | Only the name prefix (the content was not checked for a statement) |
| Not renamed | The uploaded input files of a study batch, the bundled example input files at `/examples/<name>`, a saved mapping profile, and the downloads of the legacy pages for uploaded files (including the `/wastewater` page, which has no bundled example) | Unchanged |

Only the name under which a file is saved changes: stored names, links, and file contents stay as they are. A
study labeled simulated after a run gets the prefix on its files at once (also through `/results/…` links that are
already open); the PNG, SVG, and CSV saved from an interactive chart get it only after the page is loaded again,
because the chart reads the label from a mark written into the page when the page was built. Among the legacy
pages, only the organized CSV of the bundled example on `/environmental` and `/wastewater-data` gets the prefix. For the enrichment downloads and the interactive charts' saved files only the
name was checked; whether their content states it was not checked.

### Channels for data

| Channel | Status |
|---|---|
| One-off upload, review, run | Supported; no account. Uploads wait for the review at most 30 minutes (deleted when the analysis runs, except, while saved studies are on, a signed-in member's own uploads, which can stay for the rest of the 30 minutes so that they can be kept; since 2026-12-17 a timer deletes every upload set at most about 30 minutes after the upload, also when nobody visits the site, while the server runs; at most 6 upload sets on the server); result files stay in server memory at most 10 minutes after the analysis, less when the cache is full (12 result sets or 48 MB by default). Since December 7, 2026 the upload page states this in one line above "Review files": "Up to 20 files, 10 MB in total. One analysis at a time; uploads kept up to 30 minutes, results up to 10 minutes, sometimes less." (the minutes follow the configured constants; the results wording is the results page's). Only where the app knows it runs on Render (the `RENDER` variable, the same check the study settings use) it adds "This free server sleeps when idle, so the first page can take about a minute."; this repeats Render's documentation and was not measured. The register field is shown in Auto-detect (optional), and the file box is no longer required in the HTML; an upload with no file gets the heading "The files were not reviewed." and the message "Choose one or more files to upload. …". Rule V-A2 (December 7, 2026): a table that the app does not recognize but that looks like a register (at least three register fields by name or alias, one of them register-specific such as `Specimen_ID` or `Sample_Kind`, and a required field missing) is named in the review ("<file> looks like a surveillance sample register (it has …) but has no … column …"), and Run waits until its role is chosen; before, the app suggested "Not used" for it and Run was enabled. How files are recognized did not change. |
| "No data yet?" example button (since December 7, 2026) | "See an example dashboard (simulated data)" runs the bundled synthetic surveillance example (register, individual sequences, pooled variant files) and shows the results at once, labeled simulated (banner, "Simulated records", `SIMULATED_` downloads); the same one-analysis-at-a-time rule applies (a busy server keeps the files and asks to try again). The other four examples are in the closed "Other examples (4)". The scripted two-step path (`run_surveillance_example`, used by `validation/make_surveillance_sample_exports.py`) is unchanged and has no button |
| Saved-study batch form (preview, mapping, commit) | Supported; uploaders and owners; file pickers offer `.gz` and `.gzip` |
| "Keep this in my studies" under a one-off overview (2026-12-17) | Signed-in members, only while saved studies are on (off on the hosted site), and only for files they uploaded while signed in: the files are copied into a new study or one where they are uploader or owner, as one staged batch (channel `one-off`), then Commit on the usual preview. The results page is not copied; the study reads the files again with the default settings. Simulated files go only into a study marked as simulated. Tested locally only. Details: `docs/PERSISTENT_STUDIES.md`, "Keeping a one-off analysis in a saved study" |
| `manage_studies.py import-batch` (with `--role`, `--map`, `--scientific-mode`, `--replace`, `--reference-effect`, `--relabel`) | Supported; commits without a preview, after the same staging and commit checks as the web form (including the specimen ID correction checks and the pooled-link rule); only the preview's advisory check of the combined inputs ("The detailed analysis would currently refuse these inputs: …") is not run; no 20-file limit |
| Automatic laboratory or pipeline feed | Not configured or tested; nothing is called "live" or "synchronized" |
| Register file link of a saved study (2026-12-18) | An owner saves the https address of the register that the laboratory keeps up to date (and, optionally, one address per kind of scientific file). It is read only when an uploader or owner presses "Check the source now" or `manage_studies.py fetch-source` is run; no schedule is configured. A changed file is imported like a batch made by hand, with the same checks but without a preview (channel `feed`), plus rules of the feed only: one `Snapshot_Date` in every row, not later than tomorrow (UTC), at most 20,000 register rows and 50,000 rows or records in the further files. Members other than the owners see the host only. Tested locally only; nothing was tried with a real laboratory file. Details: `docs/PERSISTENT_STUDIES.md`, "Updating a study from a file link" |
| Nextstrain | A per-study link plus an optional supplied list of included genome IDs; nothing is sent to the build, and without the owner's tick nothing is fetched from it. With the tick (since 2026-12-18) the build's public file is read in each check of the study's source, for one closed box on the study page: the build's update date, how many of the study's usable genomes it holds (names compared exactly), and, when an owner names a field of the build, one label per genome as the build gives it. The box is not printed and is in no export, report or calculation; the build's sample dates are not read |

## Declined or unsupported, with the reason

| Item | Status | Reason |
|---|---|---|
| Automatic register recognition by alias headers in a study batch | Not supported | A batch without the register field (or `--role register=FILE`) recognizes a register only by the standard `Specimen_ID` and `Sample_Kind` headers. Declaring the file is explicit and avoids guessing which table is the register. |
| Several sites or sources in the filter form | Not supported in the form | The address accepts repeated `site` and `source` parameters; the form offers one of each to stay simple. |
| PostgreSQL and object storage | PostgreSQL tried locally only; object storage untested | The study, sign-in and source tests ran once on a local PostgreSQL 18.7 server (December 18, 2026; see `docs/PERSISTENT_STUDIES.md`). The repository's own tests use SQLite and a local folder, and no hosted run exists. `backup`, `restore`, and `verify` are SQLite-only. Since December 7, 2026 a `postgres://` or `postgresql://` URL is rewritten for the installed driver. |
| Two sessions importing into one study at the same time | Untested | Not reproduced; SQLite lets one writer in at a time, so commits run one after the other. Only concurrent commits of the same batch were tested. PostgreSQL untested. |
| Persistent storage for saved studies on the hosted service | Not configured | The free hosted instance has no persistent disk. Storage is a setup decision (database, persistent folder, fixed secret key), possibly paid, and was not authorized. Saved studies stay off there until then (operator steps in `docs/PERSISTENT_STUDIES.md`). |
| Un-archiving a study | Not supported | Archiving is final and said so in every refusal. A batch still staged when its study is archived stays staged; `retention-report` lists it. |
| Sequencing-event date (`First_Sequenced_Date`) | Declined | The source does not supply it. Outcome charts stay labeled as receipt- or collection-cohort views, never as sequencing activity. |
| Automatic feed, retries, live status | Declined | Needs a real source contract, credentials outside the code, retries, and someone who reads the result. Since 2026-12-18 a saved study reads a file link when an uploader or owner presses "Check the source now" or `fetch-source` is run, with change detection and the result of the last check on the study page; no schedule is configured, and a failed read is not tried again by itself. |
| Keeping a one-off analysis after the publication review, or its finished results page | Not supported | A study reads the files as uploaded, without approved publication values, and runs its own analysis with default settings; a copied results page would not match the study's inputs. |
| Reading a source on a timer inside the web server; a source file behind a password or a private Nextstrain group; several registers per study; deleting records that a file leaves out; reading a build for one-off pages | Not supported | A timer in the web server stops when the host sleeps and would run twice with two server processes; a password or a private group would have to be stored on the server; one register per study is enough for the first use; a missing row never deletes a specimen, as for every import; the box compares the build with a saved study's genomes. |
| Nextstrain synchronization | Declined | Only a link, a supplied list and, when an owner ticks it, a read of the build's public file for one closed box on the study page; nothing is sent to the build, and its labels are never counted. No agreed file or API contract exists. |
| Renaming a specimen ID through an import without an instruction | Not supported (an explicit correction is supported) | A new ID is a new specimen and identity is never guessed. A source's correction of a mistyped ID is made explicitly: the batch form's "Specimen ID corrections" (`OLD_ID -> NEW_ID`) or `import-batch --relabel OLD_ID NEW_ID`; the specimen keeps its history (`docs/PERSISTENT_STUDIES.md`, "Explicit correction of a specimen ID"). Merging two registered specimens is not supported. The History search also finds a specimen by an earlier ID. The batch preview (and the command-line message) warns about IDs that differ only in letter case or spaces from a specimen of the same source already in the study; they stay separate specimens and are never merged. |
| Several representative genomes per specimen | Not supported | The model keeps one representative per individual specimen. |
| A second composition among typed (not usable) specimens | Declined | It would need its own validated eligibility and denominator. Such typing is counted in one sentence and exported instead. |
| Genotype proportions from pooled frequencies | Not supported | Pooled VAF is not an individual genotype proportion. |
| Two reference genomes in one study | Not supported | Coordinates of different references are never merged; use two studies. |
| Partial correction of a whole-file unit (VCF, workbook, wide or count layouts, annotation) | Not supported | Such a file cannot be filtered by record; replace the file instead. |
| A typing classifier or genome-QC re-check | Not supported | Outcomes are imported as the laboratory reported them, with their rule. |
| Deletion in the web pages or command line | Not supported | Removing data is an administrator decision after a backup; `retention-report` lists what a decision would concern and deletes nothing. |
| Self-registration, password reset in the web pages | Not supported | Accounts are created, given a new password (`set-password`), deactivated, and reactivated with the command line. `create-study --owner`, `import-batch --user`, and `analyze --user` refuse a deactivated account. Since December 7, 2026 (a later change on this branch after commit `add09ce`, committed as `d35f841`; in the code that the hosted staging site runs since December 18, 2026): an e-mail address invited by the administrator (`manage_studies.py invite`, or the `SSO_INVITED_EMAILS` setting) can make an account at its first Google sign-in, where the owner has configured Google sign-in; the address becomes the user name and is visible to the members of its studies. Off by default; tested on this computer with a simulated Google only, never against Google itself, and not configured on the hosted site. Failed password sign-ins now make the next attempt with that user name wait (3 free failures, then 2 s doubling to 300 s; a default the owner can change), and signing out ends that account's sign-in in every browser. Details: `docs/PERSISTENT_STUDIES.md`, "Sign-in". |
| A byte-order mark in CSV files | Not changed | Every CSV of the application shares one writer; changing its encoding is outside this work. Some spreadsheet programs need their UTF-8 import option. |
| Synthetic notice below the results title on one-off example runs | Left as it is | Moving it needs a nested section (which the page-structure tests do not allow) and a second copy for pages without a dashboard. The notice stands above the title. |

## Open items (not declined; still to decide or fix)

- The scroll boxes of the legacy pages `wastewater.html` and `environmental.html` are unlabeled (the results,
  study, upload, and review pages are labeled and keyboard-reachable).
- The stored CSV and PDF files of overview-only reports made before the third fix round still say "detailed
  sections use the analysis of revision K" in their Scope line (stored files are not rewritten); the report page
  of such a report is now built from its stored overview with the current wording. An overview-only report whose
  linked and analyzed counts come from the detailed analysis of an earlier revision K says "Analysis run: none for
  revision N; linked and analyzed counts use the detailed analysis of revision K (TIME)" on its page and in its
  CSV, PNG, and PDF ("…; analyzed counts use the detailed analysis of revision K (TIME); pooled linkage is not
  shown" when the stale-analysis guard applies); a study with no detailed analysis at all says "No detailed
  analysis in this report" and shows no run-derived count. The study page's overview buttons serve these frozen
  files only while the page uses the analysis the report was made with; otherwise they build the export on demand
  from the page's own overview (except in the timing case under "Known limits", "Commit during an analysis"). Overview-only reports frozen between the third and fourth fix rounds keep their
  stored files, which say "No detailed analysis in this report" also where an earlier analysis supplied counts;
  their page now shows the current wording.
- A filtered view with no specimens names its filter twice (the "Filtered view:" line and the summary sentence,
  which is made to be copied on its own).
- A mapped `.xlsx` register in a study batch was not tested.

## Known limits

- **Code version.** The recorded code version says `+uncommitted` for any working tree that differs from its
  commit and does not tell two different uncommitted trees apart; it says `+unchecked` when git knows the commit
  but could not check the tree. Commit before a run that must be reproducible, or set `APP_VERSION`.
- **Files per batch.** The web batch form takes at most 20 files and 10 MB per batch; `manage_studies.py
  import-batch` has neither limit.
- **Long option texts.** Some selects still cut their option text in the closed state: the batch form's
  reference-change select ("If the reference genome sequence changes, …") at 320 and 360 px and at 200% text
  size at 360 px, and the interactive-chart selects of the results pages (for example "Pooled variant records",
  "Interval width by depth", "Amount of data") at 200% zoom at 768 px, at 400% zoom, and at 200% text size at
  360 px. The options are complete when the select is opened.
- **"How to include" sentence.** The sentence on how to include genomes that state no typing scheme ("… or
  declare the study's typing scheme in a saved study") names the saved-study setting also on a server where saved
  studies are switched off.
- **Typing context addresses saved earlier.** A typing context key (the `typing=` value of an address) now writes
  "%" as "%25" and "|" as "%7C" inside the scheme and the version before joining them with one "|", so every
  context has its own key; keys of names without these characters are unchanged. An address saved earlier with
  the old form of a key for a scheme or version that contains "|" (for example `typing=S|X|v1` instead of
  `typing=S%7CX|v1`) no longer selects that context: the page ignores the value and says so.
- **Pooled links after a specimen ID correction.** Links are made by the ID text in the pooled files; nothing is
  translated. A correction of a pooled specimen needs the corrected pooled file (or its withdrawal), and pooled
  links are shown again only after a new detailed analysis. The pooled-link rule reads the Specimen_ID column of a
  plain long pooled variant table, standard or iVar (split per library by its sample column, or kept whole when it
  has none), and of a pooled metadata table; it does not read a VCF or a wide or count layout. The detailed
  analysis reads the specimen column of an iVar table only under the exact name `Specimen_ID`, and the rule
  follows it: under another header nothing is linked and a correction is not refused. A standard pooled variant
  table is read through the column detection, which accepts the recognized forms of the header. The refusal names the pooled file
  by its name only; when two source systems imported files of the same name it does not say which one is meant.
- **iVar specimen column under another header.** When an iVar table names its specimen column anything other than
  exactly `Specimen_ID` (for example "specimen id"), the column is not used, and neither the batch preview nor the
  study page says so: the page reports that the pooled variant files give no Specimen_ID. Name the column
  `Specimen_ID` to link the pooled libraries to the register.
- **A library with two Specimen_ID values.** When the rows of one pooled library name two different Specimen_IDs,
  the detailed analysis refuses the file ("Each sample needs one Specimen_ID; these have several: …"), so no wrong link or number is
  shown. The correction check keeps only the last value it reads for that library, so whether a specimen ID
  correction is refused for such a file depends on the row order. Correct the pooled file first.
- **Files staged before the closing correction.** A file's index is made when the file is staged and is not made
  again later. A pooled iVar table split by its sample column that was staged by an earlier version of this
  uncommitted work has no recorded Specimen_IDs, so the correction check does not see them until the file is sent
  again. Commit `108a410` stored no such index, so this concerns local development databases only.
- **Guarded state in the overview figure.** While pooled linkage is not shown after a specimen ID correction, the
  overview PNG figure leaves out the linked count but does not carry the guard sentence (the page, the CSV, and
  the PDF do). Nothing false is shown.
- **Source names with a comma.** In the pooled note, a list of source systems is joined with commas ("Not linked:
  the 2 pooled specimens with the ID X (A, B), …"), so a source name that itself contains a comma reads
  ambiguously there.
- **Stored files of earlier reports.** A report frozen before this work shows the current overview-only wording on
  its page, while its stored CSV and PDF keep the text of their time (stored files are never rewritten).
- **Header links.** The study page's header offers "My saved studies" and "New one-off analysis"; the report,
  settings, and other study pages offer "New one-off analysis" and "My studies". This predates this work.
- **History search on PostgreSQL.** Since a later commit of December 18, 2026 the History page finds current IDs
  with `icontains`, so letter case does not matter on PostgreSQL either, as for earlier IDs (seen on a local
  PostgreSQL 18.7 server only; no hosted run exists).
- **Version suffix in FASTA-to-metadata matching.** Sequence metadata match FASTA records without one trailing
  `.digits` version (a documented rule, not changed); the register links by the exact record ID.
- **Earlier-ID lookup.** Every overview build reads the stored corrections of all committed batches of the study
  (one query that grows with the number of batches; fine at class-project scale, not measured on large studies).
- **Empty register batch.** A register batch with headings and no rows is recorded as "rejected" with "Nothing
  was imported." (not as a separate status). A mapped `.xlsx` register in a study batch was not tested.
- **Text size.** The page body has a fixed 16 px font size. Text that inherits it, instead of using a relative
  size, does not grow with the browser's text-size setting, only with zoom. The header links of the study pages
  were changed to grow; other inherited text was not checked.
- **Commit during an analysis.** When a batch is committed while a detailed analysis is still being saved, the
  retained report of the new revision can be made without that analysis, yet the study page then shows the
  analysis and its export buttons serve that retained report (whose "Analysis run" line names no or another
  analysis). This needs a commit and an analysis finishing at the same moment and was reproduced only by setting
  the times by hand. Check the "Analysis run" line of an exported file against the page, or run the detailed
  analysis of the shown revision, which makes a new retained report.
- **Pooled link note with placeholder entries.** For a run that recorded a real library and also holds pooled
  specimen IDs without a recorded library (for example from an iVar table kept whole), the link note can say "this
  run did not record its library IDs" next to a sentence about that library. The counts are right; only the
  wording is wrong; read the counts, not that clause.
- **Reference names written differently.** When a reference correction keeps one reference, a variant, depth,
  profile, or masked-site file whose reference name is neither the kept one nor an earlier active one (for example
  the earlier name in lower case, or with a version suffix such as `.1`) stays active without a message. The
  detailed analysis's own reference checks still apply (a masked-site list named so was marked not evaluable, and
  nothing was mixed; other file kinds were not tested this way). Use the exact reference name in coordinate
  files, or withdraw such a file.
- **Pooled-only study on a wide screen.** On a study whose scope holds pooled specimens only, the overview has no
  cards, so at wide widths (for example 1440 px) the right half beside the pooled-only note stays blank. Nothing
  is missing; this predates the fifth fix round.
- **Label spellings (since 2026-12-04).** A change of counting rules that the user decided on 2026-12-04
  ("Standardize texts since that can improve operations and understanding"; labels merged with a note, IDs only
  flagged), narrowed the same day ("Dont change everything we still need to keep meaning. Like for things that
  shouldnt matter generally like meta data like sample name or something right we cant just change the meaning of
  the nucliotide changes"; `.claude/specs/standardize/AMENDMENT_1.md`). Site, typing scheme, typing version and QC
  rule labels that differ only in capital letters or spaces are counted as one label ("Site A", "SITE A" and
  "site  a" are one site; "Site-A" stays another), with a note on the page and in every export; stored and
  exported values stay as written. Site, scheme, version and QC rule names whose capital letters carry meaning are
  therefore counted together and listed in the note: write them so that they differ in more than letter case (the
  one-off review lists such merges before the run; a study's batch preview does not). A genotype is a typing
  result and is counted exactly as written ("AA", "Aa" and "aa" are three genotypes); genotype names that differ
  only in letter case or spaces within one scheme and version are named in the same note and in the overview CSV
  (rows `label_lookalike`) so that the register can be corrected, and are never counted together. For a register
  whose only spelling differences are in the Genotype column, the overview's numbers are those it gave before
  this work. A study batch that only re-spells a label is a changed specimen with a new version, and an older
  snapshot cannot make that change. "Not stated" is never merged, and a written "unassigned" is not named as a
  look-alike of "Unassigned"; a genotype written exactly "Unassigned" still gives two composition rows of that
  name (one for the label, one for blank genotypes), as before. Known limit: the study's batch preview does not
  list look-alike genotype names (nor label spellings that will be counted together); the study's overview names
  them once the batch is committed. IDs are never merged; look-alike IDs are warned about in the one-off review (and then under "Register
  checks" on the results page), the batch preview and the command-line message. These ID comparisons stay exact
  and are not flagged: look-alike Specimen_IDs already in a study, Specimen_IDs of different source systems, pooled
  `Specimen_ID` links and the Nextstrain genome list. Retained reports and saved analyses keep the counting of
  their time; the study page says so (details in `docs/SURVEILLANCE_OVERVIEW.md`, "Label spellings").
- **File link and Nextstrain build (2026-12-18).** No schedule is configured; the Windows Task Scheduler steps and
  the cron line of the design (`.claude/specs/accounts/design_D_updating.md`, a local record that is not in git;
  the cron line uses `flock`, which macOS does not have) are instructions that were not run, and a host's separate
  cron service cannot reach the study disk. Not tried with a real laboratory file or the collaborator's build; no
  real name lookup beyond the one public read. Not exercised: PostgreSQL, Linux, Docker, gunicorn, several worker
  processes, the hosted site, a host with 512 MB. Memory: the heaviest build the limits allow needed about 240 MB
  in the reader and raised the server process by about 275 MB, so a small host needs lower limits before an owner
  there ticks a build to read (the Zika build needed 6.9 MB); the limits are constants in the code
  (`FETCH_MAX_BYTES` in `studies/config.py`, `MAX_BRACKETS` and `MAX_SAMPLES` in `studies/nextstrain_build.py`),
  not settings. One kept read of a build can be up to about 28 MB in the database and in every backup (replaced at
  each read). A removed address: SQLite overwrites it in the database file (`secure_delete`), but `studies.db-wal`
  can hold it until SQLite writes over it, and backups made earlier keep it. The name lookup has no time limit of
  its own. A certificate that names the host only in its common name is accepted. `SOURCE_ALLOWED_HOSTS` set to
  commas and spaces only means any public host. A process stopped between the commit and the result leaves the
  header one revision behind until the next check. A study with a register source and a ticked build, no revision
  yet, whose register check fails: the press says the build was read, and the box appears with the first revision.
  The header and the "same file" sentence name the register's host only. Browsers other than Chrome, a real screen
  reader, touch and a real print dialog were not tried. Details: `docs/PERSISTENT_STUDIES.md`, "Updating a study
  from a file link".

## What was verified, and how

- Automated tests through the real routes with non-demo file names and a fake MAFFT. Whole suite on the final code,
  after the five review fix rounds and a closing correction of two findings, two tests added afterwards for failure paths that had none, the label-spelling tests of 2026-12-04, the tests of the simplified overview block of 2026-12-06, the tests of the visitor-upload change of 2026-12-07, the tests of the sign-in change of 2026-12-07, the tests of the first frontend build step of 2026-12-07, the tests of its second part of 2026-12-08, the tests of the second frontend build step of 2026-12-09, the tests of the third frontend build step of 2026-12-10, the tests of the fourth frontend build step of 2026-12-10, the tests of the fifth frontend build step of 2026-12-17, the tests of keeping a one-off analysis of 2026-12-17, and the tests of updating a study from a file link of 2026-12-18:
  `Ran 1906 tests … OK (skipped=1)` (2026-12-18). `tests/test_generality.py`
  holds the cross-route checks (second cohort through both routes with page, CSV, PDF, workbook, and JSON
  agreeing; renamed and reordered inputs; an added specimen changing the numbers; retained register-only,
  pooled-only, and combined cases; access matrix; archived-study refusals on the web and the command line;
  restart, backup and restore; command line and its account commands; long names; 1,000 rows; synthetic
  provenance; `SIMULATED_` download names; code version). The fixes of the review rounds each have a test in
  `tests/test_study_corrections.py`, `tests/test_study_integration.py`, `tests/test_overview_scope.py`,
  `tests/test_surveillance_overview.py`, `tests/test_register_mapping.py`, `tests/test_results_layout.py`,
  `tests/test_generality.py`, `tests/test_study_retention.py`, or `tests/test_specimen_relabel.py` (explicit specimen ID corrections, including
  the IDs of earlier revisions, the pooled-file refusal, also for an iVar table split by its sample column and for
  a specimen column under another header, and the stale-analysis guard). The closing correction's test of the
  reasons of retired files (History, retained report page, inputs list of the run) is in
  `tests/test_study_corrections.py`.
- Fixed in the review rounds and now checked by tests: the "Build label" field alignment on the settings page, `.gz`
  in the batch form's file pickers, plain numbers in the overview CSV's Value column, the "Upload too large" page
  heading, and labeled scroll boxes on the results, upload, and review pages. The rule for sequence IDs with a
  version (`normalize_accession` for FASTA-to-metadata matching; exact register linkage) was documented, not
  changed. The preview note "Sequence record SEQ.2 replaces SEQ.1: the two IDs differ only in the version suffix
  …" is covered by `tests/test_study_corrections.py` (`ReviewFindings3Test.test_g15_a_new_accession_version_is_named_with_both_ids_in_the_preview`;
  `ReviewFindings4Test.test_t2_a_replaced_whole_file_gets_no_version_suffix_note` checks that a replaced whole file
  gets no such note); `tests/test_study_retention.py`
  (`test_a_withdrawn_or_renamed_sequence_is_said_to_leave_its_specimen_unlinked`) pins the warning that a
  specimen naming the earlier sequence ID will be shown as not linked until the register names the new one.
- Label spellings and look-alike IDs (2026-12-04) are covered by `tests/test_label_spelling.py`: the key rule;
  the worked examples unchanged; site, scheme, version and QC rule spellings counted together (a version within
  its scheme), with the record in the page, CSV, JSON, workbook, PNG and PDF; genotype names counted exactly as
  written (AA, Aa and aa as three genotypes; a register whose only spelling differences are in the genotype
  column gives the numbers of exact comparison) and look-alike genotype names named in the note, the
  `label_lookalike` CSV rows and the chart caption, also on a study page after a batch that re-spells a genotype;
  the one-off review's list of spellings; "Not stated" and "Unassigned" kept apart; rows of one specimen that
  differ only in spelling still refused (also in a study batch with CLEAR); look-alike IDs warned in the review,
  the batch preview (also a correction onto a look-alike and a sequence-only batch) and the command line, and never
  merged; site and typing addresses and a declared typing scheme in another spelling; retained reports and saved
  results pages made before the rule.
- Visitor uploads (rules V-A1 and V-A2, the register messages, the example button, the limits line; a later change
  on this branch, made on December 7, 2026 after commit `add09ce`, committed as `4f10b42`; the hosted staging site
  runs `8e7173d` since December 18, 2026 and has it now). Tested locally on one computer with the Flask test client
  and simulated files (the synthetic register and test fixtures), with the real MAFFT:
  `tests/test_register_mapping.py` (`RegisterAloneTest`, `RegisterHintTest`, `RegisterMessageTest`,
  `DetailedRunsUnchangedTest`, and the `test_v_a1_…` tests of `RegisterRouteTest`), `tests/test_mode_upload.py`,
  `tests/test_usability_pass.py` (`LimitsLineTest`, `UploadPageSafetyTest`), `tests/test_surveillance_overview.py`
  (`ExampleDashboardTest`), and `tests/test_study_integration.py` (`RegisterOnlyTest`); 15 guard modules passed in
  two batches ("Ran 391 tests" and "Ran 229 tests", OK, 2026-12-07). The pages were also looked at in headless
  Chrome against the application running locally at 1440 and 360 px (captures `visitor_*.jpg` in
  `docs/surveillance_evidence/`). Not checked on the hosted site: the sleep sentence repeats Render's documentation
  and the wake-up time was not measured; the example button's run time there was not measured. Details and test
  names: `INTEGRATION_IMPLEMENTATION_LOG.md`, "Visitor uploads: a register alone gives the overview (December 7,
  2026)".
- Sign-in with Google for invited people and safer sessions (a later change on this branch, made on December 7,
  2026 after commit `add09ce`, committed as `d35f841`; in the code that the hosted staging site runs since December
  18, 2026). Google sign-in was built and tested on this computer with a simulated Google (locally made tokens and
  a fake token endpoint); it has not been tried against Google itself, and it is not configured on the hosted site,
  where saved studies are still switched off. Tested with the Flask test client and a fake provider object (no
  network), on SQLite: `tests/test_sso.py` and `tests/test_sign_in_security.py` ("Ran 127 tests", OK), every module
  that signs in to saved studies ("Ran 342 tests", OK) and the upload, review and results page modules ("Ran 278
  tests", OK), 2026-12-07. One walk in headless Chrome against local servers on 127.0.0.1 with a stand-in Google
  page on `localhost` at 1440 and 360 px (captures `signin_*.jpg`, `my_studies_*.jpg`, `after_fake_google_1440.jpg`
  in `docs/surveillance_evidence/`). The whole suite was run after this change (the count above). Not checked:
  Google itself, the hosted site, PostgreSQL, several worker processes. Details and test names:
  `INTEGRATION_IMPLEMENTATION_LOG.md`, "Sign-in with Google for invited people, safer sessions (December 7, 2026)".
- Keeping a one-off analysis in a saved study (2026-12-17; commit `ad76a72`, in the code that the hosted staging
  site runs since December 18, 2026). It was tested locally with the Flask test client, with HTTP requests to the
  application running on 127.0.0.1 and with headless Chrome against it, each time with a temporary SQLite database
  and a local files folder, with the simulated example files, invented test files and password accounts. It is not
  configured or observed on the hosted site, where saved studies stay switched off; PostgreSQL was not used in
  these tests. Tests: `tests/test_keep_in_study.py` (48 tests); the whole suite was run after this change (the
  count above). Not checked: the hosted site, PostgreSQL, gunicorn, several worker processes, browsers other than
  Chrome. Details: `docs/PERSISTENT_STUDIES.md`, "Keeping a one-off analysis in a saved study", and
  `INTEGRATION_IMPLEMENTATION_LOG.md`, "Keeping a one-off analysis in a saved study (account group C, December 17,
  2026)".
- Updating a study from a file link and the collaborator's Nextstrain build (2026-12-18; commit `8e7173d`, in the
  code that the hosted staging site runs since December 18, 2026). It was tested locally with the Flask test
  client, with the reader given its answers by a stand-in (a scripted host on a socket pair, or a replaced fetch),
  and by independent checkers with an https server on 127.0.0.1 with a test certificate and with headless Chrome
  against the application on 127.0.0.1, each time with a temporary SQLite database and a local files folder,
  invented register and scientific files, a labeled synthetic Nextstrain build and password accounts. No test
  contacts a public address. It is not configured or observed on the hosted site, where saved studies stay switched
  off; PostgreSQL was not used in these tests. Tests: `tests/test_source_fetch.py`, `tests/test_study_sources.py`,
  `tests/test_fetch_source_command.py`, `tests/test_nextstrain_build.py`, `tests/test_source_files.py` (97 test
  functions); the whole suite was run after this change (the count above). Besides the synthetic data, the build
  reader was tried once on a public example dataset (https://nextstrain.org/zika; no study data were sent). Not
  checked: the hosted site, PostgreSQL, gunicorn, several worker processes, a real laboratory file, the
  collaborator's build. Details: `docs/PERSISTENT_STUDIES.md`, "Updating a study from a file link", and
  `INTEGRATION_IMPLEMENTATION_LOG.md`, "Updating a study from a file link (account group D, December 17 and 18,
  2026)".
- Headless Chrome only, earlier rounds: widths 320, 360, 640, 768, 1280, 1440, 1920, and 2560 px without
  page-level horizontal scrolling on the main page cases.
- Headless Chrome only, after the fifth fix round, on the finished tree (measured with scripts, not by eye alone):
  - Widths 320, 360, 768, 1280, 1440, and 1920 px on ten pages (the one-off example results page, a study page,
    a register-only study, a study whose saved results page could not be rebuilt, studies with a 12-week and a
    20-week series, the History page, a retained report, the batch form, and the settings page): no page-level
    sideways scrolling at any of the 60 page and width pairs. The only clipped boxes are file inputs' own
    file-name text. Three states changed in the fifth round were also captured at 1440 and 360 px: a batch page
    that retires files with their reasons, a study whose pooled specimens have no sequencing status, and a study
    page in the stale-analysis guarded state.
  - Zoom on the one-off results page, a study page, the batch form, and the settings page: 200% browser zoom at
    768, 1280, 1440, and 1920 px (CSS widths 384, 640, 720, and 960 px at device scale factor 2), 400% zoom at
    1280 px (CSS width 320 px, factor 4), and 200% text size (root font size doubled) at 1280 and 360 px: 28 page
    and condition pairs. Six more conditions with every interactive-chart picker opened by script, on the one-off
    results page and a study page: 360 px with 200% text, 320 px, and 400% zoom at 1280 px. In all 34: no
    page-level sideways scrolling and no overlapping or unreachable control.
  - Controls measured per condition: one-off page 192, study page 148, batch form 19, settings page 25 (the same
    as the third round's counts); with the pickers open, one-off page 212 and study page 154. The measuring script
    leaves out only a control inside an open picker list that is scrolled out of sight inside that list, and
    records each one by name: in all 34 conditions it left out 2 controls, both in the one-off page at 360 px with
    200% text (the option "USA: AZ" at the end of two open lists; 210 of 212 measured). (After the fourth round
    the same rule was applied to any control hidden by its nearest scroll box, so fewer controls were measured.)
  - Open chart picker on narrow screens: at 520 px and narrower an open picker list takes its own row in the chart
    toolbar, with less inner padding; its "All" and "None" buttons never break inside the word (they move to a
    second row when they do not fit), and option labels wrap between words and break inside a word only when that
    word alone is wider than its line. At 360 px with 200% text every open list is 246 px wide and lies between 57
    and 303 px (after the fourth round two of them were 180 and 127 px wide and broke words into one or two
    letters per line); at 320 px every list lies between 29 and 291 px. At that width the over-time panel and the
    "Analysis settings" box have no side border or side padding. Not measured: a picker inside a closed "Analysis
    settings" box with that box opened (the script opens pickers, not the settings box; one capture of it was
    taken with a separate probe script and looked at, not measured). Still cut in the closed state: the selects listed under "Known limits".
  - From 1500 px the "Over time" chart stays inside its column (checked at 1500, 1600, and 1920 px, also with a
    17 px scrollbar). A series of more than twelve bins uses the whole row, for the "Sequencing outcomes" chart as
    well as for the "Over time" chart (checked on a 20-week study at the same widths).
  - Print (taken again after the fifth round, unchanged from the third and fourth): Letter 19 pages (one-off
    page), 18 (study page), 4 (retained report); A4 18, 18, and 4. No page except the last is more than about one
    third blank (highest 32%).
  - This was a headless Chrome on one Windows computer. No real phones or tablets, no other browser, and no
    hosted run were tested; screen readers were not tested.
