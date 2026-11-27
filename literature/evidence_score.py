"""Evidence-support score for one proposed metadata value (0-100): a documented checklist, not a probability.

The score summarizes checks that the workflow has already made, so a reviewer
can see at a glance how strongly the publication supports a proposed value
and why. It is calculated per proposed field and sample, from recorded
inputs only, so the same inputs always give the same score:

| Component (points)                         | Full points when                                        | Input                                     |
|--------------------------------------------|---------------------------------------------------------|-------------------------------------------|
| Sample-publication association (30)        | the sample's own record links the article (30), or the   | `Sample_Article_Linkage` (discovery)      |
|                                            | article text names the sample's identifier (25)         |                                           |
| Value tied to this sample (25)             | the quotation names this sample, or a sample-to-site     | `Evidence_Status` (verification)          |
|                                            | table does                                              |                                           |
| Quotation verified (20)                    | the quotation is in the cited passage and contains the   | `Evidence_Start`, `Evidence_Status`       |
|                                            | proposed value                                          |                                           |
| Collection-date compatibility (10)         | the article was not published before the collection      | `Predates_Collection`, `Chronology`       |
| Consistency with the original metadata (10)| it fills a missing value or makes one more specific      | `Metadata_Comparison`                     |
| Corroboration (5)                          | the separate association check agreed (3), another       | `Second_Stage`; other proposals           |
|                                            | publication proposes the same value (2)                 |                                           |

Each component is reported as *supports*, *missing* (the information needed
is not available), or *contradicts* (the information points the other way),
so missing evidence is never confused with contradictory evidence. Bands:
High >= 80, Moderate 60-79, Low 40-59, Very low < 40; any contradicting
component makes the band "Contradicted" whatever the total.

The score is **never** used to decide anything. Whether a proposal may be
approved is still decided only by `literature.verification.verify_fact` and
the association check (`Approvable`), and a person must still approve it. A
high score cannot override a publication that predates the collection, an
unverified association, an unsupported quotation, contradictory information,
or a sample mismatch; those appear as blocking reasons next to the score. The
score is not calibrated against known outcomes, so it is not the probability
that a value is correct.
"""

from literature.discovery import DIRECT as DIRECT_LINK, IN_TEXT, POSSIBLE, STUDY
from literature.verification import (AMBIGUOUS, CONTRADICTORY, DIRECT, INFERRED, NOT_COLLECTION, STUDY_LEVEL, TABLE,
                                     UNSUPPORTED)

SCORE_NOTE = "Evidence support score; not a probability of correctness."
BANDS = [(80, "High"), (60, "Moderate"), (40, "Low"), (0, "Very low")]
SUPPORTS, MISSING, CONTRADICTS = "supports", "missing", "contradicts"
CONTRADICTED = "Contradicted"


def band(score):
    return next(name for limit, name in BANDS if score >= limit)


def association_component(fact):
    linkage = fact.get("Sample_Article_Linkage", "")
    if linkage == DIRECT_LINK:
        return 30, SUPPORTS, "The sample's own record links this publication."
    if linkage == IN_TEXT:
        return 25, SUPPORTS, "The publication text contains the sample's exact identifier."
    if linkage == STUDY:
        return 10, MISSING, "Linked only through a shared study, not to this sample specifically."
    if linkage == POSSIBLE:
        return 5, MISSING, "Only a possible association (context only)."
    return 0, MISSING, "No verified link between this sample and the publication."


def explicit_component(fact):
    status = fact.get("Evidence_Status", "")
    if status in {DIRECT, TABLE}:
        return 25, SUPPORTS, ("A sample-to-site table ties the value to this sample." if status == TABLE else
                              "The quotation names this sample.")
    if status == INFERRED:
        return 8, MISSING, "The quotation does not name this sample; the value is inferred from context."
    if status == AMBIGUOUS:
        return 4, MISSING, "The quotation is ambiguous about which sample it describes."
    if status == CONTRADICTORY and fact.get("Metadata_Comparison") == "Conflicts with original":
        return 25, SUPPORTS, "The quotation names this sample (its value conflicts with the original; see below)."
    if status == CONTRADICTORY:
        return 0, CONTRADICTS, "The separate association check contradicted the link to this sample."
    if status == NOT_COLLECTION:
        return 0, CONTRADICTS, "The place described is not where the sample was collected."
    if status == STUDY_LEVEL:
        return 0, MISSING, "A study-level fact, not assigned to any sample."
    return 0, MISSING, "The value is not tied to this sample."


def quotation_component(fact):
    if fact.get("Evidence_Start") is None:
        return 0, CONTRADICTS, "The quotation was not found in the cited passage."
    if fact.get("Evidence_Status") == UNSUPPORTED:
        return 8, CONTRADICTS, "The quotation was found, but it does not contain the proposed value."
    return 20, SUPPORTS, "The quotation was found word for word in the publication and contains the value."


def date_component(link):
    if link is None:
        return 5, MISSING, "Publication and collection dates could not be compared."
    if link.get("Predates_Collection"):
        return 0, CONTRADICTS, link.get("Chronology") or "Published before the sample was collected."
    chronology = str(link.get("Chronology") or "")
    if chronology.startswith("Not checked"):
        return 5, MISSING, chronology
    return 10, SUPPORTS, chronology or "Not published before the sample was collected."


def metadata_component(fact):
    comparison = fact.get("Metadata_Comparison", "Not compared")
    if comparison in {"Fills missing value", "More specific than original"}:
        return 10, SUPPORTS, f"{comparison}."
    if comparison == "Conflicts with original":
        return 0, CONTRADICTS, "Conflicts with the original metadata."
    if comparison in {"Same as original", "Not more specific than original", "Original coordinates kept"}:
        return 5, MISSING, f"{comparison}: nothing new to add."
    return 5, MISSING, "Not compared with the original metadata."


def corroboration_component(fact, facts):
    points, notes, state = 0, [], MISSING
    second = str(fact.get("Second_Stage", ""))
    if second == "Specific to this sample":
        points += 3
        notes.append("The separate association check agreed it is specific to this sample.")
        state = SUPPORTS
    elif second.startswith("Contradicts"):
        notes.append("The separate association check found a contradiction.")
        state = CONTRADICTS
    elif second and not second.startswith("Not run"):
        notes.append(f"Separate association check: {second}.")
    else:
        notes.append("No separate association check was run.")
    same = [other for other in facts if other is not fact and other.get("Sample_ID") == fact.get("Sample_ID")
            and other.get("Field") == fact.get("Field") and other.get("Article_ID") != fact.get("Article_ID")
            and str(other.get("Value", "")).casefold() == str(fact.get("Value", "")).casefold()
            and other.get("Evidence_Start") is not None]
    if same:
        points += 2
        notes.append(f"Also proposed by {len(same)} other publication(s).")
        state = SUPPORTS if state != CONTRADICTS else state
    return points, state, " ".join(notes)


def blocking_reasons(fact, link):
    """Why a proposal cannot be approved (the existing rules, stated in plain words)."""

    reasons = []
    if link is not None and link.get("Predates_Collection"):
        reasons.append("The publication predates the sample's collection.")
    status = fact.get("Evidence_Status", "")
    if status == UNSUPPORTED:
        reasons.append("Unsupported quotation.")
    if status == CONTRADICTORY:
        reasons.append("Contradictory collection information.")
    if status == NOT_COLLECTION:
        reasons.append("The place described is not the collection site.")
    if status in {INFERRED, AMBIGUOUS, STUDY_LEVEL}:
        reasons.append("The sample association is not verified.")
    if not fact.get("Approvable") and not reasons:
        reasons.append(fact.get("Check_Notes") or "It adds no new information to the original metadata.")
    return reasons


def evidence_score(fact, publications=None, facts=()):
    """The score, its band, each component, and the blocking reasons for one proposed value.

    publications: the session's sample-publication table (DataFrame) or None.
    facts: every proposal of the session (for corroboration by another publication).
    """

    link = None
    if publications is not None and len(publications):
        rows = publications[(publications["Sample_ID"].astype(str) == str(fact.get("Sample_ID")))
                            & (publications["Article_ID"] == fact.get("Article_ID"))]
        link = rows.iloc[0].to_dict() if len(rows) else None
    parts = [("Sample–publication association", 30, *association_component(fact)),
             ("Value tied to this sample", 25, *explicit_component(fact)),
             ("Quotation verified in the publication", 20, *quotation_component(fact)),
             ("Publication date compatible with collection", 10, *date_component(link)),
             ("Consistent with the original metadata", 10, *metadata_component(fact)),
             ("Corroboration", 5, *corroboration_component(fact, facts))]
    components = [{"name": name, "maximum": maximum, "points": points, "state": state, "finding": finding}
                  for name, maximum, points, state, finding in parts]
    score = sum(item["points"] for item in components)
    contradictions = sum(item["state"] == CONTRADICTS for item in components)
    # Contradicting evidence is named as such, whatever the total: it is never "High" or "Moderate".
    label = CONTRADICTED if contradictions else band(score)
    return {"score": score, "band": label, "components": components, "contradictions": contradictions,
            "blocked": blocking_reasons(fact, link), "approvable": bool(fact.get("Approvable")),
            "note": SCORE_NOTE}
