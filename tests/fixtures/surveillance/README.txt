Surveillance test fixtures. EVERYTHING HERE IS INVENTED TEST DATA (synthetic): no specimen,
sequence, site, date, laboratory, QC rule, or typing scheme is real.

surveillance_contract_register.csv (one folder up) and contract_batch_b_register.csv
    The input contract's Batch A and Batch B, copied exactly from the specification.
harbor_accessions_register.csv
    A second, independent cohort: 11 individual specimens with their own IDs (one with leading zeros), dates,
    sites and genotype labels.
harbor_isolate_genomes.fasta, harbor_isolate_sheet.csv, harbor_backbone_reference.fasta
    The five representative sequences of that cohort, their metadata, and the invented reference they are
    variants of, so the cohort runs through the ordinary upload route.
harbor_pooled_register.csv, harbor_pooled_calls.csv
    Three pooled specimens and a pooled variant table with a Specimen_ID column (three libraries of two specimens).
overview_saved_by_108a410.json
    Overview objects exactly as commit 108a410 wrote them (a one-off overview, a retained report's overview, and
    the summary section), kept to check that saved shapes still render and export.
results_page_saved_by_108a410.pickle
    The results page of a saved study exactly as commit 108a410 stored it after a detailed analysis of the second
    cohort (its five sequences, their metadata, the reference and the pooled variant table). Made by running that
    commit's own code from git history; every embedded chart image was replaced by a one-pixel image to keep the
    file small. It holds only plain Python values (dictionaries, lists, text, numbers).

Expected numbers are written only in the tests that use these files.
