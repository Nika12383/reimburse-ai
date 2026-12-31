# Reimburse AI

**An AI-assisted financial document processing and reimbursement review platform built with Python, FastAPI, and locally hosted multimodal language models.**

Reimburse AI extracts structured information from natural-language expense claims and receipt images, cross-validates financial documents against organizational policies, identifies discrepancies, and generates personalized follow-up messages while preserving human oversight.

**[Watch the 64-second demo](docs/Reimburse-AI-Walkthrough.mp4)** · Follow a $10 discrepancy from submission to human review. Jump to **0:36** for the two engineering improvements, **0:40** for the timing breakdown or **0:52** for the date parsing fix.

[Overview](#overview) · [Architecture](#system-architecture) · [Engineering Decisions](#engineering-decisions) · [Performance](#performance-optimization) · [Evaluation](#receipt-extraction-evaluation) · [Installation](#installation) · [Demo](#running-the-demo)

---

## Overview

Student organizations frequently process reimbursement requests involving
unstructured expense descriptions, inconsistent receipt formats, missing
documentation and organizational spending policies.

Manual review requires treasurers to extract transaction information,
compare financial documents, identify discrepancies, verify policy
compliance and communicate findings to claimants.

Reimburse AI automates these preliminary review tasks through a hybrid
architecture combining multimodal AI inference, structured data validation
and deterministic business rules.

The application provides separate member and treasurer portals, persistent
document storage, role-based authorization and an evaluation framework
for measuring extraction accuracy and processing performance.

### Key Results

| Metric | Baseline | Optimized | Improvement |
|---|---:|---:|---:|
| Mean claim processing time | 57.60 s | 5.63 s | 90.2% reduction |
| Median claim processing time | 55.01 s | 4.73 s | 91.4% reduction |
| Receipt field accuracy | 44.14% | 87.59% | +43.45 pp |
| Transaction date accuracy | 8.51% | 97.87% | +89.36 pp |
| Transaction total accuracy | 39.58% | 75.00% | +35.42 pp |
| Incorrect non-null predictions | 81 | 12 | 85.2% reduction |
| Model calls per valid claim with receipt | 3 | 2 | 33.3% reduction |
| Follow-up generation time | 4.955 s | 0.00763 ms | >99.99% reduction |

*pp = percentage points.*

Receipt extraction metrics were measured on 50 real scanned financial
documents containing 145 annotated fields. Processing performance was
measured separately using controlled synthetic reimbursement scenarios.

Detailed methodology, benchmark results and limitations are documented below.

### How it works

![The member submits a claim. Qwen3 reads the description and Qwen3-VL reads the receipt. Python checks the evidence and prepares a draft for the treasurer, who makes the decision.](docs/claim-flow.png)

[Explore the architecture](#system-architecture) · [Why use a vision model for receipts?](#1-evaluating-ocr-and-vision-language-models)

---

## Features

### AI-Powered Document Processing

- Extracts structured reimbursement information from natural-language submissions.
- Processes receipt photographs and screenshots using a vision-language model.
- Identifies merchants, transaction dates, currencies, totals and purchased items.
- Classifies itemized receipts, invoices, card slips and bank statements.
- Applies image preprocessing and deterministic evidence normalization.
- Preserves missing or ambiguous information for human review.

### Automated Financial Validation

- Validates required reimbursement information.
- Checks supporting document eligibility.
- Evaluates spending limits, expense categories and submission deadlines.
- Cross-validates claimed amounts, currencies and transaction dates.
- Detects discrepancies between claims and supporting documents.
- Generates structured, rule-specific review findings.

### Member Portal

- Submit natural-language reimbursement requests.
- Upload and preview supporting documents.
- Track reimbursement status.
- Review automated findings.
- Search and filter previous submissions.
- Access multiple student organizations through one account.

### Treasurer Portal

- Review organization-wide reimbursement submissions.
- Monitor claim statistics and outstanding requests.
- Search claims and filter by review status.
- Inspect original receipts alongside extracted information.
- Review policy violations and financial discrepancies.
- Copy personalized follow-up drafts.
- Approve or reject eligible reimbursement requests.

### Reliability and Access Control

- Role-based authorization scoped to individual organizations.
- Argon2 password hashing.
- Session-based authentication.
- CSRF protection.
- Server-side file validation.
- Duplicate form submission prevention.
- Original document preservation during AI service failures.
- Cross-organization data isolation.
- Prevention of unauthorized and self-approval decisions.

---

## Example Workflow

A member submits the following expense description:

> I spent 56.68 CAD on lunch for the workshop volunteers on December 12, 2026.

The accompanying receipt contains a transaction total of 46.68 CAD.

### Extracted Information

| Field | Reimbursement Claim | Supporting Receipt |
|---|---|---|
| Amount | 56.68 CAD | 46.68 CAD |
| Currency | CAD | CAD |
| Expense date | 2026-12-12 | 2026-12-12 |
| Expense category | Food | — |
| Document type | — | Itemized receipt |

### Automated Review

The policy engine identifies a 10.00 CAD discrepancy.

```json
{
    "status": "Needs human judgment",
    "issues": [
        {
            "rule_id": "R06",
            "message": "Expense amount mismatch: claim states 56.68, document states 46.68."
        }
    ]
}
```

### Generated Follow-up

```text
Subject: Reimbursement Claim Status Update

Dear Maya Chen,

Your reimbursement claim requires further review.
The automated checks identified the following findings:

- Expense amount mismatch: claim states 56.68,
  document states 46.68.

The treasurer will review the findings and supporting documents.
No payment decision has been made.

Sincerely,
The Student Club Treasurer
```

The treasurer receives the original document, extracted information,
identified discrepancies and follow-up draft before making a decision.

A discrepancy may result from a submission error, an extraction error or
another inconsistency. The application does not independently establish fraud.

---

## System Architecture

<details>
<summary>View the full application flow, including authentication, storage and review</summary>

```mermaid
flowchart TD
    A[Member Portal] --> B[FastAPI Application]
    B --> C[Authentication and Authorization]
    C --> D[Claim Processing Service]

    D --> E[(SQLite Database)]
    D --> F[Original Document Storage]

    D --> G[Claim Text Extraction]
    D --> H[Receipt Image Preprocessing]

    G --> I[Qwen3 4B]
    H --> J[Qwen3-VL 2B Instruct]

    I --> K[Pydantic Validation]
    J --> L[Structured Receipt Evidence]

    L --> M[Deterministic Normalization]

    K --> N[Policy Validation Engine]
    M --> N

    N --> O[Claim and Receipt Cross-Validation]
    O --> P[Structured Review Findings]

    P --> Q[Deterministic Follow-up Generator]
    Q --> E

    E --> R[Treasurer Dashboard]
    F --> R

    R --> S[Human Review]
    S --> T[Approval or Rejection]
    T --> E
```

</details>

### Processing Pipeline

1. **Submission** — An authenticated member submits an expense description and supporting document.
2. **Persistence** — The original claim and uploaded document are stored before AI processing begins.
3. **Text extraction** — A language model converts the expense description into structured fields.
4. **Image preprocessing** — The receipt image is prepared for vision-model inference.
5. **Document extraction** — A multimodal model extracts visible transaction evidence.
6. **Normalization** — Python functions normalize dates, monetary values, merchant information and purchased items.
7. **Validation** — Pydantic enforces structured output schemas and data types.
8. **Policy evaluation** — Deterministic rules evaluate reimbursement eligibility and supporting documentation.
9. **Cross-validation** — Claim information is compared against extracted receipt evidence.
10. **Communication** — Personalized follow-up drafts are generated from structured findings.
11. **Human review** — An authorized treasurer makes the final reimbursement decision.

Claimant identity, request identifiers and submission timestamps are
retrieved from trusted application records instead of relying on
model-generated values.

---

## Technology Stack

| Component | Technology |
|---|---|
| Programming language | Python 3.13 |
| Backend | FastAPI, Uvicorn |
| Frontend | HTML, CSS, JavaScript, Jinja2 |
| Database | SQLite |
| Local AI inference | Ollama |
| Natural-language extraction | Qwen3 4B |
| Multimodal receipt extraction | Qwen3-VL 2B Instruct |
| Structured data validation | Pydantic |
| Image processing | Pillow |
| Authentication | Argon2, signed sessions |
| Automated testing | pytest |
| OCR experimentation | PaddleOCR, PaddlePaddle |
| Version control | Git, GitHub |

The application supports local AI inference without requiring a paid
external AI API.

---

## Engineering Decisions

### 1. Evaluating OCR and Vision-Language Models

On a pizza receipt, PaddleOCR read the text correctly but returned item names and prices on separate lines. The text model then had to pair each item with its price. Qwen3-VL could use the layout of the original image to make those associations directly.

Both pipelines produced the expected structured fields in one local trial on the same synthetic receipt.

| Receipt extraction pipeline | Elapsed time |
|---|---:|
| PaddleOCR → text model | 33.32 s |
| Qwen3-VL → structured evidence | 2.20 s |

I chose Qwen3-VL because it preserved the visual context and removed a processing stage. The timing difference was encouraging, but one example cannot establish a general speed or accuracy advantage. The later 50-receipt evaluation measured the vision pipeline's extraction quality. It did not compare both approaches.

The original comparison implementation is preserved in
[experiments/compare_receipts.py](experiments/compare_receipts.py).

### 2. Separating Evidence Extraction from Normalization

Early experiments showed that asking the vision model to directly
generate normalized financial values frequently produced incorrect
transaction dates, unsupported tax values and confusion between
subtotals and final transaction totals.

The improved architecture separates visual evidence extraction from
deterministic data transformation.

For example, the vision model can return:

```json
{
    "date_text": "08 Jun 2018 18:41",
    "currency_text": "MYR",
    "total": {
        "label": "NET TOTAL",
        "value": "6.70"
    }
}
```

The normalization layer then converts this evidence into structured
application data:

```json
{
    "date": "2018-06-08",
    "currency": "MYR",
    "total": 6.70
}
```

The normalization layer performs the following operations:

- Validates monetary formats and explicit currency identifiers.
- Converts supported transaction dates into ISO 8601 format.
- Distinguishes subtotals, taxes and final transaction amounts.
- Prioritizes explicitly labeled final payable amounts.
- Rejects conflicting totals of equal priority.
- Excludes payment information and summary rows from purchased items.
- Preserves unresolved ambiguities for human inspection.

The model is instructed to copy visible evidence and abstain when
information is missing or uncertain.

This design reduces unsupported transformations and makes individual
normalization rules independently testable.

### 3. Handling Ambiguous Transaction Dates

The baseline got just **4 of 47 transaction dates right (8.51%)**. Looking at individual errors revealed a clue. In each example below, the model preserved every digit in order but put the separators in the wrong places.

| Printed date | Baseline prediction | Expected ISO date |
|---|---|---|
| 27/01/2018 | 2701-20-18 | 2018-01-27 |
| 15/03/2018 | 1503-20-18 | 2018-03-15 |
| 11/02/2017 | 1102-20-17 | 2017-02-11 |

#### Separating recognition from interpretation

The vision model now transcribes the printed date. Python validates the calendar date, resolves the date order when there is enough evidence and converts the result to `YYYY-MM-DD`. This made it possible to test the parsing logic independently while keeping the same 2B-parameter vision model.

A second issue surfaced after normalization. The parser returned **25 correct dates and no wrong dates**, but left **22 blank**. Image preprocessing still left 22 blank. A clearer image alone cannot tell us whether `05/04/2026` means April 5 or May 4.

#### Measuring the fix

Each run used the same 50 SROIE development receipts, 47 of which had labeled dates. Accuracy counts blank answers as misses.

| Configuration | Correct | Wrong | Blank | Accuracy |
|---|---:|---:|---:|---:|
| [Baseline](evaluation/results/sroie_baseline_summary.json) | 4 | 43 | 0 | 8.51% |
| [Evidence extraction](evaluation/results/sroie_candidate_summary.json) | 20 | 0 | 27 | 42.55% |
| [Improved normalization](evaluation/results/sroie_normalization_v2_summary.json) | 25 | 0 | 22 | 53.19% |
| [Image preprocessing](evaluation/results/sroie_preprocessing_v2_summary.json) | 24 | 1 | 22 | 51.06% |
| [Day-first parsing and normalization](evaluation/results/sroie_date_fix_summary.json) | 46 | 1 | 0 | **97.87%** |

Using the dataset's day-first convention helped recover 22 correct answers compared with the preprocessing run, with one incorrect answer in each run. Across all changes, date accuracy improved by **89.36 percentage points**. These results describe the sample used during development. Performance on unseen receipts may differ.

#### Handling dates in the application

The SROIE experiment used `DMY`. The application defaults to `AUTO` because members can submit receipts from different regions.

| `REIMBURSE_DATE_ORDER` | Behaviour |
|---|---|
| `AUTO` | Preserve both valid interpretations when the order is unclear |
| `DMY` | Interpret numeric dates as day first |
| `MDY` | Interpret numeric dates as month first |

If a member claims May 4 and the receipt reads `05/04/2026`, the dates are compatible under one interpretation. The treasurer can still see the ambiguity. The claim alone cannot establish which date the merchant intended.

### 4. Deterministic Financial Policy Engine

Financial policy enforcement is implemented through explicit Python
rules that operate on validated structured data.

| Rule | Validation |
|---|---|
| R01 | Required information, valid monetary amounts and CAD currency |
| R02 | Itemized supporting receipt |
| R03 | Eligible expense categories |
| R04 | Spending limit of 200 CAD |
| R05 | Submission deadline of 30 days |
| R06 | Claim and supporting document cross-validation |

The policy engine produces structured findings with identifiable rule
codes and human-readable explanations.

This separation provides:

- Reproducible policy evaluation.
- Independently testable business logic.
- Consistent handling of spending thresholds.
- Traceable explanations for review findings.
- Reduced dependence on probabilistic model output for financial decisions.

The reimbursement policy is fictional and was developed specifically
for this project.

[Policy documentation](policy.md) · [Implementation](rules.py)

### 5. Failure Handling and Human Oversight

AI inference may fail because of unavailable models, invalid structured
responses or unreadable supporting documents.

The application stores original submissions before attempting extraction
and handles text and receipt extraction independently.

When one extraction stage fails, information recovered by the other
stage remains available for review.

The system routes unresolved cases for further investigation and
preserves the original supporting evidence.

Automated review results are separate from final reimbursement decisions.
Even claims that pass every automated check require human authorization.

---

## Performance Optimization

### Identifying the Bottleneck

The original reimbursement pipeline required up to three sequential
language model calls per submission:

1. Natural-language claim extraction.
2. Vision-based receipt extraction.
3. Follow-up message generation.

Initial execution times motivated the development of a dedicated
performance profiling framework.

The benchmarking framework instrumented individual processing stages
and collected:

- Wall-clock execution time.
- Model loading duration.
- Prompt evaluation duration.
- Token generation duration.
- Generated token counts.
- Structured output quality checks.

Five synthetic reimbursement scenarios were executed twice using
real local model inference.

### Baseline Profiling Results

| Processing stage | Mean execution time | Approximate share |
|---|---:|---:|
| Claim extraction | 2.61 s | 4.5% |
| Receipt extraction | 3.40 s | 5.9% |
| Follow-up generation | 51.29 s | 89.0% |
| Other processing | 0.30 s | 0.5% |
| **Total** | **57.60 s** | **100%** |

Profiling revealed that follow-up generation accounted for approximately
**89% of total claim-processing latency**.

Further analysis isolated the source of this bottleneck.

| Follow-up inference component | Mean duration |
|---|---:|
| Model loading | 0.0122 s |
| Prompt evaluation | 0.0373 s |
| Token generation | 51.1853 s |

Token generation accounted for almost the entire follow-up processing
duration.

The application was spending substantially more time generating routine
communication than interpreting the financial documents themselves.

### Optimization Strategy

#### Stage 1 — Eliminate unnecessary inference for valid claims

Claims that passed all automated checks required only a predictable
status notification.

The third model call was replaced with a deterministic template for
these submissions.

This reduced the standard valid-claim workflow from three model
inference calls to two.

#### Stage 2 — Evaluate flagged-claim generation

A separate benchmark evaluated whether language model generation
provided sufficient value for more complex reimbursement scenarios.

The following five scenarios were executed twice:

- Missing itemized receipt.
- Expense amount mismatch.
- Transaction date mismatch.
- Late submission.
- Multiple simultaneous policy violations.

The benchmark revealed that:

- All 10 model attempts reached the configured 256-token limit.
- All 10 attempts required deterministic fallback drafts.
- The model generated 2,560 tokens without producing a usable completed draft.
- Mean generation time was 4.955 seconds.
- Mean execution time after the first attempt was 4.211 seconds.

The structured review findings already contained the information
required to generate accurate follow-up communications.

#### Stage 3 — Implement deterministic follow-up generation

The remaining follow-up model calls were replaced with Python templates
that dynamically incorporate:

- Authenticated claimant information.
- Review status.
- Individual policy findings.
- Required supporting information.
- Appropriate human-review instructions.

The final implementation eliminates AI inference from the communication
stage while retaining personalized messages.

### Optimized Claim Processing Results

| Metric | Baseline | Optimized |
|---|---:|---:|
| Completed claims | 10/10 | 10/10 |
| Quality checks passed | 110/110 | 110/110 |
| Mean processing time | 57.60 s | 5.63 s |
| Median processing time | 55.01 s | 4.73 s |
| First attempt | 51.44 s | 13.47 s |
| Model calls per valid claim with receipt | 3 | 2 |

The optimized valid-claim pipeline achieved:

- **90.2% reduction in mean processing latency.**
- **91.4% reduction in median processing latency.**
- **Approximately 10.2x improvement in mean processing speed.**
- **33.3% reduction in model calls per standard valid claim.**
- Preservation of all 110 measured quality checks.

These measurements cover claim-processing service execution and
exclude browser interaction and network upload time.

[Benchmark implementation](evaluation/benchmark_pipeline.py) ·
[Baseline results](evaluation/results/pipeline_baseline.json) ·
[Optimized results](evaluation/results/pipeline_optimized.json)

### Follow-up Generation Results

| Metric | LLM-based workflow | Deterministic workflow |
|---|---:|---:|
| Completed drafts | 10/10 | 10/10 |
| Mean generation time | 4.955 s | 0.00763 ms |
| Median generation time | 4.1827 s | 0.00735 ms |
| Model calls | 10 | 0 |
| Generated tokens | 2,560 | 0 |
| Fallback drafts required | 10 | 0 |

The deterministic implementation passed all 40 automated draft checks,
including:

- Successful draft creation.
- Claimant-name preservation.
- Inclusion of all reported findings.
- Absence of automated payment decisions.

The updated implementation reduced the measured generation time to
approximately **7.63 microseconds per draft**.

These measurements isolate follow-up generation from the rest of the
reimbursement pipeline.

[Follow-up benchmark](evaluation/benchmark_followup.py) ·
[Original workflow](evaluation/results/followup_flagged.json) ·
[Deterministic workflow](evaluation/results/followup_deterministic.json)

### Engineering Takeaway

Performance profiling demonstrated that the most computationally
expensive stage of the original pipeline could be implemented using
existing structured application data.

The final architecture reserves model inference for interpreting
unstructured text and financial documents while applying deterministic
code to normalization, policy enforcement and communication.

This improves execution speed, reproducibility and traceability while
reducing opportunities for unsupported model-generated information.

All performance results are hardware-dependent and may vary with model
loading conditions and available computational resources.

---

## Receipt Extraction Evaluation

### Real-World Document Benchmark

The receipt extraction pipeline was evaluated using a reproducible
sample from the ICDAR 2019 SROIE dataset.

| Evaluation parameter | Value |
|---|---|
| Dataset | ICDAR 2019 SROIE |
| Real scanned documents | 50 |
| Random seed | 42 |
| Annotated fields | 145 |
| Merchant annotations | 50 |
| Transaction date annotations | 47 |
| Transaction total annotations | 48 |

The baseline and improved extractors were evaluated using the same
document sample and ground-truth annotations.

### Iterative Model Evaluation

The extraction pipeline was improved through multiple controlled
development iterations.

| Implementation | Overall field accuracy |
|---|---:|
| Original direct extraction | 44.14% |
| Evidence-based extraction | 64.14% |
| Improved normalization | 71.03% |
| Preprocessing experiment | 72.41% |
| Improved date interpretation | 87.59% |

The largest improvements came from separating evidence extraction
from deterministic normalization and correcting the interpretation of
transaction dates.

### Field-Level Accuracy

| Field | Baseline | Improved | Percentage point increase |
|---|---:|---:|---:|
| Merchant | 82.00% | 90.00% | 8.00 |
| Date | 8.51% | 97.87% | 89.36 |
| Total | 39.58% | 75.00% | 35.42 |
| **Overall** | **44.14%** | **87.59%** | **43.45** |

### Error Analysis

| Metric | Baseline | Improved |
|---|---:|---:|
| Correct fields | 64 | 127 |
| Incorrect non-null predictions | 81 | 12 |
| Abstained predictions | 0 | 6 |
| Failed document extractions | 0 | 0 |
| Coverage | 100.00% | 95.86% |
| Accuracy when answered | 44.14% | 91.37% |

The improved extractor produced 63 additional correct predictions
and reduced incorrect non-null predictions by approximately **85.2%**.

### Evaluation Metrics

**Field accuracy**

The proportion of annotated fields extracted correctly.

```text
Field accuracy = Correct predictions / Annotated fields
```

**Coverage**

The proportion of annotated fields for which the extractor returned
a non-null prediction.

```text
Coverage = Answered fields / Annotated fields
```

**Accuracy when answered**

The proportion of non-null predictions that were correct.

```text
Accuracy when answered = Correct predictions / Answered fields
```

Abstentions count as incorrect in overall field accuracy.

Incorrect non-null predictions may result from misreading, incorrect
normalization, document misclassification or unsupported model output.
This metric does not independently measure hallucination frequency.

### Accuracy and Latency Trade-off

| Metric | Baseline | Improved |
|---|---:|---:|
| Mean receipt extraction time | 4.64 s | 5.51 s |
| Overall field accuracy | 44.14% | 87.59% |
| Incorrect non-null predictions | 81 | 12 |

The improved receipt extractor introduced approximately 0.87 seconds
of additional mean processing time per document in this benchmark.

This trade-off was accepted because the reduction in extraction errors
was particularly valuable for financial document validation.

Separate pipeline optimizations substantially reduced overall
claim-processing latency.

### Benchmark Artifacts

- [Original extraction baseline](evaluation/results/sroie_baseline_summary.json)
- [Evidence-based extraction](evaluation/results/sroie_candidate_summary.json)
- [Normalization experiment](evaluation/results/sroie_normalization_v2_summary.json)
- [Image preprocessing experiment](evaluation/results/sroie_preprocessing_v2_summary.json)
- [Improved date extraction](evaluation/results/sroie_date_fix_summary.json)
- [Evaluation methodology](evaluation/SROIE.md)

### Evaluation Limitations

The same 50-document sample informed iterative development and should
be interpreted as a development benchmark.

The dataset contains Malaysian financial documents and does not represent
all Canadian receipt formats.

The SROIE evaluation uses a day-first date convention. The application
handles ambiguous receipt dates separately and preserves uncertainty
for human verification.

Further evaluation on an independent, previously unseen dataset would
be required to estimate generalization performance.

---

## Synthetic Receipt Evaluation

A separate dataset of 20 fictional financial documents was created
to evaluate controlled scenarios and edge cases.

| Documents | Scenario |
|---|---|
| 001–005 | Standard itemized receipts |
| 006–009 | Discounts, tips, coupons and grocery purchases |
| 010–013 | Rotated, blurred and cropped receipts |
| 014–015 | Bank statements |
| 016–017 | Card payment slips |
| 018–019 | Foreign currency transactions |
| 020 | Embedded prompt-injection test |

These examples support repeatable regression testing against known
ground-truth values.

The evaluation framework measures scalar field accuracy, exact document
accuracy, purchased-item extraction and unsupported-field predictions.

[Synthetic receipts](evaluation/receipts/) ·
[Ground truth](evaluation/ground_truth.json) ·
[Evaluation documentation](evaluation/README.md)

---

## Database Design

The application uses a relational SQLite database containing six tables.

| Table | Responsibility |
|---|---|
| `users` | Account information and password hashes |
| `clubs` | Student organizations |
| `memberships` | Organization-specific roles and permissions |
| `claims` | Original reimbursement submissions and statuses |
| `documents` | Supporting document references and extracted information |
| `reviews` | Structured review findings and follow-up drafts |

```mermaid
erDiagram
    USERS ||--o{ MEMBERSHIPS : has
    CLUBS ||--o{ MEMBERSHIPS : contains
    MEMBERSHIPS ||--o{ CLAIMS : submits
    CLAIMS ||--o{ DOCUMENTS : includes
    CLAIMS ||--o{ REVIEWS : receives
```

Users can belong to multiple organizations and hold different roles
within each organization.

For example, a student can serve as treasurer of one club while
submitting reimbursement requests as a member of another.

Foreign key constraints enforce membership relationships, while
application-level authorization controls access to claims, documents
and reimbursement decisions.

---

## Installation

### Prerequisites

- Python 3.13
- Git
- [Ollama](https://ollama.com/) for live AI inference

The following commands assume Windows Command Prompt.

### 1. Clone the repository

```bash
git clone https://github.com/Nika12383/reimburse-ai.git
cd reimburse-ai
```

### 2. Create a virtual environment

```cmd
python -m venv .venv
.venv\Scripts\activate
```

### 3. Install dependencies

```cmd
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
```

### 4. Download the AI models

With Ollama installed and running:

```cmd
ollama pull qwen3:4b
ollama pull qwen3-vl:2b-instruct
```

Verify that the models are available:

```cmd
ollama list
```

The prepopulated demonstration can be explored without running live
model inference. New AI-assisted submissions require the models to
be available.

---

## Running the Demo

The repository includes an isolated demonstration environment containing:

- Six fictional user accounts.
- Three student organizations.
- Twelve reimbursement claims.
- Synthetic supporting documents.
- Approved, rejected, pending and incomplete claims.

Start the demonstration:

```cmd
python demo_portal.py
```

Open the following URL in a private browser window:

**http://127.0.0.1:8001/login**

The terminal displays a randomly generated temporary password shared
by the demonstration accounts.

### Demo Accounts

| Email | Name | Example role |
|---|---|---|
| `sarah@example.test` | Sarah Patel | Computing Club treasurer |
| `alex@example.test` | Alex Smith | Computing Club member |
| `maya@example.test` | Maya Chen | Robotics Society treasurer |
| `noah@example.test` | Noah Brooks | Computing Club member |
| `leila@example.test` | Leila Hassan | Arts Collective treasurer |
| `ethan@example.test` | Ethan Park | Robotics Society member |

### Suggested Demonstration

1. Sign in as Sarah Patel.
2. Open the Waterloo Computing Club treasurer portal.
3. Expand Maya Chen's Claim #12.
4. Inspect the discrepancy between the claimed amount and receipt total.
5. Compare the original receipt with the extracted information.
6. Review the personalized follow-up draft.
7. Make a human approval or rejection decision.
8. Sign in as Maya Chen to verify the updated reimbursement status.

To test live AI extraction, submit a new reimbursement request with
an image from [evaluation/receipts](evaluation/receipts/).

Use the transaction date printed on the receipt. Historical examples
may trigger the submission deadline rule.

The prepopulated demonstration uses synthetic ground-truth extraction
data with the actual policy engine and follow-up generator.

New submissions use the live AI extraction pipeline.

The demo creates a temporary database, document storage directory and
session secret. Changes are discarded when the demonstration shuts down.

Use fictional data only.

---

## Testing

Run the complete automated test suite:

```cmd
python -m pytest -q
```

The test suite covers:

- Financial policy validation and boundary conditions.
- Claim and receipt cross-validation.
- Monetary normalization and conflicting transaction totals.
- Ambiguous and invalid transaction dates.
- Missing and invalid supporting documents.
- Authentication and authorization.
- Cross-organization access restrictions.
- Duplicate submission prevention.
- Supporting document access.
- AI service failures.
- Personalized follow-up generation.
- Human approval and rejection workflows.

Application integration tests use isolated databases and simulated
model responses to enable reproducible testing without live inference.

### Receipt extraction tests

```cmd
python -m pytest tests/test_receipt.py -v
```

### Synthetic receipt benchmark

```cmd
python evaluation/benchmark.py --extractor current
```

### Original extraction baseline

```cmd
python evaluation/benchmark.py --extractor baseline --output evaluation/results/baseline_rerun.json
```

### Claim-processing performance benchmark

```cmd
python evaluation/benchmark_pipeline.py --limit 5 --repeat 2
```

### Follow-up generation benchmark

```cmd
python evaluation/benchmark_followup.py
```

### Real-world receipt benchmark

Refer to the [SROIE evaluation instructions](evaluation/SROIE.md) for
dataset preparation, date conventions and benchmark execution.

### Optional OCR experiments

Install the additional experimental dependencies:

```cmd
python -m pip install -r requirements-experiments.txt
```

These dependencies are optional for the main application.

---

## Project Structure

```text
reimburse-ai/
│
├── api.py                       FastAPI routes and web application
├── auth.py                      Authentication and password management
├── claim_service.py             Claim processing orchestration
├── database.py                  SQLite initialization and schema
├── demo_portal.py               Isolated demonstration environment
├── followup.py                  Deterministic follow-up generation
├── llm.py                       Natural-language claim extraction
├── receipt.py                   Receipt extraction and normalization
├── receipt_baseline.py          Original extraction implementation
├── receipt_evidence.py          Structured document evidence
├── receipt_preprocessing.py     Image preprocessing
├── repository.py                Database access and persistence
├── rules.py                     Reimbursement policy engine
├── schemas.py                   Pydantic data models
│
├── templates/                   Web interface
├── tests/                       Unit and integration tests
├── experiments/                 OCR and model experiments
│
├── evaluation/
│   ├── receipts/                Synthetic test documents
│   ├── results/                 Recorded benchmark results
│   ├── ground_truth.json        Synthetic evaluation annotations
│   ├── benchmark.py             Synthetic extraction benchmark
│   ├── benchmark_real.py        Real receipt benchmark
│   ├── benchmark_pipeline.py    Claim-processing performance
│   └── benchmark_followup.py    Follow-up performance
│
├── policy.md
├── requirements.txt
└── requirements-experiments.txt
```

---

## Limitations and Future Improvements

Reimburse AI is a local application prototype developed around a
fictional student organization reimbursement policy.

Current limitations include:

- Vision-language models can misinterpret document text and monetary values.
- Extraction performance varies with image quality, layout and language.
- Ambiguous financial evidence may require manual verification.
- The evaluation dataset has limited geographic diversity.
- Local inference performance depends on available hardware.
- Follow-up messages are drafts and are not automatically emailed.
- Receipt authenticity is not independently established.
- The application does not execute financial transactions.

Potential future improvements include:

- Configurable organization-specific reimbursement policies.
- Independent evaluation on Canadian financial documents.
- Asynchronous document processing.
- Reviewer comments and expanded audit history.
- Duplicate expense detection.
- Automated monitoring of extraction quality and model performance.

---

## References

- [ICDAR 2019 SROIE Dataset](https://huggingface.co/datasets/jsdnrs/ICDAR2019-SROIE)
- [Ollama](https://ollama.com/)
- [Qwen](https://github.com/QwenLM)
- [FastAPI](https://fastapi.tiangolo.com/)
- [Pydantic](https://docs.pydantic.dev/)
- [PaddleOCR](https://github.com/PaddlePaddle/PaddleOCR)

---

## Author

**Nika Gulbit**

Computer Science — University of Waterloo

[GitHub](https://github.com/Nika12383)
