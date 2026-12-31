"""Measure the existing claim-processing service using real local Ollama calls."""

import argparse
from contextlib import closing
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
from statistics import mean, median
import sys
from tempfile import TemporaryDirectory
from time import perf_counter
from unittest.mock import patch


ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))


# Fix the submission date so benchmark policy results
# remain comparable across different runs.

SUBMITTED_AT = "2026-12-15 12:00:00"

CATEGORIES = {
    "standard_food": (
        "food",
        "food for a club workshop"
    ),
    "standard_supplies": (
        "supplies",
        "markers and supplies for a club workshop"
    ),
    "standard_printing": (
        "printing",
        "printing for a club workshop"
    ),
    "standard_transport": (
        "transportation",
        "transportation for a club event"
    ),
}

DURATIONS = (
    "total_duration",
    "load_duration",
    "prompt_eval_duration",
    "eval_duration"
)


def seconds(value):
    if isinstance(value, (int, float)):
        return round(value / 1e9, 4)

    return None


def summarize(values):
    values = [
        value for value in values
        if value is not None
    ]

    return {
        "samples": len(values),

        "mean_seconds": (
            round(mean(values), 4)
            if values else None
        ),

        "median_seconds": (
            round(median(values), 4)
            if values else None
        )
    }


def main():

    # Command-line arguments.

    parser = argparse.ArgumentParser(
        description=__doc__
    )

    parser.add_argument(
        "--limit",
        type=int,
        default=5,
        choices=range(1, 6)
    )

    parser.add_argument(
        "--repeat",
        type=int,
        default=1
    )

    parser.add_argument(
        "--output",
        type=Path,
        default=(
            ROOT / "evaluation/results/pipeline_latest.json"
        )
    )

    args = parser.parse_args()

    if args.repeat < 1:
        parser.error("--repeat must be at least 1")

    import ollama
    import database
    import repository as repo
    import claim_service
    import receipt as receipt_module

    # Load synthetic benchmark data.

    manifest_path = (
        ROOT / "evaluation/ground_truth.json"
    )

    manifest = json.loads(
        manifest_path.read_text(encoding="utf-8")
    )

    if manifest.get("synthetic") is not True:
        raise SystemExit(
            "This benchmark only accepts the synthetic manifest."
        )

    cases = [
        case for case in manifest["cases"]
        if case["scenario"] in CATEGORIES
    ][:args.limit]

    if len(cases) != args.limit:
        raise SystemExit(
            "Expected standard synthetic receipt cases were not found."
        )

    # Preserve the real functions so we can measure them.

    original_chat = ollama.chat

    original_preprocess = (
        receipt_module.preprocess_receipt
    )

    calls = []
    preprocessing = []

    # Measure actual Ollama calls.

    def timed_chat(*args, **kwargs):

        messages = kwargs.get("messages", [])

        if any(
            message.get("images")
            for message in messages
        ):
            stage = "receipt_extraction"

        elif "format" in kwargs:
            stage = "claim_extraction"

        else:
            stage = "followup_generation"

        record = {
            "stage": stage,
            "model": kwargs.get("model")
        }

        start = perf_counter()

        try:
            response = original_chat(
                *args,
                **kwargs
            )

            for field in DURATIONS:
                record[field + "_seconds"] = seconds(
                    getattr(response, field, None)
                )

            for field in (
                "prompt_eval_count",
                "eval_count"
            ):
                record[field] = getattr(
                    response,
                    field,
                    None
                )

            record["error"] = None

            return response

        except Exception as error:

            record["error"] = type(error).__name__

            raise

        finally:

            record["wall_seconds"] = round(
                perf_counter() - start,
                4
            )

            calls.append(record)

    # Measure image preprocessing separately.

    def timed_preprocess(*args, **kwargs):

        start = perf_counter()

        try:
            return original_preprocess(
                *args,
                **kwargs
            )

        finally:
            preprocessing.append(
                round(
                    perf_counter() - start,
                    4
                )
            )

    rows = []

    # Create an isolated temporary database and upload directory.
    # Existing application data is not modified.

    with TemporaryDirectory() as temp:

        root = Path(temp)

        with (
            patch.object(
                database,
                "DB_PATH",
                root / "benchmark.db"
            ),

            patch.object(
                claim_service,
                "BASE_DIR",
                root
            ),

            patch.object(
                claim_service,
                "UPLOAD_DIR",
                root / "uploads"
            ),

            patch.object(
                ollama,
                "chat",
                timed_chat
            ),

            patch.object(
                receipt_module,
                "preprocess_receipt",
                timed_preprocess
            )
        ):

            database.init_db()

            admin = repo.create_user(
                "Benchmark Treasurer",
                "benchmark-admin@example.test"
            )

            member = repo.create_user(
                "Benchmark Member",
                "benchmark-member@example.test"
            )

            club = repo.create_club(
                "Synthetic Benchmark Club",
                admin
            )

            repo.add_member(
                member,
                club
            )

            # Process each benchmark case.

            for repetition in range(
                1,
                args.repeat + 1
            ):

                for case in cases:

                    expected = case["expected"]

                    category, purpose = CATEGORIES[
                        case["scenario"]
                    ]

                    description = (
                        f"I spent {expected['total']:.2f} "
                        f"{expected['currency']} "
                        f"on {purpose} "
                        f"on {expected['date']}."
                    )

                    path = (
                        manifest_path.parent
                        / case["image_path"]
                    )

                    claim_id = repo.create_claim(
                        member,
                        club,
                        description
                    )

                    # Set a consistent submission date.

                    with (
                        closing(
                            database.get_connection()
                        ) as connection,
                        connection
                    ):

                        connection.execute(
                            """
                            UPDATE claims
                            SET submitted_at = ?
                            WHERE id = ?
                            """,
                            (
                                SUBMITTED_AT,
                                claim_id
                            )
                        )

                    calls.clear()
                    preprocessing.clear()

                    start = perf_counter()

                    result = None
                    error = None

                    # Run the real claim processing service.

                    try:

                        result = claim_service.process_claim(
                            claim_id,
                            str(path)
                        )

                    except Exception as exc:

                        error = type(exc).__name__

                    elapsed = round(
                        perf_counter() - start,
                        4
                    )

                    # Inspect saved results outside the timed section.

                    reviews = repo.get_claim_reviews(
                        claim_id
                    )

                    documents = repo.get_claim_documents(
                        claim_id,
                        club
                    )

                    review = (
                        reviews[0]
                        if reviews else {}
                    )

                    request = (
                        (
                            review.get("review_result") or {}
                        ).get("extracted_request")
                        or {}
                    )

                    receipt = (
                        documents[0].get("extracted_data")
                        if documents else None
                    ) or {}

                    # Ensure performance improvements do not
                    # reduce extraction or review quality.

                    checks = {

                        "claim_amount": (
                            request.get("amount")
                            == expected["total"]
                        ),

                        "claim_currency": (
                            request.get("currency")
                            == expected["currency"]
                        ),

                        "claim_date": (
                            request.get("expense_date")
                            == expected["date"]
                        ),

                        "claim_category": (
                            request.get("category")
                            == category
                        ),

                        "receipt_type": (
                            receipt.get("document_type")
                            == expected["document_type"]
                        ),

                        "receipt_merchant": (
                            str(
                                receipt.get("merchant") or ""
                            ).strip().casefold()

                            == expected["merchant"]
                            .strip().casefold()
                        ),

                        "receipt_date": (
                            receipt.get("date")
                            == expected["date"]
                        ),

                        "receipt_currency": (
                            receipt.get("currency")
                            == expected["currency"]
                        ),

                        "receipt_total": (
                            receipt.get("total")
                            == expected["total"]
                        ),

                        "ready_for_human_review": (
                            (result or {}).get("status")
                            == "Ready for human review"
                        ),

                        "draft_saved": bool(
                            review.get("draft_followup")
                        )
                    }

                    successful = (
                        error is None

                        and result is not None

                        and not result.get("error_type")

                        and not result.get(
                            "receipt_error_type"
                        )

                        and bool(
                            review.get("draft_followup")
                        )

                        and all(
                            call["error"] is None
                            for call in calls
                        )
                    )

                    row = {

                        "case": case["id"],

                        "repeat": repetition,

                        "wall_seconds": elapsed,

                        "preprocess_seconds": round(
                            sum(preprocessing),
                            4
                        ),

                        "ollama_calls": list(calls),

                        "status": (
                            result or {}
                        ).get("status"),

                        "issues": (
                            result or {}
                        ).get("issues", []),

                        "error": (
                            error

                            or (result or {}).get(
                                "error_type"
                            )

                            or (result or {}).get(
                                "receipt_error_type"
                            )
                        ),

                        "completed": successful,

                        "checks": checks
                    }

                    rows.append(row)

                    print(
                        f"{case['id']} "
                        f"run {repetition} | "
                        f"{elapsed:.2f}s | "
                        f"{sum(checks.values())}/{len(checks)} "
                        f"checks | "
                        f"{row['status']}",
                        flush=True
                    )

                    for call in calls:

                        print(
                            f"  {call['stage']}: "
                            f"{call['wall_seconds']:.2f}s | "
                            f"load: "
                            f"{call.get('load_duration_seconds')}s",
                            flush=True
                        )

    # Summarize performance for every AI stage.

    stage_summary = {}

    for stage in (
        "claim_extraction",
        "receipt_extraction",
        "followup_generation"
    ):

        records = [
            call

            for row in rows

            for call in row["ollama_calls"]

            if (
                call["stage"] == stage
                and call["error"] is None
            )
        ]

        stage_summary[stage] = {

            "wall": summarize([
                call["wall_seconds"]
                for call in records
            ]),

            "model_loading": summarize([
                call.get("load_duration_seconds")
                for call in records
            ]),

            "prompt_processing": summarize([
                call.get(
                    "prompt_eval_duration_seconds"
                )
                for call in records
            ]),

            "generation": summarize([
                call.get("eval_duration_seconds")
                for call in records
            ])
        }

    # Overall benchmark results.

    summary = {

        "claims": len(rows),

        "completed": sum(
            row["completed"]
            for row in rows
        ),

        "all_quality_checks_passed": sum(
            all(row["checks"].values())
            for row in rows
        ),

        "quality_checks_correct": sum(
            sum(row["checks"].values())
            for row in rows
        ),

        "quality_checks_total": sum(
            len(row["checks"])
            for row in rows
        ),

        "processing": summarize([
            row["wall_seconds"]
            for row in rows
            if row["completed"]
        ]),

        "first_attempt_seconds": (
            rows[0]["wall_seconds"]
        ),

        "preprocessing": summarize([
            row["preprocess_seconds"]
            for row in rows
        ]),

        "stages": stage_summary
    }

    report = {

        "run_at_utc": datetime.now(
            timezone.utc
        ).isoformat(),

        "scope": (
            "claim_service.process_claim, including "
            "receipt storage and database review writes; "
            "excludes HTTP and initial claim creation"
        ),

        "submitted_at": SUBMITTED_AT,

        "manifest_sha256": hashlib.sha256(
            manifest_path.read_bytes()
        ).hexdigest(),

        "summary": summary,

        "cases": rows
    }

    # Save the JSON report.

    args.output.parent.mkdir(
        parents=True,
        exist_ok=True
    )

    args.output.write_text(
        json.dumps(
            report,
            indent=2,
            allow_nan=False
        ) + "\n",
        encoding="utf-8"
    )

    print("\nSummary:")

    print(
        json.dumps(
            summary,
            indent=2
        )
    )

    print(
        "\nSaved:",
        args.output
    )


if __name__ == "__main__":
    main()
