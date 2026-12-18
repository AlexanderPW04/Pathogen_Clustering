"""Database tables for persistent studies (SQLAlchemy 2.0; created by the Alembic migrations in migrations/).

A current-state table (Specimen) plus immutable history (DatasetRevision, SpecimenVersion, ImportBatch,
AnalysisRun, Report) is enough: nothing is updated in place except the current state, and every change to it
is recorded as a new version tied to the revision and batch that made it.

QC outcomes and genotype assignments (with their rule, typing scheme, version, and the batch they came from)
are fields of a specimen; their history is the specimen's versions.
"""

from datetime import datetime, timezone

from flask_login import UserMixin
from sqlalchemy import (JSON, Boolean, CheckConstraint, DateTime, ForeignKey, Index, Integer, String, Text,
                        UniqueConstraint, text)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

ROLES = ("owner", "uploader", "viewer")
BATCH_STATUSES = ("staged", "committed", "no-op", "rejected", "failed", "discarded")
RUN_STATUSES = ("running", "succeeded", "failed")
# What a batch's scientific files are: new data, a record-level correction, or a declared file replacement.
SCIENTIFIC_MODES = ("add", "correct", "replace")


def utc_now():
    return datetime.now(timezone.utc)


def stored(value, default):
    """The value of a column added by a later migration; NULL (a row written before it) reads as `default`.

    Used for the nullable columns of migration 0002: stored(study.context, {}), stored(batch.scientific_mode, "add").
    """

    return default if value is None else value


class Base(DeclarativeBase):
    pass


class User(UserMixin, Base):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(primary_key=True)
    username: Mapped[str] = mapped_column(String(80), unique=True)
    password_hash: Mapped[str] = mapped_column(String(255))
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    # Raised at sign-out, deactivation, reactivation and a new password (design B5): the sign-in cookie holds the
    # number it was made with, so every older copy of the cookie stops working. Rows older than migration 0003
    # read 0 (server default).
    session_version: Mapped[int] = mapped_column(Integer, default=0, server_default="0")

    @property
    def is_active(self):
        return bool(self.active)

    def get_id(self):
        """What Flask-Login keeps in the sign-in cookie: "<id>:<session_version>" (read back by app.load_user)."""

        return f"{self.id}:{stored(self.session_version, 0)}"


class Study(Base):
    __tablename__ = "studies"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    description: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    created_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    # How long committed data are kept; None = until an owner deletes the study (never purged automatically).
    retention_days: Mapped[int | None] = mapped_column(Integer)
    archived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    synthetic: Mapped[bool] = mapped_column(Boolean, default=False)
    # Incremented at the start of every commit: the row lock serializes commits to one study.
    lock_version: Mapped[int] = mapped_column(Integer, default=0)
    # Declared scientific context (pathogen, genome scope, QC policy, typing scheme, ...); NULL = not specified.
    context: Mapped[dict | None] = mapped_column(JSON)
    # The study's own Nextstrain connection (dataset URL, build label and date, included genome IDs); NULL = none.
    nextstrain: Mapped[dict | None] = mapped_column(JSON)
    memberships = relationship("Membership", back_populates="study", cascade="all, delete-orphan")


class Membership(Base):
    __tablename__ = "memberships"
    __table_args__ = (UniqueConstraint("study_id", "user_id"),
                      CheckConstraint("role IN ('owner', 'uploader', 'viewer')", name="ck_membership_role"))
    id: Mapped[int] = mapped_column(primary_key=True)
    study_id: Mapped[int] = mapped_column(ForeignKey("studies.id", ondelete="CASCADE"))
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    role: Mapped[str] = mapped_column(String(20))
    study = relationship("Study", back_populates="memberships")
    user = relationship("User")


class ExternalIdentity(Base):
    """A Google sign-in linked to an account (migration 0004). A person is found only by (issuer, subject), never
    by e-mail address; the e-mail is kept as last seen, for the administrator only."""

    __tablename__ = "external_identities"
    __table_args__ = (UniqueConstraint("issuer", "subject", name="uq_external_identity"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    issuer: Mapped[str] = mapped_column(String(255))
    subject: Mapped[str] = mapped_column(String(255))
    email: Mapped[str | None] = mapped_column(String(320))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    last_sign_in_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Invitation(Base):
    """An invited e-mail address (manage_studies.py invite; migration 0004). It opens only the first Google sign-in
    with that verified address; user_id is set only by `invite --user` (the administrator's explicit link to an
    existing account); used_at and used_by_id record the sign-in that used it."""

    __tablename__ = "invitations"
    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(String(320), unique=True)  # normalized (studies.sso.normalize_email)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    used_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))


class ImportBatch(Base):
    __tablename__ = "import_batches"
    __table_args__ = (
        # A batch key is used once per study and source: re-importing it is a no-op or a conflict, never a new batch.
        Index("uq_committed_batch_key", "study_id", "source_namespace", "batch_key", unique=True,
              sqlite_where=text("status = 'committed'"), postgresql_where=text("status = 'committed'")),
        CheckConstraint("mode IN ('delta', 'snapshot')", name="ck_batch_mode"),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    study_id: Mapped[int] = mapped_column(ForeignKey("studies.id", ondelete="CASCADE"), index=True)
    source_namespace: Mapped[str] = mapped_column(String(120))
    batch_key: Mapped[str] = mapped_column(String(200))
    mode: Mapped[str] = mapped_column(String(20))
    source_snapshot: Mapped[str] = mapped_column(String(10))  # YYYY-MM-DD: when the source assessed the statuses
    # manual, cli, one-off (kept analysis), feed (read from a study's source file), (future) api
    channel: Mapped[str] = mapped_column(String(20), default="manual")
    status: Mapped[str] = mapped_column(String(20), default="staged")
    content_hash: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    created_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    committed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # The revision this batch created (DatasetRevision.batch_id is the foreign key; a second one here would make
    # the two tables depend on each other).
    revision_id: Mapped[int | None] = mapped_column(Integer)
    summary: Mapped[dict] = mapped_column(JSON, default=dict)  # counts, preview, problems, conflicts
    message: Mapped[str] = mapped_column(Text, default="")
    # What the batch's scientific files are (SCIENTIFIC_MODES); NULL = "add" (batches older than migration 0002).
    scientific_mode: Mapped[str | None] = mapped_column(String(20))
    correction_note: Mapped[str | None] = mapped_column(Text)  # why: required for "correct" and "replace"


class DatasetRevision(Base):
    __tablename__ = "dataset_revisions"
    __table_args__ = (UniqueConstraint("study_id", "number"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    study_id: Mapped[int] = mapped_column(ForeignKey("studies.id", ondelete="CASCADE"), index=True)
    number: Mapped[int] = mapped_column(Integer)
    batch_id: Mapped[int] = mapped_column(ForeignKey("import_batches.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)


class Specimen(Base):
    __tablename__ = "specimens"
    __table_args__ = (
        UniqueConstraint("study_id", "source_namespace", "external_id"),
        # One representative genome represents one specimen within a study.
        Index("uq_representative_sequence", "study_id", "representative_sequence_id", unique=True,
              sqlite_where=text("representative_sequence_id IS NOT NULL"),
              postgresql_where=text("representative_sequence_id IS NOT NULL")),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    study_id: Mapped[int] = mapped_column(ForeignKey("studies.id", ondelete="CASCADE"), index=True)
    source_namespace: Mapped[str] = mapped_column(String(120))
    external_id: Mapped[str] = mapped_column(String(200))
    sample_kind: Mapped[str] = mapped_column(String(20))
    representative_sequence_id: Mapped[str | None] = mapped_column(String(200))
    collection_date: Mapped[str | None] = mapped_column(String(10))
    received_date: Mapped[str | None] = mapped_column(String(10))
    location_name: Mapped[str | None] = mapped_column(String(200))
    sequenced: Mapped[str] = mapped_column(String(10), default="unknown")
    qc_status: Mapped[str] = mapped_column(String(10), default="unknown")
    qc_rule: Mapped[str | None] = mapped_column(String(200))
    genotype: Mapped[str | None] = mapped_column(String(200))
    typing_scheme: Mapped[str | None] = mapped_column(String(200))
    typing_version: Mapped[str | None] = mapped_column(String(200))
    source_snapshot: Mapped[str] = mapped_column(String(10))
    created_revision_id: Mapped[int] = mapped_column(ForeignKey("dataset_revisions.id"))
    updated_revision_id: Mapped[int] = mapped_column(ForeignKey("dataset_revisions.id"))


class SpecimenVersion(Base):
    """The full state of one specimen after one revision changed it (immutable)."""

    __tablename__ = "specimen_versions"
    __table_args__ = (UniqueConstraint("specimen_id", "revision_id"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    specimen_id: Mapped[int] = mapped_column(ForeignKey("specimens.id", ondelete="CASCADE"), index=True)
    revision_id: Mapped[int] = mapped_column(ForeignKey("dataset_revisions.id"), index=True)
    batch_id: Mapped[int] = mapped_column(ForeignKey("import_batches.id"))
    values: Mapped[dict] = mapped_column(JSON)
    changed: Mapped[list] = mapped_column(JSON)  # field names changed by this version
    cleared: Mapped[list] = mapped_column(JSON, default=list)  # fields explicitly cleared (CLEAR in the file)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)


class SequenceRecord(Base):
    """An uploaded sequence record or pooled library, distinct from the biological specimen."""

    __tablename__ = "sequence_records"
    __table_args__ = (UniqueConstraint("study_id", "kind", "record_id"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    study_id: Mapped[int] = mapped_column(ForeignKey("studies.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(30))  # individual_sequence | pooled_library
    record_id: Mapped[str] = mapped_column(String(200))
    # Never filled: a pooled library is linked by the Specimen_ID in the file index (studies/inputs.py), not here.
    specimen_external_id: Mapped[str | None] = mapped_column(String(200))
    artifact_id: Mapped[int | None] = mapped_column(ForeignKey("artifacts.id"))
    first_batch_id: Mapped[int] = mapped_column(ForeignKey("import_batches.id"))


class AnalysisRun(Base):
    __tablename__ = "analysis_runs"
    id: Mapped[int] = mapped_column(primary_key=True)
    study_id: Mapped[int] = mapped_column(ForeignKey("studies.id", ondelete="CASCADE"), index=True)
    revision_id: Mapped[int] = mapped_column(ForeignKey("dataset_revisions.id"))
    status: Mapped[str] = mapped_column(String(20), default="running")
    parameters: Mapped[dict] = mapped_column(JSON, default=dict)
    code_version: Mapped[str] = mapped_column(String(80), default="")
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    error: Mapped[str] = mapped_column(Text, default="")
    analyzed: Mapped[dict] = mapped_column(JSON, default=dict)  # IDs of sequences and pooled specimens analyzed
    triggered_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    # Which files and record versions this run used (studies.assembly), and one checksum over them.
    input_manifest: Mapped[dict | None] = mapped_column(JSON)
    inputs_digest: Mapped[str | None] = mapped_column(String(64))


class Report(Base):
    """A retained report snapshot: its numbers never change after later imports or corrections."""

    __tablename__ = "reports"
    id: Mapped[int] = mapped_column(primary_key=True)
    study_id: Mapped[int] = mapped_column(ForeignKey("studies.id", ondelete="CASCADE"), index=True)
    revision_id: Mapped[int] = mapped_column(ForeignKey("dataset_revisions.id"))
    analysis_run_id: Mapped[int | None] = mapped_column(ForeignKey("analysis_runs.id"))
    kind: Mapped[str] = mapped_column(String(20))  # overview (at each commit) | analysis (after a detailed run)
    title: Mapped[str] = mapped_column(String(300))
    overview: Mapped[dict] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)


class Artifact(Base):
    """A durable file: the database keeps its key and checksum; the bytes live in the artifact store."""

    __tablename__ = "artifacts"
    __table_args__ = (Index("ix_artifact_study_sha", "study_id", "sha256"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    study_id: Mapped[int] = mapped_column(ForeignKey("studies.id", ondelete="CASCADE"))
    kind: Mapped[str] = mapped_column(String(40))  # upload | processed_input | report_file | analysis_snapshot
    role: Mapped[str | None] = mapped_column(String(40))  # register, fasta, metadata, snv, ... for uploads
    filename: Mapped[str] = mapped_column(String(255))
    media_type: Mapped[str] = mapped_column(String(120), default="application/octet-stream")
    sha256: Mapped[str] = mapped_column(String(64))
    size: Mapped[int] = mapped_column(Integer)
    storage_key: Mapped[str] = mapped_column(String(200))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    batch_id: Mapped[int | None] = mapped_column(ForeignKey("import_batches.id"))
    analysis_run_id: Mapped[int | None] = mapped_column(ForeignKey("analysis_runs.id"))
    report_id: Mapped[int | None] = mapped_column(ForeignKey("reports.id"))
    # Scientific uploads: the records or libraries in the file with a checksum each (studies.inputs.unit_index),
    # written when the batch is staged. NULL for files committed before migration 0002 (computed when needed).
    units: Mapped[dict | None] = mapped_column(JSON)


class InputSupersession(Base):
    """A correction decision: from `revision_id` on, one unit of an earlier scientific file is no longer used.

    Rows are only ever added, inside the commit of the batch that decided them, so the inputs of an earlier
    revision always resolve the same way. unit_key "*" means the whole file.
    """

    __tablename__ = "input_supersessions"
    __table_args__ = (UniqueConstraint("superseded_artifact_id", "role", "unit_key", name="uq_input_supersession"),
                      Index("ix_input_supersessions_study_role", "study_id", "role"))
    id: Mapped[int] = mapped_column(primary_key=True)
    study_id: Mapped[int] = mapped_column(ForeignKey("studies.id", ondelete="CASCADE"))
    revision_id: Mapped[int] = mapped_column(ForeignKey("dataset_revisions.id"))
    batch_id: Mapped[int] = mapped_column(ForeignKey("import_batches.id"))
    role: Mapped[str] = mapped_column(String(40))
    unit_kind: Mapped[str] = mapped_column(String(30))  # record | library | library_reference | file | reference
    unit_key: Mapped[str] = mapped_column(String(500))
    superseded_artifact_id: Mapped[int] = mapped_column(ForeignKey("artifacts.id"))
    replacement_artifact_id: Mapped[int | None] = mapped_column(ForeignKey("artifacts.id"))
    reason: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)


class StudyChange(Base):
    """History of a study's settings (context, Nextstrain connection, synthetic flag): who changed what, when."""

    __tablename__ = "study_changes"
    id: Mapped[int] = mapped_column(primary_key=True)
    study_id: Mapped[int] = mapped_column(ForeignKey("studies.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    kind: Mapped[str] = mapped_column(String(40))
    before: Mapped[dict | None] = mapped_column(JSON)
    after: Mapped[dict | None] = mapped_column(JSON)


class SourceMapping(Base):
    """The register column mapping last confirmed for one source system (the proposal for its next batch)."""

    __tablename__ = "source_mappings"
    __table_args__ = (UniqueConstraint("study_id", "source_namespace", name="uq_source_mapping"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    study_id: Mapped[int] = mapped_column(ForeignKey("studies.id", ondelete="CASCADE"), index=True)
    source_namespace: Mapped[str] = mapped_column(String(120))
    mapping: Mapped[dict | None] = mapped_column(JSON)
    original_headers: Mapped[list | None] = mapped_column(JSON)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    updated_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))

class StudySource(Base):
    """A file the study reads from an address its owner saved (account group D; migration 0005). A row means: this
    source is read; no row: it is not. One row per study and kind: "register" (the specimen register) or
    "nextstrain" (the collaborator's build, read from step D4b on).

    The address is plain text here and so in every backup; pages show members only its host. A check claims the
    row by writing its start time into check_started_at, and every later write of that check names that time (a
    ticket): saving other values clears the claim, so a late check writes nothing on the new values."""

    __tablename__ = "study_sources"
    __table_args__ = (UniqueConstraint("study_id", "kind", name="uq_study_source"),
                      CheckConstraint("kind IN ('register', 'nextstrain')", name="ck_study_source_kind"))
    id: Mapped[int] = mapped_column(primary_key=True)
    study_id: Mapped[int] = mapped_column(ForeignKey("studies.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(20))
    # What to read: for a register its source system and import mode; for a build one label field.
    address: Mapped[str] = mapped_column(String(500))
    source_namespace: Mapped[str | None] = mapped_column(String(120))
    mode: Mapped[str | None] = mapped_column(String(20))
    files: Mapped[list | None] = mapped_column(JSON)  # further files of the detailed analysis (step D3b)
    label_field: Mapped[str | None] = mapped_column(String(200))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    updated_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    check_started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))  # the claim; runs out
    last_checked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_trigger: Mapped[str | None] = mapped_column(String(20))  # button | command
    last_checked_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    last_result: Mapped[str | None] = mapped_column(String(40))
    last_message: Mapped[str | None] = mapped_column(Text)  # the reason of a problem; empty without one
    last_changed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_revision: Mapped[int | None] = mapped_column(Integer)  # the last check that made a revision
    last_sha256: Mapped[str | None] = mapped_column(String(64))  # the files last accepted, never a refused file
    refused_sha256: Mapped[str | None] = mapped_column(String(64))
    refused_revision: Mapped[int | None] = mapped_column(Integer)
    kept: Mapped[dict | None] = mapped_column(JSON)  # nextstrain only: update date and [name, label] per sample
