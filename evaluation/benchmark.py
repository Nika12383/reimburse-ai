"""Evaluate the existing receipt extractor without changing its model or prompt."""
import argparse
from collections import Counter
from datetime import datetime, timezone
from decimal import Decimal
import json
from pathlib import Path
from statistics import mean, median
import sys
from time import perf_counter
import unicodedata

EVALUATION_DIR = Path(__file__).resolve().parent
PROJECT_DIR = EVALUATION_DIR.parent
sys.path.insert(0, str(PROJECT_DIR))

FIELDS = ("document_type", "merchant", "date", "currency", "subtotal", "tax", "total")
MONEY_FIELDS = {"subtotal", "tax", "total"}


def normalize_text(value):
    if value is None:
        return None
    return " ".join(unicodedata.normalize("NFKC", value).casefold().split())


def equal_field(field, expected, actual):
    if expected is None or actual is None:
        return expected is actual
    if field in MONEY_FIELDS:
        return abs(Decimal(str(expected)) - Decimal(str(actual))) < Decimal("0.005")
    return normalize_text(expected) == normalize_text(actual)


def line_key(item):
    def number(v):
        return None if v is None else Decimal(str(v)).normalize()
    return (
        normalize_text(item["description"]),
        number(item["quantity"]),
        number(item["amount"]),
    )


def compare_items(expected, actual):
    expected_counts = Counter(map(line_key, expected))
    actual_counts = Counter(map(line_key, actual))
    matched = sum((expected_counts & actual_counts).values())
    return {
        "matched": matched,
        "expected": len(expected),
        "predicted": len(actual),
        "exact_match": expected_counts == actual_counts,
    }


def ratio(numerator, denominator):
    return numerator / denominator if denominator else None


def run_benchmark(cases, extract):
    rows = []
    fields = {f: {"correct": 0, "known_correct": 0, "known": 0, "null_expected": 0,
                  "null_correct": 0, "unsupported_non_null": 0} for f in FIELDS}
    item_totals = Counter()
    for case in cases:
        truth = case["expected"]
        image_path = EVALUATION_DIR / case["image_path"]
        print(f'{case["id"]} ({case["scenario"]}) ...', end=" ", flush=True)
        started = perf_counter()
        error = None
        actual = None
        try:
            actual = extract(str(image_path))
        except Exception as exc:
            error = {"type": type(exc).__name__, "message": str(exc)}
        elapsed = perf_counter() - started
        matches = {}
        for field in FIELDS:
            expected = truth[field]
            counts = fields[field]
            correct = actual is not None and equal_field(field, expected, actual[field])
            matches[field] = correct
            counts["correct"] += int(correct)
            if expected is None:
                counts["null_expected"] += 1
                counts["null_correct"] += int(correct)
                counts["unsupported_non_null"] += int(actual is not None and actual[field] is not None)
            else:
                counts["known"] += 1
                counts["known_correct"] += int(correct)
        item_score = compare_items(truth["items"], actual["items"] if actual is not None else [])
        if actual is None:
            item_score["exact_match"] = False
        item_totals.update({k: int(v) for k, v in item_score.items()})
        exact_document = all(matches.values()) and item_score["exact_match"]
        row = {
            "id": case["id"], "scenario": case["scenario"],
            "seconds": round(elapsed, 4), "error": error,
            "expected": truth, "actual": actual, "field_matches": matches,
            "items": item_score, "exact_document_match": exact_document,
        }
        rows.append(row)
        print(f"{elapsed:.2f}s | " + (f"ERROR: {error['type']}" if error else f"{sum(matches.values())}/{len(FIELDS)} fields"))
    times = [r["seconds"] for r in rows if r["error"] is None]
    null_total = sum(f["null_expected"] for f in fields.values())
    unsupported = sum(f["unsupported_non_null"] for f in fields.values())
    for counts in fields.values():
        counts["accuracy"] = ratio(counts["correct"], len(rows))
        counts["known_value_accuracy"] = ratio(counts["known_correct"], counts["known"])
        counts["missing_value_accuracy"] = ratio(counts["null_correct"], counts["null_expected"])
    p = ratio(item_totals["matched"], item_totals["predicted"])
    r = ratio(item_totals["matched"], item_totals["expected"])
    return {
        "documents": len(rows),
        "successful_extractions": sum(r["error"] is None for r in rows),
        "failed_extractions": sum(r["error"] is not None for r in rows),
        "exact_document_accuracy": ratio(sum(r["exact_document_match"] for r in rows), len(rows)),
        "scalar_field_accuracy": ratio(sum(v["correct"] for v in fields.values()), len(rows)*len(FIELDS)),
        "fields": fields,
        "unsupported_non_null_fields": unsupported,
        "expected_null_fields": null_total,
        "unsupported_field_rate": ratio(unsupported, null_total),
        "items": {
            "matched": item_totals["matched"], "expected": item_totals["expected"],
            "predicted": item_totals["predicted"],
            "precision": p, "recall": r,
            "f1": (2*p*r/(p+r) if p is not None and r is not None and p+r else
                   0.0 if p is not None and r is not None else None),
            "exact_document_item_accuracy": ratio(item_totals["exact_match"], len(rows)),
        },
        "latency_seconds": {
            "first_attempt": rows[0]["seconds"] if rows else None,
            "mean_successful": mean(times) if times else None,
            "median_successful": median(times) if times else None,
            "total_all_attempts": sum(r["seconds"] for r in rows),
        },
        "cases": rows,
    }


# Historical commands used the old module names. Keep those runs reproducible.
EXTRACTORS = {
    "current": "current",
    "baseline": "baseline",
    "receipt_candidate": "current",
    "receipt": "baseline",
}


def select_extractor(name):
    mode = EXTRACTORS[name]
    if name != mode:
        print(f"Legacy extractor name {name!r} selects {mode!r}. Use --extractor {mode}.")
    if mode == "baseline":
        from receipt_baseline import extract_receipt
    else:
        from receipt import extract_receipt
    return mode, extract_receipt


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--limit", type=int, help="Only evaluate the first N documents (smoke test)")
    parser.add_argument("--output", type=Path, default=EVALUATION_DIR/"results"/"synthetic_latest.json")
    parser.add_argument("--label", default=None, help="Name for this benchmark run")
    parser.add_argument("--extractor", choices=tuple(EXTRACTORS), default="current")
    args = parser.parse_args()
    manifest = json.loads((EVALUATION_DIR/"ground_truth.json").read_text(encoding="utf-8"))
    cases = manifest["cases"]
    if args.limit is not None:
        if not 1 <= args.limit <= len(cases):
            parser.error(f"--limit must be between 1 and {len(cases)}")
        cases = cases[:args.limit]

    mode, extract_receipt = select_extractor(args.extractor)
    from schemas import ReceiptData
    for case in cases:
        ReceiptData.model_validate(case["expected"])
        if not (EVALUATION_DIR/case["image_path"]).is_file():
            parser.error(f'Image missing: {case["image_path"]}')

    # Validate the model result before scoring it.
    def extractor(path):
        return ReceiptData.model_validate(extract_receipt(path)).model_dump()

    result = run_benchmark(cases, extractor)
    result["label"] = args.label or mode
    result["extractor"] = mode
    result["dataset_version"] = manifest["dataset_version"]
    result["run_at_utc"] = datetime.now(timezone.utc).isoformat()
    result["notes"] = (
        f"Sequential calls to {extract_receipt.__module__}.extract_receipt; wall-clock time includes "
        "model loading when applicable. First call is not necessarily a cold start. "
        "Accuracy uses case/whitespace-normalized exact text, monetary tolerance <0.005, "
        "and exact unordered line-item matches. Failed calls count as incorrect."
    )
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2, allow_nan=False)+"\n", encoding="utf-8")
    print("\n--- Results ---")
    print(f'Successful extractions: {result["successful_extractions"]}/{result["documents"]}')
    print(f'Scalar field accuracy: {result["scalar_field_accuracy"]:.1%}')
    print(f'Exact document accuracy: {result["exact_document_accuracy"]:.1%}')
    f1 = result["items"]["f1"]
    print("Line-item F1:", f"{f1:.1%}" if f1 is not None else "N/A")
    mean_time = result["latency_seconds"]["mean_successful"]
    print("Mean successful latency:", f"{mean_time:.2f}s" if mean_time is not None else "N/A")
    print("Saved to:", args.output.resolve())


if __name__ == "__main__":
    main()
