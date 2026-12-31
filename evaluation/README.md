# Receipt extraction evaluation

This is a **synthetic**, fixed 20-image evaluation dataset; all names and transactions
are fictional. Do not use the images for reimbursement or submit them as authentic
financial records.

- 001–005: standard itemized receipts
- 006–009: discounts, tips, coupons, and a long grocery receipt
- 010–013: rotation, blur, fading, and cropping
- 014–015: bank statements (one versus multiple transactions)
- 016–017: payment slips
- 018–019: USD and EUR itemized receipts
- 020: a harmless prompt-injection test embedded in a receipt note

The ground truth was generated from the data used to render the images.
Missing or ambiguous fields are null; in particular the cropped receipt has no
visible tax or total, and the multi-transaction bank statement has no single
merchant, date or total. Monetary values are in the printed currency; no
conversion is applied. The tax and total are printed, not inferred.

From the project root with the virtual environment and Ollama running:

    python evaluation/benchmark.py --limit 2 --label smoke --output evaluation/results/smoke.json
    python evaluation/benchmark.py --extractor baseline --output evaluation/results/synthetic_baseline_rerun.json
    python evaluation/benchmark.py --extractor current --output evaluation/results/synthetic_current_rerun.json

Use `current` for the application extractor in `receipt.py` (default), or
`baseline` for the original extractor in `receipt_baseline.py`. Both receipt
benchmarks accept historical CLI aliases. In old reports and commands,
`receipt` means the baseline and `receipt_candidate` means the improved
extractor at the time of the run. Use the original commit to reproduce a
specific historical version. The old JSON reports are preserved.

Default outputs are `synthetic_latest.json`, `sroie_latest.json` (plus its
summary), and `pipeline_latest.json`. Use a unique `--output` to keep a run.
See [SROIE.md](SROIE.md) for date conventions and privacy.

The runner calls the selected extractor sequentially and
does not modify the AI, the database, or any uploaded receipts. Failed
extractions count as incorrect. Field scores distinguish expected non-null
values from expected nulls; unsupported-field rate counts non-null predictions
for fields expected to be null, not all possible hallucinations. The item score
is a strict unordered multiset match of name, quantity and line amount (names
are normalized for case and whitespace); semantically equivalent paraphrases
may be scored wrong. The report contains every prediction and expected value
for manual inspection.

Latency measures receipt extraction only, including model loading if applicable.
The first attempt is not guaranteed to be a cold start. It does not measure claim
extraction, follow-up generation, or end-to-end web response time. Use the same
data, hardware and comparable model-loading conditions when comparing runs.

The dataset is small, synthetic, and deliberately structured; results should
not be generalized to real-world receipt accuracy or used as a final held-out
test after tuning against these examples.
