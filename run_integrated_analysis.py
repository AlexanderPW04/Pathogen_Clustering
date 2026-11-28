"""Run the integrated individual + pooled analysis from the command line.

Use this for processed datasets that are too large for the hosted website
(for example a full per-position A/C/G/T table for the paper's PCoA). It runs
the same code as the website and writes every table (CSV) and figure (PNG)
into one output folder.

Examples:

    python run_integrated_analysis.py --example --output-folder results/example

    python run_integrated_analysis.py --snv mmc2.xlsx --output-folder results/paper

    python run_integrated_analysis.py --fasta seqs.fasta --metadata meta.csv \
        --reference NC_045512.2.fasta --snv pooled.csv --positions counts.csv \
        --output-folder results/combined
"""

import argparse
import math
import shutil
import sys
from pathlib import Path

from compare_genetic_distances import read_pair_table
from genomics.file_formats import plain_copy, split_name
from genomics.integrated_analysis import run_integrated_analysis
from genomics.spreadsheet_safety import safe_csv
from run_pipeline import output_paths, run_pipeline


PROJECT = Path(__file__).resolve().parent
EXAMPLE_FOLDER = PROJECT / "examples" / "integrated"
EXAMPLE_FILES = {
    "fasta": "synthetic_individual_sequences.fasta",
    "metadata": "synthetic_individual_metadata.csv",
    "reference": "synthetic_reference.fasta",
    "snv": "synthetic_pooled_snvs.csv",
    "positions": "synthetic_pooled_base_counts.csv",
    "signatures": "synthetic_variant_signatures.csv",
}


def parse_arguments(arguments=None):
    parser = argparse.ArgumentParser(description="Run the integrated genomic surveillance analysis.")
    parser.add_argument("--example", action="store_true",
                        help="Use the SYNTHETIC paired example in examples/integrated/")
    parser.add_argument("--fasta", type=Path, help="Individual sequences (.fasta/.fa/.fna, optionally .gz)")
    parser.add_argument("--metadata", type=Path, help="Individual metadata (.csv/.xlsx)")
    parser.add_argument("--reference", type=Path, help="Reference FASTA with one sequence")
    parser.add_argument("--snv", type=Path,
                        help="Pooled SNV table (.csv/.tsv/.xlsx), iVar table, or SNV VCF (.vcf, .vcf.gz)")
    parser.add_argument("--pooled-metadata", type=Path, help="Pooled-sample metadata")
    parser.add_argument("--positions", type=Path, help="Per-position depth or A/C/G/T counts")
    parser.add_argument("--masked-sites", type=Path, help="Problematic-site list")
    parser.add_argument("--signatures", type=Path, help="Documented variant profiles")
    parser.add_argument("--annotation", type=Path,
                        help="Genome annotation (GenBank or GFF3) of the same reference, for coding consequences")
    parser.add_argument("--max-p-distance", type=float, default=0.05)
    parser.add_argument("--max-days-apart", type=float, default=14)
    parser.add_argument("--max-km-apart", type=float, default=50)
    parser.add_argument("--complete-genomes", action="store_true",
                        help="Confirm all individual sequences are complete genomes of one pathogen")
    parser.add_argument("--qc-mode", choices=["paper", "exploratory"], default="paper")
    parser.add_argument("--date-window-days", type=float, default=14)
    parser.add_argument("--date-order", choices=["auto", "day_first", "month_first"], default="auto",
                        help="Day/month order for numeric dates such as 03/04/2021 in every table "
                             "(default: do not guess; ambiguous dates are kept as text and not used)")
    parser.add_argument("--genetic-code", type=int, default=None,
                        help="NCBI translation table for annotation CDS that state none (default: not "
                             "confirmed, so no amino-acid consequence is predicted for them)")
    parser.add_argument("--output-folder", type=Path, required=True)
    parser.add_argument("--reports", action="store_true",
                        help="Also write the consolidated XLSX workbook and the PDF report (Phase 4A)")
    return parser.parse_args(arguments)


def main(arguments=None):
    options = parse_arguments(arguments)
    inputs = {
        "fasta": options.fasta, "metadata": options.metadata, "reference": options.reference,
        "snv": options.snv, "pooled_metadata": options.pooled_metadata,
        "positions": options.positions, "masked_sites": options.masked_sites,
        "signatures": options.signatures, "annotation": options.annotation,
    }
    if options.example:
        inputs.update({key: EXAMPLE_FOLDER / name for key, name in EXAMPLE_FILES.items()})
        print("Using the SYNTHETIC integrated example (invented data).")

    supplied = {key: path for key, path in inputs.items() if path is not None}
    for key, path in supplied.items():
        if not Path(path).is_file():
            print(f"ERROR: {key} file not found: {path}", file=sys.stderr)
            return 2
    if bool(inputs["fasta"]) != bool(inputs["metadata"]):
        print("ERROR: --fasta and --metadata must be given together.", file=sys.stderr)
        return 2
    if not inputs["fasta"] and not inputs["snv"]:
        print("ERROR: give individual sequences, a pooled SNV table, or both.", file=sys.stderr)
        return 2
    for value in [options.max_p_distance, options.max_days_apart, options.max_km_apart,
                  options.date_window_days]:
        if value < 0 or not math.isfinite(value):
            print("ERROR: thresholds and the date window must be finite and non-negative.",
                  file=sys.stderr)
            return 2

    output = options.output_folder
    output.mkdir(parents=True, exist_ok=True)

    # Gzip-compressed inputs are decompressed (with a size limit) into the
    # output folder so every loader reads an ordinary file.
    for key, path in supplied.items():
        _, compressed = split_name(path.name)
        if compressed:
            folder = output / "decompressed_inputs"
            folder.mkdir(exist_ok=True)
            name = path.name[: path.name.lower().rfind(".gz")]
            try:
                inputs[key] = plain_copy(path, folder / name)
            except ValueError as error:
                print(f"ERROR: {error}", file=sys.stderr)
                return 2

    individual_data = None
    mafft_path = None
    relationship = None
    if inputs["fasta"]:
        # Work on copies so pipeline CSVs are written to the output folder.
        fasta_copy = output / Path(inputs["fasta"]).name
        metadata_copy = output / Path(inputs["metadata"]).name
        shutil.copyfile(inputs["fasta"], fasta_copy)
        shutil.copyfile(inputs["metadata"], metadata_copy)
        shared = {}
        status = run_pipeline(fasta_copy, metadata_copy, options.max_p_distance,
                              options.max_days_apart, options.max_km_apart,
                              complete_genomes=options.complete_genomes, analysis_data=shared,
                              date_order=options.date_order)
        if status != 0:
            return status
        individual_data = shared["samples"]
        mafft_path = shared["mafft_path"]
        pairs = read_pair_table(output_paths(metadata_copy)[1])
        # Cluster and candidate lists are only built by the web page, so the
        # network figure is drawn there; the distance figure is drawn here too.
        relationship = {"pairs": pairs, "candidates": None, "clusters": None,
                        "thresholds": [options.max_p_distance, options.max_days_apart,
                                       options.max_km_apart]}

    try:
        result = run_integrated_analysis(
            individual_data=individual_data, mafft_path=mafft_path,
            reference_path=inputs["reference"], snv_path=inputs["snv"],
            pooled_metadata_path=inputs["pooled_metadata"], position_path=inputs["positions"],
            masked_sites_path=inputs["masked_sites"], signature_path=inputs["signatures"],
            annotation_path=inputs["annotation"],
            settings={"qc_mode": options.qc_mode, "date_window_days": options.date_window_days,
                      "date_order": options.date_order,
                      "genetic_code": options.genetic_code},
            input_labels={key: Path(path).name for key, path in supplied.items()},
            relationship=relationship,
        )
    except (ValueError, RuntimeError) as error:
        print(f"ERROR: {error}", file=sys.stderr)
        return 1

    for name, table in result["tables"].items():
        (output / name).write_bytes(safe_csv(table))
    for name, figure in result["figures"].items():
        (output / f"{name}.png").write_bytes(figure["png"])
    if options.reports:
        from genomics.report_exports import report_files
        from integrated_view import major_findings
        files, messages = report_files(result, major_findings(result), size_limit=float("inf"))
        for name, (content, _) in files.items():
            (output / name).write_bytes(content)
        for text in messages:
            print(f"[reports] {text}")
    for section, notes in result["notes"].items():
        for text in notes:
            print(f"[{section}] {text}")
    print("Summary:")
    for key, value in result["summary"].items():
        print(f"  {key}: {value}")
    print(f"Wrote {len(result['tables'])} tables and {len(result['figures'])} figures to {output.resolve()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
