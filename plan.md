# LedgerFlow — Development Plan

## 1. Project Overview

LedgerFlow is an intelligent Accounts Payable (AP) invoice-processing system.

It automates the workflow of receiving vendor invoices, extracting relevant information, validating invoice data, matching invoices against Purchase Orders (POs), identifying discrepancies, and producing an explainable processing decision.

### Primary objective

Build a working end-to-end application that:

1. Accepts invoice PDFs.
2. Extracts structured invoice information.
3. Validates the extracted information.
4. Matches invoices against existing Purchase Orders.
5. Detects duplicates and financial discrepancies.
6. Produces a reasoned decision.
7. Maintains a complete processing history and audit trail.

The application must execute actual processing logic. Mock results and simulated workflows are not acceptable.

---

## 2. Technology Stack

| Component | Technology |
|---|---|
| Frontend | React + TypeScript |
| Styling | Tailwind CSS |
| Backend | Python + FastAPI |
| Database | PostgreSQL |
| ORM | SQLAlchemy |
| Migrations | Alembic |
| PDF extraction | PyMuPDF |
| OCR | Tesseract |
| AI extraction | LLM API with structured JSON output |
| API communication | REST |
| Live execution updates | Server-Sent Events (SSE) |
| Testing | Pytest + Vitest |
| Deployment | Docker + Docker Compose |

Keep the application modular. Avoid unnecessary microservices.

---

## 3. System Architecture

The application consists of four logical layers.

### A. Presentation Layer

Responsible for:
- Invoice uploads.
- Processing status.
- Live execution logs.
- Extracted invoice information.
- Decision explanations.
- Processing history.
- Purchase Order management.
- Manual review queue.

### B. API Layer

FastAPI handles:
- File uploads.
- Processing requests.
- Workflow execution.
- Database operations.
- Processing history.
- Live status streaming.

### C. Processing Layer

The core application logic.

Modules:
- Document extraction.
- Data normalization.
- Invoice validation.
- Vendor verification.
- Purchase Order matching.
- Duplicate detection.
- Financial reconciliation.
- Decision engine.

### D. Persistence Layer

PostgreSQL stores:
- Vendors.
- Purchase Orders.
- Purchase Order line items.
- Invoices.
- Extracted invoice data.
- Processing runs.
- Validation results.
- Decision explanations.
- Audit events.

---

## 4. Repository Structure

```text
ledgerflow/
│
├── backend/
│   ├── app/
│   │   ├── main.py
│   │   │
│   │   ├── api/
│   │   │   ├── invoices.py
│   │   │   ├── purchase_orders.py
│   │   │   ├── vendors.py
│   │   │   ├── processing.py
│   │   │   └── dashboard.py
│   │   │
│   │   ├── core/
│   │   │   ├── config.py
│   │   │   └── exceptions.py
│   │   │
│   │   ├── models/
│   │   │   ├── vendor.py
│   │   │   ├── purchase_order.py
│   │   │   ├── invoice.py
│   │   │   ├── processing_run.py
│   │   │   └── audit_log.py
│   │   │
│   │   ├── schemas/
│   │   │   ├── invoice.py
│   │   │   ├── purchase_order.py
│   │   │   └── processing.py
│   │   │
│   │   ├── services/
│   │   │   ├── extraction/
│   │   │   ├── validation/
│   │   │   ├── matching/
│   │   │   ├── reconciliation/
│   │   │   ├── duplicate_detection/
│   │   │   └── decision_engine/
│   │   │
│   │   ├── database/
│   │   │   ├── connection.py
│   │   │   └── seed.py
│   │   │
│   │   └── workflows/
│   │       └── invoice_processor.py
│   │
│   ├── tests/
│   ├── uploads/
│   ├── alembic/
│   └── requirements.txt
│
├── frontend/
│   ├── src/
│   │   ├── components/
│   │   ├── pages/
│   │   ├── services/
│   │   ├── hooks/
│   │   ├── types/
│   │   └── App.tsx
│   │
│   └── package.json
│
├── sample_data/
│   ├── invoices/
│   └── purchase_orders/
│
├── docs/
│   ├── architecture.md
│   └── business_rules.md
│
├── docker-compose.yml
└── README.md
```

---

## 5. Database Design

Implement the following entities.

### Vendor

- id
- name
- registration_number
- tax_id
- status
- created_at

### PurchaseOrder

- id
- po_number
- vendor_id
- total_amount
- currency
- status
- tolerance_percentage
- created_at

### PurchaseOrderItem

- id
- purchase_order_id
- description
- quantity
- unit_price
- total_amount

### Invoice

- id
- invoice_number
- vendor_id
- purchase_order_id
- invoice_date
- due_date
- subtotal
- tax_amount
- total_amount
- currency
- file_path
- status
- created_at

### ProcessingRun

- id
- invoice_id
- status
- started_at
- completed_at
- decision
- decision_reason

### AuditLog

- id
- processing_run_id
- stage
- event_type
- details
- timestamp

Store individual validation findings as structured records or structured JSON associated with the processing run.

Important:
- Invoice numbers must be checked for duplicates within the relevant vendor and company context.
- PO consumption must be tracked cumulatively.
- Store monetary values using decimal types, never floating-point arithmetic.
- Preserve the original uploaded document.

---

## 6. Invoice Processing Workflow

This is the central component of LedgerFlow.

Implement the workflow in the following order.

### Stage 1: Document Upload

Input:
- Invoice PDF.

Operations:
- Validate file type.
- Validate file size.
- Generate a unique file identifier.
- Store the original document.
- Create a processing run.

Output:
- Upload confirmation.
- Processing run ID.

### Stage 2: Document Extraction

Attempt text extraction using PyMuPDF.

If the document is scanned:
- Detect insufficient or unavailable text.
- Apply OCR.
- Extract the resulting text.

Use an LLM when appropriate to transform unstructured invoice text into a predefined structured schema.

Expected extraction fields:

```json
{
  "vendor_name": "",
  "vendor_tax_id": "",
  "invoice_number": "",
  "invoice_date": "",
  "due_date": "",
  "po_number": "",
  "currency": "INR",
  "line_items": [
    {
      "description": "",
      "quantity": 0,
      "unit_price": 0,
      "total": 0
    }
  ],
  "subtotal": 0,
  "tax_amount": 0,
  "total_amount": 0
}
```

Extraction requirements:
- Missing values must remain explicitly missing.
- Never invent information.
- Preserve extraction confidence where available.
- Record the source of extracted values.
- Handle invalid or malformed LLM responses.

### Stage 3: Data Validation

Validate:
- Required fields.
- Invoice number.
- Invoice date.
- Vendor identification.
- Currency.
- Subtotal.
- Tax amount.
- Total amount.
- Line-item arithmetic.

Check internal arithmetic:

`subtotal + tax_amount = total_amount`

Use configurable rounding tolerances.

Do not silently correct discrepancies. Record them as validation findings.

### Stage 4: Vendor Verification

Match the extracted vendor against the vendor database.

Check:
- Vendor existence.
- Vendor approval status.
- Tax identification consistency.
- Vendor name consistency.

If the vendor cannot be reliably identified, flag the invoice for review.

### Stage 5: Purchase Order Matching

Find the relevant PO using:

1. Explicit PO reference.
2. Vendor identification.
3. PO status.

Check:
- PO existence.
- Vendor association.
- PO approval status.
- Currency consistency.
- Remaining PO balance.

Do not assume that a missing PO reference means there is no matching PO.

If matching is ambiguous, request manual review rather than selecting an arbitrary PO.

### Stage 6: Duplicate Detection

Check for:
- Existing invoice number from the same vendor.
- Previously processed invoice.
- Repeated invoice submission.
- Potential duplicates with different invoice identifiers but matching vendor, amount and other identifying information.

Use exact matching for definitive duplicate detection.

Treat fuzzy matches as potential duplicates requiring review.

### Stage 7: Financial Reconciliation

Compare invoice information against the matched PO.

Check:

- Invoice total against PO amount.
- Individual line items against PO line items.
- Quantity differences.
- Unit-price differences.
- Tax differences.
- Remaining PO balance.
- Cumulative invoiced amount.

Use configurable tolerance thresholds.

Do not automatically approve an invoice merely because its total falls within tolerance if other critical checks fail.

### Stage 8: Decision Engine

Produce one of three outcomes:

**APPROVED**
- Required information is available.
- Vendor is approved.
- PO is valid.
- No duplicate exists.
- Reconciliation checks pass.
- No unresolved critical findings exist.

**NEEDS_REVIEW**
- Information is ambiguous.
- Potential duplicate exists.
- Minor discrepancy requires human judgment.
- PO matching is uncertain.
- Extraction confidence is insufficient.
- An exception requires manual intervention.

**REJECTED**
- Confirmed duplicate.
- Invalid or unapproved vendor.
- Invalid PO.
- Confirmed material violation of configured business rules.

The decision engine must produce:
- Final status.
- Findings.
- Reason for the decision.
- Relevant invoice and PO values.
- Recommended next action.

Important: A rejection must be based on a defined business rule, not an unsupported AI judgment.

### Stage 9: Persistence and Audit

Persist:
- Original invoice.
- Extracted information.
- Validation results.
- PO matching results.
- Reconciliation results.
- Decision.
- Decision explanation.
- Processing stage timestamps.

Every processing stage should generate an auditable event.

---

## 7. Edge Cases

Implement these four scenarios.

### Edge Case 1: Duplicate Invoice

Scenario:
A vendor submits the same invoice twice.

Expected behaviour:
- Detect the existing invoice.
- Identify the previous processing run.
- Flag the submission as a duplicate.
- Prevent duplicate approval.

### Edge Case 2: Amount Mismatch

Scenario:
The invoice amount exceeds the PO amount.

Expected behaviour:
- Calculate the variance.
- Calculate the variance percentage.
- Compare it against the configured tolerance.
- Produce a review or rejection decision according to the business rules.

### Edge Case 3: Missing Information

Scenario:
The invoice has no PO reference or invoice number.

Expected behaviour:
- Identify missing fields.
- Attempt alternative matching only when reliable.
- Do not fabricate missing information.
- Request manual intervention.

### Edge Case 4: Multiple Invoices Against One PO

Scenario:

A PO has an authorised amount of ₹1,00,000.

Three invoices arrive:

- Invoice A: ₹30,000
- Invoice B: ₹40,000
- Invoice C: ₹50,000

Expected behaviour:
- Track cumulative approved or otherwise committed PO consumption.
- Prevent the third invoice from being approved if it would exceed the authorised amount.
- Account for concurrent processing to prevent over-approval.

---

## 8. Frontend Requirements

Build the following pages.

### Dashboard

Display:
- Total invoices processed.
- Approved invoices.
- Invoices requiring review.
- Rejected invoices.
- Recent processing activity.

### Invoice Upload

Features:
- PDF upload.
- File validation.
- Processing initiation.
- Processing run identifier.

### Live Processing View

Display each stage as it executes:

1. Document upload.
2. Extraction.
3. Validation.
4. Vendor verification.
5. PO matching.
6. Duplicate detection.
7. Reconciliation.
8. Decision.

Show:
- Stage status.
- Execution timestamps.
- Findings.
- Errors.
- Extracted data.

Use SSE for live updates.

### Invoice Details

Display:
- Invoice information.
- Extracted fields.
- Original PDF.
- Matched PO.
- Reconciliation results.
- Decision explanation.
- Processing history.

### Review Queue

Display invoices requiring human intervention.

Allow the reviewer to:
- Inspect findings.
- View the original invoice.
- Correct extracted fields.
- Record a review decision.
- Provide a reason for the decision.

Manual overrides must be recorded in the audit log.

### Purchase Orders

Provide a simple interface to:
- View POs.
- View associated vendors.
- Inspect line items.
- Track remaining PO balances.

---

## 9. API Endpoints

Initial API design:

| Method | Endpoint | Purpose |
|---|---|---|
| POST | /api/invoices/upload | Upload invoice |
| POST | /api/invoices/{id}/process | Start processing |
| GET | /api/invoices | List invoices |
| GET | /api/invoices/{id} | Invoice details |
| GET | /api/runs/{id} | Processing status |
| GET | /api/runs/{id}/events | Live execution events |
| GET | /api/purchase-orders | List POs |
| GET | /api/purchase-orders/{id} | PO details |
| POST | /api/purchase-orders | Create PO |
| GET | /api/vendors | List vendors |
| GET | /api/dashboard | Dashboard statistics |
| GET | /api/review-queue | Pending reviews |
| POST | /api/invoices/{id}/review | Submit human review |

Keep the API contracts documented.

---

## 10. Testing Strategy

Create realistic sample vendors, POs and invoices.

Minimum test scenarios:

1. Valid invoice with exact PO match.
2. Scanned invoice requiring OCR.
3. Invoice with missing invoice number.
4. Invoice with missing PO reference.
5. Invoice with incorrect total.
6. Invoice with unapproved vendor.
7. Duplicate invoice.
8. Invoice exceeding PO balance.
9. Multiple invoices consuming one PO.
10. Malformed or unreadable PDF.

Test individual processing modules independently before integrating the entire workflow.

Test that a failed stage does not silently produce an approved invoice.

---

## 11. Development Milestones

### Milestone 1 — Foundation
- Repository setup.
- FastAPI initialization.
- React initialization.
- PostgreSQL configuration.
- Database models and migrations.
- Seed sample vendors and POs.

**Completion criteria:** Application starts and database operations work.

### Milestone 2 — Document Processing
- PDF upload.
- Text extraction.
- OCR fallback.
- LLM structured extraction.
- Extraction validation.

**Completion criteria:** A real PDF produces structured invoice data.

### Milestone 3 — Processing Engine
- Vendor verification.
- PO matching.
- Duplicate detection.
- Financial reconciliation.
- Decision engine.

**Completion criteria:** An invoice produces a real, explainable decision.

### Milestone 4 — Edge Cases
- Implement all four edge cases.
- Add unit tests.
- Verify cumulative PO consumption.
- Verify duplicate prevention.

**Completion criteria:** All defined scenarios behave as expected.

### Milestone 5 — Frontend
- Dashboard.
- Upload interface.
- Live processing view.
- Invoice details.
- Review queue.
- PO management.

**Completion criteria:** A user can operate the complete workflow through the UI.

### Milestone 6 — Integration and Deployment
- Integrate frontend and backend.
- Add live SSE updates.
- Add error handling.
- Add audit history.
- Dockerize application.
- Deploy to a publicly accessible environment.

**Completion criteria:** The entire application works end-to-end.

### Milestone 7 — Demonstration
- Prepare test invoices.
- Prepare happy-path demonstration.
- Prepare edge-case demonstrations.
- Record a maximum five-minute video.
- Verify the deployed application.

---

## 12. Non-Functional Requirements

- No fabricated extraction values.
- No financial decisions made solely by an LLM.
- No floating-point monetary calculations.
- No silent failures.
- No duplicate invoice approvals.
- All decisions must be explainable.
- All processing stages must be observable.
- Uploaded files must be validated.
- API keys must be stored in environment variables.
- Processing failures must be recoverable or clearly reported.
- Manual interventions must be auditable.

---

## 13. Scope Control

Prioritize functionality over unnecessary complexity.

### Must Have
- PDF upload.
- Text extraction and OCR.
- Structured invoice extraction.
- Vendor verification.
- PO matching.
- Duplicate detection.
- Reconciliation.
- Decision engine.
- Four edge cases.
- Live processing view.
- Dashboard.
- Audit trail.
- Working deployment.

### Should Have
- Manual review interface.
- Extraction confidence.
- Line-item reconciliation.
- Retry failed processing.
- Detailed processing history.

### Out of Scope
- Actual bank/payment integrations.
- Real ERP integrations.
- Automated money transfers.
- Multi-company enterprise tenancy.
- Complex accounting and tax compliance across multiple countries.
- Distributed microservices.
- Production-scale horizontal orchestration.

---

## 14. Definition of Done

LedgerFlow is considered complete when:

1. A user can upload an actual invoice PDF.
2. The backend extracts and validates its information.
3. The system identifies the corresponding vendor and PO.
4. The system detects duplicates and financial discrepancies.
5. The decision engine produces an explainable result.
6. All processing stages are visible in the frontend.
7. Results are persisted in PostgreSQL.
8. Processing history is accessible.
9. The four edge cases work.
10. The application can be demonstrated live without relying on precomputed results.

**Final principle:** Build a smaller system that genuinely works rather than a large application that only appears functional.