"""SYNTHETIC audit-trace dataset with independently calculated expected results.

Everything here is invented for the final system audit: the 600-base reference
"AUDITREF.1", its single coding sequence, six individual sequences, five
pooled sampling sites, read counts and dates. It is not real surveillance data.

The expected values are calculated here WITHOUT importing any application
module (Wilson intervals from the closed form, codons from Biopython's
translator, carrier fractions by counting), so the audit runner can compare
the application's results against them.

Planted mutations (1-based reference positions):

- M1 128 (codon 10, first base): in 3 of 6 individual sequences; pooled VAF
  increasing at every site, logit slope +0.6 per 30 days, site baselines differ.
- M2 250 (codon 50, third base): in 1 individual sequence; one partial
  individual sequence does not cover it (callable denominator 5); pooled VAF
  constant at 20%; one pooled library has no coverage there (unknown, not 0).
- M3 480 (noncoding): pooled only, constant 10%.
- M4 330 (codon 77): individual only; pooled base counts show 0 alternative
  reads at adequate depth (supported non-detection).
- One pooled row labelled with an unrelated reference "OTHERREF.1" at
  position 128 must never be matched to M1.
"""

import math
from datetime import date, timedelta
from pathlib import Path

import numpy as np
from Bio.Seq import Seq
from Bio.SeqFeature import FeatureLocation, SeqFeature
from Bio.SeqRecord import SeqRecord
from Bio import SeqIO

REFERENCE_ID = "AUDITREF.1"
OTHER_REFERENCE_ID = "OTHERREF.1"
GENOME_LENGTH = 600
CDS_START, CDS_END = 101, 400  # 1-based, inclusive, + strand, 100 codons
SEED = 461
DEPTH = 400
SITES = ["Audit Site A", "Audit Site B", "Audit Site C", "Audit Site D", "Audit Site E"]
SITE_BASELINES = [-2.2, -2.0, -1.8, -2.4, -2.1]  # logit at day 0 for M1
SITE_OFFSETS = [0, 1, 2, 3, 4]  # days added to every collection date of a site
DAYS = [0, 9, 23, 37, 58]  # irregular sampling
START = date(2026, 1, 5)
M1_SLOPE_PER_30_DAYS = 0.6
M2_VAF, M3_VAF = 0.20, 0.10
UNCOVERED_LIBRARY, UNCOVERED_POSITION = "AUD_C_3", 250

STOPS = {"TAA", "TAG", "TGA"}


def _reference():
    rng = np.random.default_rng(SEED)
    bases = np.array(list("ACGT"))
    left = "".join(rng.choice(bases, CDS_START - 1))
    right = "".join(rng.choice(bases, GENOME_LENGTH - CDS_END))
    codons = ["ATG"]
    while len(codons) < 99:
        codon = "".join(rng.choice(bases, 3))
        if codon not in STOPS:
            codons.append(codon)
    codons.append("TAA")
    return left + "".join(codons) + right


REFERENCE = _reference()


def _alt_for(position, wanted):
    """Pick a deterministic alternative base at a position ("missense", "synonymous" or "any")."""

    ref = REFERENCE[position - 1]
    for alt in "ACGT":
        if alt == ref:
            continue
        kind = consequence(position, alt)[0] if CDS_START <= position <= CDS_END else "noncoding"
        if wanted == "any" or kind == wanted:
            return alt
    raise ValueError(f"No {wanted} change at {position}")


def consequence(position, alt):
    """Independent codon translation of one substitution (standard genetic code)."""

    if not CDS_START <= position <= CDS_END:
        return ("noncoding", None, None, None)
    offset = position - CDS_START
    codon_number, codon_position = offset // 3 + 1, offset % 3
    start = CDS_START - 1 + (codon_number - 1) * 3
    ref_codon = REFERENCE[start:start + 3]
    alt_codon = ref_codon[:codon_position] + alt + ref_codon[codon_position + 1:]
    ref_aa, alt_aa = str(Seq(ref_codon).translate()), str(Seq(alt_codon).translate())
    if ref_aa == alt_aa:
        kind = "synonymous"
    elif alt_aa == "*":
        kind = "stop gained"
    else:
        kind = "missense"
    return (kind, f"{ref_aa}{codon_number}{alt_aa}", ref_codon, alt_codon)


MUTATIONS = {
    "M1": {"position": 128, "alt": None, "wanted": "missense"},
    "M2": {"position": 250, "alt": None, "wanted": "synonymous"},
    "M3": {"position": 480, "alt": None, "wanted": "any"},
    "M4": {"position": 330, "alt": None, "wanted": "missense"},
}
for _item in MUTATIONS.values():
    _item["ref"] = REFERENCE[_item["position"] - 1]
    _item["alt"] = _alt_for(_item["position"], _item["wanted"])
    _item["key"] = f"{REFERENCE_ID}:{_item['position']}:{_item['ref']}>{_item['alt']}"

# Individual sequences: which planted mutations each carries; IND_6 is partial
# (bases 230-270 are N, so position 250 is not callable there).
INDIVIDUALS = {
    "IND_1": ["M1"], "IND_2": ["M1"], "IND_3": ["M1"],
    "IND_4": ["M2"], "IND_5": ["M4"], "IND_6": [],
}
PARTIAL = {"IND_6": (230, 270)}


def individual_sequence(name):
    bases = list(REFERENCE)
    for label in INDIVIDUALS[name]:
        item = MUTATIONS[label]
        bases[item["position"] - 1] = item["alt"]
    if name in PARTIAL:
        low, high = PARTIAL[name]
        for position in range(low, high + 1):
            bases[position - 1] = "N"
    return "".join(bases)


def wilson(alt, depth, z=1.959963984540054):
    """Closed-form Wilson score interval (independent of the application)."""

    if depth <= 0:
        return (math.nan, math.nan)
    p = alt / depth
    denominator = 1 + z * z / depth
    centre = (p + z * z / (2 * depth)) / denominator
    half = z * math.sqrt(p * (1 - p) / depth + z * z / (4 * depth * depth)) / denominator
    return (max(0.0, centre - half), min(1.0, centre + half))


def pooled_design():
    """Rows (library, site, date, day, specimen) for every pooled sampling event."""

    rows = []
    for site_index, site in enumerate(SITES):
        letter = site[-1]
        for visit, day in enumerate(DAYS, start=1):
            actual = day + SITE_OFFSETS[site_index]
            rows.append({"library": f"AUD_{letter}_{visit}", "specimen": f"SPEC_{letter}_{visit}",
                         "site": site, "site_index": site_index, "day": actual,
                         "date": (START + timedelta(days=actual)).isoformat()})
    return rows


def pooled_alt_reads(label, event):
    """Deterministic alternative read count (rounded expectation, no sampling noise)."""

    if label == "M1":
        logit = SITE_BASELINES[event["site_index"]] + M1_SLOPE_PER_30_DAYS * event["day"] / 30.0
        return int(round(DEPTH / (1 + math.exp(-logit))))
    if label == "M2":
        return int(round(DEPTH * M2_VAF))
    if label == "M3":
        return int(round(DEPTH * M3_VAF))
    return 0  # M4 is never present in pooled samples


def write_dataset(folder):
    """Write every input file and return {name: path} plus the expected results."""

    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    paths = {name: folder / name for name in (
        "audit_reference.fasta", "audit_reference.gb", "audit_individual_sequences.fasta",
        "audit_individual_metadata.csv", "audit_pooled_snvs.csv", "audit_pooled_base_counts.csv")}

    paths["audit_reference.fasta"].write_text(f">{REFERENCE_ID} SYNTHETIC audit reference\n{REFERENCE}\n",
                                              encoding="utf-8")
    record = SeqRecord(Seq(REFERENCE), id=REFERENCE_ID, name="AUDITREF",
                       description="SYNTHETIC audit reference", annotations={"molecule_type": "DNA"})
    record.features.append(SeqFeature(FeatureLocation(CDS_START - 1, CDS_END, strand=1), type="CDS",
                                      qualifiers={"gene": ["audit_gene"], "product": ["audit protein"],
                                                  "codon_start": ["1"], "transl_table": ["1"],
                                                  "translation": [str(Seq(REFERENCE[CDS_START - 1:CDS_END - 3]).translate())]}))
    SeqIO.write(record, paths["audit_reference.gb"], "genbank")

    with open(paths["audit_individual_sequences.fasta"], "w", encoding="utf-8") as handle:
        for name in INDIVIDUALS:
            handle.write(f">{name}\n{individual_sequence(name)}\n")
    lines = ["Accession,Pathogen,Gene_Segment,Collection_Date,Location_Name,Latitude,Longitude,Host_Source"]
    for index, name in enumerate(INDIVIDUALS):
        when = (START + timedelta(days=3 + 7 * index)).isoformat()
        lines.append(f"{name},Synthetic audit virus,Complete genome,{when},Audit City,40.0{index},-105.0{index},"
                     "Synthetic individual specimen")
    paths["audit_individual_metadata.csv"].write_text("\n".join(lines) + "\n", encoding="utf-8")

    snv = ["Sample_ID,Specimen_ID,Library_ID,Reference_Genome,Position,Ref,Alt,Alt_Frequency,Read_Depth,"
           "Alt_Depth,Collection_Date,Location_Name"]
    counts = ["Sample_ID,Reference_ID,Position,A_Count,C_Count,G_Count,T_Count"]
    expected_rows = []
    for event in pooled_design():
        for label in ("M1", "M2", "M3", "M4"):
            item = MUTATIONS[label]
            alt_reads = pooled_alt_reads(label, event)
            covered = not (event["library"] == UNCOVERED_LIBRARY and item["position"] == UNCOVERED_POSITION)
            if covered:
                base = {b: 0 for b in "ACGT"}
                base[item["ref"]] = DEPTH - alt_reads
                base[item["alt"]] += alt_reads
                counts.append(f"{event['library']},{REFERENCE_ID},{item['position']},"
                              f"{base['A']},{base['C']},{base['G']},{base['T']}")
            reported = covered and alt_reads >= 2
            if reported:
                snv.append(f"{event['library']},{event['specimen']},{event['library']},{REFERENCE_ID},"
                           f"{item['position']},{item['ref']},{item['alt']},{alt_reads / DEPTH:.6f},{DEPTH},"
                           f"{alt_reads},{event['date']},{event['site']}")
            low, high = wilson(alt_reads, DEPTH) if covered else (math.nan, math.nan)
            expected_rows.append({"Mutation": label, "Variant_Key": item["key"], "Sample_ID": event["library"],
                                  "Location_Name": event["site"], "Collection_Date": event["date"],
                                  "Covered": covered, "Reported": reported,
                                  "Alt_Reads": alt_reads if covered else None,
                                  "Depth": DEPTH if covered else None,
                                  "VAF": alt_reads / DEPTH if covered else None,
                                  "Wilson_Lower": low, "Wilson_Upper": high})
    # The incompatible row: same position and alleles as M1, unrelated reference label.
    first = pooled_design()[0]
    m1 = MUTATIONS["M1"]
    snv.append(f"{first['library']},{first['specimen']},{first['library']},{OTHER_REFERENCE_ID},{m1['position']},"
               f"{m1['ref']},{m1['alt']},0.300000,{DEPTH},120,{first['date']},{first['site']}")
    paths["audit_pooled_snvs.csv"].write_text("\n".join(snv) + "\n", encoding="utf-8")
    paths["audit_pooled_base_counts.csv"].write_text("\n".join(counts) + "\n", encoding="utf-8")
    return paths, expected(expected_rows)


def expected(pooled_rows):
    """Independently derived expected results for the audit runner."""

    carriers = {}
    for label, item in MUTATIONS.items():
        callable_names = [n for n in INDIVIDUALS
                          if not (n in PARTIAL and PARTIAL[n][0] <= item["position"] <= PARTIAL[n][1])]
        carrying = [n for n in callable_names if label in INDIVIDUALS[n]]
        carriers[label] = (len(carrying), len(callable_names))
    return {
        "mutations": {label: {**item, "consequence": consequence(item["position"], item["alt"]),
                              "carriers": carriers[label]} for label, item in MUTATIONS.items()},
        "categories": {"M1": "Shared", "M2": "Shared", "M3": "Pooled only", "M4": "Individual only"},
        "longitudinal": {"M1": "Increasing", "M2": "No supported change", "M3": "No supported change"},
        "m1_true_slope": M1_SLOPE_PER_30_DAYS,
        "pooled_rows": pooled_rows,
        "pooled_libraries": len(pooled_design()),
        "individual_sequences": len(INDIVIDUALS),
        "unknown": [(UNCOVERED_LIBRARY, MUTATIONS["M2"]["key"])],
        "other_reference": OTHER_REFERENCE_ID,
    }


if __name__ == "__main__":
    import sys

    out = Path(sys.argv[1] if len(sys.argv) > 1 else "audit_trace_data")
    written, truth = write_dataset(out)
    for label, item in truth["mutations"].items():
        print(label, item["key"], item["consequence"], "carriers", item["carriers"])
    print("written to", out.resolve())
