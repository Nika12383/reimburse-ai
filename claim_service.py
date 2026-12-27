import json
import shutil
from pathlib import Path
from uuid import uuid4

import ollama
import httpx

from llm import review_text_details
from followup import generate_followup
from repository import (
    create_claim,
    get_claim,
    save_claim_review,
    get_claim_reviews
)


BASE_DIR = Path(__file__).resolve().parent
UPLOAD_DIR = BASE_DIR / "uploads"


def store_document(image_path):
    source = Path(image_path)

    if not source.is_file():
        raise FileNotFoundError("Receipt image does not exist.")

    if source.suffix.lower() not in (
        ".png",
        ".jpg",
        ".jpeg",
        ".webp"
    ):
        raise ValueError("Unsupported image file type.")

    UPLOAD_DIR.mkdir(exist_ok=True)

    filename = uuid4().hex + source.suffix.lower()

    destination = UPLOAD_DIR / filename

    shutil.copyfile(source, destination)

    return destination


def process_claim(claim_id, image_path=None):
    claim = get_claim(claim_id)

    if claim is None:
        raise ValueError("Claim does not exist.")

    if claim["status"] in ("approved", "rejected"):
        raise ValueError("Claim has already been finalized.")

    stored_image = None

    if image_path:
        stored_image = store_document(image_path)

    try:
        request, receipt, result = review_text_details(
            claim["description"],
            str(stored_image) if stored_image else None
        )

        draft = None

        if "error_type" not in result:
            try:
                draft = generate_followup(result)

            except (
                ollama.ResponseError,
                ConnectionError,
                httpx.RequestError
            ):
                pass

        save_claim_review(
            claim_id=claim_id,
            request=request,
            receipt=receipt,
            result=result,
            draft=draft,
            image_path=(
                stored_image.relative_to(BASE_DIR).as_posix()
                if stored_image
                else None
            )
        )

    except Exception:
        if stored_image:
            stored_image.unlink(missing_ok=True)

        raise

    return result


if __name__ == "__main__":
    user_id = int(input("Enter member ID: "))
    club_id = int(input("Enter club ID: "))

    description = input("Enter reimbursement request: ")

    image_path = input(
        "Enter receipt image path: "
    ).strip().strip('"')

    claim_id = create_claim(
        user_id,
        club_id,
        description
    )

    result = process_claim(
        claim_id,
        image_path or None
    )

    print("\nReview result:")
    print(json.dumps(result, indent=4))

    print("\nSaved claim:")
    print(json.dumps(get_claim(claim_id), indent=4))

    print("\nSaved review:")
    print(json.dumps(get_claim_reviews(claim_id), indent=4))