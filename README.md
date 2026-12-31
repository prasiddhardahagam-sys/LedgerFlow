# LedgerFlow

LedgerFlow is a working end-to-end accounts-payable (AP) invoice-processing prototype built for the Zamp AI Solutions Analyst case study (Problem Statement PS-1: Finance / AP — Invoice processing from PDF to decision).

It accepts vendor invoice PDFs, extracts structured data, validates arithmetic and required fields, verifies the vendor, matches a purchase order, detects duplicates and financial discrepancies, and produces an explainable policy-controlled decision with a complete audit trail.

## Live Prototype

- Frontend: <https://ledgerflow-web-63k6.onrender.com>
- API: <https://ledgerflow-api-vsco.onrender.com>
- Swagger: <https://ledgerflow-api-vsco.onrender.com/docs>
- Health: <https://ledgerflow-api-vsco.onrender.com/api/health>

The prototype is deployed on Render Free with a Neon PostgreSQL database. Render Free spins down after 15 minutes of inactivity, so the first request can take 30–60 seconds and may need a refresh. The deployed app is a single shared, unauthenticated workspace intended for demo/sample data only.

## What It Does

1. Accepts a PDF invoice through the web UI or API.
2. Extracts structured fields and line items using deterministic parsing, with OCR fallback for scanned PDFs and optional Gemini enrichment.
3. Validates missing fields, dates, currency, line arithmetic, totals, and extraction confidence.
4. Verifies the vendor identity and approval status against the vendor master.
5. Matches an explicit purchase order, or infers one only when a single eligible PO exists.
6. Detects exact and potential duplicate invoices.
7. Reconciles line items, tax rate, PO balance, and cumulative quantities against the PO.
8. Produces **APPROVED**, **NEEDS_REVIEW**, or **REJECTED** with explicit findings, reasons, and next actions.
9. Supports human review with corrections, re-evaluation, override documentation, and audit history.
10. Tracks PO consumption for every approved invoice.

The application performs real processing; it is not a mock or static dashboard. The deterministic parser is the primary path, so the system does not depend on an LLM to make a financial decision.

## Architecture

```text
Browser (React + Vite)
    |
    | REST + SSE
    v
FastAPI backend
    |
    +--> PDF upload validation and storage (PostgreSQL bytea)
    +--> 8-stage processing workflow
    |       upload -> extraction -> validation -> vendor verification
    |       -> PO matching -> duplicate detection -> reconciliation -> decision
    +--> Manual review service (corrections + re-evaluation + audit)
    +--> SSE event polling from persisted audit logs
    |
    v
PostgreSQL
    vendors, purchase orders, invoices, documents, runs, findings, audit logs,
    review decisions, PO consumption, and item consumption
```

### Key architectural choices

- **Deterministic first:** invoices are parsed with PyMuPDF text extraction and layout-aware rules; Tesseract OCR handles scanned documents. Gemini, when enabled, only fills gaps and records disagreement warnings—it never silently replaces deterministic values or makes the payment decision.
- **Policy-driven decisions:** every finding has a policy (`HARD_REJECT`, `REVIEW_BLOCKING`, `REVIEW_OVERRIDEABLE`, or `INFO`). The decision engine applies those policies deterministically.
- **Auditable by design:** every stage emits persisted audit events with timestamps, summaries, and finding codes. Manual review actions are recorded with reviewer, reason, corrections, and re-evaluation.
- **Financial correctness:** the backend uses `Decimal` and PostgreSQL `Numeric` for monetary values; frontend formatting is display-only.
- **Concurrency safety:** cumulative PO balance and quantity checks use PostgreSQL advisory locks and row locking before approval/consumption.
- **No local disk dependency:** uploaded PDF bytes are stored directly in PostgreSQL (`invoice_documents.content`), so deployment does not need a persistent disk; the document is served through `/api/invoices/{id}/document`.

## Processing Workflow

| Stage | What happens |
|---|---|
| **Upload** | Validates filename, PDF MIME type, size, non-empty content, and `%PDF-` signature. Stores the original bytes and SHA-256, creates the invoice, and queues a processing run. |
| **Extraction** | Extracts PDF text, detects low-text pages and runs Tesseract OCR when needed, parses fields and tables from visual rows, and optionally calls Gemini for missing/unstructured values. Missing values stay missing. |
| **Validation** | Checks required fields (`invoice_number`, `invoice_date`, `currency`, `subtotal`, `tax_amount`, `total_amount`, `line_items`), date range and due-date order, line totals, subtotal/tax/total arithmetic, and extraction confidence. |
| **Vendor verification** | Matches normalized tax ID/name against the vendor master, handles name variations and conflicts, and rejects unapproved vendors. |
| **PO matching** | Resolves explicit PO references; if absent, infers a PO only when there is exactly one eligible approved PO for the vendor, currency, and balance. Ambiguous cases go to review. |
| **Duplicate detection** | Hard-rejects exact file SHA matches and exact same-vendor/normalized-invoice-number matches. Flags fuzzy matches (same vendor/amount with close date or similar invoice number) for review. |
| **Reconciliation** | Compares line items, unit price, quantity, tax rate, and cumulative PO balance/quantity. Tracks consumption from previously approved invoices. |
| **Decision** | Applies the finding policies, persists the explanation, records PO consumption only when approved, and emits the terminal audit event. |

### Decision policies

| Finding policy | Effect | Examples |
|---|---|---|
| `HARD_REJECT` | Automatically **REJECTED**; cannot be manually approved | Duplicate file/number, unapproved vendor, PO not found, PO vendor/currency mismatch, closed PO, material price variance, balance/quantity beyond tolerance |
| `REVIEW_BLOCKING` | **NEEDS_REVIEW**; must be corrected before manual approval | Missing required fields, arithmetic mismatch, tax-rate mismatch, ambiguous/missing PO, line not on PO, identity conflict |
| `REVIEW_OVERRIDEABLE` | **NEEDS_REVIEW**; reviewer may approve with a documented reason | Unit-price variance within the material threshold, fuzzy duplicate, low extraction confidence, fuzzy vendor-name match |
| `INFO` | No blocking effect; informational note | Inferred unique PO, vendor-name variation with matching tax ID |

A run is **APPROVED** when there are no hard, blocking, or overrideable findings. Human review is only available for invoices in `NEEDS_REVIEW`; hard or blocking findings still prevent approval after corrections, while overrideable findings require a documented review reason. Rejections are recorded without consuming the PO.

### Default business rules

| Setting | Default |
|---|---:|
| Maximum upload size | 10 MB |
| Maximum PDF pages | 10 |
| OCR enabled / minimum text chars / OCR DPI | `true` / 60 / 250 |
| Minimum extraction confidence | 0.75 |
| Rounding tolerance | 0.02 |
| Default PO tolerance | 2.0% |
| Material price variance threshold | 10.0% |
| Tax-rate tolerance | 0.5 percentage points |
| Supported currencies | INR, USD, EUR, GBP |
| Duplicate date window | 2 days |
| Fuzzy duplicate invoice-number similarity | 85% |

For price and balance/quantity checks, amounts within the PO tolerance pass; excess amounts within the PO tolerance for balance/quantity checks are review-blocking, while prices beyond PO tolerance but within the material threshold are review-overrideable; amounts beyond the material threshold are hard rejects. PO lines that are not invoiced are recorded but do not create findings; invoice lines that do not match any PO line are review-blocking.

## Data Model

| Table | Purpose |
|---|---|
| `vendors` | Master supplier records and approval status (`APPROVED`, `PENDING`, `SUSPENDED`, `INACTIVE`) |
| `purchase_orders`, `purchase_order_items` | Approved/closed PO budgets, currencies, tolerances, line-item quantities and prices |
| `invoices` | Invoice header, raw/current values, processing status, duplicate fingerprint, totals, timestamps |
| `invoice_documents` | Original PDF bytes, filename, content type, hash, size |
| `invoice_line_items` | Persisted extracted/corrected invoice lines |
| `processing_runs` | One run per upload/retry/attempt with status, decision, reason, explanation, extraction/reconciliation/duplicate snapshots |
| `findings` | Structured validation/matching/reconciliation findings with code, severity, policy, message, details |
| `audit_logs` | Immutable stage and review events used by the UI and SSE stream |
| `review_decisions` | Manual reviewer decisions, reasons, corrections, overridden findings, and re-evaluation snapshots |
| `po_consumptions`, `po_item_consumptions` | Cumulative PO amount and line-quantity consumption from approved invoices |

Alembic manages schema migrations (`backend/alembic/versions/a715f373a7f9_initial_schema.py`). The startup bootstrap seeds vendors and POs when `SEED_ON_STARTUP=true`.

## Seeded Demo Data

The local/startup bootstrap creates:

| Vendor | Tax ID | Status |
|---|---|---|
| Sunrise Office Supplies Pvt Ltd | `27AABCS1234F1Z5` | `APPROVED` |
| Horizon Industrial Components Ltd | `27AABCH5678K1Z2` | `APPROVED` |
| QuickFix Traders | `07AAQCF9012L1Z8` | `PENDING` |
| Apex Facility Services LLP | `29AAEFA3456M1Z1` | `APPROVED` |
| Legacy Print Solutions | `33AABCL7777P1Z9` | `SUSPENDED` |

| PO | Vendor | Total | Tax rate | Status |
|---|---|---:|---:|---|
| `PO-2026-001` | Sunrise Office Supplies Pvt Ltd | INR 36,580.00 | 18% | `APPROVED` |
| `PO-2026-002` | Horizon Industrial Components Ltd | INR 94,400.00 | 18% | `APPROVED` |
| `PO-2026-100` | Sunrise Office Supplies Pvt Ltd | INR 100,000.00 | 0% | `APPROVED` |
| `PO-2026-004` | Apex Facility Services LLP | INR 53,100.00 | 18% | `APPROVED` |
| `PO-2026-006` | QuickFix Traders | INR 11,800.00 | 18% | `APPROVED` (vendor is pending) |
| `PO-2026-007` | Horizon Industrial Components Ltd | INR 14,160.00 | 18% | `CLOSED` |

The frontend Purchase Orders page is read-only for review/search/balances; creating a PO is available through `POST /api/purchase-orders`.

## API Reference

Base path: `/api`. Errors use:

```json
{
  "error": {
    "code": "ERROR_CODE",
    "message": "Human-readable explanation",
    "details": {}
  }
}
```

| Method | Endpoint | Purpose |
|---|---|---|
| `GET` | `/api/health` | Database connectivity health check |
| `POST` | `/api/invoices/upload` | Validate/store PDF and create queued invoice + run (`201`) |
| `POST` | `/api/invoices/{id}/process` | Start/retry processing; `202` background or `200` when `SYNC_PROCESSING=true` |
| `GET` | `/api/invoices` | List invoices with `status`, `vendor_id`, `purchase_order_id`, `limit`, `offset` filters |
| `GET` | `/api/invoices/{id}` | Full invoice detail, latest run, findings, history, reviews, PO/consumption |
| `GET` | `/api/invoices/{id}/document` | Stream the original uploaded PDF inline |
| `POST` | `/api/invoices/{id}/review` | Submit reviewer name, `APPROVED`/`REJECTED`, reason, optional corrections |
| `GET` | `/api/dashboard` | Status counts, approved value, review queue count, recent activity |
| `GET` | `/api/review-queue` | Invoices awaiting review with findings and approval eligibility |
| `GET` | `/api/runs/{id}` | Run status, stage summaries, findings, extracted/reconciliation/duplicate data, audit events |
| `GET` | `/api/runs/{id}/events` | SSE stream of persisted audit events (`after_id` or `Last-Event-ID` cursor; 15s heartbeats) |
| `GET` | `/api/vendors` | Vendor master records with PO counts |
| `GET` | `/api/purchase-orders` | POs with consumed/remaining balances |
| `GET` | `/api/purchase-orders/{id}` | PO detail, line-item balances, consumption history, vendor |
| `POST` | `/api/purchase-orders` | Create a validated PO with line items and optional totals |
| `POST` | `/api/demo/reset` | Password-protected demo reset: clears invoices/PDFs/runs/reviews/audit/consumption, keeps seeded vendors/POs |

### Live updates

The frontend opens an `EventSource` to `/api/runs/{id}/events` and reloads run/invoice/dashboard/review data as events arrive. Supported event types are `stage_started`, `stage_completed`, `stage_failed`, and `run_completed`; manual reviews emit `manual_review` events into the same audit history. SSE is backed by polling persisted audit logs every 400 ms, with 15-second heartbeats, so reconnects can replay events using the cursor.

## Frontend

Routes:

| Route | Page |
|---|---|
| `/` | Dashboard: status counts, needs-attention queue, recent activity |
| `/upload` | PDF upload, validation, queued-run confirmation, start processing |
| `/runs/:runId` | Live processing: SSE status, stage timeline, findings, extracted data, decision, audit trail |
| `/invoices` | Invoice register with status/vendor filters and search |
| `/invoices/:invoiceId` | Invoice detail: original PDF, extracted fields, line items, findings, matched PO, history, reviews |
| `/review` | Human review queue with all/eligible/blocked filters |
| `/review/:invoiceId` | Review workspace: inspect findings/PDF, edit fields/line items, record decision/reason, re-evaluate |
| `/purchase-orders` | Searchable/filterable PO list with balances, line-item consumption, vendor details |

The UI uses a dark, Zamp-inspired palette with self-hosted **Geist** and **Geist Mono** fonts and restrained pixel-style accents. The production build is static (`frontend/dist`) and can be served by any static host.

When `VITE_ENABLE_DEMO_RESET=true`, the sidebar shows a **Reset demo data** button (also available in the mobile nav). Clicking it opens a confirmation dialog that requires the demo reset password before calling `POST /api/demo/reset`; the password is sent only with that request and is never embedded in the frontend bundle.

## Invoice Test Lab

The repository includes two sets of test data:

- `sample_data/invoices/` — 23 original fixtures used by backend tests (clean text, scanned, multipage, variance, duplicates, missing fields, corrupt PDF, and more).
- `sample_data/invoice_lab/` — **63 generated regression/demo cases** with ground truth in `manifest.json`:
  - `demo/` — 14 files designed to run sequentially from a clean seeded database
  - `sequences/duplicate_pair/` — base, duplicate invoice number, exact-file copy
  - `sequences/fuzzy_duplicate/` — base and potential duplicate
  - `sequences/split_po_100k/` — 30k + 40k approved, 50k rejected against PO-2026-100
  - `regression/` — 35 independent cases across layouts, currencies, dates, tax labels, vendor/PO edge cases, and arithmetic errors
  - `errors/` — not-a-PDF, empty, oversized, corrupt, encrypted, and too-many-pages fixtures
- `sample_data/invoice_lab/README.md` contains the full case table, expected decisions, key findings, and upload/reset guidance.

The lab uses eight PyMuPDF templates—`classic_grid`, `modern_minimal`, `split_blocks`, `dense_retail`, `service_invoice`, `multipage`, `legacy_mono`, and `utility_bill`—plus clean and degraded scanned variants.

Generate or verify the lab inside the backend container:

```powershell
docker compose exec -T backend python /scripts/generate_invoice_dataset.py --output /sample_data/invoice_lab
docker compose exec -T backend python /scripts/verify_invoice_dataset.py --root /sample_data/invoice_lab --extract
```

The verifier checks manifest/file hashes, sizes, expected structure, upload validation errors, processing failures, and deterministic extraction fields/line items. The generator also keeps the existing `sample_data/invoices/` fixtures untouched.

For a deterministic demo, start with a clean seeded database and upload `sample_data/invoice_lab/demo/` in filename order, or follow a `sequences/` folder in listed order. For independent regression cases, reset the database before each case marked `requires_clean_db: true` in `manifest.json`.

## Getting Started

### Prerequisites

- Docker Desktop with Docker Compose
- Ports `5173`, `8000`, and `5432` available locally
- Optional: a Gemini API key if you want to enable optional LLM enrichment

### Run locally with Docker

```powershell
docker compose up -d --build
```

Services:

- Frontend: <http://localhost:5173>
- Backend API: <http://localhost:8000>
- Swagger UI: <http://localhost:8000/docs>
- PostgreSQL: `localhost:5432` (`ledgerflow` / `ledgerflow`, test DB `ledgerflow_test`)

On startup the backend runs:

```text
alembic upgrade head
python -m app.database.bootstrap
uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
```

The first startup creates the schema and seeds vendors/POs. Uploaded PDFs and all processing data persist in the local `pgdata` volume until removed.

### Run without Docker

Backend (Python 3.12+, PostgreSQL, Tesseract installed):

```powershell
cd backend
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements-dev.txt
# Set DATABASE_URL, CORS_ORIGINS, and other values from .env.example
alembic upgrade head
python -m app.database.bootstrap
uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
```

Frontend (Node 22):

```powershell
cd frontend
npm ci
$env:VITE_API_BASE_URL = "http://localhost:8000"
npm run dev
```

### Environment variables

Copy `.env.example` to `.env` for local customization; `.env` is gitignored. Docker Compose defines the local database/frontend URLs directly and reads the Gemini and demo-reset variables (`EXTRACTION_LLM_PROVIDER`, `GEMINI_API_KEY`, `GEMINI_MODEL`, `ALLOW_DEMO_RESET`, `DEMO_RESET_TOKEN`, `VITE_ENABLE_DEMO_RESET`) from the root `.env`.

| Variable | Purpose | Default |
|---|---|---|
| `DATABASE_URL` | SQLAlchemy PostgreSQL URL | local Docker DB in Compose; Neon URL in Render |
| `TEST_DATABASE_URL` | Test DB for pytest | `ledgerflow_test` in local Docker |
| `CORS_ORIGINS` | Comma-separated allowed frontend origins | local frontend URLs |
| `VITE_API_BASE_URL` | Frontend API base URL (build-time for static deployment) | `http://localhost:8000` |
| `MAX_UPLOAD_MB` / `MAX_PDF_PAGES` | Upload limits | 10 / 10 |
| `OCR_ENABLED` / `OCR_MIN_CHARS` / `OCR_DPI` | OCR fallback settings | true / 60 / 250 |
| `EXTRACTION_MIN_CONFIDENCE` | Low-confidence threshold | 0.75 |
| `ROUNDING_TOLERANCE` | Arithmetic tolerance | 0.02 |
| `DEFAULT_PO_TOLERANCE_PCT` | PO tolerance | 2.0 |
| `MATERIAL_VARIANCE_PCT` | Price materiality threshold | 10.0 |
| `TAX_RATE_TOLERANCE_PCT` | Tax rate tolerance in percentage points | 0.5 |
| `SUPPORTED_CURRENCIES` | Accepted currency codes | `INR,USD,EUR,GBP` |
| `EXTRACTION_LLM_PROVIDER` | `none` or `gemini` | `none` |
| `GEMINI_API_KEY` / `GEMINI_MODEL` | Optional Gemini enrichment settings | unset / `gemini-2.5-flash` |
| `SEED_ON_STARTUP` | Seed vendors/POs at startup | `true` |
| `SYNC_PROCESSING` | Run processing inline instead of background | `false` |
| `ALLOW_DEMO_RESET` | Enable the password-protected demo reset endpoint | `false` |
| `DEMO_RESET_TOKEN` | Shared password required by the reset endpoint; store only in env/Render secrets | unset |
| `VITE_ENABLE_DEMO_RESET` | Show the frontend Reset demo data button (build-time) | `false` |

`WORKER_CONCURRENCY` is present in configuration as a reserved setting; the current prototype processes runs in-process through FastAPI background tasks.

## Testing

Run the backend suite using the separate test database:

```powershell
docker compose exec -T backend pytest -q
docker compose exec -T backend ruff check app tests
```

Current backend coverage is **123 tests** covering extraction/OCR/layout parsing, validation, vendor verification, PO matching, duplicate detection, reconciliation, decision policies, API flows, manual review, workflow persistence/consumption, and demo reset protection.

Run frontend checks:

```powershell
cd frontend
npm test
npm run build
npm run typecheck
```

Current frontend suite is **26 tests** covering formatting, review correction helpers, findings UI, upload, review queue, review detail, purchase orders, and reset dialog behavior.

## Deployment (Render + Neon)

The repository includes `render.yaml` for a prototype deployment:

- **`ledgerflow-api`** — Docker web service built from `backend/Dockerfile` production stage, free plan, Singapore region, health check `/api/health`
- **`ledgerflow-web`** — static frontend built from `frontend/`, Node 22, SPA rewrite `/* -> /index.html`

Recommended Neon setup:

1. Create a Neon project/branch and use the **direct** PostgreSQL connection string.
2. Convert the URL scheme to `postgresql+psycopg://` and keep `sslmode=require`.
3. Set these Render values in the backend service:
   - `DATABASE_URL` = Neon connection string
   - `CORS_ORIGINS` = exact frontend origin, e.g. `https://<your-service>.onrender.com`
   - `EXTRACTION_LLM_PROVIDER=none` (or `gemini` plus `GEMINI_API_KEY` if optional enrichment is desired)
   - `SEED_ON_STARTUP=true`, `OCR_ENABLED=true`, `SYNC_PROCESSING=false`
   - `ALLOW_DEMO_RESET=true` and a secret `DEMO_RESET_TOKEN` (required for the frontend reset button)
4. Set the frontend service variables:
   - `VITE_API_BASE_URL` = exact backend base URL, with **no `/api` suffix** and no trailing slash
   - `VITE_ENABLE_DEMO_RESET=true` to show the reset button
5. Redeploy/rebuild the static frontend after changing `VITE_API_BASE_URL` or `VITE_ENABLE_DEMO_RESET`; redeploy the backend after changing `CORS_ORIGINS`, `ALLOW_DEMO_RESET`, `DEMO_RESET_TOKEN`, or other runtime env.

The production Docker command runs migrations and the seed bootstrap before starting Uvicorn, and binds to `${PORT:-8000}` for Render. The Blueprint marks secret/URL values as `sync: false`, so they are entered in the Render dashboard rather than committed. Uploaded PDFs live in Neon, so Render’s ephemeral disk is not required.

Render Free spins down idle web services; for a live interview/demo, either wait for the first request to wake the API or upgrade the backend temporarily to Render Starter. The prototype intentionally uses one shared database and has no authentication.

## Resetting Demo Data

There are two supported ways to clear billing data.

### 1. Protected frontend button

When `VITE_ENABLE_DEMO_RESET=true` and the backend has `ALLOW_DEMO_RESET=true` plus `DEMO_RESET_TOKEN`, the sidebar/mobile nav shows **Reset demo data**. Clicking it opens a confirmation dialog asking for the reset password; the **Clear demo data** button calls `POST /api/demo/reset` with an `X-Demo-Reset-Token` header and `{"confirm":"RESET"}`. The endpoint:

- refuses reset while a processing run is actively `RUNNING`
- clears invoices, PDFs, runs, findings, audit logs, reviews, and PO consumption in one transaction
- preserves seeded vendors and POs and resets PO balances/identities
- returns counts of cleared and preserved records

### 2. Manual SQL / fresh database

For the local workspace, `docker compose down -v` then `docker compose up -d --build` deletes the local PostgreSQL volume and recreates the seeded vendor/PO baseline.

For the hosted Neon database, either use a fresh Neon project/database and update Render's `DATABASE_URL`, or clear invoice-related tables while keeping seeded vendors/POs:

```sql
TRUNCATE TABLE
  po_item_consumptions,
  po_consumptions,
  review_decisions,
  audit_logs,
  findings,
  processing_runs,
  invoice_line_items,
  invoice_documents,
  invoices
RESTART IDENTITY CASCADE;
```

The reset button and SQL operation are irreversible; only use them on the demo/test database.

## Known Limitations

- **Prototype, not production:** single shared workspace, no authentication/roles, no tenant isolation, no rate limiting, and limited recovery guarantees on the Free tiers.
- **In-process processing:** runs execute through FastAPI `BackgroundTasks`, not a durable external queue; an instance restart can interrupt in-flight work.
- **No ERP/payment integration:** approved invoices are recorded and consume PO budgets; actual payment scheduling/ERP sync is out of scope.
- **Read-only master data UI:** vendors are seeded; purchase orders can be created via the API, but the UI currently focuses on inspection, filtering, balances, and consumption history.
- **LLM is optional:** Gemini is disabled by default in Docker/Render; deterministic parsing and OCR produce the decision. Enabling Gemini on a public prototype can expose API quota; protect it or keep it off for shared demos.
- **Scanned PDFs depend on Tesseract:** OCR quality varies with scan quality; corrupt, empty, encrypted, oversized, or too-many-page PDFs fail visibly and never produce an approved decision.
- **Render Free cold starts:** the API can take 30–60 seconds to wake after idle time.
