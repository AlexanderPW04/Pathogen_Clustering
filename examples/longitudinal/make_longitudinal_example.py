"""Write the SYNTHETIC longitudinal (repeated-sampling) demonstration files.

Everything here is invented: the 300-base reference "SYNLONG.1", the six
sampling sites, specimens, libraries, dates, read counts, and the true
trends. It is not real surveillance data and must not be cited as evidence
about any pathogen, place, or sequencing protocol.

Known patterns (seed 20261126, beta-binomial read counts with rho = 0.005):

- 40 A>G: increasing, +0.35 log-odds per 30 days at every site;
- 90 C>T: decreasing, -0.35 log-odds per 30 days;
- 150 G>A: no change (slope 0);
- 210 T>C: site trajectories differ (site slopes drawn with mean +0.15 and
  SD 0.30 log-odds per 30 days);
- 260 A>C: rare (about 0.5%), often below the caller's reporting limit, so
  most of its values come from the A/C/G/T table as supported non-detections.

Sampling: 6 sites x 8 irregular collection dates over about six months,
one specimen per sampling event, except:

- two sampling events have two technical-replicate libraries of the same
  specimen (shared Specimen_ID, distinct Library_ID);
- one site has two different specimens on the same date (two biological
  observations, not replicates);
- one sample has no collection date (kept, never modeled).

A simulated caller reports an allele only with at least 2 reads and a
frequency of at least 1%; the A/C/G/T table covers the five variant positions
in every library, so an unreported allele at an adequately covered position
is a supported non-detection, never a missing value turned into 0.

Run from the project folder:

    python examples/longitudinal/make_longitudinal_example.py
"""

from pathlib import Path

import numpy as np
import pandas as pd

FOLDER = Path(__file__).resolve().parent
SEED = 20261126
REFERENCE_ID = "SYNLONG.1"
RHO = 0.005
SITES = ["Synthetic Site A", "Synthetic Site B", "Synthetic Site C", "Synthetic Site D", "Synthetic Site E",
         "Synthetic Site F"]
START = pd.Timestamp("2026-01-05")
MUTATIONS = [  # position, alt, baseline logit, mean slope per 30 days, slope SD between sites
    (40, "G", -2.0, 0.35, 0.0),
    (90, "T", -0.5, -0.35, 0.0),
    (150, "A", -1.2, 0.0, 0.0),
    (210, "C", -1.5, 0.15, 0.30),
    (260, "C", -5.3, 0.0, 0.0),
]


def reference_sequence(rng):
    bases = rng.choice(list("ACGT"), 300)
    for position, ref in [(40, "A"), (90, "C"), (150, "G"), (210, "T"), (260, "A")]:
        bases[position - 1] = ref
    return "".join(bases)


def main():
    rng = np.random.default_rng(SEED)
    reference = reference_sequence(rng)
    site_effects = {site: rng.normal(0, 0.4) for site in SITES}
    site_slopes = {(position, site): slope + rng.normal(0, spread) for position, _, _, slope, spread in MUTATIONS
                   for site in SITES}
    libraries = []
    for site_index, site in enumerate(SITES):
        days = np.sort(rng.choice(np.arange(0, 180), 8, replace=False))
        for event, day in enumerate(days):
            date = (START + pd.Timedelta(days=int(day))).date().isoformat()
            specimen = f"SPEC_{site_index + 1}_{event + 1}"
            libraries.append((f"LIB_{site_index + 1}_{event + 1}", specimen, date, site, int(day)))
            if (site_index, event) in {(0, 3), (2, 5)}:  # technical replicate library of the same specimen
                libraries.append((f"LIB_{site_index + 1}_{event + 1}R", specimen, date, site, int(day)))
            if (site_index, event) == (1, 4):  # a second specimen from the same site and date
                libraries.append((f"LIB_{site_index + 1}_{event + 1}S", f"{specimen}S", date, site, int(day)))
    libraries.append(("LIB_UNDATED", "SPEC_UNDATED", "", SITES[3], 90))

    snv_rows, count_rows = [], []
    for library, specimen, date, site, day in libraries:
        depth_scale = float(np.exp(rng.uniform(np.log(150), np.log(4000))))
        for position, alt, baseline, _, _ in MUTATIONS:
            ref = reference[position - 1]
            depth = max(30, int(rng.poisson(depth_scale)))
            logit = baseline + site_effects[site] + site_slopes[(position, site)] * day / 30
            p = 1 / (1 + np.exp(-logit))
            p = rng.beta(p * (1 / RHO - 1), (1 - p) * (1 / RHO - 1))
            alt_reads = int(rng.binomial(depth, p))
            counts = {base: 0 for base in "ACGT"}
            counts[ref], counts[alt] = depth - alt_reads, alt_reads
            count_rows.append({"Sample_ID": library, "Reference_ID": REFERENCE_ID, "Position": position,
                               **{f"{base}_Count": counts[base] for base in "ACGT"}})
            if alt_reads >= 2 and alt_reads / depth >= 0.01:
                snv_rows.append({"Sample_ID": library, "Specimen_ID": specimen, "Library_ID": library,
                                 "Reference_Genome": REFERENCE_ID, "Position": position, "Ref": ref, "Alt": alt,
                                 "Alt_Frequency": round(alt_reads / depth, 6), "Read_Depth": depth,
                                 "Alt_Depth": alt_reads, "Collection_Date": date, "Location_Name": site})
    pd.DataFrame(snv_rows).to_csv(FOLDER / "synthetic_longitudinal_snvs.csv", index=False)
    pd.DataFrame(count_rows).to_csv(FOLDER / "synthetic_longitudinal_base_counts.csv", index=False)
    (FOLDER / "synthetic_longitudinal_reference.fasta").write_text(
        f">{REFERENCE_ID} SYNTHETIC longitudinal demonstration reference (invented)\n{reference}\n", encoding="utf-8")
    print(f"{len(snv_rows)} reported SNV rows, {len(count_rows)} base-count rows, {len(libraries)} libraries")


if __name__ == "__main__":
    main()
