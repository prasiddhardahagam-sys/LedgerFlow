import type {
  AuditEvent,
  ExtractionData,
  Finding,
  InvoiceDetail,
  InvoiceLineItem,
  InvoiceSummary,
  PurchaseOrderDetail,
  PurchaseOrderItem,
  PurchaseOrderItemDetail,
  PurchaseOrderSummary,
  ReviewDecision,
  ReviewQueueItem,
  RunDetail,
  RunSummary,
  StageSummary,
  Vendor,
} from "../types/api";

const CREATED_AT = "2026-04-12T10:00:00Z";
const COMPLETED_AT = "2026-04-12T10:00:04Z";

export function makeVendor(overrides: Partial<Vendor> = {}): Vendor {
  return {
    id: 1,
    name: "Acme Supplies Pvt Ltd",
    normalized_name: "acme supplies",
    registration_number: "U27100MH2018PTC123456",
    tax_id: "27ABCDE1234F1Z5",
    normalized_tax_id: "27ABCDE1234F1Z5",
    status: "APPROVED",
    created_at: CREATED_AT,
    purchase_orders_count: 2,
    ...overrides,
  };
}

export function makeFinding(overrides: Partial<Finding> = {}): Finding {
  return {
    id: 1,
    processing_run_id: 7,
    stage: "vendor_verification",
    code: "VENDOR_NAME_REVIEW",
    severity: "WARNING",
    policy: "REVIEW_OVERRIDEABLE",
    message: "Vendor name is a close but non-exact match to the master record.",
    field: "vendor_name",
    details: { similarity: 0.88 },
    created_at: CREATED_AT,
    ...overrides,
  };
}

export function makeRunSummary(overrides: Partial<RunSummary> = {}): RunSummary {
  return {
    id: 7,
    invoice_id: 1,
    attempt: 1,
    trigger: "UPLOAD",
    status: "COMPLETED",
    started_at: CREATED_AT,
    completed_at: COMPLETED_AT,
    decision: "NEEDS_REVIEW",
    decision_reason: "One overrideable finding requires reviewer judgment.",
    next_action: "Manual review required.",
    created_at: CREATED_AT,
    ...overrides,
  };
}

function makeStages(): StageSummary[] {
  const stages: Array<StageSummary["stage"]> = [
    "upload",
    "extraction",
    "validation",
    "vendor_verification",
    "po_matching",
    "duplicate_detection",
    "reconciliation",
    "decision",
  ];
  return stages.map((stage) => ({
    stage,
    status: "completed",
    started_at: CREATED_AT,
    completed_at: COMPLETED_AT,
    duration_ms: 120,
    findings_count: 0,
    finding_codes: [],
    summary: null,
    error: null,
  }));
}

export function makeExtractionData(overrides: Partial<ExtractionData> = {}): ExtractionData {
  return {
    vendor_name: { value: "Acme Supplies Pvt Ltd", source: "pdf_text", confidence: 0.96, raw: null },
    vendor_tax_id: { value: "27ABCDE1234F1Z5", source: "pdf_text", confidence: 0.94, raw: null },
    invoice_number: { value: "INV-2048", source: "pdf_text", confidence: 0.97, raw: null },
    invoice_date: { value: "2026-04-05", source: "pdf_text", confidence: 0.93, raw: null },
    po_number: { value: "PO-2026-001", source: "pdf_text", confidence: 0.95, raw: null },
    currency: { value: "INR", source: "default", confidence: 0.9, raw: null },
    subtotal: { value: "1000.00", source: "pdf_text", confidence: 0.95, raw: null },
    tax_amount: { value: "180.00", source: "pdf_text", confidence: 0.95, raw: null },
    total_amount: { value: "1180.00", source: "pdf_text", confidence: 0.95, raw: null },
    line_items: [
      {
        description: "Cloud hosting - April",
        quantity: "1",
        unit_price: "1000.00",
        total: "1000.00",
        source: "pdf_table",
        confidence: 0.92,
      },
    ],
    line_items_source: "pdf_table",
    line_items_confidence: 0.92,
    method: "pdfplumber",
    page_count: 1,
    ocr_used: false,
    llm_used: false,
    ...overrides,
  };
}

export function makeRunDetail(overrides: Partial<RunDetail> = {}): RunDetail {
  return {
    ...makeRunSummary(),
    explanation: {
      decision: "NEEDS_REVIEW",
      reason: "One overrideable finding requires reviewer judgment.",
      next_action: "Manual review required.",
      summary: { hard_reject: 0, review_blocking: 0, review_overrideable: 1, info: 0 },
    },
    extraction_data: makeExtractionData(),
    reconciliation_data: null,
    duplicate_data: null,
    findings: [makeFinding()],
    audit_events: [],
    stages: makeStages(),
    ...overrides,
  };
}

export function makeInvoiceLines(): InvoiceLineItem[] {
  return [
    {
      id: 101,
      line_number: 1,
      description: "Cloud hosting - April",
      quantity: "1",
      unit_price: "1000.00",
      total_amount: "1000.00",
    },
  ];
}

export function makeInvoiceSummary(overrides: Partial<InvoiceSummary> = {}): InvoiceSummary {
  return {
    id: 1,
    original_filename: "INV-2048.pdf",
    content_type: "application/pdf",
    content_sha256: "abc123",
    file_size: 48210,
    status: "NEEDS_REVIEW",
    invoice_number: "INV-2048",
    normalized_invoice_number: "INV2048",
    po_number: "PO-2026-001",
    vendor_id: 1,
    vendor_name: "Acme Supplies Pvt Ltd",
    purchase_order_id: 1,
    purchase_order_number: "PO-2026-001",
    invoice_date: "2026-04-05",
    due_date: "2026-05-05",
    subtotal: "1000.00",
    tax_amount: "180.00",
    total_amount: "1180.00",
    currency: "INR",
    file_path: "invoices/abc123.pdf",
    document_url: "/api/invoices/1/document",
    created_at: CREATED_AT,
    updated_at: CREATED_AT,
    decided_at: null,
    latest_run: makeRunSummary(),
    ...overrides,
  };
}

export function makeInvoiceDetail(overrides: Partial<InvoiceDetail> = {}): InvoiceDetail {
  return {
    ...makeInvoiceSummary(),
    vendor_name_raw: "Acme Supplies Pvt Ltd",
    vendor_tax_id_raw: "27ABCDE1234F1Z5",
    po_number_raw: "PO-2026-001",
    po_number_normalized: "PO2026001",
    vendor: makeVendor(),
    purchase_order: makePurchaseOrderSummary(),
    document: {
      filename: "INV-2048.pdf",
      content_type: "application/pdf",
      size_bytes: 48210,
      sha256: "abc123",
      url: "/api/invoices/1/document",
    },
    line_items: makeInvoiceLines(),
    latest_run: makeRunDetail(),
    processing_history: [makeRunSummary()],
    review_decisions: [],
    consumption: null,
    ...overrides,
  };
}

export function makeQueueItem(overrides: Partial<ReviewQueueItem> = {}): ReviewQueueItem {
  return {
    ...makeInvoiceSummary(),
    findings: [makeFinding()],
    hard_reject_count: 0,
    review_blocking_count: 0,
    review_overrideable_count: 1,
    info_count: 0,
    can_approve: true,
    ...overrides,
  };
}

export function makePurchaseOrderItem(
  overrides: Partial<PurchaseOrderItem> = {},
): PurchaseOrderItem {
  return {
    id: 11,
    line_number: 1,
    description: "Cloud hosting - April",
    quantity: "2",
    unit_price: "500.00",
    total_amount: "1000.00",
    ...overrides,
  };
}

export function makePurchaseOrderItemDetail(
  overrides: Partial<PurchaseOrderItemDetail> = {},
): PurchaseOrderItemDetail {
  return {
    ...makePurchaseOrderItem(),
    consumed_quantity: "1",
    remaining_quantity: "1",
    consumed_amount: "500.00",
    remaining_amount: "500.00",
    ...overrides,
  };
}

export function makePurchaseOrderSummary(
  overrides: Partial<PurchaseOrderSummary> = {},
): PurchaseOrderSummary {
  return {
    id: 1,
    po_number: "PO-2026-001",
    normalized_po_number: "PO2026001",
    vendor_id: 1,
    vendor_name: "Acme Supplies Pvt Ltd",
    subtotal: "2000.00",
    tax_amount: "360.00",
    total_amount: "2360.00",
    currency: "INR",
    status: "APPROVED",
    tolerance_percentage: "2.00",
    consumed_amount: "200.00",
    remaining_amount: "2160.00",
    created_at: CREATED_AT,
    items: [makePurchaseOrderItem()],
    ...overrides,
  };
}

export function makePurchaseOrderDetail(
  overrides: Partial<PurchaseOrderDetail> = {},
): PurchaseOrderDetail {
  return {
    ...makePurchaseOrderSummary(),
    items: [makePurchaseOrderItemDetail()],
    consumptions: [],
    ...overrides,
  };
}

export function makeReviewDecision(
  overrides: Partial<ReviewDecision> = {},
): ReviewDecision {
  return {
    id: 3,
    invoice_id: 1,
    processing_run_id: 7,
    reviewer_name: "Priya Sharma",
    decision: "APPROVED",
    reason: "Verified against source document.",
    corrections: null,
    overridden_findings: [],
    evaluation: null,
    created_at: COMPLETED_AT,
    ...overrides,
  };
}

export function makeAuditEvent(overrides: Partial<AuditEvent> = {}): AuditEvent {
  return {
    id: 1,
    processing_run_id: 7,
    stage: "decision",
    event_type: "run_completed",
    actor: "system",
    details: { decision: "NEEDS_REVIEW" },
    timestamp: COMPLETED_AT,
    ...overrides,
  };
}
