import type {
  InvoiceDetail,
  ReviewCorrections,
  ReviewLineItemCorrection,
} from "../types/api";
import { formatMoney, toDateInput, toNumber } from "./format";

export interface LineItemDraft {
  key: string;
  description: string;
  quantity: string;
  unit_price: string;
  total: string;
}

export interface ReviewFormDraft {
  vendor_name: string;
  vendor_tax_id: string;
  invoice_number: string;
  invoice_date: string;
  due_date: string;
  po_number: string;
  currency: string;
  subtotal: string;
  tax_amount: string;
  total_amount: string;
  line_items: LineItemDraft[];
}

export interface BuiltCorrections {
  corrections: ReviewCorrections | null;
  error: string | null;
}

function numericString(value: unknown): string {
  if (value === null || value === undefined || value === "") return "";
  return String(value);
}

export function buildDraft(invoice: InvoiceDetail): ReviewFormDraft {
  const extraction = invoice.latest_run?.extraction_data;
  const sourceLines =
    invoice.line_items.length > 0
      ? invoice.line_items.map((line) => ({
          description: line.description,
          quantity: line.quantity,
          unit_price: line.unit_price,
          total: line.total_amount,
        }))
      : (extraction?.line_items ?? []).map((line) => ({
          description: line.description,
          quantity: line.quantity,
          unit_price: line.unit_price,
          total: line.total,
        }));

  return {
    vendor_name: invoice.vendor_name_raw ?? invoice.vendor_name ?? "",
    vendor_tax_id: invoice.vendor_tax_id_raw ?? invoice.vendor?.tax_id ?? "",
    invoice_number: invoice.invoice_number ?? "",
    invoice_date: toDateInput(invoice.invoice_date),
    due_date: toDateInput(invoice.due_date),
    po_number: invoice.po_number_raw ?? invoice.po_number ?? "",
    currency: invoice.currency ?? "",
    subtotal: numericString(invoice.subtotal),
    tax_amount: numericString(invoice.tax_amount),
    total_amount: numericString(invoice.total_amount),
    line_items: sourceLines.map((line, index) => ({
      key: `line-${index}`,
      description: line.description ?? "",
      quantity: numericString(line.quantity),
      unit_price: numericString(line.unit_price),
      total: numericString(line.total),
    })),
  };
}

function parseOptionalAmount(
  raw: string,
  label: string,
): { value: number | null; error: string | null } {
  const trimmed = raw.trim();
  if (!trimmed) return { value: null, error: null };
  const parsed = Number(trimmed);
  if (!Number.isFinite(parsed)) {
    return { value: null, error: `${label} must be a valid number.` };
  }
  if (parsed < 0) {
    return { value: null, error: `${label} cannot be negative.` };
  }
  return { value: parsed, error: null };
}

function normalizedDate(value: string): string {
  return value.trim();
}

function numbersDiffer(a: string, b: unknown): boolean {
  const left = toNumber(a.trim() || null);
  const right = toNumber(b === "" || b === null || b === undefined ? null : (b as number | string));
  if (left === null && right === null) return false;
  if (left === null || right === null) return true;
  return Math.abs(left - right) > 1e-9;
}

export function buildCorrections(
  original: InvoiceDetail,
  draft: ReviewFormDraft,
): BuiltCorrections {
  const corrections: ReviewCorrections = {};
  const base = buildDraft(original);

  const textFields: Array<
    | "vendor_name"
    | "vendor_tax_id"
    | "invoice_number"
    | "po_number"
    | "currency"
  > = ["vendor_name", "vendor_tax_id", "invoice_number", "po_number", "currency"];
  for (const field of textFields) {
    const next = draft[field].trim();
    const previous = base[field].trim();
    if (next !== previous) {
      corrections[field] = next || null;
    }
  }

  for (const field of ["invoice_date", "due_date"] as const) {
    const next = normalizedDate(draft[field]);
    const previous = normalizedDate(base[field]);
    if (next !== previous) {
      if (next && !/^\d{4}-\d{2}-\d{2}$/.test(next)) {
        return { corrections: null, error: "Dates must use the YYYY-MM-DD format." };
      }
      corrections[field] = next || null;
    }
  }

  for (const field of ["subtotal", "tax_amount", "total_amount"] as const) {
    const raw = draft[field].trim();
    if (numbersDiffer(raw, base[field])) {
      const parsed = parseOptionalAmount(raw, humanFieldLabel(field));
      if (parsed.error) return { corrections: null, error: parsed.error };
      corrections[field] = parsed.value;
    }
  }

  const linesChanged =
    draft.line_items.length !== base.line_items.length ||
    draft.line_items.some((line, index) => {
      const prior = base.line_items[index];
      if (!prior) return true;
      return (
        line.description.trim() !== prior.description.trim() ||
        numbersDiffer(line.quantity, prior.quantity) ||
        numbersDiffer(line.unit_price, prior.unit_price) ||
        numbersDiffer(line.total, prior.total)
      );
    });

  if (linesChanged) {
    const lineCorrections: ReviewLineItemCorrection[] = [];
    for (const [index, line] of draft.line_items.entries()) {
      const label = `Line ${index + 1}`;
      const quantity = parseOptionalAmount(line.quantity, `${label} quantity`);
      if (quantity.error) return { corrections: null, error: quantity.error };
      const unitPrice = parseOptionalAmount(line.unit_price, `${label} unit price`);
      if (unitPrice.error) return { corrections: null, error: unitPrice.error };
      const total = parseOptionalAmount(line.total, `${label} total`);
      if (total.error) return { corrections: null, error: total.error };
      lineCorrections.push({
        description: line.description.trim() || null,
        quantity: quantity.value,
        unit_price: unitPrice.value,
        total: total.value,
      });
    }
    corrections.line_items = lineCorrections;
  }

  return {
    corrections: Object.keys(corrections).length > 0 ? corrections : null,
    error: null,
  };
}

function humanFieldLabel(field: string): string {
  return field
    .split("_")
    .map((part) => part.charAt(0).toUpperCase() + part.slice(1))
    .join(" ");
}

export interface BlockingFeedback {
  title: string;
  messages: string[];
}

export function blockingFeedback(error: unknown): BlockingFeedback | null {
  const details = (error as { details?: unknown } | null)?.details;
  if (!details || typeof details !== "object") return null;
  const record = details as Record<string, unknown>;
  const collections = [
    "hard_reject_findings",
    "review_blocking_findings",
    "review_overrideable_findings",
  ];
  const messages: string[] = [];
  for (const key of collections) {
    const value = record[key];
    if (!Array.isArray(value)) continue;
    for (const entry of value) {
      if (entry && typeof entry === "object") {
        const message = (entry as Record<string, unknown>).message;
        if (typeof message === "string" && !messages.includes(message)) {
          messages.push(message);
        }
      }
    }
  }
  if (messages.length === 0) return null;
  return {
    title: "Approval is blocked by remaining findings",
    messages,
  };
}

export function fieldValueSummary(label: string, value: string, currency: string): string {
  if (["subtotal", "tax_amount", "total_amount"].includes(label)) {
    return formatMoney(value, currency);
  }
  return value || "Missing";
}
