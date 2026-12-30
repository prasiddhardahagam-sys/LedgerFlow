import type {
  FindingPolicy,
  InvoiceStatus,
  ProcessingStage,
  RunStatus,
  StageStatus,
} from "../types/api";

export interface StageMeta {
  key: ProcessingStage;
  label: string;
  shortLabel: string;
  description: string;
}

export const STAGE_META: StageMeta[] = [
  {
    key: "upload",
    label: "Document upload",
    shortLabel: "Upload",
    description: "Secures the PDF and records its fingerprint.",
  },
  {
    key: "extraction",
    label: "Extraction",
    shortLabel: "Extract",
    description: "Reads invoice fields and line items, with OCR and LLM fallback.",
  },
  {
    key: "validation",
    label: "Validation",
    shortLabel: "Validate",
    description: "Checks required fields, dates, and arithmetic.",
  },
  {
    key: "vendor_verification",
    label: "Vendor verification",
    shortLabel: "Vendor",
    description: "Matches supplier identity and tax registration.",
  },
  {
    key: "po_matching",
    label: "PO matching",
    shortLabel: "Match PO",
    description: "Identifies the correct approved purchase order.",
  },
  {
    key: "duplicate_detection",
    label: "Duplicate detection",
    shortLabel: "Duplicates",
    description: "Screens for repeated and near-match invoices.",
  },
  {
    key: "reconciliation",
    label: "Reconciliation",
    shortLabel: "Reconcile",
    description: "Compares prices, tax, quantities, and available balance.",
  },
  {
    key: "decision",
    label: "Decision",
    shortLabel: "Decide",
    description: "Applies policy and records the auditable outcome.",
  },
];

export const STAGE_LABEL: Record<string, string> = Object.fromEntries(
  STAGE_META.map((stage) => [stage.key, stage.label]),
);

export const STAGE_SHORT_LABEL: Record<string, string> = Object.fromEntries(
  STAGE_META.map((stage) => [stage.key, stage.shortLabel]),
);

export const INVOICE_STATUS_LABEL: Record<InvoiceStatus, string> = {
  UPLOADED: "Uploaded",
  PROCESSING: "Processing",
  APPROVED: "Approved",
  NEEDS_REVIEW: "Needs review",
  REJECTED: "Rejected",
  FAILED: "Failed",
};

export const RUN_STATUS_LABEL: Record<RunStatus, string> = {
  QUEUED: "Queued",
  RUNNING: "Running",
  COMPLETED: "Completed",
  FAILED: "Failed",
};

export const STAGE_STATUS_LABEL: Record<StageStatus, string> = {
  pending: "Pending",
  running: "Running",
  completed: "Completed",
  failed: "Failed",
  interrupted: "Interrupted",
};

export const FINDING_POLICY_LABEL: Record<FindingPolicy, string> = {
  HARD_REJECT: "Hard reject",
  REVIEW_BLOCKING: "Blocking review",
  REVIEW_OVERRIDEABLE: "Overrideable",
  INFO: "Informational",
};

export const POLICY_DESCRIPTION: Record<FindingPolicy, string> = {
  HARD_REJECT: "Cannot be approved; correct the source data or master data.",
  REVIEW_BLOCKING: "Must be resolved before manual approval is allowed.",
  REVIEW_OVERRIDEABLE: "Can be accepted by a reviewer with a documented reason.",
  INFO: "Included for context and does not block processing.",
};

export const EVENT_LABEL: Record<string, string> = {
  stage_started: "Stage started",
  stage_completed: "Stage completed",
  stage_failed: "Stage failed",
  run_completed: "Processing completed",
  manual_review: "Manual review recorded",
};

const FIELD_LABEL: Record<string, string> = {
  vendor_name: "Vendor name",
  vendor_tax_id: "Vendor tax ID",
  invoice_number: "Invoice number",
  invoice_date: "Invoice date",
  due_date: "Due date",
  po_number: "PO number",
  currency: "Currency",
  subtotal: "Subtotal",
  tax_amount: "Tax amount",
  total_amount: "Total amount",
  line_items: "Line items",
  purchase_order: "Purchase order",
  vendor: "Vendor",
  duplicate: "Duplicate check",
  balance: "PO balance",
  tax: "Tax",
};

const EXTRACTION_FIELDS = [
  "vendor_name",
  "vendor_tax_id",
  "invoice_number",
  "invoice_date",
  "due_date",
  "po_number",
  "currency",
  "subtotal",
  "tax_amount",
  "total_amount",
] as const;

export const EXTRACTION_FIELD_LIST = EXTRACTION_FIELDS;

export function prettyLabel(value: string | null | undefined): string {
  if (!value) return "—";
  return value
    .replace(/[_-]+/g, " ")
    .replace(/\b\w/g, (letter) => letter.toUpperCase());
}

export function findingCodeLabel(code: string): string {
  return prettyLabel(code.toLowerCase());
}

export function stageLabel(stage: string | null | undefined): string {
  if (!stage) return "Unknown stage";
  return STAGE_LABEL[stage] ?? prettyLabel(stage);
}

export function fieldLabel(field: string | null | undefined): string {
  if (!field) return "";
  return FIELD_LABEL[field] ?? prettyLabel(field);
}

export function eventLabel(eventType: string): string {
  return EVENT_LABEL[eventType] ?? prettyLabel(eventType);
}

export function activityTitle(event: {
  event_type: string;
  stage: string;
  details: Record<string, unknown> | null;
}): string {
  if (event.event_type === "manual_review") {
    const decision = event.details?.decision;
    return decision ? `Manual review · ${prettyLabel(String(decision))}` : "Manual review";
  }
  if (event.event_type === "run_completed") {
    return "Invoice processed";
  }
  if (event.event_type === "stage_started") {
    return `${stageLabel(event.stage)} started`;
  }
  if (event.event_type === "stage_completed") {
    return `${stageLabel(event.stage)} completed`;
  }
  if (event.event_type === "stage_failed") {
    return `${stageLabel(event.stage)} failed`;
  }
  return `${stageLabel(event.stage)} · ${eventLabel(event.event_type)}`;
}

export function fileValidationError(file: File | null | undefined): string | null {
  if (!file) return "Choose a PDF invoice to continue.";
  const isPdfType = file.type === "application/pdf";
  const isPdfName = file.name.toLowerCase().endsWith(".pdf");
  if (!isPdfType && !isPdfName) {
    return "Only PDF files are accepted.";
  }
  if (file.size === 0) {
    return "This file is empty. Choose a PDF with invoice content.";
  }
  const maxBytes = 10 * 1024 * 1024;
  if (file.size > maxBytes) {
    return "The PDF exceeds the 10 MB upload limit.";
  }
  return null;
}
