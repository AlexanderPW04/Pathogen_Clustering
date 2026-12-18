# Persistent surveillance studies (updated 2026-12-03)

Branch `feat/surveillance-continuity`. The first version of saved studies is commit `108a410` (December 2).
Scientific-file corrections, identity rules (including the explicit correction of a specimen ID), register mapping
in batches, the settings page, overview filters, the retention report, the account commands of the command line,
the five review fix rounds of December 3, and a closing correction of two findings are commit `6c5fdfa` on this branch.
The branch was pushed to GitHub under the same name on December 3. The label-spelling rules and look-alike ID
warnings of December 4 are a later commit on this branch, made after that push. Nothing was merged into `main`. The
code reached the hosted staging site on December 6, 2026 through the branch `Nextstrain`; saved studies stay
switched off there.

A *study* keeps its data between visits. Each committed import batch becomes a numbered **data revision**.
Specimen changes are kept as immutable versions. Detailed analyses and reports are tied to the revision they used,
and their files are kept in the study's artifact folder with checksums.

Two ways to use the application, stated once:
- **One-off analysis** (upload → review → results): no account. Uploaded files wait on the server's temporary
  disk for the review for at most 30 minutes; they are deleted as soon as the analysis runs, and the server keeps
  at most 6 such upload sets (an older set is removed when a newer one needs room). Since 2026-12-17, while saved
  studies are on, a signed-in member's own uploads can stay after an analysis that gives results, for the rest of
  their 30 minutes, so that the member can keep them in a saved study (see "Keeping a one-off analysis in a
  saved study"). A timer deletes every upload set at most about 30 minutes after the upload, also when nobody
  visits the site, while the server runs. Result files are kept in server
  memory for at most 10 minutes after the analysis, and earlier when the cache is full (at most 12 result sets and
  48 MB compressed by default, `RESULT_CACHE_MB`; the least recently used set goes first). Anyone with the result
  link can download them until then; a server restart loses them. The public synthetic examples work this way.
- **Saved study:** needs an account and membership; records, files, and reports stay in the configured database
  and artifact folder until an administrator removes them. Nothing is deleted automatically.

Which outputs each combination of inputs gives: `docs/SURVEILLANCE_CAPABILITIES.md`. The overview's metric rules:
`docs/SURVEILLANCE_OVERVIEW.md`.

## What a user sees

- **Saved studies** link in the page header ("Saved studies (sign in)", or "My saved studies" after signing in)
  and on the upload page. Both appear only when saved studies are switched on on that server. After signing
  in: *My studies* (role, current revision, last import) and *Create a study* (with an option "this study holds
  simulated records").
- **Study results page** (`/studies/<id>`): the same results page as a one-off run, with a study header instead
  of the upload toolbar: study name, revision, newest import, contributing source systems with their newest
  snapshots, and one freshness sentence (for example "Overview includes revision 2; detailed analysis last
  completed for revision 1."). Then the overview (always the current revision; its filter form sits under its
  heading, and, since a later change on this branch made on December 6, 2026 after commit `5bce444`, its export
  buttons and the sentence saying what they give sit in a share row below its charts), the detailed analyses (from the newest successful run, with their revision stated), and "Data and methods" last. When the
  overview is newer than the analysis, "Reports and downloads" (with "Individual files") says "From the detailed
  analysis of revision K; the overview at the top includes revision N.", and the run's own overview files are
  labeled "Surveillance overview (CSV) of the detailed analysis of revision K" (likewise the PNG). A study page
  without register cards shows the run's counts under "Records analyzed in the detailed analysis of revision K".
- **A study with a register source file** (since 2026-12-18): the header also has two source lines and, while the
  source is read, "Check the source now" for uploaders and owners; with a ticked build, a closed Nextstrain box
  follows the overview (see "Updating a study from a file link").
- **When the saved results page cannot be rebuilt** by this version of the application, the header does not say a
  detailed analysis is shown or up to date. It says "Overview includes revision N; the saved results page of the
  detailed analysis of revision K could not be rebuilt by this version of the application (its retained reports
  remain available)." Uploaders and owners get "Run detailed analysis for revision N", which rebuilds it. A viewer
  reads "The detailed analyses are not shown: an uploader or owner of the study can run the detailed analysis of
  revision N to show them." when the study is newer than its last analysis, and "… can run the detailed analysis
  again to rebuild them." otherwise. On such a page the provenance block under "Data and methods"
  reads "Analysis run: No detailed analysis shown on this page", and its Scope line does not say that detailed
  sections use the analysis of an earlier revision. When the overview is newer than the last analysis, the
  next-step sentence for uploaders and owners reads "The detailed analyses are not shown: running the detailed
  analysis for revision N shows them." (otherwise "… again rebuilds them.").
- **Filters** (collection dates, site, source system, typing context) apply to the overview only. Filtered
  exports are built on demand and labeled "Filtered view"; the retained report of the whole revision stays
  linked. A site or typing context in the address written in another letter case or spacing selects the
  revision's own (since 2026-12-04); the source system must be written exactly. Details:
  `docs/SURVEILLANCE_OVERVIEW.md`.
- **Label spellings** (since 2026-12-04): a change of counting rules that the user decided on 2026-12-04
  ("Standardize texts since that can improve operations and understanding"; labels merged with a note, IDs only
  flagged; narrowed the same day so that a genotype keeps its meaning, `.claude/specs/standardize/AMENDMENT_1.md`).
  Site, typing scheme, typing version and QC rule labels that differ only in letter case or spaces are counted as
  one label in the overview ("Site A" and "site  a" are one site; "Site-A" stays another), with a note naming the
  spellings (the overview CSV lists every one, rows `label_spelling`). A genotype is counted exactly as written:
  "Genotype A" and "genotype  a" are two genotypes, named in the same note and in the overview CSV (rows
  `label_lookalike`) so that the register can be corrected. Every stored value stays as written. IDs are never merged (see "Identity rules"). Details and limits: `docs/SURVEILLANCE_OVERVIEW.md`,
  "Label spellings". A retained report made before this rule is no longer the page's
  export: the page builds its exports now and says the retained report "was made before label spellings that
  differ only in letter case or spaces were counted together and is under History and reports". A saved results
  page of an analysis made before the rule says under its heading that its files keep the counting of their time.
- **Add or update a batch** (uploaders and owners): source system, batch key, source snapshot date, import mode
  ("Update" or "Full snapshot"; the hint under the field says "Update: only new or changed records. Full
  snapshot: every record the source holds now. In both modes a missing row never deletes a specimen."), the
  register, and scientific files (a general box plus one field per role). For scientific files: what they are
  ("New data", "Correction", or "Replacement or withdrawal", explained in the hint), a note, the earlier files to
  replace, and the reference declaration. An optional "Specimen ID corrections" text area takes explicit
  corrections of a specimen ID (see "Identity rules"). The form states its limits: 20 files and 10 MB per batch.
  Every file picker also offers gzip files (`.gz`, `.gzip`).
- **Preview** of the batch: register rows new / changed (old → new) / unchanged / conflicts / problems / absent
  from a snapshot; the column mapping of the register; scientific units new / corrected / retired / withdrawn;
  "The detailed analysis would currently refuse these inputs: …" when the would-be inputs fail the review (a
  warning, not a block); and, in an always-visible block "Look-alike IDs (not merged; this does not stop the
  import)", IDs that differ only in letter case or spaces (within the file, against specimens of the same source
  already in the study, and representative IDs that match a sequence record only when letter case is ignored, in
  either direction, also for a batch of sequences without a register, and a representative ID that looks like the
  representative of another specimen of the study). A specimen whose representative the batch removes with `CLEAR`
  is not warned about that representative. These warnings never block, and they stay on the batch page.
  The preview does not list label spellings that will be counted together, nor look-alike genotype names; the
  study's overview names both once the batch is committed. Then **Commit** or **Discard**, or "Stage these files again as …" to change the mode
  without uploading again. A batch with a file that could not be read when it was staged (for example a damaged
  `.gz` file) offers neither "Stage these files again" nor the column-mapping form; the page says "<file> could
  not be read when this batch was staged, so it was not kept with the batch. Upload it again in a new batch, with
  the other files of this batch."
- **Run detailed analysis** (uploaders and owners) for the current revision. A study without scientific files has
  no run button; its note under the overview says what the overview covers and which files enable the analysis.
  An unexpected error while the inputs of a revision are put together is recorded as a failed run ("The inputs of
  revision N could not be put together (<error>). Nothing was analyzed; please report this message."), not shown
  as a server error page. The run's own overview files (`surveillance_overview.csv` and `.png`, the overview in
  `analysis_summary.json`, the full PDF report, and the workbook's "Surveillance overview" sheet) are the study's
  overview: pooled specimens linked with their source system in view, and one analysis time (the run's finish
  time). In a study marked as simulated, `provenance.csv` (and the workbook's Provenance sheet) starts with the
  row "Data source | Simulated records | Simulated study records (not real surveillance data)".
- **Download names of simulated records.** Every result file downloaded from a study labeled as simulated is
  saved as `SIMULATED_<name>`: the on-demand overview exports (CSV, PNG, PDF, also filtered views), the retained
  result and report files, the files behind the `/results/…` links of its runs, and the PNG, SVG, and CSV saved
  from the interactive charts of its results page. Only the download name changes; the stored file names, links,
  and file contents stay as they are. The uploaded input files of a batch keep their own names. When a study is
  labeled simulated after a run, its files get the prefix at once, also through `/results/…` links that are
  already open. The PNG, SVG, and CSV saved from an interactive chart take the prefix only after the page is
  loaded again (the chart reads the label from a mark written into the page when it was built).
- **History and reports:** every batch, every analysis (status, revision, code version, error, failed optional
  steps), "Inputs used" of each run, the retained reports, per-specimen history, members, archiving, and the
  retention note. On an archived study the member form is replaced by "The study is archived, so its members can
  no longer be changed."
- **Study settings** (owners only): declared context, Nextstrain connection, register source file (since
  2026-12-18; see "Updating a study from a file link"), simulated-records label, retention period, and the history
  of every change.
- **Retained report** pages show the frozen overview of their revision, whether it is still current or
  superseded, the provenance block, and the CSV, PNG, and PDF (after a detailed analysis also the full PDF
  report, workbook, and summary JSON).

## Keeping a one-off analysis in a saved study

Added on 2026-12-17 (account group C), a later change on this branch after commit `add09ce`; committed as `ad76a72`
and pushed on December 18, 2026, and in the code that the hosted staging site runs since then. Saved studies stay
switched off on the hosted site, so nothing of this section is offered there. Code: `studies/keep.py`, `app.py`
(`settle_uploads`, `kept_upload`, the expiry timer), `study_views.py` (`keep`), `templates/_keep_in_study.html`,
`templates/studies/keep.html`.

- **Who sees the box.** Only while saved studies are on, and only under the overview of a one-off results page
  (never on a study page). A member who was signed in when uploading the files and is signed in when the run
  ends reads "Copy the files of this analysis into a saved study. Possible for at most 30 minutes after the
  upload." and the link **Keep this in my studies** (for the simulated example also "They stay marked as
  simulated."). Instead, one line says why the analysis cannot be kept: to a visitor ("This analysis is not kept.
  Invited members can keep an analysis in their saved studies: sign in first, then start again."), to a member
  who did not upload these files while signed in to this account, after the publication review, and when the
  files were removed during the run. A signed-out re-run of files a member is keeping shows no line about
  keeping: their owner can still keep them after signing in again.
- **The keep page** (`/studies/keep/<name>`). The name (`one-off-YYYYMMDD-HHMMSS-` and 8 hexadecimal characters)
  is made at the first kept run of the files and is also the batch key of the copy. It is not a secret: only the
  account that uploaded the files can open the page; anyone else gets the same page as for a name that does not
  exist ("The files of this analysis are not here to copy. …"). The page lists the time of the newest run of
  these files, the files to copy with their roles, and the files not used in the analysis (not copied). Fields:
  "Keep in" ("A new study", or a study in which the member is uploader or owner and which is not archived), the
  name of a new study, the source system, and the source snapshot date (filled in from the register's
  `Snapshot_Date`). A register with several snapshot dates is refused: split it by `Snapshot_Date` and use "Add or
  update a batch".
- **What is stored when.** "Copy into the study and show the preview" stores the files with the study at once,
  as one staged import batch (channel `one-off`), and deletes the uploaded set from the temporary folder. The
  member lands on the existing batch preview; the records are added only when they press Commit. Discarding the
  batch does not delete the stored files (only the server administrator can), and every member of the study can
  open them. The page says both before the copy. The study then shows its own overview and runs its own detailed
  analysis with its existing button.
- **What is not copied.** The results page, its figures and its download links. The study reads the files again:
  it uses the file types and the register columns chosen on the review page (a column choice only when it decides
  something; otherwise the mapping the study last confirmed), but not the other choices of the review page, and it
  uses the default settings, so its numbers can differ from the one-off page.
- **Simulated files** (for example "See an example dashboard (simulated data)") go only into a new study, which is
  marked as simulated, or into a study already marked so. The mark comes from the uploaded set, never from the
  form. The badge "Simulated records" now also stands after the study name on the batch, History, specimen and
  "Add or update a batch" pages of a simulated study.
- **Refusals create nothing.** Every check (role, archived study, simulated files, name, source system, a near
  twin of a source system already in the study, snapshot date) comes before a study is made. If storing the files
  still fails, a new study made for them is removed again, but only while it holds no import batch. One copy runs
  at a time: a second press at the same moment is answered at once with "The server is copying files into a study
  just now, perhaps these. Try again in a minute …", and a later open of the same link goes to the batch ("These
  files were already copied into …").
- **How long uploads stay.** A visitor's uploads are deleted when the analysis runs, as before. A member's own set
  stays after their run that gives results, for the rest of its 30 minutes, until it is copied, or until their
  newer kept analysis of other files replaces it (one kept set per member). A re-run, "Back to upload" or the
  publication review never removes a kept set. When the 6 upload places are full, kept sets are removed first. A
  timer now deletes every upload set at most about 30 minutes after the upload, also when nobody visits the site,
  while the server runs; before, an expired set stayed on disk until the next upload.
- **Changed sentences.** While saved studies are on, every reader, a visitor too, now reads "The file review can
  no longer be shown. Select the files again below to return to it." after "Back to file review", and the
  files-gone text ends "uploads are kept for at most 30 minutes. Please upload them again." without "and never
  after an analysis": a signed-out reader can be the owner of files that are still kept. With saved studies off,
  as on the hosted site, the old sentences stay. `tests/test_ui_navigation.py` was changed for this (one test).
  A member's own review page says that after the analysis the results page can offer to copy the files, and that
  for this they can stay on the server for the rest of the 30 minutes. While the files stay, the results page's
  "Data handling" says "The uploaded files are still on the server; they are deleted at most 30 minutes after the
  upload."
- **Started with `python app.py`.** The running module is now also registered as `app`. Without this, keeping
  did not work when the app was started this way (found by the security check), and the result links of a
  study's detailed analysis answered 404 (an older fault, repaired with it). `gunicorn app:app` (the Docker
  image) was not affected.
- **Not changed:** every calculation, threshold, validation and metadata rule; the upload limits, the 30 minutes
  and the 6 upload sets; the result store; CSP, CSRF, escaping and role checks; the surveillance overview block.
  No package, setting, migration or CSS rule; `frontend/` was not rebuilt.

Keeping a one-off analysis in a saved study was tested locally with the Flask test client, with HTTP requests to
the application running on 127.0.0.1 and with headless Chrome against it, each time with a temporary SQLite
database and a local files folder, with the simulated example files, invented test files and password accounts. It
is not configured or observed on the hosted site, where saved studies stay switched off; PostgreSQL was not used in
these tests.

## Updating a study from a file link

Added on December 17 and 18, 2026 (account group D), a later change on this branch after commit `add09ce`;
committed as `8e7173d` and pushed on December 18, 2026, and in the code that the hosted staging site runs since
then. Saved studies stay switched off on the hosted site, so nothing of this section is offered there. Code:
`studies/fetch.py` (the reader), `studies/sources.py` (the saved source and one check),
`studies/nextstrain_build.py` (the build), `study_views.py` (`check_source`, `save_source`, `save_nextstrain`),
`manage_studies.py` (`fetch-source`), `templates/_nextstrain_build.html`.

No schedule is configured. Nothing was tried with a real laboratory file.

- **What an owner saves.** In Study settings, the section "Register source file": the https address of the register
  that the laboratory keeps up to date, the source system name, and the import mode ("Update" or "Full snapshot").
  The file must open for anyone who has the address: the server sends no password, cookie or sign-in. Leaving the
  address blank removes the source; data already imported from it stay in the study. A link that opens without a
  password often carries a token in its path or query: treat the address as a secret. It is stored as written in
  the database and in every backup (see "Storage" and the limits); only an owner sees it on a page.
- **When it is read.** Only when a member who may import (uploader or owner) presses "Check the source now" on the
  study page, or when `python manage_studies.py fetch-source (STUDY_ID | --all) [--analyze]` is run on the server.
  The button is shown only while a source of the study is in use (saved or ticked by a member who is still an
  active owner, study not archived): the register's file link, or a ticked Nextstrain build once the study has a
  revision. A study with a ticked build and no register address reads the build alone. The study header names the
  register's host, when it was last checked, by whom (or "by the fetch command") and with what result, the last
  check that changed the study (time and revision), and either when the file is read or why it is not read now; a
  problem of the last check is said under these lines.
- **What the reader accepts** (`studies/fetch.py`). https only, on the standard port, and a public host name (no IP
  numbers, no `localhost`). The name is looked up once; every answer must be a public address, and the connection
  goes to a checked address, so a second answer cannot move it. The certificate is checked against the host name.
  At most 3 redirects, each checked again by the same rules. At most 10 MB, and 60 seconds for the whole read
  (connection, handshake, headers and file); the import that follows is not part of this limit. No password, cookie
  or sign-in is sent, and no compressed transfer (an HTTP Content-Encoding) is accepted; a .gz file is unpacked
  with the upload limit. A web page instead of a file and a file cut off before its end are refused. A refusal
  names hosts only, never the address. `SOURCE_ALLOWED_HOSTS`, when set, allows only those hosts, and the host a
  link redirects to must be on the list too.
- **What a check does.** A changed file is imported like a batch made by hand, with the same checks but without a
  preview: channel `feed`, batch key `feed-YYYYMMDD-HHMMSS-` and 8 random hexadecimal characters. It is listed
  under History, and its batch page says "Read from" with the host and who started the check. The same file as the
  last accepted one imports nothing. A changed file whose records are all in the study already still leaves one
  "no-op" batch and a stored copy of the file. A file that is refused leaves the study unchanged and the page says
  why; a file that the import checks refuse also leaves its refused batch under History. A new revision updates the
  overview; the detailed analysis runs only by its button, or by `--analyze`.
- **Rules of the feed only** (uploads by hand keep their rules). The register needs a `Snapshot_Date` column with
  the same date in every row, not later than tomorrow (UTC), and it may have at most 20,000 rows. Further files: a
  record that was taken out of use by hand does not come back (the file is refused; the exact name counts, and the
  same name in another letter case is another record, as everywhere in a study); a pooled variant file must name
  its sample; and together they may hold at most 50,000 rows or records in one check, counted from the bytes before
  anything is staged: the line breaks of each text table are counted, so its heading line counts (a table of
  exactly 50,000 data rows that ends with a line break is refused).
- **The laboratory's file wins.** A value corrected only in this application, by a batch made by hand, is
  overwritten by the next changed file, or that file is refused when the hand-made batch has a later date. Correct
  the value in the laboratory's file.
- **Files for the detailed analysis** (optional). In the closed block "Files for the detailed analysis" of the
  source form: one https address per kind of scientific file, with the rules of the register address. They are read
  in the same check as the register, with one 10 MB limit and one 60-second limit for all files together, and
  imported with the register as one batch; if one file cannot be read, nothing is imported. Removing the register
  address removes them too.
- **Who sees the address, and who keeps the source.** Only the owner's settings form shows the whole address. Every
  other page, the change history, the printed settings summary and the command show the host only; the change
  history also keeps 8 characters of the address's checksum. The source is read only while the member who saved it
  is an active owner of the study; another owner can save it again to take it over. An archived study is not read
  (no button; the page refuses; the command says "skipped"). One check at a time: a second press is told that the
  server is reading another source, and a check that stopped leaves a claim that runs out after 15 minutes.
- **Storage.** Table `study_sources` (migration `0005_study_sources`), one row per study and kind (`register`,
  `nextstrain`), with the result of the last check. It is in the backup: the address is kept in the database and
  its backups. For SQLite the database is now opened with `PRAGMA secure_delete=ON`, and both engines hide
  statement parameters in error texts (`hide_parameters=True`).
- **The collaborator's Nextstrain build.** Nothing is fetched from the build until an owner ticks "Read the build's
  public file when this study's source is checked" in the Nextstrain connection; "Label to show (optional)" names
  one field of the build. Then the build's public file is read in the same check, after the register when the study
  has a register address, with its own 30 seconds; the command reads it in the same order. Limits: 10 MB, 500,000
  opening brackets, 20,000 samples. Kept: the build's update date, the name of each tip and, when an owner names a
  field of the build, its label as the build gives it. The build's sample dates are not read: builds store rounded
  decimal dates, which can be a day off. Shown: one closed box after the overview on the study page ("Nextstrain
  build updated DATE: k of this study's n usable genomes are in it"), with at most 50 rows. It is not printed and
  is in no export, report or calculation. Names are compared exactly, letter case included and without trimming,
  with `Representative_Sequence_ID` of the usable genomes of the whole newest revision; date and site filters do
  not change the box. The labels are as given by the build: they are not this study's typing, not a lineage
  assignment by this application, and are never counted. Nothing is sent to the build.
- **Sentences that change with the tick.** With the tick, and only then, the overview's link text, the overview CSV
  label and the Nextstrain entry in the provenance of a detailed analysis say that the public file is read. They
  follow the recorded tick, not the state: while the study is archived, or while the member who ticked is no longer
  an active owner, they still say so, and the box says that the build is not read now. Ticking is a change of the
  settings, so an earlier retained report is then called older than the settings. Without the tick the study's
  pages and files keep their earlier wording (compared apart from times, tokens, result numbers and file checksums;
  only the owner's settings page has the new fields).
- **The command.** It prints one line per study source and build, then a total that also counts the builds read and
  not read. Its exit status is 1 for any problem, among them a build that was not read. A letter the console cannot
  print is written as `\uXXXX`. `--analyze` then runs the detailed analysis of the newest revision of each study
  whose register source was checked, when the study has scientific files, no analysis was ever tried on that
  revision, and no other analysis is running. An error of one study does not stop the next. To check at set times,
  the computer that holds the study database would have to run this command (`python manage_studies.py fetch-source
  --all`) from its own task scheduler; the design (`.claude/specs/accounts/design_D_updating.md`, a local record
  that is not in git) gives the steps for the Windows Task Scheduler and a cron line, as instructions that were not
  run. A host's separate cron service cannot reach the study disk.
- **The one real read.** Once, on 2026-12-18 (UTC), a checker read the public dataset https://nextstrain.org/zika
  with the reader as built: 1,032,749 bytes in 11.86 s; updated 2026-11-15; 1,045 samples. That build has no field
  `clade_membership` (it has gt, num_date, author, country, region, div, strain, url), and its names are
  accessions. So the label field depends on the build, and a genome is found only when the study's
  `Representative_Sequence_ID` is the build's own tip name. This was a public example dataset, not the
  collaborator's build (its address is not configured), and no study data were sent.
- **First real use.** The owner supplies the register's link (readable without a password, one `Snapshot_Date`),
  and for the box the dataset address and the label field. Press the button once and read that batch under History.
- **Not changed:** `app.py` (so the Content-Security-Policy), the one-off analysis, every calculation, threshold
  and validation rule of uploads by hand, `templates/_surveillance_overview.html`, `static/`, `frontend/src` (no
  frontend build), `literature/`, `requirements.txt`, `Dockerfile`. No new package. Two small changes in shared
  code: `genomics/surveillance_overview.py` (`address_issue` takes an optional `limit`; nothing else) and
  `studies/db.py` (above); `templates/index.html` has two lines that include the box on a study's page.

Limits and what was not verified: the bullet "Updating a study from a file link" under "Not done or not
verified" below.

Updating a study from a file link was tested locally with the Flask test client, with the reader given its answers
by a stand-in (a scripted host on a socket pair, or a replaced fetch), and by independent checkers with an https
server on 127.0.0.1 with a test certificate and with headless Chrome against the application on 127.0.0.1, each
time with a temporary SQLite database and a local files folder, invented register and scientific files, a labeled
synthetic Nextstrain build and password accounts. No test contacts a public address. It is not configured or
observed on the hosted site, where saved studies stay switched off; PostgreSQL was not used in these tests.

## Import rules (`studies/ingest.py`: one service for the web form, the command line, a kept one-off analysis and a study's file link)

| Situation | Result |
|---|---|
| Same study + source + batch key + same content again | No-op (nothing changes) |
| Same batch key, different content | Conflict: stage it as a new correction batch with its own key |
| Same content under a new key | No-op ("every record matches the study already") |
| Known specimen changes (for example pending → sequenced) | The specimen is updated and a new version kept; never a second specimen |
| A second library or sequence for a specimen | A sequence record; never a new specimen |
| Rows missing from a later batch (update or snapshot mode) | Nothing is deleted. Snapshot mode reports how many are absent. |
| Blank cell | Keeps the established value |
| `CLEAR` in a cell | Clears that value on purpose (status fields become "unknown"); recorded in the version's `cleared` list |
| Batch snapshot older than a specimen's newest snapshot, and it would change that specimen | Refused, listing the conflicts |
| Invalid register (values, dates, duplicates, required columns) | Refused at preview; nothing imported. Delta problems name the row and column. |
| Gzip-compressed file (`.gz`, `.gzip`, or gzip content) | Decompressed with the one-off upload's helper; stored and shown under its name without `.gz`; the same content compressed or not is the same batch. An unreadable gzip file rejects the batch, naming it. |
| A register with column headings but no rows | Not committed (the command line exits with status 1). Sent alone: "Nothing was imported." and "<file> has column headings but no rows, so it holds no specimen records to import." Sent beside other files, the problem adds "Stage the batch again without <file>, or with its rows." |
| Commit pressed on a batch of a study archived after the preview | Refused with the archived sentence (see "Archiving"); the batch stays staged |
| A batch staged before unit indexes existed (schema 0001) | At commit today's file checks run (for example repeated sequence IDs); a problem refuses it with "Not imported: <file>: <problem>." |

**Gzip limit, as the code applies it.** The 60 MB limit (60 × 1024 × 1024 bytes) is one decompression budget for
all gzip files of one batch, not a limit per file. The gzip files are decompressed in the order of the batch, and
each one may use only what the earlier ones left; uncompressed files of the batch do not count against it. A file
that would go past the budget is refused with "<file> expands to more than N MB when decompressed (the limit
applies to all gzip files of one batch together); split the files over several batches.", where N is what was
left, and the batch is not imported. When that gzip file is the batch's only upload, this is the only reason given
(no "Add a surveillance sample register or scientific files to import." before it). This holds for the web form
and the command line. The web form also limits one batch to 10 MB as uploaded and 20 files; the
command line has neither of these two limits. (The one-off upload page uses one 60 MB budget per upload too, but
there every file of the upload, compressed or not, counts against it, and its message is unchanged: it ends
"(the limit applies to all files in one upload)" and points to the command-line analysis for large files.)

**Commits.** A commit is one database transaction. It takes the study's lock (SQLite: `BEGIN IMMEDIATE`;
PostgreSQL: a row update on the study, not tested), then plans the batch again against the state as it is now. If
the effect differs from the preview, nothing is applied ("The study changed after this preview (revision A → B)").
Uniqueness constraints back this up for batch keys, specimens, revision numbers, and representative sequences.
Uploaded files are written to the artifact folder and re-read against their checksums before the batch is marked
committed. A concurrent duplicate ends as `failed` or `no-op`, never as double counts (tested: three threads
committing the same batch at once on SQLite). Every commit freezes exactly one overview report of the new revision,
from the web form and the command line alike. **Not tested:** two different batches imported into one study at the
same time from two sessions. SQLite lets one writer in at a time, so such commits run one after the other; on
PostgreSQL this is untested.

## Register column mapping in a batch

- A file in the register field (command line: `--role register=FILE`) is the register whatever its headers.
  Without it, a table is taken for the register only when it has the standard `Specimen_ID` and `Sample_Kind`
  headers.
- Columns are matched by name, then by documented alias, then by the choices for the batch. The preview shows
  each field, the column it is read from and how it was matched, and the unused columns. An unmapped required
  field blocks the batch with "Choose the column for …" and one select per field; **Apply mapping** stages a new
  batch from the stored bytes. Pressing it with every select left blank keeps the batch's earlier choices (or the
  mapping proposed for the source system); it does not clear them.
- When a source system's newest register batch read columns under other headers (Apply mapping, `--map`, or a
  documented alias), the study's provenance block names them: "Register columns: SOURCE: Field from 'header'; …",
  on the study page (Data and methods), on retained report pages, and in the overview CSV and compact PDF.
- The mapping a batch was previewed with is stored on the batch and used again at its commit.
- A committed register saves its mapping for its source system. The next batch of that source gets it as a
  proposal, labeled as such in the preview; committing confirms it. Another source never gets it.
- Command line: `--map FIELD=HEADER` (repeatable); the command prints which columns it read.

## Scientific-file corrections

A committed file is never changed or deleted. Each is read as **units**, each with a content checksum:

| Role | Unit | Unit key |
|---|---|---|
| Sequences (FASTA) | one sequence record | the record ID without one trailing `.digits` version, as the analysis matches it to metadata |
| Individual-sequence metadata | one row | the same ID, from the ID column |
| Pooled-sample metadata | one row | Sample_ID |
| Pooled variant table, plain long table | one library (all its rows) | library ID |
| Pooled variant VCF, iVar without a sample column, workbook, wide or count layouts | the whole file | the file's checksum (its library IDs are listed) |
| Per-position depth or counts | one library on one reference | `Sample_ID|Reference_ID` |
| Reference | the reference | Reference_ID + sequence checksum |
| Annotation, variant profiles, masked sites | the whole file | one active file per study |

A batch says what its scientific files are:
- **New data** (`add`): the same unit again changes nothing. The same ID with different content is a conflict
  that names the file, batch, and revision holding the active version, with the ways out (stage as a correction,
  or rename a different record that shares the ID).
- **Correction** (`correct`, note required): every unit must correspond to an active unit of the same role and
  key; it supersedes every earlier holder of that key. A unit that corresponds to nothing is a conflict ("these
  are new records, not corrections"). Other units of the earlier files stay active. A whole-file unit cannot be
  partly corrected; the preview says to replace that file.
- **Replacement** (`replace`, note required): the user selects earlier files from the study's active files; they
  are retired as a whole and the uploads are new data against what remains. Selecting files and uploading none is
  a declared withdrawal (for example a contaminated library). Files are never matched by name.
- A correction or replacement whose source snapshot is older than that of the batch holding the active unit is a
  conflict.
- One pooled library in two variant files of the same batch, when at least one of the files can only be used
  whole (for example a VCF beside a per-library table), is refused at staging: "Pooled library X is in two variant
  files of this batch, A and B, and at least one of them can only be used whole. Stage only one of the two files."
  (web form and command line).
- A register-only batch (no scientific files and no replacement) commits even when an earlier retained scientific
  file cannot be read back, also when it corrects the ID of an individual specimen (such a correction does not
  read the scientific files); a batch that brings or replaces scientific files, or that corrects the ID of a
  pooled specimen of its source system, is refused in that case.

**Reference rule.** The same Reference_ID and sequence in other bytes is a repeat. The same sequence under
another ID is a relabel (refused as new data; accepted as a correction; coordinate files stay active). A different
sequence is refused as new data. As a correction it needs a declaration:
- `retire`: every active variant, depth, annotation, profile, and masked-site file not in the batch is retired
  ("called against the earlier reference"); sequences and their metadata stay. The variant, depth, annotation,
  profile, and masked-site files of the same correction batch are taken as new data called against the new
  reference;
- `keep`: the earlier reference file was the wrong file, and the existing coordinate files were called against
  the new one; they stay active, and the analysis's own reference checks still apply.

A reference correction replaces every active reference of the study, not only the first (a study upgraded from
data that held two references is fixed by one correction batch). The preview lists every reference file it
replaces, and the batch page's "Retired with the earlier reference …" line and the History's reference
declaration ("A, B → C") name every earlier reference. The History's input lists, the retained report page,
and the results page's input list give each retired file the reason "called against the earlier reference
EARLIER" (for a correction that keeps one reference, each file gets its own reason, see below).

A correction batch that sends again one of several active references (same ID and sequence) keeps that one and
settles the others as above: the preview asks for the declaration ("Say what happens to the files called against
the earlier reference: …"), and with `retire` every active variant, depth, annotation, profile, and masked-site
file that cannot be shown to hold only positions on the kept reference is retired as a whole: a file called
against another reference, a file that also holds rows on another reference, and a file that records no
reference name (for example a table without a reference column). A file whose recorded reference names are
all the kept one stays active. So does, without a message, a file that names a reference that is neither the kept
one nor an earlier active one (for example the earlier name in lower case or with a `.1` suffix); the analysis's
own reference checks then apply to it (known limit in `docs/SURVEILLANCE_CAPABILITIES.md`). Variant and depth files record the reference names they state, an annotation the
sequence names it holds, and a variant profile table or masked-site list the names in its Reference_ID column
(so the kept reference's own profiles and masked sites stay active; such a file without that column is retired
with "records no reference name"). The preview note gives the count and the advice: "New reference KEPT (was
EARLIER): N earlier file(s) that cannot be shown to hold only positions on KEPT are retired (listed below). Send
a file again with only those rows to keep using it. Sequences and their metadata stay." The list under it, on
the preview and on the committed batch page, names each file once with its reason: "Retired with the earlier
reference EARLIER: FILE (ROLE, batch B, revision R: REASON); … Their files stay in the study's history and
earlier analyses keep using them.", where REASON is "records no reference name", "also holds rows on EARLIER",
or "called against EARLIER". The same reason is recorded with the retired file, so the History's input lists, the
retained report page, and the results page's input list of a later analysis say "retired with the earlier
reference EARLIER: records no reference name", "retired with the earlier reference EARLIER: also holds rows on
EARLIER", or, for a file really called against the earlier reference, "called against the earlier reference
EARLIER". Records written before this change keep their earlier text ("called against the earlier reference
EARLIER" for every such file). When the new reference is not one of the active ones, the note keeps its earlier
wording ("New reference NEW (was EARLIER): N earlier file(s) with positions on the earlier reference are retired.
Sequences and their metadata stay."), the list gives no reasons, and every retired file is recorded as "called
against the earlier reference EARLIER". With `keep`, every file stays active.

**Depth tables after a relabel.** The depth rows of a library stay keyed by the reference name they were imported
under. After a relabel, a depth table under the new reference name is refused both as a correction and as new
data: the message names the libraries, the reference name they are active under, and the earlier depth file. It
says the rows "are not a correction of them" (correction) or "would hold the same libraries twice" (new data), and
tells the user to replace that file (a replacement batch with it selected and the new table uploaded).

Old coordinates are never relabeled silently. The reference cannot be withdrawn while coordinate files are active.
To analyze two references side by side, use two studies.

**Inputs manifest.** Each detailed analysis assembles the active units of its revision (one FASTA of active
records; active rows of the metadata and depth tables; variant tables without superseded libraries; the active
whole files) and stores a manifest: revision, an inputs digest over the active units, the active reference, per
file the units used and excluded with the reason and the deciding batch, the reference declarations, the
settings, and the code version. History and report pages show it as "Inputs used"; `manage_studies.py inputs`
prints it. An earlier revision always resolves to the same manifest, and its report files stay byte-identical
after later corrections (tested). A re-run of a revision reuses that revision's stored settings.

**Unsupported, said on the preview:** partly correcting a whole-file unit; differing column sets between two
metadata or depth files (use the same columns, or replace the earlier file); two references in one study; a
correction that names no existing record.

## Identity rules

- A specimen is (study, source system, Specimen_ID). IDs are text, only trimmed; leading zeros are kept.
- A source-system name that differs from an existing one only by letter case or spaces is refused, naming the
  existing spelling. The form offers the study's source systems. This refusal keeps its own, stricter key (every
  space removed, so "DEMO- LIMS" is refused too); it is not the label rule of 2026-12-04, and source names are
  never merged when counting.
- Without an explicit instruction, a new external specimen ID is always a new specimen: an ID change is never
  guessed, and two registered specimens are never merged. The only way to change a specimen's ID is the explicit
  correction below. Since 2026-12-04 the preview (and the command-line message, which has no preview) warns when
  an ID that the batch adds, also the new ID of a correction, differs only in letter case or spaces from a
  specimen of the same source already in the study: "They are counted as separate specimens and are never
  merged, also after a commit." If they are one specimen, write the ID as it is registered before committing, or,
  when the registered ID is the mistyped one, stage the batch with the correction `REGISTERED_ID -> NEW_ID`. IDs of
  another source system are not compared (the same ID in two sources is two specimens).
- A batch that only re-spells a label (for example "Site A" as "site a", or "Genotype A" as "genotype a") changes
  a stored value: the specimen is listed as changed and gets a new version, and an older snapshot cannot make that
  change. The overview counts two spellings of a site, typing scheme, typing version or QC rule as one label; a
  re-spelled genotype is counted as written, apart from rows still written the old way, and while such rows remain
  in the same scheme and version both spellings are named in the overview's note ("… are counted as separate genotypes. If they are one genotype, correct the
  register.").
- Two rows of one specimen in one batch that disagree, also only in the spelling of a label, are refused, as in a
  one-off register. A study batch also needs this because a `CLEAR` cell is applied by the row that is kept: the
  outcome must never depend on which spelling comes first.
- The same Specimen_ID from two source systems is two specimens. Where an ID repeats across sources it is shown as
  `ID (source)` on the page, in History search, on the specimen page, and in the CSV; the overview lists the IDs
  used by several sources.
- Sequence record IDs and pooled library IDs are study-wide. A sequence ID already imported from another source
  is a repeat when its content is identical (said in the preview) and a conflict naming that source otherwise.
- A sequence record is keyed by its ID without one trailing `.digits` version (the rule the analysis uses to match
  FASTA records to metadata rows), so `SEQ.1` and `SEQ.2` in one file are refused as a repeated ID, and `SEQ.2`
  in a later correction batch corrects `SEQ.1`. The register links a specimen to its sequence by the exact record
  ID, version included; after such a correction the preview names both IDs ("Sequence record SEQ.2 replaces
  SEQ.1: the two IDs differ only in the version suffix …"; likewise for a sequence metadata row, and never for a
  whole file such as a masked-site list, an annotation, or variant profiles) and warns that
  specimens naming `SEQ.1` will show as not linked until the register names `SEQ.2`. Details:
  `docs/SURVEILLANCE_OVERVIEW.md` ("Linkage").
- One specimen per representative sequence ID in a study. The preview computes the owner of each representative
  ID after the batch (a transfer or a swap inside one batch commits) and refuses two owners. A representative ID
  that names a superseded or never-imported sequence is listed as unlinked with its reason.
- Pooled libraries are never specimens. A `Specimen_ID` in a pooled file links a library to the pooled specimen
  with that ID in the importing source system; if none there, to the only one in the study; if several, it is
  not linked and is named as ambiguous on the page and in the CSV. When a detailed analysis recorded no library or
  source for the pooled files of a pooled specimen ID that several sources registered, the overview counts every
  pooled specimen behind that ID as not linked, so registered = linked + not linked ("Not linked: the 2 pooled
  specimens with the ID X (A, B), for which this run recorded no library or source."), and does not count them as
  pooled libraries or as ambiguous libraries. In such a run, a Specimen_ID of the pooled files that is not a pooled
  specimen of the study is reported as "The pooled files name N Specimen_ID(s) that are not pooled specimens of
  this study." and is not counted as a library. When such a run links nothing, the link note reads "(0 specimen(s)
  of the revision; this run did not record its library IDs)" instead of counting 0 libraries. (In a run that
  recorded a real library and also holds such placeholder entries, the note can use this clause although a
  library was recorded; the counts are right.) A new detailed analysis records, with its specimen and the source
  system that imported the file, each library that names a Specimen_ID in a pooled variant table split by its
  sample column (a standard table, or an iVar table with a column named exactly `Specimen_ID`) or in a row of a
  pooled metadata table. A
  pooled variant table kept whole (for example an iVar table without a sample column) has no such entry: its
  Specimen_IDs are linked by the ID alone, so the placeholder entries and the clause above can still occur.

### Explicit correction of a specimen ID

When a source corrects a mistyped Specimen_ID, a batch can say so explicitly. The specimen then keeps its internal
identity and its history and takes the new ID.

- **Instruction.** Web: the batch form's optional "Specimen ID corrections" text area, one correction per line as
  `OLD_ID -> NEW_ID`. Command line: `import-batch … --relabel OLD_ID NEW_ID` (repeatable; two separate arguments,
  so any ID text works). A form line without the arrow is a problem that names it ("Specimen ID correction line
  “…” is not of the form OLD_ID -> NEW_ID."). An empty earlier or new ID (a form line with one side of the arrow
  empty, or `--relabel OLD ""` / `--relabel "" NEW`) gives "Specimen ID correction: both IDs are required (OLD_ID
  -> NEW_ID)." The form field holds at most 20,000 characters; a longer field is never cut: the preview gives
  "Specimen ID corrections: at most 20,000 characters in one batch; split the corrections over several batches."
  and none of the field is used.
- **Conditions.** Each failure is listed in the preview (the command line prints it), and nothing is imported:
  the batch has a register, and the row of NEW_ID is in it; OLD_ID is a specimen of this study and this source
  system; NEW_ID is not already one ("Two registered specimens are never merged; nothing was changed."); OLD_ID is
  not itself a row of the same register; the two IDs differ; no ID appears in two corrections of one batch. The
  existing rules still apply to the row: Sample_Kind cannot change, and an older snapshot cannot overwrite newer
  data. The same ID in another source system is a different specimen and is not touched. Roles, the CSRF check,
  and the archived-study refusal are the same as for any batch.
- **Repeating an applied correction.** When OLD_ID is no longer a specimen because a committed batch of this
  source already corrected it to NEW_ID, a new batch with the same correction is refused with "Specimen ID
  correction OLD -> NEW: OLD was already corrected to NEW in revision N; leave out the correction." (nothing is
  written). The same committed batch sent again under its own key is a no-op, as for any batch.
- **Pooled specimens: the pooled files must agree.** A pooled library links to its specimen only by the
  Specimen_ID text in the pooled file. A correction OLD -> NEW of a pooled specimen is therefore refused, in the
  preview and again at commit (nothing is written), while a pooled library would still name OLD after the batch:
  "Specimen ID correction OLD -> NEW: pooled library L in FILE still names OLD. Send the corrected pooled file in
  this batch (as a correction or a replacement) or withdraw it, so that the pooled data and the register name the
  same ID." (with several libraries: "pooled libraries L1, L2 in FILE still name OLD."). The check uses the study's
  scientific inputs as they would be after the batch: the active parts of the earlier files, minus what this batch
  corrects, replaces, or withdraws, plus this batch's own files. A library counts when its file was imported by
  the same source system, or by a source that has no pooled specimen OLD of its own (such a file would link to
  this specimen). So the way through is one batch with the register row of NEW_ID, the instruction, and the
  corrected pooled file (or a withdrawal of the old one, in this batch or an earlier one); the next detailed
  analysis then links the same libraries to NEW_ID. A pooled variant table kept whole (for example an iVar table
  without a sample column, whose library ID is its file name) that has a Specimen_ID column counts too: the
  message then names the file's library ID and file (for example "pooled library PL-0901-a in PL-0901-a.tsv still
  names PW-0901."). An iVar table split per library by its sample column counts the same way (for example "pooled
  library PL-0901-a in split_calls.tsv still names PW-0901."); after the accepted correction, a detailed analysis
  of the new revision links that library to NEW_ID within the source system that imported the file. The
  detailed analysis reads the specimen column of an iVar table only under the exact name `Specimen_ID`, and the
  check follows it: under another header (for example "specimen id") nothing is linked and a correction is not
  refused. A standard pooled variant table is read through the column detection, which accepts the recognized
  forms of the header. A batch that corrects the ID of a pooled specimen of its source system reads the study's
  retained scientific files at staging and at commit; if one cannot be read back, the batch is refused with the
  existing "A retained scientific file of this study could not be read back …" problem. A correction of an
  individual specimen's ID in a register-only batch does not read them, so an unreadable retained file does not
  hold it up.
- **Effect at commit** (in the batch's one transaction): the same specimen row takes NEW_ID, the row of NEW_ID is
  applied to it as an ordinary change, and the specimen gets one new version in that revision whose changed
  fields include the Specimen ID. The counts do not change. In snapshot mode OLD_ID is not counted as absent. The
  commit message (shown on the batch page and in the batch's line in History) says "1 specimen ID corrected: OLD
  -> NEW (same specimen, history kept)."; the specimen page says "Earlier ID: OLD, corrected in revision N." (one
  line per earlier ID, newest first). Representative sequence links stay, because they do not depend on the
  specimen ID (tested: the linked counts of a detailed analysis are the same before and after).
- **Batch page wording by batch state.** The preview shows the change as "Specimen ID: OLD → NEW" among the
  changed specimens. A staged batch without problems or conflicts says "Committing this batch gives specimen OLD
  the ID NEW (same specimen, history kept)." A staged batch with problems or conflicts, and a rejected, failed,
  discarded, or repeated (no-op) batch, says "Requested specimen ID correction(s): OLD -> NEW (not applied)." A
  committed batch shows only its commit message. The form's help adds that a pooled file that still names OLD_ID
  must be corrected or withdrawn in this batch or an earlier one.
- **Kept with the batch.** The corrections are part of the batch's identity: the same key and file without them
  is a reused key with different content (a conflict), and the same committed batch sent again changes nothing.
  "Stage these files again as …" and "Apply mapping" keep them. A study that changed between the preview and the
  commit (for example NEW_ID registered meanwhile) refuses the commit.
- **Earlier revisions keep the IDs they had.** The ID is stored on the specimen row, and the earlier ID is read
  back from the stored instructions of the committed batches: for an earlier revision, the corrections committed
  after it are undone, newest first, within their source system. So the overview of an earlier revision, its CSV,
  PDF, and figure, the reports frozen before the correction, and a re-run of an earlier revision
  (`manage_studies.py analyze ID --revision N`) name each specimen with the ID it had at that revision, and the
  pooled links of that revision stay as they were.
- **Analysis older than the correction.** When the newest detailed analysis is of revision K, the overview shows
  revision N > K, a specimen ID was corrected in a revision R with K < R ≤ N, and a pooled library of that
  analysis states the earlier or the new ID of that correction, pooled linkage from that analysis is not computed.
  The overview then gives no linked count (not a zero; the CSV row "Pooled specimens linked to the pooled
  analysis" reads "Not available") and says once, on the page and in the CSV and PDF: "Pooled linkage is not
  shown: a specimen ID was corrected in revision R, after the analyzed revision K. A detailed analysis of revision
  N links pooled libraries again." (The overview PNG figure leaves out the linked count but does not carry this
  sentence.) An overview-only report in this state says "Analysis run: none for revision N; analyzed counts use
  the detailed analysis of revision K (TIME); pooled linkage is not shown". An analysis at or after the
  correction, and an analysis whose libraries name neither ID, are linked as before. A correction made by another
  source system is not counted for a library whose own source system has its own pooled specimen with that ID at
  the shown revision (the library links inside its own source); a library with no recorded source, a library of
  the correcting source, and a library whose source has no pooled specimen with that ID still get the guard.
- **History search.** The History page's specimen search ("Specimen ID contains") also finds a specimen by an
  earlier ID; the result then reads "NEW (SOURCE), earlier ID OLD".
- Without the instruction, the same register row creates a new specimen (tested: the count rises by one).
- **Limits.** Pooled links are made by the ID text in the pooled files; no ID is translated, so a pooled file
  must name the new ID itself. The pooled check reads the Specimen_ID column that was recorded, when the file was
  staged, for each plain long pooled variant table, standard or iVar (split per library by its sample column, or
  kept whole when it has none), and each pooled metadata table. It does not read a VCF or a wide or count layout.
  For an iVar table it reads the column only under the exact name `Specimen_ID`, as the detailed analysis does;
  under another header nothing is linked and a correction is not refused. The refusal names
  the file by its name only, so when two source systems imported files of the same name it does not say which one
  is meant. A new detailed analysis is needed before pooled links are shown again after such a correction. Two registered specimens are never merged. After a chain that
  returns to an ID (A → B → C → A), the specimen page's "Earlier ID" lines also name the current ID (historically
  true). Every overview build reads the corrections of all committed batches of the study (one query; fine at
  class-project scale, not measured on large studies).

## Study settings (`/studies/<id>/settings`, owners only)

- **Declared context**, each value optional and shown as "not specified" when blank: pathogen or taxon, genome
  scope ("Whole genome", "Partial region", "Segmented genome"; the hint under the field explains partial region
  and segmented), region or segment, QC acceptance policy and its origin ("Imported with the register" or
  "Study's own QC pipeline"), typing scheme, version, and source, and "every specimen was received by the
  laboratory (per source contract)". The context relabels the overview cards (partial region, segmented, receipt
  by contract), places genomes that state no typing scheme, and is printed in every export. It is never guessed
  from the data. The declared typing scheme, version and QC policy are kept as typed and compared with the rows
  ignoring letter case and spaces (since 2026-12-04), so "testlab-scheme" names the context written
  "TESTLAB-SCHEME". The reference identity comes from the active reference file, not from this form.
- **Nextstrain connection:** dataset address (https with a host name and a path; `https://:443/x` is refused with
  "The dataset address must be a complete https:// address."), build label, build date, source revision, and
  optionally the list of genome IDs the build includes (pasted, or a one-column file; at most 20,000). The
  overview states how many usable genomes of the shown scope are in the list. Without the tick described next, it
  is a link plus a supplied list: nothing is sent or fetched, nothing is synchronized, there is no live feed. Since
  2026-12-18 one exception: when an owner ticks "Read the build's public file when this study's source is checked",
  that public file is read for one closed box on the study page (see "Updating a study from a file link"); nothing
  is sent to the build. The change history keeps the list's
  count and a checksum. An address with a user name or password before the host is refused ("Not saved. The
  dataset address contains a user name or password. …"); the field's help says not to paste an address that
  contains a password or an access token, because every member sees the address and reports keep it. An address
  longer than 500 characters, with a space, a backslash, or a control character, or one that cannot be read as an
  address is refused with "Not saved. The dataset address cannot be used as a link: …"; it is never shortened. An
  address with a query string is accepted (the help text warns against it). An address saved before these rules
  that breaks one of them (for example one with a user name or password) is not shown: the overview says, for
  example, "Study's Nextstrain dataset: the saved link contains a user name or password, so it is not shown. The
  study owner can replace it on the study's settings page."
- **Register source file** (since 2026-12-18): the https address of the register that the laboratory keeps up to
  date, the source system name and the import mode, and, in a closed block, optional addresses of files for the
  detailed analysis. Only owners see the whole address; the line under the form says who saved the source and that
  it is read only while that member is an active owner. Details: "Updating a study from a file link".
- **Simulated records:** on-only. An owner can turn the label on; nobody can turn it off. The study's pages carry
  the label; the overview CSV, figure, and PDF, the full PDF report, the workbook, `analysis_summary.json`, and
  `provenance.csv` state it inside; every result and report file is downloaded as `SIMULATED_<name>` (see
  "Download names of simulated records" above; the uploaded input files keep their names).
- **Retention period** in days (1 to 36,500, or blank; the digits 0–9 only): a recorded policy. Nothing is
  deleted automatically when it passes. Anything else, also a value of more than 10 digits, gives "Not saved. The
  retention period is a whole number of days from 1 to 36,500, or blank."
- Every change is a `study_changes` row listed on the page. A report made before a change keeps its text; the
  next revision's report carries the new values. An archived study refuses every settings change.

## Data model (`studies/models.py`; migrations `0001_persistent_studies`, `0002_input_corrections`)

`users`, `studies` (with `context`, `nextstrain`, `synthetic`, `retention_days`, `archived_at`), `memberships`
(owner / uploader / viewer), `import_batches` (source, key, mode, source snapshot, channel, status, content hash,
preview summary with the mapping, scientific mode, correction note, revision), `dataset_revisions`, `specimens`,
`specimen_versions` (immutable), `sequence_records`, `analysis_runs` (revision, status, parameters, code version,
times, error, input manifest and digest), `reports` (frozen overview JSON), `artifacts` (kind, role, file name,
SHA-256, size, storage key, units), `input_supersessions` (correction decisions, per revision), `study_changes`
(settings history), `source_mappings` (the register mapping proposed per source). Migration 0002 upgrades a
populated 0001 database without loss (tested on SQLite).

The sign-in change of December 7, 2026 (see "Sign-in" below) adds two migrations, each with a working downgrade:
`0003_session_version` adds `users.session_version` (a per-account counter, 0 for every existing row) and
`0004_external_identities` adds `external_identities` (a Google sign-in linked to an account: issuer, subject, the
e-mail address last seen, times) and `invitations` (an invited e-mail address, the account an administrator linked
it to, and when and by which account it was used). An existing database upgrades with every user, study and
membership row kept and downgrades again (`tests/test_sso.py`
`IdentityMigrationTest.test_an_existing_database_upgrades_with_its_users_and_studies_untouched`,
`tests/test_study_retention.py`
`MigrationTest.test_a_populated_database_of_the_first_schema_upgrades_and_the_study_still_opens`; SQLite only).
Backups count the two new tables.

Account group D (December 17 and 18, 2026) adds migration `0005_study_sources`, with a working downgrade: the table
`study_sources` (the address of a file a study reads, the source system and mode, the optional further addresses,
the label field of the build, who saved it, the claim of a running check, the result of the last check and the kept
read of the build), one row per study and kind (`register`, `nextstrain`); no row means nothing is read. No
existing table changes. Backups count it. Tested on SQLite only (a populated 0004 database upgraded, downgraded and
upgraded again); see "Updating a study from a file link".

## Configuration (`studies/config.py`; `studies.example.env` has placeholders only)

| Variable | Meaning | Default |
|---|---|---|
| `STUDY_DATABASE_URL` | SQLAlchemy URL; PostgreSQL for a shared deployment (`postgresql+psycopg://…`; tried on a local server only, December 18, 2026). Since December 7, 2026 a provider's `postgresql://` or `postgres://` address is rewritten to `postgresql+psycopg://` (the installed psycopg 3 driver) before SQLAlchemy and Alembic see it; the address is never printed. `migrate` creates a missing SQLite folder; `verify`, `backup` and `retention-report` refuse a missing database and create nothing | `sqlite:///instance/studies.db` |
| `STUDY_ARTIFACT_DIR` | Folder for retained files; on a server it must be a persistent volume | `instance/artifacts` |
| `SECRET_KEY` | Signs sign-in cookies; a fixed value keeps sign-ins across restarts. A new value ends every earlier sign-in | random per process |
| `SSO_GOOGLE_CLIENT_ID` | Client ID of the owner's Google "Web application" client. Google sign-in is on only when saved studies are on and this, `SSO_GOOGLE_CLIENT_SECRET` and a valid `SSO_REDIRECT_BASE` are all set | blank (Google sign-in off) |
| `SSO_GOOGLE_CLIENT_SECRET` | The client's secret; in the server's environment only, never in a file in the repository | blank |
| `SSO_REDIRECT_BASE` | The site's public address, no path: `https://HOST[:PORT]`, or plain http only as `http://127.0.0.1:PORT` or `http://localhost:PORT` (a port is required). `[::1]` is not accepted. Also refused: a path (a single `/` at the end is dropped), a query, a fragment, a user name or password, a space, a backslash, `%`, an empty port, a port 0 and a host ending in `.`. A written default port (`:443` for https, `:80` for http) is dropped, as browsers drop it. The address Google returns to is this value plus `/studies/sso/google/callback`, never the request's own host | blank |
| `SSO_INVITED_EMAILS` | Invited e-mail addresses, separated by commas, spaces or new lines; compared after trimming and lower-casing. An entry that is not an address is ignored, and the log says only how many were ignored | blank |
| `PASSWORD_SIGN_IN` | `off`, `false`, `no` or `0` hides the password form and makes `POST /studies/login` answer 404 (Google sign-in still works). Blank, `on`, `true`, `yes` or `1` keeps it on; any other word keeps it on and writes one warning | on |
| `SESSION_COOKIE_SECURE` | Cookie over HTTPS only; set it only where the site is served over https (over plain http a browser may refuse the cookie, so signing in can fail). Read by two modules with different accepted values: `app.py` switches it on anywhere for `true`, `1`, or `yes`; `studies/config.py` (applied by `study_views.py`) switches it on on Render (`RENDER` set) unless it is `false`, `0`, or `no` | off locally; on on Render |
| `STUDY_RETENTION_DAYS` | Retention period recorded on new studies: ASCII digits, 1 to 36,500 (the settings form's range). Any other value, also a larger number or one of more than 10 digits, is ignored with a warning in the server log ("STUDY_RETENTION_DAYS='…' is ignored: give a whole number of days from 1 to 36,500."); reading the settings and `create-study` never fail because of it | none |
| `STUDIES_ENABLED` | `false` switches saved studies off | on |
| `APP_VERSION` | Code version recorded with each analysis and report, used as given (the first 80 characters are kept). Without it, `RENDER_GIT_COMMIT` or `SOURCE_COMMIT` (as given, likewise at most 80 characters), else the git commit, followed by `+uncommitted` when the working tree has changed or new files (for example `108a410+uncommitted`), or by `+unchecked` when git knows the commit but could not check the working tree (git failed or took too long); git runs with `--no-optional-locks`, so it never takes the index lock of someone working in the checkout; worked out once per server process; `unknown` without git | |
| `NEXTSTRAIN_DATASET_URL` | Nextstrain link for one-off pages only; studies use their own setting. Not shown when it is not an https address, holds a user name or password, is longer than 500 characters, holds a space, a backslash, or a control character, or cannot be read (the overview says why) | none |
| `SOURCE_ALLOWED_HOSTS` | The host names a study's source file, its further files and a ticked Nextstrain build may be read from, separated by commas (exact names, compared in lower case); the host a link redirects to must be listed too. Blank, or commas and spaces only, means any public host. Set the real hosts on a shared server. Private, local and reserved network addresses are never contacted, with or without it (since 2026-12-18; see "Updating a study from a file link") | blank (any public host) |

`instance/` is git-ignored. **On Render** (where `RENDER` is set) saved studies stay **off** until
`STUDY_DATABASE_URL`, `STUDY_ARTIFACT_DIR`, and `SECRET_KEY` are all set. They also stay off when nothing is
configured and the application folder is not writable. The page then says that saved studies are not set up; the
variable names appear only in the server log.

The sign-in settings (`SSO_*`, `PASSWORD_SIGN_IN`) are read from the environment each time they are used, like the
other settings here. No page and no
log line shows their names or values. A setting that cannot be used gives one warning in the server log: "Google
sign-in stays off: the public address of the site in the server settings is not valid (it must be https, or http
only for 127.0.0.1 or localhost with a port, and no path).", "Google sign-in stays off: part of its server
settings is missing.", "Password sign-in stays on: its server setting is not one of on, off, true, false, yes,
no.", or "N invited address(es) from the server settings were ignored: not e-mail addresses." The warning is
written again each time the settings are read (for example each time the sign-in page is shown) until the
setting is corrected. An `SSO_REDIRECT_BASE` whose port is written with leading zeros (for example
`http://localhost:05000`) or whose host has a letter outside ASCII is refused with the first warning above,
because a browser would never send the address in that form. Write the address exactly as the browser shows it.

Dependencies (added with `108a410`): SQLAlchemy 2.0.36, Alembic 1.14.0, Flask-Login 0.6.3, psycopg 3.2.3
(installed; tried with a local PostgreSQL 18.7 server). Passwords use Werkzeug's scrypt hashing; forms that change
data carry a CSRF token. No CDN was added; the CSP is unchanged. The sign-in change of December 7, 2026 adds no
package (see "Sign-in" below).

## Accounts and access

```
python manage_studies.py migrate
python manage_studies.py create-user alice           # asks for the password (at least 10 characters)
python manage_studies.py create-study "Arizona 2026" --owner alice [--synthetic]
python manage_studies.py add-member 1 bob viewer     # adds bob, or changes bob's role
python manage_studies.py set-password bob            # asks for the new password; ends bob's open sign-ins
python manage_studies.py deactivate-user bob         # the account can no longer sign in; nothing is deleted
python manage_studies.py reactivate-user bob
python manage_studies.py invite carol@example.org [--user carol]   # Google sign-in, see "Sign-in" below
python manage_studies.py uninvite carol@example.org
python manage_studies.py list-invites
```

- Owners can also add members on the History page. For a user name that does not exist and for a role that does
  not exist the form gives the same sentence, "Unknown user name or role. Accounts are created by the server
  administrator.", without repeating the name typed.
- `create-user` exits with "A user named NAME already exists." before asking for a password, and with "Use a
  password of at least 10 characters." for a shorter one. `set-password NAME` asks for the new password with a
  hidden prompt (never as an argument), applies the same rule, and prints "The password of NAME was changed;
  every open sign-in of NAME has ended."
- `add-member` for an existing member with another role changes the role, as the History page form does ("NAME
  is now ROLE of study N."). It exits with one sentence and status 1 for a member who already has that role
  ("NAME is already ROLE of study N."), an unknown user ("No user named NAME."), or an unknown study number,
  including numbers the database cannot hold ("No study numbered N."). `inputs` and `analyze` also exit with
  "No study numbered N." and, for a `--revision` the study does not have, "Study N has no revision M.".
- `deactivate-user NAME` prints "NAME is deactivated: the account can no longer sign in, and an open session ends
  at its next request." It is refused when NAME is the only active owner of a study that is not archived ("NAME
  is the only active owner of study 1, 3. Make another member owner first; …"). `reactivate-user NAME` prints
  "NAME is active again and can sign in." Both say "nothing changed" when the account is already in that state.
- `create-study --owner NAME`, `import-batch --user NAME`, and `analyze --user NAME` refuse a deactivated account
  with "NAME is deactivated; reactivate the account first." (exit status 1, nothing written). `add-member` does
  not check this; its last-owner rule counts active owners only.
- Every study route checks membership. A non-member gets 404 (the study's existence is not revealed); a viewer
  trying to import, map, commit, discard, or analyze gets 403; settings, members, the simulated label, and
  archiving are owner-only. A deactivated account loses its session. A study, batch, file, report, or specimen
  number larger than 2,147,483,647 in a `/studies` address gives 404.
- The last owner of a study cannot be given a lower role: "<name> is the only owner of this study. Make another
  member owner first; a study always keeps at least one owner." (the command line's `add-member` says "… the only
  owner of study N. …"). Only owners whose account is active count: a study whose other owners are deactivated
  cannot demote its last active owner. Once another active member is owner, the first may step down.
- An upload over the request limit gives a page headed "Upload too large" (files over 10 MB in one request) or
  "Form field too large" (one text field over its limit), with HTTP 413.
- Result links of a study's analysis (`/results/<id>/…`, chart data, the longitudinal re-run) and the on-demand
  overview exports need a signed-in member. When such a link has expired, a member is told to reopen the study
  page, which restores the files; the error page is headed "Result file not available".
- No self-registration and no password reset in the web pages (an operator sets a new password with
  `manage_studies.py set-password NAME`). Failed password sign-ins make the next attempt with that user name wait
  (see "The wait after failed password sign-ins" below).

## Sign-in

This section describes a later change on this branch, made on December 7, 2026 after commit `add09ce`; it was
committed as `d35f841` on December 18, 2026, and the hosted staging site runs `8e7173d` since then, where saved
studies and sign-in stay switched off (`/studies` answers "Saved studies are not set up on this server."; only the
home page, the built files and the saved-studies notice were observed there; no analysis was run on it). It adds
sign-in with Google for invited people and makes password sign-in and sessions safer. It was tested on this
computer only, with the Flask test client, a simulated Google and SQLite, and in one local headless-Chrome walk
(see "Verified locally" below).

Google sign-in was built and tested on this computer with a simulated Google (locally made tokens and a fake token
endpoint); it has not been tried against Google itself, and it is not configured on the hosted site, where saved
studies are still switched off. The ID token is checked as OpenID Connect allows for a token received directly
from Google over a verified HTTPS connection: its signature is not checked. Only SQLite was used for these tests;
on December 18, 2026 the tests of `tests/test_sso.py` also ran on a local PostgreSQL server, not on a
host (see "A free trial on Render and PostgreSQL tried locally").

### Google sign-in for invited people

- **When it is on.** Only when saved studies are on and `SSO_GOOGLE_CLIENT_ID`, `SSO_GOOGLE_CLIENT_SECRET` and a
  valid `SSO_REDIRECT_BASE` are all set (see "Configuration"). Otherwise the sign-in page has no Google link and
  `/studies/sso/google` and its callback answer 404 (with saved studies off, the existing page that says saved
  studies are off or not set up, HTTP 503).
  It is off by default, and nothing in this repository switches it on.
- **On the sign-in page** (only when it is on): the help sentence adds "or at the first Google sign-in of an
  invited address", then a link (not a form) "Sign in with Google (invited addresses only)" and the line "Signing
  out here does not sign you out of Google.", then the password form. With Google sign-in off the page is as
  before.
- **Who may sign in.** A person is found only by Google's fixed account number (issuer and subject), never by
  e-mail address. A first sign-in needs an invitation of the e-mail address, and Google must say it has confirmed
  that address (`email_verified` is the boolean true or the exact text "true"). Invitations come from
  `manage_studies.py invite` or from `SSO_INVITED_EMAILS`; addresses are compared after trimming and lower-casing.
  An invitation opens only the first sign-in. Afterwards the account is managed like any other: withdrawing the
  invitation or removing the address from the setting does not end it; `deactivate-user` does.
- **The new account.** The first sign-in of an invited address creates an account whose user name is that e-mail
  address (lower-cased). **The address is therefore visible to the members of every study the account joins** (the
  History page lists members by user name, and the page header shows "Sign out ADDRESS"). The account gets the
  scrypt hash of a random secret nobody sees, so it cannot sign in with a password. With `invite ADDRESS --user
  NAME` the first Google sign-in is linked instead to the existing account NAME. An address that is already the
  user name of a password account (also when it differs only in upper and lower case) is never merged with it.
- **Refusals, as the page shows them.** No refusal names an account other than the visitor's own, and an uninvited
  address and an address Google has not confirmed get the same sentence:
  - "This Google account cannot be used to sign in here. Only invited people whose e-mail address Google has
    confirmed can sign in. Ask the server administrator." (HTTP 403)
  - "This account is switched off. Ask the server administrator." (403; a deactivated account, also one
    deactivated while the sign-in was in progress)
  - "An account with this e-mail address as its user name already exists. Ask the server administrator to link it
    to your Google sign-in." (403; also when two first sign-ins for one invitation happen at the same moment and
    the other one wins)
  - "This e-mail address is longer than this server allows for an account name. Ask the server administrator."
    (403; more than 80 characters)
  - "Sign-in with Google was cancelled or refused. Nothing was changed." (400)
  - "This sign-in link expired or did not start on this page. Go back to the sign-in page and try again." (400; no
    pending sign-in in this browser, a wrong state, a missing code, or more than 10 minutes since the start)
  - "Google's answer could not be checked, so you were not signed in." (400; a check of the ID token failed; the
    server log names only the failed check, for example "the nonce check")
  - "Google could not confirm the sign-in just now. Try again in a minute." (502; the token endpoint gave no usable
    answer)
  - "Google sign-in cannot be reached just now. Try again in a minute." (502; Google's discovery document could not
    be read or failed a check; nothing is kept)
  - "Open this site at its public address, then sign in with Google again." (400): the start moves the browser
    once to the host of `SSO_REDIRECT_BASE`, so that the session cookie lives on the host Google returns to; a
    second mismatch shows this sentence instead of moving again.
- **What is checked.** The flow is Google's authorization-code flow with PKCE (S256), the scopes `openid` and
  `email` only. The callback checks, in this order: the pending sign-in kept in this browser's session (taken out
  of the session, so it is used once), its provider, its state and its age (10 minutes at most); then Google's
  `error` parameter; then that a code is present. The code is exchanged at Google's token endpoint, and the ID token
  is taken only from that answer. Its issuer (`https://accounts.google.com` or `accounts.google.com`), audience
  (exactly the client ID), authorized party (when present), expiry, issue time (60 seconds of clock difference
  allowed, at most 10 minutes old), nonce and subject are checked. Every call
  to Google goes through one `requests` session that ignores proxy and certificate settings from the environment,
  keeps the certificate check on, follows no redirect and gives up after 10 seconds. The page after sign-in is
  only `/studies` or an address under `/studies/`; anything else goes to My studies. The CSP is unchanged
  (`form-action 'self'`): the Google start is a link, not a form.
- **The library choice.** No new package was added: the flow is written with `requests`, which the project
  already requires, so there is no extra library to keep up to date. The trade-off: the signature of the ID token
  is not checked, which OpenID Connect allows because the token never passes through the browser (it comes
  straight from Google's token endpoint over a verified HTTPS connection).
- **One provider.** Only Google is known (`/studies/sso/<provider>` answers 404 for any other name, also for
  `Google` with a capital letter). Another provider needs its own check before it can be added: Microsoft, for
  example, does not promise a confirmed e-mail claim.
- **Sign-out.** "Signing out here does not sign you out of Google." The Google account stays signed in to Google in
  that browser.

Invitation commands (what they print; a refusal exits with status 1 and changes nothing):

```
python manage_studies.py invite carol@example.org
  Invited carol@example.org: the first Google sign-in with this verified address creates an account.
python manage_studies.py invite carol@example.org --user carol
  Invited carol@example.org: the first sign-in with this verified address is linked to the existing account carol.
python manage_studies.py uninvite carol@example.org
  The invitation of carol@example.org was withdrawn.
python manage_studies.py list-invites
  carol@example.org  invited 2026-12-07  not used yet
  (or "used DATE by account NAME"; "(linked to the existing account NAME)" for --user; then
  "Also invited by SSO_INVITED_EMAILS: N address(es)." and the addresses; "No invitations." when there are none)
```

Refusals: "Not an e-mail address: TEXT."; "ADDRESS is already invited; nothing changed."; "ADDRESS was already used
to sign in (account NAME); nothing changed."; for `--user` "No user named NAME." or "NAME is deactivated;
reactivate the account first."; `uninvite` of an address without an invitation "ADDRESS has no invitation made by
this command."; `uninvite` of a used invitation "The invitation of ADDRESS was already used (account NAME). To stop
that account signing in, run deactivate-user NAME." When the address is also listed in `SSO_INVITED_EMAILS`,
`uninvite` adds " It is also listed in SSO_INVITED_EMAILS on this server; remove it there." (the command line may
name the setting; pages and logs never do).

### Sessions

- **Sign-in starts a new session.** Password and Google sign-in clear the whole cookie session first, so nothing
  set before sign-in (including the form token) carries over.
- **Signing out ends every sign-in of that account, on every browser.** Each account has a counter that is part of
  its sign-in cookie. Sign-out, `set-password`, `deactivate-user` and `reactivate-user` raise it, so every older
  copy of the cookie stops working at once. A command that changes nothing ("… nothing changed") leaves it alone.
  Signing in again in another browser keeps the other sessions open.
- **People signed in before this change sign in once more**: their cookie has no counter, which counts as signed
  out (never an error).
- **A copied cookie works until sign-out, deactivation or a new password, for up to 31 days.** A person who closes
  the browser without signing out leaves any copy of the cookie valid until then (Flask's default signature age
  of 31 days). There is no setting for a shorter lifetime.
- **After restoring a backup, change `SECRET_KEY`.** A restore brings back the counters of the time of the backup,
  so a cookie that was ended after the backup could work again; a new `SECRET_KEY` ends every earlier sign-in.

### The wait after failed password sign-ins

- Per submitted user name (known and unknown names alike): the first 3 failures cost nothing; after that, the next
  attempt with that name is checked only after 2 seconds, then 4, 8, … doubling up to 300 seconds. An attempt
  inside the wait gets HTTP 429 and "Too many failed sign-ins with this user name. Wait N seconds, then try again."
  ("Wait 1 second" for one second); it is neither checked nor counted. A successful sign-in clears the name's
  record.
- A record is forgotten 15 minutes after its last failure, and at most 10,000 names are kept (the oldest is
  dropped). No account is ever locked, and the server never sleeps.
- Each attempt is counted before its password is checked, in one locked step, so attempts sent at the same moment
  cannot all be checked before the wait starts (an attempt that ends in a server error therefore also counts).
- Every checked attempt computes exactly one scrypt hash: an unknown name is checked against a fixed dummy hash and
  a deactivated account's real hash is checked too, so the time taken does not tell them apart.
- These numbers are defaults built as designed; the owner can change them later. The record lives in the memory of
  one server process: a restart forgets it, and with several worker processes each keeps its own.
- Google sign-in is not affected by the wait.
- `PASSWORD_SIGN_IN=off` hides the password form and makes `POST /studies/login` answer 404; the page then says
  "Sign-in with a password is switched off on this server." With Google sign-in also off, that sentence is all the
  page offers: nobody can sign in. Keep password sign-in on unless Google sign-in is configured.

### Known limits of the sign-in change

- Not tried against Google itself; not configured on the hosted site; PostgreSQL only through the tests on this
  computer (December 18, 2026), not on a host.
- A pending Google sign-in lives only in the browser's signed session cookie. Taking it out of the session makes it
  single-use for that cookie, but a copy of the cookie made before the callback still holds it; against the real
  Google, one-time use rests on Google's single-use code, which is bound to the PKCE verifier. A server-side record
  of used sign-ins was not built (it would be a design addition, and under several worker processes it would hold
  per process only).
- The development server (`python app.py`) writes every request line to its console, including the callback's
  `state` and `code`. The application's own log holds neither value. Do not share that console output; the code is
  single-use and short-lived.
- The return from Google relies on the browser sending the `SameSite=Lax` session cookie on a top-level return
  from another site. This was seen in one local headless-Chrome walk from a stand-in page on `localhost` back to
  `127.0.0.1`; Google's real domain and an https host were not tried.
- There is no deletion of accounts (deactivate instead), no self-registration and no password reset in the web
  pages.

### The owner's steps to register with Google

These are the owner's own steps; nobody else sets these values. From Google's documentation as read on 2026-12-06
(developers.google.com/identity/protocols/oauth2/web-server, developers.google.com/identity/openid-connect/openid-connect,
support.google.com/cloud/answer/15549945); NOT CHECKED marks what could not be confirmed.

1. In the Google Cloud console create (or pick) a project for the class prototype.
2. Google Auth Platform -> Branding: app name, support e-mail; no logo (a logo can bring brand verification;
   whether verification applies otherwise is NOT CHECKED, the console says). Audience: **External**, status
   **Testing**. With only the `openid` and e-mail scopes, test users need not be listed; the unverified-app cap is
   100 new users.
3. Clients -> Create client -> **Web application**. Authorized redirect URIs, exactly (scheme, case and trailing
   `/` must match):
   - `http://127.0.0.1:5000/studies/sso/google/callback` (local; Google exempts localhost addresses from the https
     rule and from the no-IP rule; whether the console accepts this exact form is NOT CHECKED, if not use the next
     one and open the site at `http://localhost:5000`)
   - `http://localhost:5000/studies/sso/google/callback`
   - `https://pathogen-clustering-2.onrender.com/studies/sso/google/callback` (hosted; does nothing until saved
     studies and these settings are configured there, which has not been decided). The console may ask for the
     authorized domain on the Branding page (NOT CHECKED for `onrender.com` addresses).
   No JavaScript origins are needed.
4. Copy the client ID. The secret is shown once: keep it in a password manager. **Never paste the secret into the
   chat, a file in the repository, or an issue.**
5. Locally, in the shell that starts the app (not in a tracked file): `SSO_GOOGLE_CLIENT_ID`,
   `SSO_GOOGLE_CLIENT_SECRET`, `SSO_REDIRECT_BASE=http://127.0.0.1:5000`, and either `SSO_INVITED_EMAILS=<your
   address>` or `python manage_studies.py invite <your address>`. Open the site at the same host as
   `SSO_REDIRECT_BASE`.
6. On a host, later and only with approval: the same names in the host's environment settings.

## Command line (`python manage_studies.py --help`)

`--database-url` and `--artifact-dir` come **before** the command. Commands: `migrate`, `create-user`,
`set-password`, `deactivate-user`, `reactivate-user`, `invite`, `uninvite`, `list-invites`, `create-study`,
`add-member`, `import-batch`, `inputs`, `analyze`, `fetch-source` (since 2026-12-18), `backup`, `restore`,
`verify`, `retention-report`.

```
python manage_studies.py import-batch 1 --user alice --source LAB-LIMS --key 2026-12-06 --snapshot 2026-12-06 \
    register.csv sequences.fasta metadata.csv [--mode snapshot] [--role reference=ref.fasta]
python manage_studies.py import-batch 1 --user alice --source LAB-LIMS --key fix-7 --snapshot 2026-12-08 \
    --scientific-mode correct --note "sample 12 was re-sequenced" --role fasta=sample12.fasta
python manage_studies.py import-batch 1 --user alice --source LAB-LIMS --key 2026-12-13 --snapshot 2026-12-13 \
    --role register=lims_export.csv --map Specimen_ID="Lab No" --map Sample_Kind="Material"
python manage_studies.py import-batch 1 --user alice --source LAB-LIMS --key fix-id-3 --snapshot 2026-12-10 \
    corrected_register.csv --relabel LAB-0012 LAB-0021
python manage_studies.py inputs 1 [--revision 2]     # active scientific files, with the IDs --replace takes
python manage_studies.py import-batch 1 --user alice --source LAB-LIMS --key swap-3 --snapshot 2026-12-09 \
    --scientific-mode replace --replace 14 --note "run 3 was contaminated" [new_run3.csv]
python manage_studies.py analyze 1 --user alice [--revision 2]
python manage_studies.py fetch-source 1 [--analyze]  # or --all: every study with a saved source
```

`import-batch` also takes `--reference-effect keep|retire` and `--relabel OLD_ID NEW_ID` (an explicit specimen ID
correction, repeatable; see "Explicit correction of a specimen ID"). It stages and commits in one step (there is no
preview on the command line). The checks of staging and of the commit are the same as on the web form: the
register, the files, the scientific-file conflicts, and the specimen ID correction checks, including the
pooled-link rule. Only the preview's advisory check of the combined inputs ("The detailed analysis would currently
refuse these inputs: …", a warning on the web form, never a refusal) is not run there. A refused batch prints its
problems on one line: the messages are joined with "; " and the line ends with one full stop, after " (+N more)"
when there are more than the line shows. A member without upload rights is
told "<user> may not import into study N." (`import-batch`) or "<user> may not start a detailed analysis of study
N." (`analyze`). On an archived study `import-batch`, `analyze`, and `add-member` stop with the archived sentence
(see below) and a non-zero exit status; nothing is staged, run, or added. A laboratory or pipeline job can
call it, or `studies.ingest.import_batch`, with its own batch keys as checkpoints: a retried batch is a no-op and
a changed one is a conflict. **No automatic feed is configured or tested.** Since 2026-12-18 a study can also read
a file link that an owner saved, but only when an uploader or owner presses "Check the source now" or someone runs
`fetch-source` (see "Updating a study from a file link"). Checks at set times would still need a real source
contract, a computer that runs the command beside the study database, retries, and someone who reads the result.
Nothing is called "live" or "synchronized".

## Retention, archiving, deletion, backup, restore

- **Retention.** Committed data never expire with the result cache. Nothing is purged automatically. A study's
  retention period is a recorded policy. `python manage_studies.py retention-report` (read only) lists studies
  whose oldest committed import is older than their period, and batches that were never committed with the
  number and size of their stored files. It ends with "Deleting is an administrator's decision: make a backup
  first". It deletes nothing.
- **Archiving.** An owner can archive a study: it stays readable and refuses imports, analyses, discarding a staged
  batch, member changes, and settings changes, with one sentence: "The study is archived (read-only): it accepts
  no more imports, analyses, or member changes. Archiving is final: a study cannot be un-archived." The batch form
  and "Run detailed analysis" answer with HTTP 403 and show that sentence; discarding and member changes return to
  the page with it as a message; the command line exits with it (see above). Pressing Commit on a batch of a study
  archived after its preview (for example from a page left open) is refused with the same sentence before
  anything is imported, and the batch stays staged. A batch that was still staged when its study was archived
  stays staged for good, because discarding it is refused; `retention-report` lists it under "Batches never
  committed". Archiving a study that is already archived changes nothing (its recorded time stays) and says "The
  study is already archived; nothing changed."
- **Deletion.** There is no deletion workflow in the web pages or the command line. Removing a study is an
  administrator action on the database (its tables cascade from `studies`), after a backup.
- **Backup (SQLite only).** `python manage_studies.py backup backup.zip` writes a consistent copy of the
  database, every referenced artifact, and a manifest with row counts and checksums.
- **Restore.** `python manage_studies.py --database-url sqlite:///clean/studies.db --artifact-dir clean/files
  restore backup.zip` restores into an **empty** location only, re-checks every file's checksum, applies newer
  migrations, and reconciles row counts with the manifest. A backup made at schema 0001 restores and upgrades.
  After a restore, change `SECRET_KEY`: the restored session counters are those of the time of the backup, so a
  sign-in cookie that was ended after the backup could work again; a new key ends every earlier sign-in.
- **Verify (SQLite only).** `python manage_studies.py verify` checks the rows and every referenced file's checksum
  (including correction decisions) and names a damaged or missing file. It never creates a database.
- **PostgreSQL.** `backup`, `restore`, and `verify` refuse a non-SQLite URL with a message. Back up the database
  with `pg_dump` and the artifact volume at the same time; restore both, run `manage_studies.py migrate`, and check
  the artifact checksums. This path is documented, **not tested**.

## Switching saved studies on for a hosted service (operator steps)

Saved studies stay **off** on the hosted service until the settings below exist. In short, an operator needs: a
database address (`STUDY_DATABASE_URL`), a folder on a persistent disk for stored files (`STUDY_ARTIFACT_DIR`), a
fixed `SECRET_KEY`, an owner account made with `manage_studies.py create-user` and `create-study --owner`, and
backups (`backup`, `restore`, and `verify` work for SQLite only). This work has given no running host any
of them: the free staging instance has no persistent disk, so saved studies stay off there until a database and a
persistent folder exist, and a persistent folder (a paid disk) was not chosen: the free trial of `render.yaml` has none. Until then the page says "Saved studies are not set up on
this server." and the missing variable names appear only in the server log. The steps below were run locally on
SQLite and a local folder, and in part on a local PostgreSQL server; **none was tested on a hosted service.**
There is no automated or live data feed:
data enter a study only through the batch form, `manage_studies.py import-batch` and, since 2026-12-18, a saved
file link that is read only when an uploader or owner presses "Check the source now" or someone runs `manage_studies.py
fetch-source`; no schedule is configured.

1. **Database.** Set `STUDY_DATABASE_URL`. A SQLite file must lie on a persistent disk (for example
   `sqlite:////var/data/studies.db`, four slashes for an absolute path). PostgreSQL
   (`postgresql+psycopg://USER:PASSWORD@HOST:5432/DBNAME`) was tried on this computer only (PostgreSQL 18.7,
   December 18, 2026), never on a host. Since December 7, 2026 a provider URL starting `postgresql://` or
   `postgres://` is rewritten to the installed psycopg 3 driver, and every PostgreSQL connection asks for the time
   zone UTC. `render.yaml` describes a free trial on Render with a PostgreSQL database; see "A free trial on
   Render and PostgreSQL tried locally".
2. **Artifact folder.** Set `STUDY_ARTIFACT_DIR` to a folder on a persistent disk that the server's user can write
   (the Docker image runs as a non-root user). The only artifact backend is a local folder (`LocalArtifactStore`);
   object storage is not supported or tested. A service's own disk without a mounted persistent disk loses the
   files on restart or deploy. The free web service of `render.yaml` has no disk: its folder `/tmp/study-files`
   is emptied at every sleep, restart and deploy.
3. **Fixed secret key.** Set `SECRET_KEY` to a long random value kept in the host's environment settings, never
   in Git. On Render (where `RENDER` is set) saved studies stay off until `STUDY_DATABASE_URL`,
   `STUDY_ARTIFACT_DIR`, and `SECRET_KEY` are all set.
4. **Optional settings:** `SESSION_COOKIE_SECURE` (on by default on Render; set it only where the site is served
   over https), `STUDY_RETENTION_DAYS` (a whole number from 1 to 36,500; another value is ignored with a logged
   warning),
   `APP_VERSION` (otherwise the host's `RENDER_GIT_COMMIT` is recorded), and `STUDIES_ENABLED=false` to keep saved
   studies off. Google sign-in (`SSO_*`, with an https `SSO_REDIRECT_BASE`) and `PASSWORD_SIGN_IN` are optional
   too; they were never set on a host (see "Sign-in"). `SOURCE_ALLOWED_HOSTS` (since 2026-12-18) limits the hosts a
   study's source file, its further files and a ticked Nextstrain build may be read from: set the real hosts on a
   shared server. See "Configuration" above.
5. **Database migration.** With the same environment (or `--database-url` and `--artifact-dir` before the
   command): `python manage_studies.py migrate`. The server and every `manage_studies.py` command also bring the
   database to the newest schema when they open it; running `migrate` first checks that the URL works.
6. **First user and study.** `python manage_studies.py create-user NAME` asks for the password (at least 10
   characters) on the terminal, so it needs a shell with access to the configured database. Then
   `python manage_studies.py create-study "Study name" --owner NAME [--synthetic]`. Owners add members on the
   History page or with `python manage_studies.py add-member STUDY_ID NAME owner|uploader|viewer` (the same
   command changes an existing member's role; it never demotes the last active owner). There is no
   self-registration and no password reset in the web pages (only an address the administrator invited can make
   an account, at its first Google sign-in, where Google sign-in is configured).
7. **Accounts later** (same shell access): `python manage_studies.py set-password NAME` asks for a new password
   (at least 10 characters) with a hidden prompt and ends every open sign-in of NAME;
   `python manage_studies.py invite ADDRESS` lets an invited person make an account at their first Google sign-in
   (only where Google sign-in is configured); `python manage_studies.py deactivate-user NAME` stops the
   account from signing in (an open session ends at its next request; nothing is deleted; refused while NAME is
   the only active owner of a study that is not archived); `python manage_studies.py reactivate-user NAME` lets
   it sign in again. Each command that cannot do its work (unknown user or study, short password, existing name)
   ends with one sentence and exit status 1.
8. **Back up, restore, and verify** (SQLite only; commands as `python manage_studies.py --help` lists them):
   - `python manage_studies.py backup backup.zip` writes the database, every referenced artifact, and a manifest
     with row counts and checksums into one file; keep it off the server.
   - `python manage_studies.py --database-url sqlite:///clean/studies.db --artifact-dir clean/files restore
     backup.zip` restores into an empty location only and reconciles the rows and checksums.
   - `python manage_studies.py verify` checks the rows and every referenced file's checksum against the configured
     database and folder; run it after a restore and after any move of the disk.
   - `python manage_studies.py retention-report` lists what a deletion decision would concern; it deletes nothing.
   - PostgreSQL: `backup`, `restore`, and `verify` refuse a non-SQLite URL. The documented path (`pg_dump` plus a
     copy of the artifact folder taken at the same time) is **not tested**.

**Not tested:** Render itself and Render's PostgreSQL (PostgreSQL was tried on this computer only; see "A free
trial on Render and PostgreSQL tried locally"); `pg_dump`; any object store; a real host without a persistent
disk (only imitated locally by emptying the files folder); any hosted run of saved studies; two sessions importing
into one study at the same time. Nothing was merged into `main`; saved studies stay switched off on the hosted
staging site.

## A free trial on Render and PostgreSQL tried locally (December 18, 2026)

Added in a later commit on the same branch. The owner asked on December 18, 2026 for a new Render project with a
database and a web service for saved studies and sign-in, chose Render's free plans first (a trial that costs
nothing), and will create the project by hand in the Render dashboard from a Blueprint file. **Nothing was created
or tried on Render when this was written:** the Blueprint was never used, no database and no new web service exist,
Google sign-in is not registered, and no paid plan was chosen. The existing staging site is unchanged (saved
studies off). The branch `Nextstrain`, which the Blueprint names, did not hold `render.yaml` when this was
written. The owner's steps, in order: `docs/RENDER_ACCOUNTS_SETUP.md`.

**What `render.yaml` creates and sets.** The Blueprint at the repository root describes one project, "Unified
Genomic Surveillance", with one environment, "Staging", holding:

- a web service `unified-genomic-surveillance`: Docker (the repository's `Dockerfile`), plan free, region oregon,
  branch `Nextstrain`, a deploy at every commit to that branch (`autoDeployTrigger: commit`), health check
  `/health`;
- a PostgreSQL database `genomic-surveillance-db`: plan free, region oregon, major version 18, `ipAllowList: []`
  (no connection from outside Render's private network).

It sets four variables: `STUDY_DATABASE_URL` (Render links it from the database's connection string; it is never
written out), `SECRET_KEY` (Render makes a random value once: `generateValue: true`), `STUDY_ARTIFACT_DIR` =
`/tmp/study-files`, and `PASSWORD_SIGN_IN` = `off` (the password form is hidden: a password account is made with a
command, and the free plan has no command line). It leaves to the owner, who adds them by hand on the web service's
Environment page after the service exists: `SSO_GOOGLE_CLIENT_ID`, `SSO_GOOGLE_CLIENT_SECRET`, `SSO_REDIRECT_BASE`,
`SSO_INVITED_EMAILS` and `GEONAMES_USERNAME`. The file names them in its comments only: Render keeps a variable
that was added by hand when the Blueprint does not name it (Render's Blueprint reference, read 2026-12-18), so
creating the project asks for nothing and a later sync does not remove them. The file names no other service, so it
does not change the existing staging service; both free web services share the workspace's 750 free instance hours
a month. `tests/test_render_blueprint.py` (6 tests) reads the file as text (no YAML library is installed): both
plans free, one web service and one database, no disk; every variable named is one the application reads; no
secret, e-mail address or database address in the file; the health check is a page of the application; the database
takes no outside connection; line length and no trailing spaces.

**What the free plans mean here** (Render's pages, read 2026-12-18). It is a trial, not storage: keep no real data
there.

- The free web service (0.1 CPU, 512 MB) sleeps after 15 minutes without inbound traffic and takes about one minute
  to wake. Its file system is lost at every spin-down, restart and deploy; it has no persistent disk, no shell, no
  one-off job and no pre-deploy command. So the files of a study (uploads, results of detailed analyses, retained
  reports) are lost at every sleep.
- The free PostgreSQL database holds 1 GB, with one active free database per workspace and no backups. It expires
  30 days after creation and cannot be used from then on; 14 days later Render deletes it with its data unless it
  was upgraded. The database rows (accounts, studies, memberships, register rows, the overview's stored report)
  stay until the database expires.
- There is no command line on the free host: `manage_studies.py` cannot run there, and the database takes no
  outside connection. Accounts therefore come only from the first Google sign-in of an address in
  `SSO_INVITED_EMAILS`; there is no password account and no `invite`, `deactivate-user`, `add-member` or `backup`
  on the host. A study's owner adds a member on the History page once that person has signed in once.

**PostgreSQL tried on the developer's computer.** PostgreSQL 18.7 for Windows (the binaries zip from EDB, the
distributor named on postgresql.org; SHA-256 checked against EDB's published value) was unpacked into a temporary
folder, not installed, and run on 127.0.0.1 only with a throwaway data folder, with psycopg 3.2.3, SQLAlchemy
2.0.36 and Alembic 1.14.0.

- The five migrations (0001 to 0005) ran on an empty PostgreSQL database: `manage_studies.py migrate` printed "The
  database schema is up to date."; 18 tables; version `0005_study_sources`.
- The repository's own tests still use SQLite; none needs a PostgreSQL server. For the trial, a scratch harness
  that is not in the repository (kept in `.claude/specs/accounts/hosting/postgres_trial/`) replaced
  `studies.db.engine_address` so that every `sqlite:///` study database of a test became its own new PostgreSQL
  database, and ran 22 study, sign-in, source and overview test modules unchanged. First run, before any change:
  886 tests, all but 18 passed; 2 of the 18 were real differences (the time zone, below), and 16 open the SQLite
  file themselves or test the SQLite-only commands (`backup`, `restore`, `verify`, a trigger made with the sqlite3
  module, the SQLite folder, the unchanged-address test). Second run, with the time-zone and lock changes: 888
  tests, 872 passed; the same 16 SQLite-only tests did not pass, and no other. After the search change,
  `tests.test_specimen_relabel` passed again on PostgreSQL (60 tests).
- One walk through the real application configured as on Render (`RENDER` set, a provider-style `postgresql://`
  address, a files folder, a fixed `SECRET_KEY`), with Flask's test client over https: `/health` 200; saved studies
  on; the sign-in page 200 with the cookie flags HttpOnly, SameSite and Secure; `create-user`, `invite`,
  `list-invites`; a wrong password refused; sign-in; a new study; a batch with the synthetic surveillance register
  staged and committed through the web form; the study page with the surveillance overview; History; settings;
  three file downloads 200; `inputs` and `retention-report` exit 0; `verify` refused with its PostgreSQL message.
- The same walk after the files folder was emptied (what a free host does at every sleep): the study page still
  opened with its overview; History and the batch page opened; each of the three file downloads answered 410 "This
  retained file is missing or damaged in the artifact store; restore it from a backup."; staging the register again
  was accepted; nothing crashed.
- Not tried: Render itself; Render's PostgreSQL; Linux, Docker or gunicorn with saved studies; a 512 MB host; real
  Google sign-in (still only the simulated Google of the tests, now also on PostgreSQL); `pg_dump`; two server
  processes; two imports into one study at the same moment.

**Three small code changes found by the trial.**

1. `studies/db.py`, `make_engine`: every PostgreSQL connection asks for the time zone UTC
   (`connect_args={"options": "-c timezone=UTC"}`, the constant `UTC_SESSION`). Reason: PostgreSQL gives stored
   times back in the connection's time zone, and the pages and commands print stored times as UTC without
   converting. With a local server set to another time zone, `list-invites` printed the day before and the study
   header printed "01:30 UTC" for 08:30 UTC. After the change a connection reports "UTC" and both tests pass on
   PostgreSQL. SQLite is not affected. Test: `tests/test_studies.py`
   `DatabaseAddressTest.test_a_postgres_connection_asks_for_utc` (no server needed: it reads what `make_engine`
   asks SQLAlchemy for).
2. `studies/db.py`, `migrate`: one lock (`MIGRATING`, a `threading.Lock`) is held while Alembic upgrades. Reason:
   Alembic keeps one context for the whole process, so two upgrades at once in one process use each other's
   connection. Four threads opening an empty PostgreSQL database at the same moment (as four first requests would
   on the server's four threads) waited for each other without end, until stopped after more than ten minutes; the
   same on SQLite without the lock crashed the Python process. With the lock, 32 of 32 first uses on PostgreSQL and
   24 of 24 on SQLite succeeded. Test: `DatabaseAddressTest.test_migrations_take_turns_within_one_process` (it
   checks that the lock is held during the upgrade; it starts no threads). Not covered: two separate processes
   opening an empty PostgreSQL database at once (the image runs one worker).
3. `study_views.py`, `history`: the specimen search uses `icontains` instead of `contains`, so the database
   lower-cases both sides. Reason: PostgreSQL's `LIKE` tells letter case apart (SQLite's does not, for A to Z), so
   on PostgreSQL "sp01" did not find SP01. Nothing changes on SQLite. Test: three more assertions in
   `tests/test_specimen_relabel.py` `test_the_history_search_finds_an_earlier_id` (a lower-case search finds a
   current ID and an earlier ID); the module passed on SQLite and on PostgreSQL (60 tests each).

The comments of `requirements.txt`, `studies.example.env` and the docstring of `studies/config.py` no longer say
that PostgreSQL was never run. No scientific calculation, threshold, metadata requirement, validation rule,
migration, route, permission or page text changed, and no package was added.

**Limits found on PostgreSQL and not changed.**

- The database's own error text can name stored values. PostgreSQL adds a DETAIL line to some errors: "Failing row
  contains (...)" after a NOT NULL or CHECK violation, "Key (...)=(...) already exists." after a unique violation.
  `hide_parameters` hides SQLAlchemy's own parameter list, not this line (seen on PostgreSQL 18.7 with a scratch
  table). So the rule of account group D that a failed statement's message names no value (a study's source address
  can hold the secret of a share link) is tested and true on SQLite only. On PostgreSQL such an error would need a
  failed constraint on the table of study sources, which no known path produces.
- `backup`, `restore` and `verify` stay SQLite only; `pg_dump` is documented and not tried.
- An `options=` part in a PostgreSQL address is replaced by the application's own (`-c timezone=UTC`). The
  address Render gives has none; an address of another provider that needs such a part would not connect as
  given.
- Text order follows the database's collation on PostgreSQL (display order only).
- A value longer than its column is refused by PostgreSQL where SQLite stores it (for example a sequence record ID
  over 200 characters: the batch is recorded as failed).
- A free host has no persistent folder: after a sleep the retained files answer 410, as in the walk above.

## Verified locally (SQLite and a local folder)

- **Tests.** Whole suite on the final tree, after the five review fix rounds and a closing correction of two
  findings, and two tests added afterwards for failure paths that had none (a failing overview step; a stored file
  damaged before the commit), the label-spelling tests of 2026-12-04 (`tests/test_label_spelling.py`), the tests of the simplified
  overview block of 2026-12-06, the tests of the visitor-upload change of 2026-12-07, the tests of the sign-in change of 2026-12-07, the tests of the first frontend build step of 2026-12-07, the tests of its second part of 2026-12-08, the tests of the second frontend build step of 2026-12-09, the tests of the third frontend build step of 2026-12-10, the tests of the fourth frontend build step of 2026-12-10, the tests of the fifth frontend build step of 2026-12-17, the tests of keeping a one-off analysis of 2026-12-17, and the tests of updating a study from a file link of 2026-12-18:
  `Ran 1906 tests … OK (skipped=1)` (2026-12-18). Study tests: `tests/test_studies.py`,
  `tests/test_study_corrections.py`, `tests/test_study_retention.py`, `tests/test_study_integration.py`,
  `tests/test_generality.py`, `tests/test_specimen_relabel.py` (explicit specimen ID corrections: without the
  instruction a new specimen; with it the same internal specimen, the worked example's 8/6/4 unchanged, two
  versions, the earlier ID shown; each refusal, empty IDs, the 20,000-character field, a repeated correction; the
  command line; restaging and Apply mapping; a report frozen before keeps the earlier ID; an interrupted commit
  leaves the study unchanged; IDs read at each revision after a chain A → B → C, after A → B → A, after a freed ID
  was taken by a new specimen, and with the same ID in two source systems; the pooled-file refusal and its ways
  through; an earlier revision keeping its pooled links; the stale-analysis guard; the History search by an
  earlier ID). They cover, through the web routes and `manage_studies.main` with files and a fake
  MAFFT: Batch A then Batch B (8/6/4 → 10/8/6, 75%), repeats and stale snapshots, CLEAR, concurrent duplicate
  commits of one batch,
  corrections of sequences, metadata, variant and depth files and the reference with earlier reports unchanged,
  identity across source systems, mapping in batches, settings, filters and filtered exports, a second cohort
  through both the one-off route and the study route with page, CSV, PDF, workbook, and JSON agreeing, an access
  matrix of 26 endpoints × 5 roles plus CSRF, restart with an expired cache, backup and restore into a clean
  location followed by opening the study and a report through the routes, the command line (import, CLEAR,
  verify, retention report), 200-character names, a 1,000-row register (preview 0.1 s; commit and study page
  1.1–1.3 s on this computer), gzip files, synthetic provenance through every export, and the review findings
  of the five fix rounds (archived-study refusals on the web and the command line, the last active owner,
  too-large IDs, settings input checks, Nextstrain address checks, multi-reference corrections, depth tables after
  a relabel, unstored uploads, the empty register, the code version, the account commands, `SIMULATED_`
  download names, export buttons after a later analysis, pooled specimens without a sequencing status, one key per
  typing context, the guard's source rule, the kept reference's own profile and masked-site files, a very long
  `STUDY_RETENTION_DAYS`, an individual ID correction beside an unreadable retained file, and the pooled-link rule
  for a pooled variant table kept whole), and the closing correction's two findings (the pooled-link rule for an
  iVar table split by its sample column, including a specimen column under another header; the reason of each
  file retired by a reference correction that keeps one reference, on the History page, the retained report page,
  and in the run's inputs list).
- **Sign-in change (December 7, 2026; see "Sign-in").** The whole suite was run after this change (the count
  above). Before that, the checker who confirmed the last repair ran, on this computer, with the real
  MAFFT and with Google simulated by a fake provider object (no network): `tests.test_sso` with
  `tests.test_sign_in_security`, "Ran 127 tests in 113.650s", "OK"; every module that signs in to saved studies
  (`tests.test_study_integration`, `test_studies`, `test_study_corrections`, `test_study_retention`,
  `test_specimen_relabel`, `test_generality`, `test_results_layout`), "Ran 342 tests in 1237.752s", "OK"; and the
  upload, review and results page modules, "Ran 278 tests in 287.898s", "OK". The same checker changed the
  repaired checks one at a time in a scratch copy and saw each change caught by its test (11 of 11); the final
  checker before it did the same for the first repair and for the design's security checklist. The final checker
  also walked the routes with the Flask test client (each refusal showed its sentence; the fifth wrong password
  showed the wait) and once in headless Chrome against local servers on 127.0.0.1, with a stand-in Google page on
  `localhost` (the invited address signed in and reached My studies; the wait page; no page scrolls sideways at
  1440 or 360 px; captures in `docs/surveillance_evidence/`).
- **Keeping a one-off analysis (2026-12-17; see "Keeping a one-off analysis in a saved study").** It was tested
  locally with the Flask test client, with HTTP requests to the application running on 127.0.0.1 and with headless
  Chrome against it, each time with a temporary SQLite database and a local files folder, with the simulated
  example files, invented test files and password accounts. It is not configured or observed on the hosted site,
  where saved studies stay switched off; PostgreSQL was not used in these tests.
  Tests: `tests/test_keep_in_study.py` (48 tests: the expiry timer, the owner of an upload, the record of the
  files, the channel, whose uploads a run deletes, the box and every sentence by state, the keep page, a new and an
  existing study, refusals, double submits, simulated files, the start as `python app.py`). Builders and checkers
  changed the code one place at a time in copies and saw nearly every change caught by a test; not caught: the
  largest-number check of the chosen study (SQLite answers 404 anyway; the check is for PostgreSQL) and two places
  left without a test by agreement (the code there was read and is right). The independent checks ran the app on
  127.0.0.1 with two or three accounts: whose files, with the folder on disk; double submits (3 rounds of 8
  threads: one study, one batch each); 150 s of four members and two visitors with a 14 s lifetime (no wrong owner
  or file, no folder left); CSRF, redirects and odd names; the staging token in no page, address or log line; the
  expiry with no request (a 20 s lifetime: both folders gone at 21 s). A visitor's run of 8 example and upload
  paths gave byte-identical downloads before and after the change, and the same files kept and imported through
  the batch form gave the same overview numbers and 100 byte-identical result files (both measured before the
  repairs after the three checks, which changed no file under `genomics/` or `literature/`; not measured again).
  Headless Chrome at 1440 and 360 px, light and dark, and with JavaScript off: no page wider than the window, no
  console error, the box and the form hidden in print. The badge on the specimen and "Add or update a batch"
  pages was added after these checks, with a test that failed before; the whole suite (the count above) covers
  it, no browser check does.
- **Updating a study from a file link (2026-12-18; see that section above).** It was tested locally with the Flask
  test client, with the reader given its answers by a stand-in (a scripted host on a socket pair, or a replaced
  fetch), and by independent checkers with an https server on 127.0.0.1 with a test certificate and with headless
  Chrome against the application on 127.0.0.1, each time with a temporary SQLite database and a local files folder,
  invented register and scientific files, a labeled synthetic Nextstrain build and password accounts. No test
  contacts a public address. It is not configured or observed on the hosted site, where saved studies stay switched
  off; PostgreSQL was not used in these tests. Tests: five modules with 97 test functions,
  `tests/test_source_fetch.py` (16: the reader against a scripted host), `tests/test_study_sources.py` (35),
  `tests/test_fetch_source_command.py` (11), `tests/test_nextstrain_build.py` (24) and `tests/test_source_files.py`
  (11); `tests/fixtures/nextstrain/synthetic_build.json` is a labeled synthetic build. The tests of D2b, D3a, D3b
  and D4b were written first and seen failing; those of the file reader (D1), the saved address (D2a) and the build
  reader (D4a) were shown failing on changed code (mutations) instead. Builders and checkers changed the code one
  place at a time in copies (more than 200 changes); the changes that no test caught are listed in
  `.claude/specs/accounts/build_D/`, among them where the reader checks the size (the same refusal comes after at
  most about 1 MB more is read). The independent checks, with a guard that stopped every connection outside
  127.0.0.1: redirects to private addresses, dripped, endless and cut answers, too large and compressed answers, a
  wrong certificate; a token planted in the addresses was found only in the owner's settings form and in
  `study_sources` (and in the database's backups and write-ahead file; see the limits); four requests at once while
  a source dripped for 60 s were answered; CSRF, roles, a former owner and an archived study. The same files by
  hand and through the file link gave equal numbers, overview CSV and run files; the pages and downloads of a study
  without a source, or with the build not ticked, were equal to those before the change apart from times, tokens,
  result numbers and file checksums (the settings page has the new fields). Headless Chrome at 1440 and 360 px,
  light and dark: no page wider than the window, no console error, the box closed and not printed, the button
  reached by Tab. Confirmation after the repairs: 35 modules, 785 tests, OK, and 39 modules, 853 tests in 2,042 s,
  OK.
- **Browser.** Headless Chrome on one Windows computer only, saved and served pages at widths 320 to 2560 px: no
  page-level horizontal scrolling on the one-off, study, register-only, settings, batch preview, and filtered
  pages. After the fifth fix round, on the finished tree: 200% browser zoom at 768, 1280, 1440, and 1920 px, 400%
  at 1280 px, and 200% text size at 1280 and 360 px on the one-off results page, a study page, the batch form, and
  the settings page (28 page and condition pairs), plus 6 conditions with every interactive-chart picker open (the
  one-off page and a study page, each at 360 px with 200% text, at 320 px, and at 400% zoom at 1280 px): in all
  34, no page-level sideways scrolling and no overlapping or unreachable control. Controls measured per condition:
  192 on the one-off page, 148 on the study page, 19 on the batch form, 25 on the settings page, and 212 and 154
  with the pickers open; the measuring script leaves out only a control inside an open picker list that is
  scrolled out of sight inside that list, records each by name, and left out 2 (one-off page at 360 px with 200%
  text). An open picker list stays inside the page, and at 360 px with 200% text its "All" and "None" buttons and
  option labels no longer break inside words (details in `docs/SURVEILLANCE_CAPABILITIES.md`). Letter and A4 PDFs of the one-off page, a study
  page, and a retained report were printed and measured: no page except the last is more than about one third
  blank (highest 32%). No other browser, no real devices, and no screen reader were tested.

## Not done or not verified

- No production persistence. PostgreSQL was tried on this computer only, not on a host; object storage and a real
  host without a persistent disk are not tested (see above).
- Nothing of the Render trial (`render.yaml`) was created or tried on Render when this was written: the Blueprint
  was never used, and no database, no new web service and no Google registration exist. See "A free trial on
  Render and PostgreSQL tried locally".
- On PostgreSQL the database's own error text can name stored values (a DETAIL line such as "Failing row contains
  (...)" or "Key (...)=(...) already exists."), which `hide_parameters` does not hide. The rule that a failed
  statement's message names no value (a study's source address can hold the secret of a share link) is therefore
  tested and true on SQLite only; no known path produces such an error on the table of study sources. Not
  changed.
- Two sessions importing into one study at the same time are not tested (SQLite runs one writer at a time;
  PostgreSQL untested).
- A batch still staged when its study is archived stays staged; `retention-report` lists it.
- Zoom was checked at the widths listed above only, in headless Chrome; viewport, zoom, and print checks are not
  automated.
- The filter form offers one site and one source at a time (the address accepts several).
- The page names the first 50 unlinked representatives (the overview CSV lists all of them, with the ambiguous
  pooled links and the IDs used by several sources); counts are complete.
- CSV files have no byte-order mark; some spreadsheet programs need their UTF-8 import option.
- The options of the batch form's import mode and scientific-files selects and of the settings page's genome
  scope and QC origin selects are now short. The batch form's reference-change select ("If the reference genome
  sequence changes, …") still has long option texts that are cut while closed at 320 and 360 px and at 200% text
  size at 360 px.
- The command line has no 20-file limit per batch (the web form has one).
- After an explicit correction of a pooled specimen's ID, pooled links are shown again only after a new detailed
  analysis; pooled files must name the new ID themselves (nothing is translated). The pooled-link rule does not
  read a VCF or a wide or count layout, and it reads the specimen column of an iVar table only under the exact
  name `Specimen_ID` (see "Limits" above).
- History search: since a later commit on the same branch (December 18, 2026) it uses `icontains`, so letter case
  does not matter on PostgreSQL either, for current and earlier IDs (tested on a local PostgreSQL server).
- A register batch with headings and no rows is recorded as "rejected" with "Nothing was imported."
- A mapped `.xlsx` register in a study batch was not tested.
- One representative genome per specimen. Account management is command-line only.
- Sign-in (December 7, 2026): not tried against Google itself; not configured on the hosted site; PostgreSQL
  only through the tests on this computer (December 18, 2026); the failure record of the wait rule is in the
  memory of one worker process and a restart forgets it; no deletion of accounts; a copied cookie works for up to
  31 days unless the account signs out, is deactivated or
  gets a new password; a pending Google sign-in can be replayed from a cookie copied before the callback (Google's
  single-use code is the remaining guard); the development server prints the callback's `state` and `code`;
  password sign-in off with Google sign-in off leaves no way to sign in; after a restore `SECRET_KEY` must be
  changed by hand. See "Known limits of the sign-in change".
- Keeping a one-off analysis (2026-12-17): not configured or observed on the hosted site; PostgreSQL, gunicorn and
  browsers other than Chrome not tested. Left out: removing a member from a study, a privacy page, and deleting
  a study, batch, file or account by its owner (only the administrator can remove stored files); keeping after
  the publication step. The results page itself is not copied: the study reads the files again with the default
  settings. A register with several snapshot dates is refused. One kept set per member, and it takes one of the 6
  upload places for up to 30 minutes. After a Discard the files must be uploaded again to copy them elsewhere. The
  staged files, the timer and the two locks live in one server process (the Docker image runs one worker);
  several worker processes would break keeping. When the server stops, the timer is lost; a leftover folder is
  deleted by the first upload that finds it older than 30 minutes, as before. On Windows a file that is open at
  the expiry keeps its folder until such an upload. An owner who adds a member by user name still learns whether
  that account exists (unchanged, by ruling). With saved studies off and `RENDER` set, the log line "Saved studies
  stay off on this host …" is written once more per run than before.
- Updating a study from a file link (2026-12-18): no schedule is configured; the Windows Task Scheduler steps and
  the cron line of the design (`.claude/specs/accounts/design_D_updating.md`, a local record that is not in git;
  the cron line uses `flock`, which macOS does not have) are instructions that were not run, and a host's separate
  cron service cannot reach the study disk. Not tried with a real laboratory file or the collaborator's build; no
  real name lookup beyond the one public read. Not exercised: PostgreSQL on a host (the tests of study sources ran
  on a local PostgreSQL server on December 18, 2026), Linux, Docker, gunicorn, several worker processes, the
  hosted site, a host with 512 MB. Memory: the heaviest build the limits allow needed about 240 MB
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
  reader, touch and a real print dialog were not tried. See "Updating a study from a file link".
