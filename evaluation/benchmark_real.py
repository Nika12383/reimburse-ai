"""Benchmark only annotated merchant, date and total fields on real SROIE receipts."""
import argparse
from datetime import datetime, timezone
import hashlib
import importlib
import json
from pathlib import Path
from statistics import mean, median
from time import perf_counter
from benchmark import equal_field, ratio

ROOT = Path(__file__).resolve().parent
FIELDS = ("merchant", "date", "total")


def evaluate(cases, extract, dataset_dir):
    scores = {f: dict(correct=0, wrong_non_null=0, abstained=0, failed=0, annotated=0) for f in FIELDS}
    rows = []
    for n, case in enumerate(cases, 1):
        path = dataset_dir / case["image_path"]
        if hashlib.sha256(path.read_bytes()).hexdigest() != case["sha256"]:
            raise ValueError(f"Cached image changed: {path}")
        start = perf_counter()
        actual, error = None, None
        try:
            actual = extract(str(path))
        except Exception as exc:
            error = {"type": type(exc).__name__, "message": str(exc)}
        seconds = perf_counter() - start
        matches = {}
        for field, expected in case["expected"].items():
            counts = scores[field]
            counts["annotated"] += 1
            if actual is None:
                key = "failed"
            elif actual[field] is None:
                key = "abstained"
            elif equal_field(field, expected, actual[field]):
                key = "correct"
            else:
                key = "wrong_non_null"
            counts[key] += 1
            matches[field] = key
        rows.append({"id": case["id"], "seconds": round(seconds,4), "error": error,
                     "expected": case["expected"],
                     "actual": {f: actual[f] for f in FIELDS} if actual is not None else None,
                     "outcomes": matches})
        print(f"{n}/{len(cases)} {case['id']} | {seconds:.2f}s | {matches}", flush=True)
    totals = {k: sum(v[k] for v in scores.values()) for k in next(iter(scores.values()))}
    for counts in [*scores.values(), totals]:
        counts["accuracy"] = ratio(counts["correct"], counts["annotated"])
        counts["coverage"] = ratio(counts["correct"] + counts["wrong_non_null"], counts["annotated"])
        counts["accuracy_when_answered"] = ratio(counts["correct"], counts["correct"] + counts["wrong_non_null"])
    times = [r["seconds"] for r in rows if r["error"] is None]
    return {"documents": len(rows), "failed_extractions": len(rows)-len(times), "fields": scores,
            "overall": totals, "mean_successful_seconds": mean(times) if times else None,
            "median_successful_seconds": median(times) if times else None,
            "first_attempt_seconds": rows[0]["seconds"] if rows else None, "cases": rows}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--extractor", choices=("receipt","receipt_candidate"), default="receipt")
    parser.add_argument("--limit", type=int)
    parser.add_argument("--output", type=Path, default=ROOT/"results"/"sroie_baseline.json")
    args = parser.parse_args()
    dataset_dir = ROOT / "sroie"
    manifest = json.loads((dataset_dir/"ground_truth.json").read_text(encoding="utf-8"))
    cases = manifest["cases"]
    if args.limit is not None:
        if not 1 <= args.limit <= len(cases):
            parser.error("--limit outside available sample")
        cases = cases[:args.limit]

    from schemas import ReceiptData
    fn = importlib.import_module(args.extractor).extract_receipt
    def extract(path):
        return ReceiptData.model_validate(fn(path)).model_dump()

    result = evaluate(cases, extract, dataset_dir)
    result.update({"extractor": args.extractor, "source": manifest["source"],
                   "source_revision": manifest["source_revision"], "seed": manifest["seed"],
                   "manifest_sha256": hashlib.sha256((dataset_dir/"ground_truth.json").read_bytes()).hexdigest(),
                   "run_at_utc": datetime.now(timezone.utc).isoformat()})
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2,allow_nan=False)+"\n", encoding="utf-8")
    print("\nOverall:", json.dumps(result["overall"],indent=2))
    print("Mean successful extraction (s):",result["mean_successful_seconds"])
    print("Saved:", args.output)
    # An aggregate report omits document-level predictions for safer sharing.
    summary = {k:v for k,v in result.items() if k!="cases"}
    summary_path = args.output.with_name(args.output.stem+"_summary.json")
    summary_path.write_text(json.dumps(summary,indent=2,allow_nan=False)+"\n",encoding="utf-8")
    print("Aggregate summary:", summary_path)


if __name__ == "__main__":
    main()
