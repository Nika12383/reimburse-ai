import os
import re
import secrets

from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory

from fastapi import (
    FastAPI,
    Request,
    Form,
    HTTPException,
    File,
    UploadFile
)

from fastapi.responses import (
    HTMLResponse,
    RedirectResponse,
    FileResponse
)

from fastapi.templating import Jinja2Templates
from starlette.middleware.sessions import SessionMiddleware

from PIL import Image, UnidentifiedImageError

from database import init_db
from auth import authenticate_user, get_user

from repository import (
    get_user_clubs,
    get_club_membership,
    create_claim_once,
    get_member_claims,
    get_claim_reviews,
    get_club_claims,
    get_claim_documents,
    get_document_for_club,
    set_claim_decision
)

from claim_service import process_claim


# Application initialization

init_db()

app = FastAPI(
    title="Reimburse AI",
    description="AI-powered reimbursement management for student clubs"
)


session_secret = os.environ["REIMBURSE_SESSION_SECRET"]

app.add_middleware(
    SessionMiddleware,
    secret_key=session_secret,
    max_age=8 * 60 * 60,
    same_site="lax",
    https_only=False
)


BASE_DIR = Path(__file__).resolve().parent

templates = Jinja2Templates(
    directory=str(BASE_DIR / "templates")
)


MAX_UPLOAD_SIZE = 10 * 1024 * 1024

ALLOWED_IMAGE_FORMATS = {
    "PNG": ".png",
    "JPEG": ".jpg",
    "WEBP": ".webp"
}


# Security helpers

def get_csrf_token(request):
    if "csrf_token" not in request.session:
        request.session["csrf_token"] = secrets.token_urlsafe(32)

    return request.session["csrf_token"]


def verify_csrf_token(request, token):
    expected = request.session.get("csrf_token", "")

    if not expected or not secrets.compare_digest(
        token.encode(),
        expected.encode()
    ):
        raise HTTPException(
            status_code=403,
            detail="Invalid form submission."
        )


def require_club_role(request, club_id, required_role):
    user_id = request.session.get("user_id")

    if user_id is None:
        raise HTTPException(
            status_code=401,
            detail="Please sign in."
        )

    membership = get_club_membership(
        user_id,
        club_id
    )

    if membership is None or membership["role"] != required_role:
        raise HTTPException(
            status_code=403,
            detail="You do not have permission to access this club."
        )

    return user_id, membership


# Receipt upload validation

def validate_receipt_upload(receipt):
    contents = receipt.file.read(
        MAX_UPLOAD_SIZE + 1
    )

    if len(contents) > MAX_UPLOAD_SIZE:
        raise HTTPException(
            status_code=413,
            detail="Receipt images must be 10 MB or smaller."
        )

    try:
        with Image.open(BytesIO(contents)) as image:
            extension = ALLOWED_IMAGE_FORMATS.get(
                image.format
            )

            if extension is None:
                raise ValueError(
                    "Unsupported image format."
                )

            if image.width * image.height > 20_000_000:
                raise ValueError(
                    "Image dimensions are too large."
                )

            image.verify()

    except (
        UnidentifiedImageError,
        Image.DecompressionBombError,
        OSError,
        ValueError,
        SyntaxError
    ):
        raise HTTPException(
            status_code=400,
            detail="Please upload a valid PNG, JPEG, or WEBP image."
        )

    return contents, extension


# Home page

@app.get("/")
def home(request: Request):
    if request.session.get("user_id"):
        return RedirectResponse(
            "/dashboard",
            status_code=303
        )

    return RedirectResponse(
        "/login",
        status_code=303
    )


@app.get("/health")
def health():
    return {"status": "healthy"}


# Authentication

@app.get("/login", response_class=HTMLResponse)
def login_page(request: Request):
    return templates.TemplateResponse(
        request=request,
        name="login.html",
        context={
            "error": None,
            "email": "",
            "csrf_token": get_csrf_token(request)
        }
    )


@app.post("/login", response_class=HTMLResponse)
def login(
    request: Request,
    email: str = Form(...),
    password: str = Form(...),
    csrf_token: str = Form(...)
):
    verify_csrf_token(
        request,
        csrf_token
    )

    email = email.strip()

    user = authenticate_user(
        email,
        password
    )

    # Keep the user on the login page if authentication fails.

    if not user:
        return templates.TemplateResponse(
            request=request,
            name="login.html",
            context={
                "error": (
                    "Incorrect email or password. "
                    "Please try again."
                ),
                "email": email,
                "csrf_token": get_csrf_token(request)
            },
            status_code=200
        )

    # Clear the previous session after successful authentication.

    request.session.clear()

    request.session["user_id"] = user["id"]

    return RedirectResponse(
        "/dashboard",
        status_code=303
    )


@app.post("/logout")
def logout(
    request: Request,
    csrf_token: str = Form(...)
):
    verify_csrf_token(
        request,
        csrf_token
    )

    request.session.clear()

    return RedirectResponse(
        "/login",
        status_code=303
    )


# Main dashboard

@app.get("/dashboard", response_class=HTMLResponse)
def dashboard(request: Request):
    user_id = request.session.get("user_id")

    if user_id is None:
        return RedirectResponse(
            "/login",
            status_code=303
        )

    user = get_user(user_id)

    if user is None:
        request.session.clear()

        return RedirectResponse(
            "/login",
            status_code=303
        )

    response = templates.TemplateResponse(
        request=request,
        name="dashboard.html",
        context={
            "user": user,
            "clubs": get_user_clubs(user_id),
            "csrf_token": get_csrf_token(request)
        }
    )

    response.headers["Cache-Control"] = "no-store"

    return response


# Member portal

@app.get(
    "/clubs/{club_id}/member",
    response_class=HTMLResponse
)
def member_portal(
    request: Request,
    club_id: int
):
    user_id, club = require_club_role(
        request,
        club_id,
        "member"
    )

    claims = get_member_claims(
        user_id,
        club_id
    )

    for claim in claims:
        reviews = get_claim_reviews(
            claim["id"]
        )

        claim["issues"] = []

        if reviews:
            claim["issues"] = (
                reviews[0]["review_result"]["review"]["issues"]
            )

    response = templates.TemplateResponse(
        request=request,
        name="member.html",
        context={
            "club": club,
            "claims": claims,
            "submission_key": secrets.token_urlsafe(32),
            "csrf_token": get_csrf_token(request)
        }
    )

    response.headers["Cache-Control"] = "no-store"

    return response


# Claim submission

@app.post("/clubs/{club_id}/claims")
def submit_claim(
    request: Request,
    club_id: int,
    description: str = Form(...),
    csrf_token: str = Form(...),
    submission_key: str = Form(...),
    receipt: UploadFile | None = File(None)
):
    user_id, _ = require_club_role(
        request,
        club_id,
        "member"
    )

    verify_csrf_token(
        request,
        csrf_token
    )

    if not re.fullmatch(r"[A-Za-z0-9_-]{43}", submission_key):
        raise HTTPException(
            status_code=400,
            detail="Invalid submission identifier. Reload the member page."
        )

    description = description.strip()

    if not description or len(description) > 3000:
        raise HTTPException(
            status_code=400,
            detail="Enter a description of up to 3000 characters."
        )

    with TemporaryDirectory() as temp_dir:
        image_path = None

        if receipt is not None and receipt.filename:
            contents, extension = validate_receipt_upload(
                receipt
            )

            image_path = str(
                Path(temp_dir) / ("receipt" + extension)
            )

            Path(image_path).write_bytes(contents)

        claim_id, created = create_claim_once(
            user_id,
            club_id,
            description,
            submission_key
        )

        # Only the first request with this form identifier runs the AI.
        if created:
            process_claim(claim_id, image_path)

    return RedirectResponse(
        f"/clubs/{club_id}/member",
        status_code=303
    )


# Treasurer portal

@app.get(
    "/clubs/{club_id}/admin",
    response_class=HTMLResponse
)
def admin_portal(
    request: Request,
    club_id: int
):
    admin_id, club = require_club_role(
        request,
        club_id,
        "admin"
    )

    claims = get_club_claims(club_id)

    for claim in claims:
        reviews = get_claim_reviews(
            claim["id"]
        )

        claim["documents"] = get_claim_documents(
            claim["id"],
            club_id
        )

        claim["extracted_request"] = None
        claim["review"] = None
        claim["draft_followup"] = None

        if reviews:
            latest_review = reviews[0]

            review_data = latest_review["review_result"]

            claim["extracted_request"] = review_data.get(
                "extracted_request"
            )

            claim["review"] = review_data.get(
                "review"
            )

            claim["draft_followup"] = latest_review.get(
                "draft_followup"
            )

    statistics = {
        "total": len(claims),

        "pending_review": sum(
            claim["status"] == "pending_review"
            for claim in claims
        ),

        "needs_information": sum(
            claim["status"] == "needs_information"
            for claim in claims
        ),

        "approved": sum(
            claim["status"] == "approved"
            for claim in claims
        ),

        "rejected": sum(
            claim["status"] == "rejected"
            for claim in claims
        )
    }

    response = templates.TemplateResponse(
        request=request,
        name="admin.html",
        context={
            "club": club,
            "claims": claims,
            "admin_id": admin_id,
            "statistics": statistics,
            "csrf_token": get_csrf_token(request)
        }
    )

    response.headers["Cache-Control"] = "no-store"

    return response


# View supporting documents

@app.get("/clubs/{club_id}/documents/{document_id}")
def view_document(
    request: Request,
    club_id: int,
    document_id: int
):
    require_club_role(
        request,
        club_id,
        "admin"
    )

    document = get_document_for_club(
        document_id,
        club_id
    )

    if document is None:
        raise HTTPException(
            status_code=404,
            detail="Document not found."
        )

    upload_directory = (
        BASE_DIR / "uploads"
    ).resolve()

    file_path = (
        BASE_DIR / document["file_path"]
    ).resolve()

    if not file_path.is_relative_to(upload_directory):
        raise HTTPException(
            status_code=403,
            detail="Invalid document location."
        )

    if not file_path.is_file():
        raise HTTPException(
            status_code=404,
            detail="Document file not found."
        )

    allowed_types = {
        ".png": "image/png",
        ".jpg": "image/jpeg",
        ".jpeg": "image/jpeg",
        ".webp": "image/webp"
    }

    media_type = allowed_types.get(
        file_path.suffix.lower()
    )

    if media_type is None:
        raise HTTPException(
            status_code=400,
            detail="Unsupported document type."
        )

    return FileResponse(
        path=file_path,
        media_type=media_type,
        headers={
            "Cache-Control": "no-store",
            "X-Content-Type-Options": "nosniff"
        }
    )


# Human approval and rejection

@app.post(
    "/clubs/{club_id}/claims/{claim_id}/decision"
)
def decide_claim(
    request: Request,
    club_id: int,
    claim_id: int,
    decision: str = Form(...),
    csrf_token: str = Form(...)
):
    admin_id, _ = require_club_role(
        request,
        club_id,
        "admin"
    )

    verify_csrf_token(
        request,
        csrf_token
    )

    if decision not in ("approved", "rejected"):
        raise HTTPException(
            status_code=400,
            detail="Invalid decision."
        )

    updated = set_claim_decision(
        claim_id,
        club_id,
        admin_id,
        decision
    )

    if not updated:
        raise HTTPException(
            status_code=409,
            detail="This claim cannot be updated."
        )

    return RedirectResponse(
        f"/clubs/{club_id}/admin",
        status_code=303
    )