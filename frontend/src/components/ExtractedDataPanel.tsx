import { FileSearch, ScanLine } from "lucide-react";

import {
  formatConfidence,
  formatDate,
  formatMoney,
  formatNumber,
} from "../lib/format";
import { EXTRACTION_FIELD_LIST, prettyLabel } from "../lib/labels";
import type { ExtractionData, ExtractedField } from "../types/api";
import { Pill } from "./badges";
import { Card, EmptyState, cx } from "./ui";

const MONEY_FIELDS = new Set(["subtotal", "tax_amount", "total_amount"]);
const DATE_FIELDS = new Set(["invoice_date", "due_date"]);

const FIELD_LABELS: Record<(typeof EXTRACTION_FIELD_LIST)[number], string> = {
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
};

function sourceTone(source: string) {
  switch (source.toLowerCase()) {
    case "manual":
      return "emerald" as const;
    case "llm":
      return "violet" as const;
    case "ocr":
      return "sky" as const;
    case "text":
      return "indigo" as const;
    default:
      return "slate" as const;
  }
}

function displayValue(
  fieldName: string,
  field: ExtractedField | undefined,
  currency: string | null,
): string {
  if (!field || field.value === null || field.value === undefined || field.value === "") {
    return "Missing";
  }
  if (MONEY_FIELDS.has(fieldName)) {
    return formatMoney(field.value as string | number, currency);
  }
  if (DATE_FIELDS.has(fieldName)) {
    return formatDate(String(field.value));
  }
  return String(field.value);
}

function confidenceWidth(value: number | null): string {
  if (value === null) return "0%";
  const pct = value <= 1 ? value * 100 : value;
  return `${Math.max(4, Math.min(100, Math.round(pct)))}%`;
}

export function ExtractedDataPanel({
  extraction,
  currency,
  title = "Extracted data",
}: {
  extraction: ExtractionData | null;
  currency?: string | null;
  title?: string;
}) {
  if (!extraction) {
    return (
      <Card className="p-5">
        <h2 className="text-base font-semibold text-slate-950">{title}</h2>
        <EmptyState
          icon={<ScanLine className="h-5 w-5" aria-hidden="true" />}
          title="Extraction has not run yet"
          description="Fields, confidence, and line items will appear here as soon as the extraction stage completes."
        />
      </Card>
    );
  }

  const currencyValue =
    currency ??
    (extraction.currency?.value ? String(extraction.currency.value) : null) ??
    "INR";
  const lines = extraction.line_items ?? [];
  const warnings = extraction.warnings ?? [];
  const fieldsPresent = EXTRACTION_FIELD_LIST.filter((name) => {
    const field = extraction[name];
    return field && field.value !== null && field.value !== undefined && field.value !== "";
  }).length;
  const methodBits = [
    extraction.method ? prettyLabel(extraction.method) : null,
    extraction.page_count ? `${extraction.page_count} page${extraction.page_count === 1 ? "" : "s"}` : null,
    extraction.ocr_used ? `OCR (${(extraction.ocr_pages ?? []).join(", ") || "used"})` : null,
    extraction.llm_used ? "LLM assisted" : null,
  ].filter(Boolean);

  return (
    <Card className="overflow-hidden">
      <div className="flex flex-wrap items-start justify-between gap-3 border-b border-slate-100 px-5 py-4">
        <div className="flex items-start gap-3">
          <span className="flex h-9 w-9 items-center justify-center rounded-xl bg-indigo-50 text-indigo-600">
            <ScanLine className="h-5 w-5" aria-hidden="true" />
          </span>
          <div>
            <h2 className="text-base font-semibold text-slate-950">{title}</h2>
            <p className="mt-0.5 text-sm text-slate-500">
              {fieldsPresent}/{EXTRACTION_FIELD_LIST.length} fields captured
              {lines.length > 0 ? ` · ${lines.length} line item${lines.length === 1 ? "" : "s"}` : ""}
            </p>
          </div>
        </div>
        <div className="flex flex-wrap gap-1.5">
          {methodBits.map((bit) => (
            <Pill key={String(bit)} tone="slate">
              {bit}
            </Pill>
          ))}
        </div>
      </div>

      <div className="grid gap-3 p-4 sm:grid-cols-2 sm:p-5">
        {EXTRACTION_FIELD_LIST.map((name) => {
          const field = extraction[name];
          const missing = !field || field.value === null || field.value === undefined || field.value === "";
          const pct = field?.confidence !== null && field?.confidence !== undefined ? field.confidence : null;
          return (
            <div
              key={name}
              className={cx(
                "rounded-xl border px-3.5 py-3",
                missing ? "border-amber-200 bg-amber-50/40" : "border-slate-200 bg-slate-50/40",
              )}
            >
              <div className="flex items-center justify-between gap-2">
                <p className="text-[11px] font-semibold uppercase tracking-wide text-slate-500">
                  {FIELD_LABELS[name]}
                </p>
                {!missing && field ? (
                  <Pill tone={sourceTone(field.source)} className="px-2 py-0.5 text-[10px]">
                    {prettyLabel(field.source)}
                  </Pill>
                ) : null}
              </div>
              <p
                className={cx(
                  "mt-1 break-words text-sm font-semibold",
                  missing ? "text-amber-700" : "text-slate-900",
                )}
              >
                {displayValue(name, field, currencyValue)}
              </p>
              {!missing && field && pct !== null ? (
                <div className="mt-2 flex items-center gap-2">
                  <div className="h-1.5 flex-1 overflow-hidden rounded-full bg-slate-200">
                    <div
                      className={cx(
                        "h-full rounded-full",
                        pct >= 0.85 ? "bg-emerald-500" : pct >= 0.7 ? "bg-amber-400" : "bg-rose-400",
                      )}
                      style={{ width: confidenceWidth(pct) }}
                    />
                  </div>
                  <span className="w-9 text-right text-[10px] font-semibold text-slate-500">
                    {formatConfidence(pct)}
                  </span>
                </div>
              ) : null}
            </div>
          );
        })}
      </div>

      <div className="border-t border-slate-100 px-4 py-4 sm:px-5">
        <div className="mb-2.5 flex flex-wrap items-center justify-between gap-2">
          <h3 className="flex items-center gap-1.5 text-sm font-semibold text-slate-900">
            <FileSearch className="h-4 w-4 text-slate-400" aria-hidden="true" />
            Line items
          </h3>
          {extraction.line_items_confidence !== null &&
          extraction.line_items_confidence !== undefined ? (
            <span className="text-xs text-slate-500">
              Confidence {formatConfidence(extraction.line_items_confidence)}
              {extraction.line_items_source ? ` · ${prettyLabel(extraction.line_items_source)}` : ""}
            </span>
          ) : null}
        </div>
        {lines.length === 0 ? (
          <p className="rounded-xl border border-dashed border-slate-200 px-4 py-4 text-sm text-slate-500">
            No line items were extracted from this document.
          </p>
        ) : (
          <div className="overflow-x-auto rounded-xl border border-slate-200">
            <table className="w-full min-w-[520px] text-left text-sm">
              <thead className="bg-slate-50 text-[11px] uppercase tracking-wide text-slate-500">
                <tr>
                  <th className="px-3.5 py-2.5 font-semibold">#</th>
                  <th className="px-3.5 py-2.5 font-semibold">Description</th>
                  <th className="px-3.5 py-2.5 text-right font-semibold">Qty</th>
                  <th className="px-3.5 py-2.5 text-right font-semibold">Unit price</th>
                  <th className="px-3.5 py-2.5 text-right font-semibold">Total</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {lines.map((line, index) => (
                  <tr key={`${index}-${line.description ?? "line"}`} className="text-slate-700">
                    <td className="px-3.5 py-2.5 text-xs text-slate-400">{index + 1}</td>
                    <td className="px-3.5 py-2.5">
                      <span className="font-medium text-slate-900">
                        {line.description || "Unlabelled item"}
                      </span>
                      <span className="mt-0.5 block text-[11px] text-slate-400">
                        {prettyLabel(line.source)}
                        {line.confidence !== null ? ` · ${formatConfidence(line.confidence)}` : ""}
                      </span>
                    </td>
                    <td className="px-3.5 py-2.5 text-right tabular-nums">
                      {formatNumber(line.quantity, 4)}
                    </td>
                    <td className="px-3.5 py-2.5 text-right tabular-nums">
                      {formatMoney(line.unit_price, currencyValue)}
                    </td>
                    <td className="px-3.5 py-2.5 text-right font-semibold tabular-nums text-slate-900">
                      {formatMoney(line.total, currencyValue)}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      {warnings.length > 0 || extraction.raw_text ? (
        <div className="space-y-2 border-t border-slate-100 px-4 py-4 sm:px-5">
          {warnings.length > 0 ? (
            <div className="rounded-xl border border-amber-200 bg-amber-50/60 p-3">
              <p className="text-xs font-semibold uppercase tracking-wide text-amber-800">
                Extraction warnings
              </p>
              <ul className="mt-1.5 list-disc space-y-1 pl-4 text-xs text-amber-800">
                {warnings.map((warning) => (
                  <li key={warning}>{warning}</li>
                ))}
              </ul>
            </div>
          ) : null}
          {extraction.raw_text ? (
            <details className="rounded-xl border border-slate-200 bg-slate-50/60 px-3.5 py-2.5">
              <summary className="cursor-pointer select-none text-xs font-semibold text-slate-600">
                Raw extracted text
              </summary>
              <pre className="mt-2 max-h-64 overflow-auto whitespace-pre-wrap break-words font-mono text-[11px] leading-relaxed text-slate-600">
                {extraction.raw_text}
              </pre>
            </details>
          ) : null}
        </div>
      ) : null}
    </Card>
  );
}
