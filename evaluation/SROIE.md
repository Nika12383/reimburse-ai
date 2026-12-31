# SROIE receipt evaluation

Source: ICDAR 2019 Scanned Receipts OCR and Information Extraction (Huang et al.),
as repackaged and extended by jsdnrs.
https://huggingface.co/datasets/jsdnrs/ICDAR2019-SROIE
License listed by dataset publisher: CC BY 4.0.
The downloader selects 50 reproducible random test rows using seed 42 and
records source row indices, source revision (when available in the API URL),
image hashes, and only the relevant merchant/date/total labels in a local
manifest. Images are converted to PNG. Dates are normalized day-first as in
SROIE; unsupported annotation formats are omitted, not treated as absent facts.
Only merchant, date and total are scored. Other receipt fields are unannotated,
not automatically false or missing. The dataset is from Malaysia rather than
Canada and contains real scans; it is not a fully representative Canadian test.
The dataset may contain sensitive information. Keep real images and individual
predictions out of the public repository; share only aggregate summaries.

From the project root in Windows CMD with the virtual environment active,
run the preparation script once if the local dataset is missing. Use a
separate CMD session for the benchmark settings and close it afterwards.

    python evaluation/prepare_sroie.py
    python -m pytest -q tests/test_receipt.py
    set "REIMBURSE_DATE_ORDER=DMY"
    set "REIMBURSE_PREPROCESS=1"
    python evaluation/benchmark_real.py --extractor baseline --output evaluation/results/sroie_baseline_rerun.json
    python evaluation/benchmark_real.py --extractor current --output evaluation/results/sroie_current_rerun.json

The current extractor uses printed evidence, deterministic normalization
and optional preprocessing. The DMY setting is specific to this evaluation.
The application passes AUTO explicitly for receipts. The baseline has its
own prompt and does not use these normalization settings.

See [README.md](README.md) for legacy CLI aliases. Earlier runs informed
development, so report this sample as a development benchmark. Compare
coverage, incorrect non-null predictions and accuracy together. The model
can still misread labels, dates or values. Human verification is required.
