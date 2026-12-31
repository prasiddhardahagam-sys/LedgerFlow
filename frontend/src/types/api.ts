export type Numeric = string | number;

export type InvoiceStatus =
  | "UPLOADED"
  | "PROCESSING"
  | "APPROVED"
  | "NEEDS_REVIEW"
  | "REJECTED"
  | "FAILED";

export type RunStatus = "QUEUED" | "RUNNING" | "COMPLETED" | "FAILED";

export type Decision = "APPROVED" | "NEEDS_REVIEW" | "REJECTED";

export type ReviewDecisionValue = "APPROVED" | "REJECTED";

export type FindingPolicy =
  | "HARD_REJECT"
  | "REVIEW_BLOCKING"
  | "REVIEW_OVERRIDEABLE"
  | "INFO";

export type FindingSeverity = "INFO" | "WARNING" | "ERROR" | "CRITICAL";

export type StageStatus =
  | "pending"
  | "running"
  | "completed"
  | "failed"
  | "interrupted";

export type ProcessingStage =
  | "upload"
  | "extraction"
  | "validation"
  | "vendor_verification"
  | "po_matching"
  | "duplicate_detection"
  | "reconciliation"
  | "decision";

export type PurchaseOrderStatus = "DRAFT" | "APPROVED" | "CLOSED" | "CANCELLED";

export type VendorStatus = "APPROVED" | "PENDING" | "SUSPENDED" | "INACTIVE";

export interface Finding {
  id: number;
  processing_run_id: number;
  stage: ProcessingStage;
  code: string;
  severity: FindingSeverity;
  policy: FindingPolicy;
  message: string;
  field: string | null;
  details: Record<string, unknown> | null;
  created_at: string;
}

export interface AuditEvent {
  id: number;
  processing_run_id: number;
  stage: ProcessingStage | "review" | string;
  event_type: string;
  actor: string;
  details: Record<string, unknown> | null;
  timestamp: string;
}

export interface RunSummary {
  id: number;
  invoice_id: number;
  attempt: number;
  trigger: string;
  status: RunStatus;
  started_at: string | null;
  completed_at: string | null;
  decision: Decision | null;
  decision_reason: string | null;
  next_action: string | null;
  created_at: string;
}

export interface StageSummary {
  stage: ProcessingStage;
  status: StageStatus;
  started_at: string | null;
  completed_at: string | null;
  duration_ms: number | null;
  findings_count: number | null;
  finding_codes: string[];
  summary: Record<string, unknown> | null;
  error: string | null;
}

export interface ExtractedField {
  value: unknown;
  source: string;
  confidence: number | null;
  raw: string | null;
}

export interface ExtractedLineItem {
  description: string | null;
  quantity: Numeric | null;
  unit_price: Numeric | null;
  total: Numeric | null;
  source: string;
  confidence: number | null;
  raw?: string | null;
}

export interface ExtractionData {
  vendor_name?: ExtractedField;
  vendor_tax_id?: ExtractedField;
  invoice_number?: ExtractedField;
  invoice_date?: ExtractedField;
  due_date?: ExtractedField;
  po_number?: ExtractedField;
  currency?: ExtractedField;
  subtotal?: ExtractedField;
  tax_amount?: ExtractedField;
  total_amount?: ExtractedField;
  line_items?: ExtractedLineItem[];
  line_items_source?: string;
  line_items_confidence?: number | null;
  raw_text?: string;
  method?: string;
  page_count?: number;
  ocr_used?: boolean;
  ocr_pages?: number[];
  llm_used?: boolean;
  warnings?: string[];
}

export interface ReconciliationBalance {
  po_total_amount?: Numeric;
  consumed_before?: Numeric;
  remaining_before?: Numeric;
  invoice_total?: Numeric;
  cumulative_after?: Numeric;
  tolerance_percentage?: Numeric;
  band?: string;
  excess_amount?: Numeric;
  remaining_after?: Numeric;
}

export interface ReconciliationTax {
  invoice_subtotal?: Numeric;
  invoice_tax_amount?: Numeric;
  po_subtotal?: Numeric;
  po_tax_amount?: Numeric;
  tolerance_percentage_points?: Numeric;
  invoice_tax_rate_percentage?: Numeric;
  po_tax_rate_percentage?: Numeric;
  difference_percentage_points?: Numeric;
  band?: string;
}

export interface ReconciliationData {
  status?: string;
  reason?: string;
  findings_count?: number;
  purchase_order?: {
    purchase_order_id?: number;
    po_number?: string;
    currency?: string;
    subtotal?: Numeric;
    tax_amount?: Numeric;
    total_amount?: Numeric;
    tolerance_percentage?: Numeric;
  };
  balance?: ReconciliationBalance;
  tax?: ReconciliationTax;
  line_items?: Array<Record<string, unknown>>;
  unmatched_po_lines?: Array<Record<string, unknown>>;
  [key: string]: unknown;
}

export interface DecisionCounts {
  hard_reject?: number;
  review_blocking?: number;
  review_overrideable?: number;
  info?: number;
  total?: number;
  [key: string]: number | undefined;
}

export interface DecisionExplanation {
  decision?: Decision;
  reason?: string;
  next_action?: string;
  summary?: DecisionCounts;
  policies?: Record<string, unknown>;
  findings?: Array<Record<string, unknown>>;
  values?: Record<string, unknown>;
  [key: string]: unknown;
}

export interface RunDetail extends RunSummary {
  explanation: DecisionExplanation | null;
  extraction_data: ExtractionData | null;
  reconciliation_data: ReconciliationData | null;
  duplicate_data: Record<string, unknown> | null;
  findings: Finding[];
  audit_events: AuditEvent[];
  stages: StageSummary[];
}

export interface InvoiceSummary {
  id: number;
  original_filename: string;
  content_type: string;
  content_sha256: string;
  file_size: number;
  status: InvoiceStatus;
  invoice_number: string | null;
  normalized_invoice_number: string | null;
  po_number: string | null;
  vendor_id: number | null;
  vendor_name: string | null;
  purchase_order_id: number | null;
  purchase_order_number: string | null;
  invoice_date: string | null;
  due_date: string | null;
  subtotal: Numeric | null;
  tax_amount: Numeric | null;
  total_amount: Numeric | null;
  currency: string | null;
  file_path: string | null;
  document_url: string | null;
  created_at: string;
  updated_at: string;
  decided_at: string | null;
  latest_run: RunSummary | null;
}

export interface Vendor {
  id: number;
  name: string;
  normalized_name: string;
  registration_number: string | null;
  tax_id: string | null;
  normalized_tax_id: string | null;
  status: VendorStatus;
  created_at: string;
  purchase_orders_count?: number;
}

export interface InvoiceLineItem {
  id: number;
  line_number: number;
  description: string;
  quantity: Numeric;
  unit_price: Numeric;
  total_amount: Numeric;
}

export interface PurchaseOrderItem {
  id: number;
  line_number: number;
  description: string;
  quantity: Numeric;
  unit_price: Numeric;
  total_amount: Numeric;
}

export interface PurchaseOrderItemDetail extends PurchaseOrderItem {
  consumed_quantity: Numeric;
  remaining_quantity: Numeric;
  consumed_amount: Numeric;
  remaining_amount: Numeric;
}

export interface PurchaseOrderSummary {
  id: number;
  po_number: string;
  normalized_po_number: string;
  vendor_id: number;
  vendor_name: string | null;
  subtotal: Numeric;
  tax_amount: Numeric;
  total_amount: Numeric;
  currency: string;
  status: PurchaseOrderStatus;
  tolerance_percentage: Numeric;
  consumed_amount: Numeric;
  remaining_amount: Numeric;
  created_at: string;
  items: PurchaseOrderItem[];
}

export interface POConsumption {
  id: number;
  purchase_order_id?: number;
  invoice_id: number;
  processing_run_id: number;
  amount: Numeric;
  source: string;
  created_at: string;
  lines: Array<{
    id: number;
    po_item_id: number;
    quantity: Numeric;
    amount: Numeric;
    details: Record<string, unknown> | null;
  }>;
}

export interface PurchaseOrderDetail extends PurchaseOrderSummary {
  items: PurchaseOrderItemDetail[];
  consumptions: Array<{
    id: number;
    invoice_id: number;
    invoice_number: string | null;
    processing_run_id: number;
    amount: Numeric;
    source: string;
    created_at: string;
    lines: POConsumption["lines"];
  }>;
}

export interface ReviewDecision {
  id: number;
  invoice_id: number;
  processing_run_id: number;
  reviewer_name: string;
  decision: ReviewDecisionValue;
  reason: string;
  corrections: Record<string, unknown> | null;
  overridden_findings: Array<Record<string, unknown>> | null;
  evaluation: Record<string, unknown> | null;
  created_at: string;
}

export interface InvoiceDetail extends InvoiceSummary {
  vendor_name_raw: string | null;
  vendor_tax_id_raw: string | null;
  po_number_raw: string | null;
  po_number_normalized: string | null;
  vendor: Vendor | null;
  purchase_order: PurchaseOrderSummary | null;
  document: {
    filename: string;
    content_type: string;
    size_bytes: number;
    sha256: string;
    url: string;
  } | null;
  line_items: InvoiceLineItem[];
  latest_run: RunDetail | null;
  processing_history: RunSummary[];
  review_decisions: ReviewDecision[];
  consumption: POConsumption | null;
}

export interface RecentActivity extends AuditEvent {
  run_id: number;
  invoice_id: number | null;
  invoice_number: string | null;
  original_filename: string | null;
}

export interface DashboardData {
  total_invoices: number;
  uploaded_invoices: number;
  processing_invoices: number;
  approved_invoices: number;
  needs_review_invoices: number;
  rejected_invoices: number;
  failed_invoices: number;
  approved_total_amount: Numeric;
  review_queue_count: number;
  recent_activity: RecentActivity[];
}

export interface ReviewQueueItem extends InvoiceSummary {
  findings: Finding[];
  hard_reject_count: number;
  review_blocking_count: number;
  review_overrideable_count: number;
  info_count: number;
  can_approve: boolean;
}

export interface UploadResponse {
  message: string;
  invoice: InvoiceSummary;
  run: RunSummary;
}

export interface ProcessResponse {
  invoice_id: number;
  synchronous: boolean;
  run: RunDetail;
}

export interface ReviewLineItemCorrection {
  description?: string | null;
  quantity?: number | null;
  unit_price?: number | null;
  total?: number | null;
}

export interface ReviewCorrections {
  vendor_name?: string | null;
  vendor_tax_id?: string | null;
  invoice_number?: string | null;
  invoice_date?: string | null;
  due_date?: string | null;
  po_number?: string | null;
  currency?: string | null;
  subtotal?: number | null;
  tax_amount?: number | null;
  total_amount?: number | null;
  line_items?: ReviewLineItemCorrection[];
}

export interface ReviewRequest {
  reviewer_name: string;
  decision: ReviewDecisionValue;
  reason: string;
  corrections?: ReviewCorrections | null;
}

export interface ReviewResponse {
  review: ReviewDecision;
  invoice: InvoiceSummary;
}

export interface DemoResetResponse {
  status: "reset";
  confirmed: "RESET";
  cleared: Record<string, number>;
  preserved: Record<string, number>;
}

export interface ListResponse<T> {
  items: T[];
  total: number;
}

export interface InvoiceListResponse extends ListResponse<InvoiceSummary> {
  limit: number;
  offset: number;
}
