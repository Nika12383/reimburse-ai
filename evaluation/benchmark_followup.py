"""Benchmark deterministic follow-up generation on the same five scenarios."""
import json
import sys
from pathlib import Path
from statistics import mean, median
from time import perf_counter

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from followup import generate_followup

CASES = [
    ("missing_receipt", "Needs information or documents",
     [("R02", "An itemized receipt is required.")]),
    ("amount_mismatch", "Needs human judgment",
     [("R06", "Expense amount mismatch: claim states 87.40, document states 62.15.")]),
    ("date_mismatch", "Needs human judgment",
     [("R06", "Expense date mismatch: claim states 2026-12-06, document states 2026-12-05.")]),
    ("late_submission", "Needs human judgment",
     [("R05", "Request was submitted after 30 days.")]),
    ("multiple_issues", "Needs human judgment",
     [("R01", "Expense amount must be provided in CAD."),
      ("R05", "Request was submitted after 30 days."),
      ("R06", "Expense amount mismatch: claim states 87.40, document states 62.15.")]),
]


def main():
    rows = []
    for repetition in range(1, 3):
        for case, status, findings in CASES:
            result = {
                "status": status,
                "issues": [
                    {"rule_id": rule, "message": message}
                    for rule, message in findings
                ]
            }
            start = perf_counter()
            draft = generate_followup(result, "Alex Smith")
            elapsed = perf_counter() - start

            checks = {
                "draft_created": bool(draft),
                "claimant_name_preserved": "Dear Alex Smith," in draft,
                "all_findings_preserved": all(
                    issue["message"] in draft for issue in result["issues"]
                ),
                "not_a_payment_decision": (
                    "No payment decision has been made." in draft
                    if status == "Needs human judgment"
                    else "Please provide any requested information or documents." in draft
                )
            }
            rows.append({
                "case": case,
                "repeat": repetition,
                "seconds": round(elapsed, 9),
                "checks": checks,
                "issues": result["issues"],
                "draft": draft
            })
            print(f"{case} | run {repetition} | {elapsed*1000:.4f} ms | "
                  f"{sum(checks.values())}/{len(checks)} checks", flush=True)

    times = [row["seconds"] for row in rows]
    summary = {
        "runs": len(rows),
        "completed": sum(row["checks"]["draft_created"] for row in rows),
        "all_quality_checks_passed": sum(all(row["checks"].values()) for row in rows),
        "quality_checks_correct": sum(sum(row["checks"].values()) for row in rows),
        "quality_checks_total": sum(len(row["checks"]) for row in rows),
        "mean_seconds": round(mean(times), 9),
        "median_seconds": round(median(times), 9),
        "mean_milliseconds": round(mean(times) * 1000, 6),
        "generation_method": "deterministic_template",
        "model_calls": 0
    }
    output = ROOT / "evaluation/results/followup_deterministic.json"
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps({"summary": summary, "cases": rows}, indent=2), encoding="utf-8")
    print("\nSummary:")
    print(json.dumps(summary, indent=2))
    print("\nSaved:", output)


if __name__ == "__main__":
    main()
