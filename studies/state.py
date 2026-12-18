"""A study's specimens at any revision, and the surveillance overview built from them.

The state at revision N is each specimen's newest version whose revision number is at most N. Historical
revisions therefore keep their original values after later corrections. The overview is built with the same
function as the one-off results page (genomics.surveillance_overview.build_overview), so the two cannot differ.

A specimen is (source system, Specimen_ID): two laboratories may use the same ID for different specimens. Every
row therefore carries its source system and a unique key, links to the detailed analysis are resolved with the
source system in view, and a link that could belong to two specimens is reported, never guessed.
"""

from datetime import timedelta, timezone

import pandas as pd
from sqlalchemy import func, select

from genomics.surveillance_overview import (NOT_SHOWN, accepted_parts, address_issue, build_overview,
                                            name_run_counts, plural, renamed_columns, select_scope, split_context, summary_text,
                                            whole_scope)
from studies.config import STALE_RUN_MINUTES, code_version
from studies.ingest import FIELDS, ISO_DATE
from studies.models import (AnalysisRun, DatasetRevision, ImportBatch, SequenceRecord, Specimen, SpecimenVersion,
                            StudySource, stored, utc_now)

COLUMN_OF = {field: column for column, field in FIELDS.items()}
STUDY_SOURCE = "Retained study data"
SYNTHETIC_STUDY = "Synthetic example study (simulated data)"
# The overview object keeps every unlinked link and shared ID (the CSV exports them all); the page names only the
# first 50 of each (templates/_surveillance_overview.html) and says how many more there are.
LISTED = 50
NOT_CONNECTED = "Nextstrain link: not configured."


def specimen_key(source, specimen_id):
    """The identity of one specimen in a study: its source system and its ID there."""

    return f"{source}|{specimen_id}"


def latest_revision(session, study_id):
    return session.scalars(select(DatasetRevision).where(DatasetRevision.study_id == study_id)
                           .order_by(DatasetRevision.number.desc())).first()


def revision_by_number(session, study_id, number):
    return session.scalars(select(DatasetRevision).where(DatasetRevision.study_id == study_id,
                                                         DatasetRevision.number == number)).first()


def id_corrections(session, study_id):
    """[(revision number, source system, earlier ID, new ID)]: the study's specimen ID corrections, oldest first.

    Read from the stored instruction of each committed batch (summary["relabels"]); a batch is committed only
    when every one of its corrections was applied, so no schema change is needed to know an earlier ID.
    """

    rows = session.execute(
        select(DatasetRevision.number, ImportBatch.source_namespace, ImportBatch.summary)
        .join(ImportBatch, DatasetRevision.batch_id == ImportBatch.id)
        .where(DatasetRevision.study_id == study_id, ImportBatch.status == "committed")
        .order_by(DatasetRevision.number)).all()
    return [(number, source, old, new) for number, source, summary in rows
            for old, new in (summary or {}).get("relabels") or [] if new]


def undone_corrections(session, study_id, number):
    """({specimen id: Specimen_ID at revision `number`}, [(revision, specimen id, earlier ID)] undone).

    Starts from today's IDs and undoes the corrections committed after revision `number`, newest first, within
    their source system. Right after the revision of a correction exactly one specimen of that source (one that
    existed then) had the new ID, because a correction never merges two specimens; so walking back newest first
    always finds the one specimen it renamed, even when a freed ID was later given to a new specimen.
    """

    rows = session.execute(
        select(Specimen.id, Specimen.source_namespace, Specimen.external_id, DatasetRevision.number)
        .join(DatasetRevision, Specimen.created_revision_id == DatasetRevision.id)
        .where(Specimen.study_id == study_id)).all()
    names, undone = {row[0]: row[2] for row in rows}, []
    for revision, source, old, new in reversed(id_corrections(session, study_id)):
        if revision <= number:
            break
        renamed = next((specimen for specimen, namespace, _, created in rows
                        if namespace == source and created <= revision and names[specimen] == new), None)
        if renamed is not None:
            names[renamed] = old
            undone.append((revision, renamed, old))
    return names, undone


def earlier_ids(session, study_id, specimen_id):
    """[(earlier ID, revision number)] of one specimen whose ID was corrected, newest first."""

    return [(old, revision) for revision, specimen, old in undone_corrections(session, study_id, 0)[1]
            if specimen == specimen_id]


def specimens_at(session, study_id, number):
    """[(namespace, Specimen_ID, values)] at revision `number` (each specimen's newest version up to it).

    Each specimen is named with the ID it had at that revision (undone_corrections), so an earlier revision is
    shown, exported and re-analyzed with the IDs its files and register stated then.
    """

    newest = (select(SpecimenVersion.specimen_id, func.max(DatasetRevision.number).label("number"))
              .join(DatasetRevision, SpecimenVersion.revision_id == DatasetRevision.id)
              .where(DatasetRevision.study_id == study_id, DatasetRevision.number <= number)
              .group_by(SpecimenVersion.specimen_id).subquery())
    rows = session.execute(
        select(Specimen.id, Specimen.source_namespace, SpecimenVersion.values)
        .join(SpecimenVersion, SpecimenVersion.specimen_id == Specimen.id)
        .join(DatasetRevision, SpecimenVersion.revision_id == DatasetRevision.id)
        .join(newest, (newest.c.specimen_id == SpecimenVersion.specimen_id) & (newest.c.number == DatasetRevision.number))
        ).all()
    names = undone_corrections(session, study_id, number)[0]
    return sorted(((namespace, names[specimen], values) for specimen, namespace, values in rows),
                  key=lambda row: (row[0], row[1]))


def register_at(session, study_id, number):
    """The study state in the parsed-register shape that build_overview reads."""

    rows = []
    for namespace, specimen_id, values in specimens_at(session, study_id, number):
        row = {"Specimen_ID": specimen_id, "Source_System": namespace,
               "Specimen_Key": specimen_key(namespace, specimen_id)}
        for field, column in COLUMN_OF.items():
            value = values.get(field)
            row[column] = "" if value is None else str(value)
        rows.append(row)
    columns = ["Specimen_ID", "Source_System", "Specimen_Key"] + list(FIELDS)
    table = pd.DataFrame(rows, columns=columns)
    # One row is one specimen. An ID that several sources use is shown with its source, so two specimens are
    # never read as one.
    repeated = table["Specimen_ID"].duplicated(keep=False)
    table["Specimen_Label"] = table["Specimen_ID"].where(~repeated,
                                                         table["Specimen_ID"] + " (" + table["Source_System"] + ")")
    for column in ["Collection_Date", "Received_Date"]:
        dates = table[column].where(table[column].str.match(ISO_DATE.pattern))
        table[column + "_Value"] = pd.to_datetime(dates, format="%Y-%m-%d", errors="coerce")
    table["Snapshot_Date"] = ""
    return {"table": table, "problems": [], "warnings": [], "notes": [], "columns_used": list(FIELDS), "snapshot": None}


def revision_snapshot(session, study_id, number):
    """The newest source snapshot date among the batches up to revision `number`."""

    return session.scalar(select(func.max(ImportBatch.source_snapshot))
                          .join(DatasetRevision, DatasetRevision.batch_id == ImportBatch.id)
                          .where(DatasetRevision.study_id == study_id, DatasetRevision.number <= number))


def scope_snapshot(snapshots, table):
    """The register snapshot an overview of `table` states, from source_snapshots(...).

    Only the sources with specimens in `table` count (a filter on one source, or on a site that only one source
    uses, gives that source's own snapshot). When those sources sent different snapshots, each is named
    ("per source: A 2026-12-02, B 2027-03-01"): one source being recent says nothing about the others.
    """

    # An empty selection has no source in view, so it states no snapshot (never those of other sources).
    items = ([item for item in snapshots if item["source"] in set(table["Source_System"])]
             if "Source_System" in table else list(snapshots))
    if len({item["snapshot"] for item in items}) <= 1:
        return items[0]["snapshot"] if items else None
    return "per source: " + ", ".join(f"{item['source']} {item['snapshot'] or 'not stated'}" for item in items)


def latest_successful_run(session, study_id, up_to=None):
    query = (select(AnalysisRun).join(DatasetRevision, AnalysisRun.revision_id == DatasetRevision.id)
             .where(AnalysisRun.study_id == study_id, AnalysisRun.status == "succeeded"))
    if up_to is not None:
        query = query.where(DatasetRevision.number <= up_to)
    return session.scalars(query.order_by(DatasetRevision.number.desc(), AnalysisRun.id.desc())).first()


def analyzed_ids_of(run):
    if run is None or not run.analyzed:
        return {"sequences": set(), "pooled_specimens": set(), "pooled_libraries": set(),
                "pooled_specimen_column": False}
    return {"sequences": set(run.analyzed.get("sequences", [])),
            "pooled_specimens": set(run.analyzed.get("pooled_specimens", [])),
            "pooled_libraries": set(run.analyzed.get("pooled_libraries", [])),
            "pooled_specimen_column": bool(run.analyzed.get("pooled_specimen_column"))}


def source_snapshots(session, study_id, number):
    """[{"source", "snapshot"}]: every source system that contributed up to revision `number`, each with the
    newest source snapshot it sent. One source being recent says nothing about the others, so each is listed."""

    rows = session.execute(
        select(ImportBatch.source_namespace, func.max(ImportBatch.source_snapshot))
        .join(DatasetRevision, DatasetRevision.batch_id == ImportBatch.id)
        .where(DatasetRevision.study_id == study_id, DatasetRevision.number <= number)
        .group_by(ImportBatch.source_namespace).order_by(ImportBatch.source_namespace)).all()
    return [{"source": name, "snapshot": snapshot or None} for name, snapshot in rows]


def register_columns(session, study_id, number):
    """[{"source", "columns"}]: per source system, the register columns its newest register batch up to revision
    `number` read under another header (renamed_columns). Sources read with the standard headers are left out."""

    batches = session.scalars(
        select(ImportBatch).join(DatasetRevision, DatasetRevision.batch_id == ImportBatch.id)
        .where(DatasetRevision.study_id == study_id, DatasetRevision.number <= number)
        .order_by(DatasetRevision.number.desc())).all()
    newest = {}
    for batch in batches:
        mapping = (batch.summary or {}).get("mapping")
        if mapping and batch.source_namespace not in newest:
            newest[batch.source_namespace] = {item["field"]: item["column"] for item in mapping.get("fields", [])}
    return [{"source": source, "columns": renamed_columns(newest[source])} for source in sorted(newest)
            if renamed_columns(newest[source])]


def build_ticked(session, study_id):
    """Has an owner ticked "Read the build's public file" (account group D)? Then the sentences that say nothing is
    fetched from the build are replaced, and only then."""

    return session.scalar(select(StudySource.id).where(StudySource.study_id == study_id,
                                                       StudySource.kind == "nextstrain")) is not None


def study_nextstrain(study, table, reading=False):
    """The study's own Nextstrain connection for an overview of `table` (the shape of nextstrain_link()).

    Without `reading` it is a link only: nothing is exchanged with the build. With `reading` (an owner ticked
    "Read the build's public file"; studies/sources.check_build) only the link's text changes, to say so; nothing
    of the build enters this record. When the owner supplied the build's list of included
    genomes, the record also says how many usable representative genomes of this scope are in that list (exact
    IDs), as supplied on that date. A build may be a filtered subset, so this is never the denominator.
    """

    link = stored(study.nextstrain, {})
    if not link.get("url"):
        return {"configured": False, "url": None, "text": NOT_CONNECTED}
    issue = address_issue(link["url"])
    if issue:  # saved before today's rule: never shown (the owner replaces it on the settings page)
        return {"configured": False, "url": None, "source": "study",
                "text": "Study's Nextstrain dataset: " + NOT_SHOWN[issue].replace("the configured", "the saved")
                        + " The study owner can replace it on the study's settings page."}
    supplied = str(link.get("updated_at") or "")[:10]
    record = {"configured": True, "url": link["url"], "source": "study",
              "text": ("Collaborator's Nextstrain dataset (opens the external site; its public file is read when this "
                       "study's source is checked)") if reading else
                      "Collaborator's Nextstrain dataset (opens the external site; a link only, no data exchange)",
              "build_label": link.get("build_label"), "build_date": link.get("build_date"),
              "source_revision": link.get("source_revision"), "included_count": link.get("included_count"),
              "updated_at": link.get("updated_at")}
    if reading:  # the CSV export names it too (studies/reports.py); never the build's labels
        record["public_file_read"] = True
    label = f" “{link['build_label']}”" if link.get("build_label") else ""
    facts = [text for text in ["build" + label if label else "",
                               f"dated {link['build_date']}" if link.get("build_date") else "",
                               f"made from {link['source_revision']}" if link.get("source_revision") else ""] if text]
    details = []
    if facts:
        details.append(f"Build details as supplied by the study owner on {supplied}: " + ", ".join(facts) + ".")
    if link.get("included_ids") is not None:
        individual = table[table["Sample_Kind"].eq("individual")]
        usable = individual[accepted_parts(individual)["accepted"]] if len(individual) else individual
        matched = int(usable["Representative_Sequence_ID"].isin(set(link["included_ids"])).sum())
        record.update(usable=len(usable), matched=matched)
        record["statement"] = (
            f"Nextstrain build{label}: {matched:,} of the {len(usable):,} usable representative genome(s) in this "
            f"scope are in its list of {link.get('included_count', 0):,} included genome(s), as supplied on "
            f"{supplied}. A build may be a filtered subset; it is not the laboratory denominator.")
        details.append(record["statement"])
    record["details"] = " ".join(details)
    return record


def study_provenance(session, study, number, analysed, specimens, selection=None):
    """Where a study overview comes from: the record every export prints (build_overview's `provenance`).

    `analysed` is the revision the detailed analysis covers (None: no analysis yet); `specimens` the number of
    specimens at revision `number`; `selection` the active filter, when the overview is a filtered view.
    """

    revision = revision_by_number(session, study.id, number)
    batch = session.get(ImportBatch, revision.batch_id) if revision else None
    detailed = (f"; detailed sections use the analysis of revision {analysed}" if analysed is not None
                else "; no detailed analysis yet")
    if selection and selection.get("active"):
        scope = (f"Study “{study.name}”, revision {number}, filtered view: {selection['included']:,} of "
                 f"{selection['total']:,} specimen(s); {selection['text']}. The detailed sections are not filtered"
                 + detailed)
    else:
        scope = (f"Study “{study.name}”: cumulative data through revision {number} ({specimens:,} specimen(s))"
                 + detailed)
    return {"source_label": SYNTHETIC_STUDY if study.synthetic else STUDY_SOURCE, "scope": scope,
            "study": study.name, "revision": number, "sources": source_snapshots(session, study.id, number),
            "last_import": (f"{batch.committed_at:%Y-%m-%d %H:%M} UTC (batch {batch.batch_key}, source "
                            f"{batch.source_namespace})" if batch is not None and batch.committed_at else None),
            "analysis_revision": analysed, "freshness": freshness_text(number, analysed),
            "code_version": code_version(), "context": dict(stored(study.context, {})),
            "register_columns": register_columns(session, study.id, number)}


def scope_options(register):
    """What an overview of this revision can be narrowed to: its sites, source systems and typing contexts."""

    whole = whole_scope(register["table"])
    contexts = []
    for key in sorted(whole["ranking"]):  # "scheme|version" of every typing context with a typed genome
        scheme, version = split_context(key, whole["contexts"])
        contexts.append({"key": key, "label": f"{scheme} ({version or 'no version stated'})"})
    return {"specimens": whole["specimens"], "sites": whole["sites"], "sources": whole["sources"],
            "typing": contexts}


def study_overview(session, study, number, run=None, filters=None, register=None):
    """The overview of a study at revision `number`, linked to the IDs of `run` (the detailed analysis).

    `filters` (already validated: date_from, date_to, sites, sources, typing) selects a scope of the revision;
    without them the overview covers the whole revision. `register` is register_at(...) when the caller has
    read it already.
    """

    filters = filters or {}
    revision = revision_by_number(session, study.id, number)
    if register is None:
        register = register_at(session, study.id, number)
    scoped, selection = select_scope(register, filters.get("date_from"), filters.get("date_to"),
                                     filters.get("sites"), filters.get("sources"))
    scoped["snapshot"] = scope_snapshot(source_snapshots(session, study.id, number), scoped["table"])
    ids = analyzed_ids_of(run)
    analysed = run_revision_number(session, run)
    if run is not None:
        ids["label"] = f"the detailed analysis of revision {analysed}"
    overview = build_overview(
        {"individual": None, "pooled": None}, scoped, SYNTHETIC_STUDY if study.synthetic else STUDY_SOURCE,
        analysis_time=f"{run.finished_at:%Y-%m-%d %H:%M} UTC" if run and run.finished_at else "Not yet run",
        ids=ids, linked=run is not None, selection=selection, typing=filters.get("typing"),
        synthetic=bool(study.synthetic),  # the study's explicit flag, never read from a label
        # the study's own connection, never the server's
        nextstrain=study_nextstrain(study, scoped["table"], build_ticked(session, study.id)),
        provenance=study_provenance(session, study, number, analysed, len(register["table"]), selection))
    overview["revision"] = number
    overview["batch_id"] = revision and revision.batch_id
    if run is not None and analysed != number:  # the run counts come from an earlier revision's analysis
        name_run_counts(overview["run_counts"], f"in {ids['label']}")
    add_sources(overview, register["table"])
    if run is not None:
        explain_unlinked(session, overview, scoped["table"], run, analysed)
        link_pooled(overview, register["table"], scoped["table"], run, ids,
                    corrected_since(session, study.id, run, ids, analysed, number, register["table"]))
    if overview["nextstrain"].get("statement"):
        overview["notes"].append(overview["nextstrain"]["statement"])
    overview["summary"] = summary_text(overview)  # the sentence states the pooled links and the build's list
    return overview


# ---------------------------------------------------------------------------------------------
# Source systems and links to the detailed analysis
# ---------------------------------------------------------------------------------------------

def add_sources(overview, table):
    """List the contributing source systems with their specimen counts, and the IDs that several of them use."""

    counted = {}
    for source, kind in zip(table["Source_System"], table["Sample_Kind"]):
        entry = counted.setdefault(source, {"specimens": 0, "individual": 0, "pooled": 0})
        entry["specimens"] += 1
        entry[kind] = entry.get(kind, 0) + 1
    snapshots = {item["source"]: item["snapshot"] for item in overview["provenance"]["sources"]}
    overview["sources"] = [{"source": source, "snapshot": snapshots.get(source), **counted.get(source, {
        "specimens": 0, "individual": 0, "pooled": 0})} for source in sorted(set(snapshots) | set(counted))]
    shared = table[table["Specimen_ID"].duplicated(keep=False)]
    repeated = [{"id": specimen_id, "sources": sorted(rows["Source_System"])}
                for specimen_id, rows in shared.groupby("Specimen_ID", sort=True)]
    overview["repeated_ids"] = {"count": len(repeated), "listed": repeated}  # every one (the page shows a few)


def excluded_sequences(manifest):
    """{sequence ID: why it is no longer used} from a run's list of inputs (studies.assembly)."""

    reasons = {}
    for entry in (manifest or {}).get("files", []):
        if entry.get("role") == "fasta":
            for item in entry.get("excluded", []):
                reasons[str(item["unit"])] = (f"{item['reason']} (batch {item.get('batch')}, revision "
                                             f"{item.get('revision')})")
    return reasons


def explain_unlinked(session, overview, table, run, analysed):
    """Say why each representative sequence that the analysis did not read is not linked.

    A representative ID links by the exact ID to a sequence the analysis read. When its record was superseded
    or withdrawn, was imported only after the analyzed revision, or was never imported, the specimen is listed
    as not linked with that reason; its register outcome is still counted as reported.
    """

    linkage = overview.get("linkage")
    if not linkage or not linkage.get("unmatched"):
        return
    unmatched = set(linkage["unmatched"])
    superseded = excluded_sequences(run.input_manifest)
    imported = dict(session.execute(
        select(SequenceRecord.record_id, DatasetRevision.number)
        .join(DatasetRevision, DatasetRevision.batch_id == SequenceRecord.first_batch_id)
        .where(SequenceRecord.study_id == run.study_id, SequenceRecord.kind == "individual_sequence",
               SequenceRecord.record_id.in_(sorted(unmatched)))).all())
    rows = table[table["Sample_Kind"].eq("individual") & table["Representative_Sequence_ID"].isin(unmatched)]
    unlinked = []
    for sequence, label in zip(rows["Representative_Sequence_ID"], rows["Specimen_Label"]):
        if sequence in superseded:
            reason = f"its sequence record is no longer used: {superseded[sequence]}"
        elif sequence not in imported:
            reason = "no sequence with this ID has been imported into the study"
        elif imported[sequence] > analysed:
            reason = (f"its sequence was imported in revision {imported[sequence]}, after the analyzed revision "
                      f"{analysed}")
        else:
            reason = f"its sequence is not among the records the analysis of revision {analysed} read"
        unlinked.append({"sequence": sequence, "specimen": label, "reason": reason})
    linkage["unlinked"] = sorted(unlinked, key=lambda item: item["sequence"])  # every one; the page shows LISTED
    linkage["unlinked_count"] = len(unlinked)


def library_links(run, ids):
    """{library: {"specimen", "source"}}: the Specimen_ID each analyzed pooled library states, with the source
    system of the batch that imported the file (from the run's list of inputs)."""

    stated = dict((run.input_manifest or {}).get("library_specimens") or {})
    if ids["pooled_libraries"]:  # only libraries the analysis read
        stated = {library: link for library, link in stated.items() if library in ids["pooled_libraries"]}
    known = {link["specimen"] for link in stated.values()}
    for specimen_id in sorted(ids["pooled_specimens"] - known):  # a run without that list: the ID alone
        stated[f"(library of {specimen_id})"] = {"specimen": specimen_id, "source": None, "placeholder": True}
    return stated


def resolve_pooled_links(pooled, stated):
    """Which pooled specimen each library belongs to -> (linked {library: key}, ambiguous, unmatched).

    A library links to the pooled specimen with its Specimen_ID in the source system that imported the file;
    if that source has none, to the only pooled specimen with that ID in the study; if several sources have
    one, it is not linked and is reported as ambiguous.
    """

    by_id = {}
    for specimen_id, source, key in zip(pooled["Specimen_ID"], pooled["Source_System"], pooled["Specimen_Key"]):
        by_id.setdefault(specimen_id, {})[source] = key
    linked, ambiguous, unmatched = {}, [], []
    for library, link in sorted(stated.items()):
        candidates = by_id.get(link["specimen"], {})
        if link.get("source") in candidates:
            linked[library] = candidates[link["source"]]
        elif len(candidates) == 1:
            linked[library] = next(iter(candidates.values()))
        elif candidates:
            ambiguous.append({"library": library, "specimen": link["specimen"], "sources": sorted(candidates)})
        else:
            unmatched.append({"library": library, "specimen": link["specimen"]})
    return linked, ambiguous, unmatched


def corrected_since(session, study_id, run, ids, analysed, number, table=None):
    """Why the pooled links of `run` (revision `analysed`) cannot be shown at revision `number`, or None.

    A specimen ID corrected after the analyzed revision, which a library of that run states (as the earlier or
    the new ID), would link the library by an ID that no longer means the same specimen. Links are never
    translated, so they are not computed: a new detailed analysis links them again.

    A correction by another source system is skipped for a library whose own source has a pooled specimen with
    that ID at revision `number` (`table`, the register then): the library links inside its own source, which
    the other source's correction cannot change. A placeholder library (no recorded source) is never skipped.
    """

    links = list(library_links(run, ids).values())
    pooled = table[table["Sample_Kind"].eq("pooled")] if table is not None else table
    own = set(zip(pooled["Source_System"], pooled["Specimen_ID"])) if pooled is not None else set()

    def affected(link, source, old, new):
        if link["specimen"] not in (old, new):
            return False
        other_source = link.get("source") is not None and link["source"] != source
        return not (other_source and (link["source"], link["specimen"]) in own)

    revisions = [revision for revision, source, old, new in id_corrections(session, study_id)
                 if analysed < revision <= number and any(affected(link, source, old, new) for link in links)]
    if not revisions:
        return None
    return (f"Pooled linkage is not shown: a specimen ID was corrected in revision {revisions[0]}, after the "
            f"analyzed revision {analysed}. A detailed analysis of revision {number} links pooled libraries again.")


def link_pooled(overview, table, scoped, run, ids, blocked=None):
    """Count the pooled specimens linked to the pooled analysis with their source system in view.

    `blocked` (corrected_since) replaces the count and the note: no linked count is given, not even a zero.
    """

    summary = overview.get("pooled")
    stated = library_links(run, ids)
    if not summary or not stated:
        return  # no pooled specimens in scope, or the analyzed files state no Specimen_ID
    if blocked:
        summary.update(linked=None, link_note=blocked, link_blocked=True)
        overview["gaps"] = [gap for gap in overview["gaps"]
                            if gap["missing"] != "Specimen_ID in the pooled variant files"]
        return
    linked, ambiguous, unmatched = resolve_pooled_links(table[table["Sample_Kind"].eq("pooled")], stated)
    rows = scoped[scoped["Sample_Kind"].eq("pooled")]
    summary["linked"] = int(rows["Specimen_Key"].isin(set(linked.values())).sum())
    # A placeholder "(library of X)" stands for a run that did not record its library IDs: not a library.
    libraries = [library for library in linked if not stated[library].get("placeholder")]
    # An ambiguous placeholder is a pooled specimen several sources registered, not a library: it is named as
    # that specimen and kept out of the ambiguous-library count, gap and rows.
    unplaced = [item for item in ambiguous if stated[item["library"]].get("placeholder")]
    ambiguous = [item for item in ambiguous if not stated[item["library"]].get("placeholder")]
    # Likewise a placeholder whose Specimen_ID no pooled specimen has is a named ID, not a library.
    unknown_ids = [item for item in unmatched if stated[item["library"]].get("placeholder")]
    unmatched = [item for item in unmatched if not stated[item["library"]].get("placeholder")]
    summary["libraries_linked"] = len(libraries)
    summary["ambiguous"] = ambiguous  # every one (the CSV lists them all)
    summary["ambiguous_count"] = len(ambiguous)
    summary["unmatched_libraries"] = len(unmatched)
    specimens = f"{len(set(linked.values())):,} specimen(s) of the revision"
    recorded = any(not link.get("placeholder") for link in stated.values())  # not only placeholders
    note = ("Linked by the Specimen_ID in the pooled files, within the source system that imported each file ("
            + (f"{len(libraries):,} librar{'y' if len(libraries) == 1 else 'ies'} for {specimens}"
               if libraries or (recorded and not linked)
               else f"{specimens}; this run did not record its library IDs")
            + ").")
    if ambiguous:
        named = "; ".join(f"{item['library']} names {item['specimen']}, a pooled specimen of "
                          f"{' and '.join(item['sources'])}" for item in ambiguous[:5])
        note += (f" Not linked, because several sources use the ID and the importing source has none: {named}"
                 + (f" (and {len(ambiguous) - 5} more)" if len(ambiguous) > 5 else "") + ".")
        overview["gaps"].append({
            "missing": f"An unambiguous specimen for {len(ambiguous):,} pooled librar"
                       f"{'y' if len(ambiguous) == 1 else 'ies'} ({named})",
            "unlocks": "linking them (import the pooled file under the source system that registered the "
                       "specimen)"})
    # The specimens behind each such ID in this scope (one per source), so registered = linked + not linked.
    behind = [(item["specimen"], sorted(set(rows.loc[rows["Specimen_ID"].eq(item["specimen"]), "Source_System"])))
              for item in unplaced]
    behind = [(specimen_id, sources) for specimen_id, sources in behind if sources]
    if behind:
        total = sum(len(sources) for _, sources in behind)
        named = "; ".join(f"the {plural(len(sources), 'pooled specimen')} with the ID {specimen_id} "
                          f"({', '.join(sources)})" for specimen_id, sources in behind[:5])
        note += (f" Not linked: {named}" + (f" (and {len(behind) - 5} more IDs)" if len(behind) > 5 else "")
                 + ", for which this run recorded no library or source.")
        listed = "; ".join(f"{specimen_id}: {', '.join(sources)}" for specimen_id, sources in behind[:5])
        overview["gaps"].append({
            "missing": f"The library and source system of the pooled files for {plural(total, 'pooled specimen')} "
                       f"whose ID several sources registered ({listed}"
                       + (f"; and {len(behind) - 5} more IDs" if len(behind) > 5 else "") + ")",
            "unlocks": "linking them (a new detailed analysis records each pooled file's library and source system)"})
    if unknown_ids:
        note += (f" The pooled files name {len(unknown_ids):,} Specimen_ID(s) that are not pooled specimens of this "
                 "study.")
    if unmatched:
        note += (f" {len(unmatched):,} librar{'y names' if len(unmatched) == 1 else 'ies name'} a Specimen_ID that "
                 "is not a pooled specimen of this study.")
    summary["link_note"] = note


def run_revision_number(session, run):
    return session.scalar(select(DatasetRevision.number).where(DatasetRevision.id == run.revision_id)) if run else None


INTERRUPTED = "Interrupted: the server stopped during the analysis."


def interrupt_stale_runs(session, study_id, minutes=STALE_RUN_MINUTES):
    """Mark runs that are still "running" long after any analysis ends as failed (the server stopped meanwhile).

    Called whenever a study's runs are read, so a crashed run never stays "running" forever.
    """

    limit = utc_now() - timedelta(minutes=minutes)
    for run in session.scalars(select(AnalysisRun).where(AnalysisRun.study_id == study_id,
                                                         AnalysisRun.status == "running")):
        started = run.started_at if run.started_at.tzinfo else run.started_at.replace(tzinfo=timezone.utc)
        if started < limit:
            run.status, run.error, run.finished_at = "failed", INTERRUPTED, utc_now()
    session.flush()


def freshness_text(number, analysed):
    """Which revision an overview includes and which one its detailed analysis covers (None: none yet)."""

    text = f"Overview includes revision {number}" if number else "No data imported yet"
    if analysed is None:
        return text + "; no detailed analysis has completed yet."
    if analysed == number:
        return text + f"; detailed analysis is up to date (revision {analysed})."
    return text + f"; detailed analysis last completed for revision {analysed}."


def freshness(session, study_id, current_number):
    """Which revision the overview and the detailed analysis describe, and the newest run's outcome."""

    interrupt_stale_runs(session, study_id)
    succeeded = latest_successful_run(session, study_id)
    newest = session.scalars(select(AnalysisRun).where(AnalysisRun.study_id == study_id)
                             .order_by(AnalysisRun.id.desc())).first()
    analysed = run_revision_number(session, succeeded)
    text = freshness_text(current_number, analysed)
    failed = newest if newest is not None and newest.status == "failed" else None
    if failed is not None:
        text += (f" The latest detailed analysis (revision {run_revision_number(session, failed)}) failed: "
                 f"{failed.error[:200]}")
    running = newest is not None and newest.status == "running"
    if running:
        text += (f" A detailed analysis of revision {run_revision_number(session, newest)} is running "
                 f"(started {newest.started_at:%Y-%m-%d %H:%M} UTC).")
    return {"text": text, "analysis_revision": analysed, "current": current_number,
            "stale": succeeded is not None and analysed != current_number, "failed": failed is not None,
            "run": succeeded, "running": running}
