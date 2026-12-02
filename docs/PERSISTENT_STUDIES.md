# Persistent surveillance studies (2026-12-02)

Branch `feat/surveillance-overview`. A *study* keeps its data between visits. Each committed import batch becomes a
numbered **data revision**. Specimen changes are kept as immutable versions. Detailed analyses and reports are
tied to the revision they used, and their files are kept in a durable artifact store. The one-off analysis
(upload → review → results, held in memory for about 10 minutes) and the public synthetic examples are unchanged
and need no account.

## What a user sees

- **Saved studies** link in the page header. After signing in: *My studies* (role, current revision, last
  import) and *Create a study*.
- **Study results page** (`/studies/<id>`). This is the existing results page with a study header on top:
  - study name and data scope ("cumulative through revision N");
  - newest source snapshot, last committed import (time and batch key), and when the detailed analysis ran;
  - a **freshness line**, for example "Overview includes revision 2; detailed analysis last completed for
    revision 1.", plus the failure reason when a newer detailed analysis failed;
  - controls: *Add or update a batch*, *Run detailed analysis for revision N*, *History and reports*.

  The **surveillance overview is always computed from the current revision**. The detailed sections underneath
  come from the newest successful detailed analysis, with their revision stated.
- **Add or update a batch.** Enter the source system, a batch key, the source snapshot date, and the mode (update
  or full snapshot). Upload the register (with only new or changed rows) and any new sequences, metadata,
  variant files, or a reference. Then check the **preview** (new, changed with old → new values, unchanged,
  conflicts, problems, specimens absent from a snapshot) and **Commit** or **Discard**.
- **History and reports.** Shows every batch (status, revision, channel, result), every detailed analysis (status,
  revision, code version, error), and the retained reports. It also offers per-specimen version history, members
  (owners add viewers, uploaders, or owners), archiving, and the retention note.
- **Retained report** pages show the frozen overview of their revision, with its CSV, PNG, and PDF (after a
  detailed analysis also the full PDF report, workbook, and summary JSON).

## Import rules (studies/ingest.py — one service for the page, the command line, and future connectors)

| Situation | Result |
|---|---|
| Same study + source + batch key + same content again | No-op (nothing changes) |
| Same batch key, different content | Refused: "use a new batch key" |
| Same content under a new key | No-op ("every record matches the study already") |
| Known specimen changes (for example pending → sequenced) | The specimen is updated, and a new version is kept; never a second specimen |
| A second library or sequence for a specimen | A sequence record; never a new specimen |
| Rows missing from a later batch (update or snapshot mode) | Nothing is deleted. Snapshot mode reports how many are absent. |
| Blank cell | Keeps the established value |
| `CLEAR` in a cell | Clears that value on purpose (status fields become "unknown"); recorded in the version's `cleared` list |
| Batch snapshot older than a specimen's newest snapshot, and it would change that specimen | Refused, listing the conflicts. A newer snapshot that confirms values also blocks older changes. |
| A representative sequence already used by another specimen in the study | Refused (conflict) |
| Invalid register (values, dates, duplicates, required columns) | Refused at preview; nothing imported |
| Specimen ID | Unique within (study, source system); kept as text, never normalized |

**Commits.** A commit is one database transaction. It takes the study's lock (SQLite: `BEGIN IMMEDIATE`;
PostgreSQL: a row update on the study), then re-checks the batch against the state as it is *now*, so an import
made in the meantime is never overwritten. Uniqueness constraints back this up for batch keys, specimens, revision
numbers, and representative sequences. Uploaded files are written to the artifact store and re-read against their
checksums before the batch is marked committed. If anything fails, nothing of the batch is committed. A concurrent
duplicate ends as `failed` or `no-op`, never as double counts.

**Detailed analysis** (`Run detailed analysis`, or `study_views.run_detailed_analysis`):
- **Inputs.** The study's cumulative scientific files: all sequence and pooled variant files; one reference,
  annotation, profile set, and masked-site list (different ones are a conflict); and metadata and per-position
  tables combined by rows (different rows for one ID are a conflict).
- **Run.** The inputs pass through the existing review and the existing pipeline, with the register state of
  that revision.
- **Storage.** The run's result files, its results page, the PDF report, the workbook, the summary JSON, and
  the overview report are stored.
- **Failure.** A failed run is recorded with its reason, and the last successful analysis stays in use.
- **Cost.** An analysis runs only when a user presses the button (or calls the function), never on a page view.

## Data model (studies/models.py; migration migrations/versions/0001_persistent_studies.py)

`users`, `studies`, `memberships` (owner / uploader / viewer), `import_batches` (source, key, mode, source snapshot,
channel, status, content hash, preview summary, revision), `dataset_revisions`, `specimens` (current state),
`specimen_versions` (immutable: values, changed, cleared, batch, revision), `sequence_records` (FASTA records and
pooled libraries, separate from specimens), `analysis_runs` (revision, status, parameters, code version, times,
error, analyzed IDs), `reports` (frozen overview JSON), `artifacts` (kind, role, file name, SHA-256, size,
storage key, and the batch, run, or report it belongs to). QC outcomes and genotype assignments (with rule,
scheme, version, source batch) are specimen fields; their history is the specimen versions.

## Configuration (studies/config.py; studies.example.env has placeholders only)

| Variable | Meaning | Default |
|---|---|---|
| `STUDY_DATABASE_URL` | SQLAlchemy URL; PostgreSQL in a shared deployment (`postgresql+psycopg://…`) | `sqlite:///instance/studies.db` |
| `STUDY_ARTIFACT_DIR` | Durable folder for retained files (a persistent volume in deployment) | `instance/artifacts` |
| `SECRET_KEY` | Signs login cookies; set it so sign-ins survive restarts | random per process |
| `SESSION_COOKIE_SECURE` | `true` behind HTTPS | off |
| `STUDY_RETENTION_DAYS` | Retention period recorded on new studies | none |
| `STUDIES_ENABLED` | `false` switches studies off | on |

`instance/` is git-ignored. **On Render** (where `RENDER` is set), studies stay **off** until `STUDY_DATABASE_URL` and
`STUDY_ARTIFACT_DIR` are configured. The page then says that durable storage has not been set up. A service's own
disk is not durable across restarts and deploys, so the database and the files are never put there silently.

New dependencies: SQLAlchemy 2.0.36 (models), Alembic 1.14.0 (migrations), Flask-Login 0.6.3 (sign-in sessions),
psycopg 3.2.3 (PostgreSQL driver; installed but **not run against a PostgreSQL server** here). Passwords use
Werkzeug's scrypt hashing; forms that change data carry a CSRF token. No external CDN was added, and the CSP is
unchanged.

## Accounts and access

```
python manage_studies.py migrate
python manage_studies.py create-user alice           # asks for the password (at least 10 characters)
python manage_studies.py create-study "Arizona 2026" --owner alice
python manage_studies.py add-member 1 bob viewer
```

- Owners can also add members on the History page.
- Every study, batch, history, specimen, report, and file route checks membership. A non-member gets 404 (the
  study's existence is not revealed); a viewer trying to import or analyze gets 403.
- Result links of a study's analysis (the shared `/results/<id>/…` and chart-data routes) need a signed-in member.
  A random link alone is not enough.
- There is no self-registration, password reset, or login rate limiting yet.

## Command-line and future automatic ingestion

`python manage_studies.py import-batch <study> --user U --source S --key K --snapshot YYYY-MM-DD [--mode snapshot]
register.csv [other files]` uses the same import service. A laboratory or pipeline job can call it, or
`studies.ingest.import_batch`, with its own batch keys as checkpoints: a retried batch is a no-op, and a changed
one is refused. **No automatic feed is configured or tested in this repository.** One needs a real source
contract, credentials managed outside the code, change detection, retries, and visible last-success and failure
status. Until then, updates come from manual batches and the command line.

## Retention, archiving, deletion, backup, restore

- **Retention.** Committed data never expire with the 10-minute result cache. Nothing is purged automatically.
  `retention_days` records a study's policy; enforcing deletion is an administrator decision, not a background
  job.
- **Archiving.** An owner can archive a study: it stays readable and accepts no imports.
- **Deletion.** There is no deletion workflow in the web pages. Removing a study is an administrator action on the
  database (all its tables cascade from `studies`), done after a backup.
- **Backup (local SQLite).** `python manage_studies.py backup backup.zip` writes a consistent online copy of the
  database, every referenced artifact, and a manifest with row counts and checksums.
- **Restore.** `python manage_studies.py --database-url sqlite:///clean/studies.db --artifact-dir clean/files restore
  backup.zip` restores into an **empty** location only, re-checks every file's checksum, applies newer
  migrations, and reconciles row counts with the manifest. `python manage_studies.py verify` checks a live
  installation.
- **PostgreSQL deployment.** Back up the database with `pg_dump` and the artifact volume (snapshot or copy) at the
  same time. Restore both, then run `manage_studies.py migrate` and an integrity check (`verify` covers SQLite;
  for PostgreSQL run the same artifact checksum check against the restored volume). This path is documented, not
  tested here.

## Verified locally

- **Tests.** `tests/test_studies.py`, 18 tests on a temporary SQLite database and artifact folder each:
  - Batch A then Batch B gives 10 / 8 / 6, recovery 75%, genotypes A3 / B2 / unassigned 1. DEMO-SP007 is updated,
    with two versions.
  - Batch B again, the same content under a new key, and an older conflicting snapshot change nothing; a reused key
    with different content is refused.
  - Blank cells keep values; CLEAR clears a value with history; a snapshot never deletes; a library never adds a
    specimen; an invalid register imports nothing.
  - An interrupted commit (an error after the first specimen) commits nothing, and a retry succeeds. Three
    concurrent commits of the same batch give one commit and 8 specimens.
  - After a restart with an empty result cache, both batches, the study page, and the retained report files are
    still there. Batch A's report still says 8 / 6 / 4 after Batch B.
  - Backup and restore into a clean location reconcile every row and file. Migrations run twice and match the
    models.
  - Non-members get 404 on the study page, history, report, file, batch, and commit routes; a viewer cannot run an
    analysis; anonymous users go to sign-in; a study's cached result links need a member. Forms without the CSRF
    token are refused. The upload form leads to the preview and the commit.
  - A failed newer analysis keeps the older successful one, and the page says so.
  - A full detailed analysis (MAFFT and the existing pipeline) runs on the cumulative synthetic files, and its page
    and downloads come back after the cache expires.
- **Command line.** migrate, create-study, import-batch (a repeat is a no-op), verify, backup, and restore into a
  clean location (matches the manifest).
- **Browser.** Sign-in, My studies, the study page at desktop and 375 px width (header, freshness warning,
  current-revision overview, detailed sections below), History, the retained revision-1 report (still 8 / 6 / 4 /
  66.7% after the update), and the batch form.

## Not done or not verified

- **No production persistence is configured.** Render's database and storage were not changed (no authorization,
  and the free service has no persistent disk). Studies stay off there until a PostgreSQL database and a persistent
  volume or object store are set up. That is an explicit, possibly paid, setup decision.
- PostgreSQL was not tested (no server available), and there is no object-store backend yet (only the local
  directory class).
- There are no overview date or site filters; overviews cover the whole revision.
- No automatic laboratory feed exists.
- There is no Nextstrain build exchange: only the configured link.
- Account management is command-line only.
- One representative genome per specimen.
- A changed scientific file is combined at analysis time. Conflicting single files (for example two different
  references) stop the analysis with a message rather than being merged.
