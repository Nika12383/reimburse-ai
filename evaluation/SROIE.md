# SROIE and evidence-first candidate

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

From project root, with the existing virtual environment active:

    python evaluation/prepare_sroie.py
    python evaluation/benchmark_real.py --output evaluation/results/sroie_baseline.json
    python -m pytest -q tests/test_receipt_candidate.py
    python evaluation/benchmark.py --extractor receipt_candidate --label candidate --output evaluation/results/synthetic_candidate.json
    python evaluation/benchmark_real.py --extractor receipt_candidate --output evaluation/results/sroie_candidate.json

The existing receipt.py is unchanged. The experiment uses the same Ollama
model but changes the prompt, intermediate schema and deterministic conversion.
A monetary value must have an allowed printed-label claim from the model.
The converter rejects ambiguous numeric date formats, bare dollar signs,
unrecognized amount labels, and purchased items on bank statements/card slips.
It does not calculate missing fields. The stricter allowed-label lists and date
normalizer can reject valid but unusual receipts, so compare coverage and
accuracy as well as wrong non-null answers.

The AI can still misread pixels, fabricate the evidence labels themselves, or
misclassify a document. This is not independent OCR verification and cannot
guarantee no hallucinations. Human inspection remains necessary. Do not deploy
the candidate until the real and synthetic comparisons are reviewed.
