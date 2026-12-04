"""Persistent surveillance studies: retained specimens, import batches, revisions, analysis runs, and reports.

The existing one-off analysis (upload -> review -> results, kept in memory for about 10 minutes) is
unchanged. A *study* keeps its data: every committed import batch becomes a numbered dataset revision,
specimen changes are recorded as immutable versions, analysis runs and reports are tied to the revision
they used, and their files live in a durable artifact store.

Modules: config (environment settings), models (SQLAlchemy tables), db (engine, sessions, migrations),
storage (durable files), ingest (reusable batch import: preview and commit), state (study state at a
revision and the overview built from it), inputs (scientific files as correctable units: what is active at a
revision, and what a batch would add, correct, or replace), assembly (the active scientific inputs of a revision
written as files for a detailed analysis, with their manifest), reports (retained report snapshots),
auth (users, roles, CSRF), backup (backup, restore, integrity check).
"""
