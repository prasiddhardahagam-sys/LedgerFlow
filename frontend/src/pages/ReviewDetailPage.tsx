import { useQuery, useQueryClient } from "@tanstack/react-query";
import {
  AlertTriangle,
  ArrowLeft,
  CheckCircle2,
  Info,
  Plus,
  RefreshCw,
  Scale,
  Trash2,
  XCircle,
} from "lucide-react";
import { useRef, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";

import { FindingsList } from "../components/FindingsList";
import { PdfViewer } from "../components/PdfViewer";
import { InvoiceStatusBadge, Pill } from "../components/badges";
import {
  Button,
  Card,
  EmptyState,
  ErrorState,
  InlineNotice,
  LoadingState,
  PageHeader,
  SectionTitle,
  buttonClass,
  cx,
} from "../components/ui";
import { formatDate, formatMoney } from "../lib/format";
import {
  blockingFeedback,
  buildCorrections,
  buildDraft,
} from "../lib/review";
import type {
  BlockingFeedback,
  LineItemDraft,
  ReviewFormDraft,
} from "../lib/review";
import {
  errorMessage,
  getInvoice,
  submitReview,
} from "../services/api";
import type { InvoiceDetail, ReviewDecisionValue } from "../types/api";

type TextFieldKey =
  | "vendor_name"
  | "vendor_tax_id"
  | "invoice_number"
  | "invoice_date"
  | "due_date"
  | "po_number"
  | "currency"
  | "subtotal"
  | "tax_amount"
  | "total_amount";

const EDITABLE_FIELDS: Array<{
  key: TextFieldKey;
  label: string;
  type?: "text" | "date";
  inputMode?: "text" | "decimal";
  placeholder?: string;
  hint?: string;
}> = [
  {
    key: "vendor_name",
    label: "Vendor name",
    placeholder: "Registered supplier name",
    hint: "Used for vendor matching when tax ID is absent or conflicts.",
  },
  { key: "vendor_tax_id", label: "Vendor tax ID", placeholder: "e.g. 27ABCDE1234F1Z5" },
  { key: "invoice_number", label: "Invoice number", placeholder: "e.g. INV-2048" },
  { key: "invoice_date", label: "Invoice date", type: "date" },
  { key: "due_date", label: "Due date", type: "date" },
  { key: "po_number", label: "PO number", placeholder: "e.g. PO-2026-014" },
  { key: "currency", label: "Currency", placeholder: "INR" },
  {
    key: "subtotal",
    label: "Subtotal",
    inputMode: "decimal",
    placeholder: "0.00",
    hint: "Amounts must reconcile with line items and the PO.",
  },
  { key: "tax_amount", label: "Tax amount", inputMode: "decimal", placeholder: "0.00" },
  { key: "total_amount", label: "Total amount", inputMode: "decimal", placeholder: "0.00" },
];

const INPUT_CLASS =
  "w-full rounded-xl border border-slate-200 bg-white px-3.5 py-2.5 text-sm text-slate-900 shadow-sm transition placeholder:text-slate-400 focus:border-indigo-400 focus:outline-none focus:ring-2 focus:ring-indigo-100";

function loadReviewerName(): string {
  try {
    return window.localStorage.getItem("ledgerflow.reviewer") ?? "";
  } catch {
    return "";
  }
}

function saveReviewerName(value: string) {
  try {
    window.localStorage.setItem("ledgerflow.reviewer", value);
  } catch {
    // Storage can be unavailable in private browsing modes.
  }
}

function ReviewWorkspace({ invoice }: { invoice: InvoiceDetail }) {
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const reviewCounter = useRef(0);
  const [draft, setDraft] = useState<ReviewFormDraft>(() => buildDraft(invoice));
  const [decision, setDecision] = useState<ReviewDecisionValue>("APPROVED");
  const [reviewer, setReviewer] = useState(loadReviewerName);
  const [reason, setReason] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [blocking, setBlocking] = useState<BlockingFeedback | null>(null);

  const findings = invoice.latest_run?.findings ?? [];
  const hardRejectCount = findings.filter((finding) => finding.policy === "HARD_REJECT").length;
  const blockingCount = findings.filter((finding) => finding.policy === "REVIEW_BLOCKING").length;
  const overrideableCount = findings.filter(
    (finding) => finding.policy === "REVIEW_OVERRIDEABLE",
  ).length;
  const infoCount = findings.filter((finding) => finding.policy === "INFO").length;

  const updateField = (field: TextFieldKey, value: string) => {
    setDraft((previous) => ({ ...previous, [field]: value }));
  };

  const updateLine = (key: string, field: keyof Omit<LineItemDraft, "key">, value: string) => {
    setDraft((previous) => ({
      ...previous,
      line_items: previous.line_items.map((line) =>
        line.key === key ? { ...line, [field]: value } : line,
      ),
    }));
  };

  const addLine = () => {
    reviewCounter.current += 1;
    setDraft((previous) => ({
      ...previous,
      line_items: [
        ...previous.line_items,
        {
          key: `new-line-${reviewCounter.current}`,
          description: "",
          quantity: "",
          unit_price: "",
          total: "",
        },
      ],
    }));
  };

  const removeLine = (key: string) => {
    setDraft((previous) => ({
      ...previous,
      line_items: previous.line_items.filter((line) => line.key !== key),
    }));
  };

  const resetDraft = () => {
    setDraft(buildDraft(invoice));
    setError(null);
    setBlocking(null);
  };

  const handleSubmit = async () => {
    setError(null);
    setBlocking(null);
    const trimmedReviewer = reviewer.trim();
    const trimmedReason = reason.trim();
    if (!trimmedReviewer) {
      setError("Enter your name before recording a decision.");
      return;
    }
    if (!trimmedReason) {
      setError("Provide a reason for your decision. It is stored in the audit log.");
      return;
    }
    const built = buildCorrections(invoice, draft);
    if (built.error) {
      setError(built.error);
      return;
    }
    saveReviewerName(trimmedReviewer);
    setSubmitting(true);
    try {
      await submitReview(invoice.id, {
        reviewer_name: trimmedReviewer,
        decision,
        reason: trimmedReason,
        ...(built.corrections ? { corrections: built.corrections } : {}),
      });
      void queryClient.invalidateQueries({ queryKey: ["invoice", invoice.id] });
      void queryClient.invalidateQueries({ queryKey: ["invoices"] });
      void queryClient.invalidateQueries({ queryKey: ["review-queue"] });
      void queryClient.invalidateQueries({ queryKey: ["dashboard"] });
      void queryClient.invalidateQueries({ queryKey: ["purchase-orders"] });
      navigate(`/invoices/${invoice.id}`, { state: { reviewedDecision: decision } });
    } catch (caught) {
      setError(errorMessage(caught));
      setBlocking(blockingFeedback(caught));
    } finally {
      setSubmitting(false);
    }
  };

  const approvalCurrentlyBlocked = hardRejectCount > 0 || blockingCount > 0;

  return (
    <>
      <PageHeader
        eyebrow={`Manual review · Invoice #${invoice.id}`}
        title={invoice.vendor_name ?? invoice.original_filename}
        description={`${invoice.invoice_number ?? "No invoice number"} · ${invoice.original_filename} · ${formatMoney(
          invoice.total_amount,
          invoice.currency,
        )}`}
        actions={
          <Link to={`/invoices/${invoice.id}`} className={buttonClass("secondary")}>
            <ArrowLeft className="h-4 w-4" aria-hidden="true" />
            Invoice details
          </Link>
        }
      />

      <Card className="mb-6 overflow-hidden">
        <div className="flex flex-wrap items-center gap-2.5 border-b border-slate-100 px-5 py-4">
          <InvoiceStatusBadge status={invoice.status} />
          <Pill tone="amber">Manual review required</Pill>
          {invoice.purchase_order ? (
            <Pill tone="slate">PO {invoice.purchase_order.po_number}</Pill>
          ) : (
            <Pill tone="orange">No PO matched</Pill>
          )}
          <span className="ml-auto text-xs text-slate-500">
            Uploaded {formatDate(invoice.created_at)}
          </span>
        </div>
        <div className="grid grid-cols-2 gap-4 px-5 py-4 sm:grid-cols-4">
          <div>
            <p className="text-[10px] font-bold uppercase tracking-wide text-slate-400">Vendor</p>
            <p className="mt-1 truncate text-sm font-semibold text-slate-800">
              {invoice.vendor_name ?? "Unknown vendor"}
            </p>
          </div>
          <div>
            <p className="text-[10px] font-bold uppercase tracking-wide text-slate-400">
              Invoice total
            </p>
            <p className="mt-1 text-sm font-bold tabular-nums text-slate-900">
              {formatMoney(invoice.total_amount, invoice.currency)}
            </p>
          </div>
          <div>
            <p className="text-[10px] font-bold uppercase tracking-wide text-slate-400">
              Findings
            </p>
            <div className="mt-1 flex flex-wrap gap-1">
              {hardRejectCount > 0 ? <Pill tone="rose">{hardRejectCount} hard</Pill> : null}
              {blockingCount > 0 ? <Pill tone="orange">{blockingCount} blocking</Pill> : null}
              {overrideableCount > 0 ? <Pill tone="amber">{overrideableCount} overrideable</Pill> : null}
              {infoCount > 0 ? <Pill tone="sky">{infoCount} info</Pill> : null}
              {findings.length === 0 ? <Pill tone="slate">None</Pill> : null}
            </div>
          </div>
          <div>
            <p className="text-[10px] font-bold uppercase tracking-wide text-slate-400">
              Document
            </p>
            <p className="mt-1 truncate text-sm font-semibold text-slate-800">
              {invoice.document?.filename ?? "Not stored"}
            </p>
          </div>
        </div>
      </Card>

      {approvalCurrentlyBlocked ? (
        <InlineNotice tone="warning" title="Automated approval is blocked" className="mb-6">
          Hard-reject or review-blocking findings are present. You can reject, or correct the
          extracted fields below and resubmit so the rules are re-evaluated before approval.
        </InlineNotice>
      ) : overrideableCount > 0 ? (
        <InlineNotice tone="info" title="This invoice needs a documented judgment" className="mb-6">
          No blocking findings remain. Approving will record the {overrideableCount} overrideable
          finding{overrideableCount === 1 ? "" : "s"} and your reason in the audit trail.
        </InlineNotice>
      ) : null}

      <div className="grid grid-cols-1 gap-6 xl:grid-cols-[minmax(0,1.15fr)_minmax(360px,0.85fr)]">
        <div className="order-2 space-y-6 xl:order-1">
          <Card className="overflow-hidden">
            <div className="flex items-center justify-between gap-3 border-b border-slate-100 px-5 py-4">
              <SectionTitle
                icon={<Scale className="h-4 w-4" aria-hidden="true" />}
                title="Why this invoice needs review"
                description="Findings from the latest completed automated evaluation."
              />
              <span className="rounded-full bg-slate-100 px-2.5 py-1 text-[11px] font-bold text-slate-600">
                {findings.length}
              </span>
            </div>
            <div className="p-4 sm:p-5">
              <FindingsList
                findings={findings}
                emptyMessage="No findings are attached to the latest run."
              />
            </div>
          </Card>

          <Card className="overflow-hidden">
            <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-100 px-5 py-4">
              <SectionTitle
                icon={<RefreshCw className="h-4 w-4" aria-hidden="true" />}
                title="Correct extracted fields"
                description="Change only what differs from the source invoice. Corrections are logged and re-evaluated."
              />
              <button
                type="button"
                onClick={resetDraft}
                disabled={submitting}
                className="text-xs font-semibold text-slate-500 hover:text-indigo-700 disabled:opacity-50"
              >
                Reset to current values
              </button>
            </div>
            <div className="p-4 sm:p-5">
              <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
                {EDITABLE_FIELDS.map((field) => (
                  <div key={field.key}>
                    <label
                      htmlFor={`review-${field.key}`}
                      className="mb-1.5 block text-xs font-semibold text-slate-700"
                    >
                      {field.label}
                    </label>
                    <input
                      id={`review-${field.key}`}
                      type={field.type ?? "text"}
                      inputMode={field.inputMode}
                      value={draft[field.key]}
                      onChange={(event) => updateField(field.key, event.target.value)}
                      placeholder={field.placeholder}
                      className={INPUT_CLASS}
                      disabled={submitting}
                    />
                    {field.hint ? (
                      <p className="mt-1 text-[11px] text-slate-400">{field.hint}</p>
                    ) : null}
                  </div>
                ))}
              </div>

              <div className="mt-6 border-t border-slate-100 pt-5">
                <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
                  <div>
                    <h3 className="text-sm font-semibold text-slate-900">Line items</h3>
                    <p className="mt-0.5 text-xs text-slate-500">
                      Editing any line replaces the invoice line set during re-evaluation.
                    </p>
                  </div>
                  <button
                    type="button"
                    onClick={addLine}
                    disabled={submitting}
                    className={buttonClass("secondary", "px-3 py-2 text-xs")}
                  >
                    <Plus className="h-3.5 w-3.5" aria-hidden="true" />
                    Add line
                  </button>
                </div>

                {draft.line_items.length === 0 ? (
                  <p className="rounded-xl border border-dashed border-slate-200 px-4 py-5 text-sm text-slate-500">
                    No line items are recorded. Add a line if the invoice requires one for
                    reconciliation.
                  </p>
                ) : (
                  <div className="space-y-2">
                    {draft.line_items.map((line, index) => (
                      <div
                        key={line.key}
                        className="rounded-xl border border-slate-200 bg-slate-50/50 p-3"
                      >
                        <div className="mb-2 flex items-center justify-between">
                          <span className="text-[11px] font-bold uppercase tracking-wide text-slate-400">
                            Line {index + 1}
                          </span>
                          <button
                            type="button"
                            onClick={() => removeLine(line.key)}
                            disabled={submitting}
                            className="inline-flex items-center gap-1 rounded-lg px-2 py-1 text-[11px] font-semibold text-slate-400 hover:bg-rose-50 hover:text-rose-600 disabled:opacity-50"
                            aria-label={`Remove line ${index + 1}`}
                          >
                            <Trash2 className="h-3 w-3" aria-hidden="true" />
                            Remove
                          </button>
                        </div>
                        <div className="grid grid-cols-2 gap-2 sm:grid-cols-12">
                          <div className="col-span-2 sm:col-span-5">
                            <label
                              htmlFor={`line-${line.key}-description`}
                              className="mb-1 block text-[10px] font-semibold uppercase tracking-wide text-slate-400"
                            >
                              Description
                            </label>
                            <input
                              id={`line-${line.key}-description`}
                              value={line.description}
                              onChange={(event) =>
                                updateLine(line.key, "description", event.target.value)
                              }
                              placeholder="Item description"
                              className={cx(INPUT_CLASS, "px-2.5 py-1.5 text-xs")}
                              disabled={submitting}
                            />
                          </div>
                          <div className="sm:col-span-2">
                            <label
                              htmlFor={`line-${line.key}-quantity`}
                              className="mb-1 block text-[10px] font-semibold uppercase tracking-wide text-slate-400"
                            >
                              Qty
                            </label>
                            <input
                              id={`line-${line.key}-quantity`}
                              inputMode="decimal"
                              value={line.quantity}
                              onChange={(event) =>
                                updateLine(line.key, "quantity", event.target.value)
                              }
                              className={cx(INPUT_CLASS, "px-2.5 py-1.5 text-right text-xs tabular-nums")}
                              disabled={submitting}
                            />
                          </div>
                          <div className="sm:col-span-2">
                            <label
                              htmlFor={`line-${line.key}-unit-price`}
                              className="mb-1 block text-[10px] font-semibold uppercase tracking-wide text-slate-400"
                            >
                              Unit price
                            </label>
                            <input
                              id={`line-${line.key}-unit-price`}
                              inputMode="decimal"
                              value={line.unit_price}
                              onChange={(event) =>
                                updateLine(line.key, "unit_price", event.target.value)
                              }
                              className={cx(INPUT_CLASS, "px-2.5 py-1.5 text-right text-xs tabular-nums")}
                              disabled={submitting}
                            />
                          </div>
                          <div className="sm:col-span-3">
                            <label
                              htmlFor={`line-${line.key}-total`}
                              className="mb-1 block text-[10px] font-semibold uppercase tracking-wide text-slate-400"
                            >
                              Line total
                            </label>
                            <input
                              id={`line-${line.key}-total`}
                              inputMode="decimal"
                              value={line.total}
                              onChange={(event) =>
                                updateLine(line.key, "total", event.target.value)
                              }
                              className={cx(INPUT_CLASS, "px-2.5 py-1.5 text-right text-xs tabular-nums")}
                              disabled={submitting}
                            />
                          </div>
                        </div>
                      </div>
                    ))}
                  </div>
                )}
              </div>
            </div>
          </Card>

          <Card className="overflow-hidden">
            <div className="border-b border-slate-100 px-5 py-4">
              <SectionTitle
                icon={<CheckCircle2 className="h-4 w-4" aria-hidden="true" />}
                title="Record your decision"
                description="Your identity, reason, corrections, and the re-evaluation are all stored in the audit trail."
              />
            </div>
            <div className="space-y-5 p-4 sm:p-5">
              <div>
                <label
                  htmlFor="review-reviewer"
                  className="mb-1.5 block text-xs font-semibold text-slate-700"
                >
                  Reviewer name
                </label>
                <input
                  id="review-reviewer"
                  value={reviewer}
                  onChange={(event) => setReviewer(event.target.value)}
                  placeholder="e.g. Priya Sharma"
                  className={INPUT_CLASS}
                  disabled={submitting}
                  autoComplete="name"
                />
              </div>

              <div>
                <p className="mb-2 text-xs font-semibold text-slate-700">Decision</p>
                <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                  <button
                    type="button"
                    aria-pressed={decision === "APPROVED"}
                    onClick={() => setDecision("APPROVED")}
                    disabled={submitting}
                    className={cx(
                      "flex items-start gap-3 rounded-xl border p-3.5 text-left transition focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-indigo-500 focus-visible:ring-offset-2",
                      decision === "APPROVED"
                        ? "border-emerald-400 bg-emerald-50 ring-2 ring-emerald-100"
                        : "border-slate-200 bg-white hover:border-emerald-200 hover:bg-emerald-50/30",
                    )}
                  >
                    <CheckCircle2
                      className={cx(
                        "mt-0.5 h-5 w-5 shrink-0",
                        decision === "APPROVED" ? "text-emerald-600" : "text-slate-400",
                      )}
                      aria-hidden="true"
                    />
                    <span>
                      <span className="block text-sm font-semibold text-slate-900">
                        Approve
                      </span>
                      <span className="mt-0.5 block text-[11px] leading-relaxed text-slate-500">
                        Allows payment if no hard or blocking findings remain, and consumes the PO
                        balance.
                      </span>
                    </span>
                  </button>
                  <button
                    type="button"
                    aria-pressed={decision === "REJECTED"}
                    onClick={() => setDecision("REJECTED")}
                    disabled={submitting}
                    className={cx(
                      "flex items-start gap-3 rounded-xl border p-3.5 text-left transition focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-indigo-500 focus-visible:ring-offset-2",
                      decision === "REJECTED"
                        ? "border-rose-400 bg-rose-50 ring-2 ring-rose-100"
                        : "border-slate-200 bg-white hover:border-rose-200 hover:bg-rose-50/30",
                    )}
                  >
                    <XCircle
                      className={cx(
                        "mt-0.5 h-5 w-5 shrink-0",
                        decision === "REJECTED" ? "text-rose-600" : "text-slate-400",
                      )}
                      aria-hidden="true"
                    />
                    <span>
                      <span className="block text-sm font-semibold text-slate-900">
                        Reject
                      </span>
                      <span className="mt-0.5 block text-[11px] leading-relaxed text-slate-500">
                        Closes the review without consuming any PO balance. The invoice is not
                        payable.
                      </span>
                    </span>
                  </button>
                </div>
              </div>

              <div>
                <label
                  htmlFor="review-reason"
                  className="mb-1.5 block text-xs font-semibold text-slate-700"
                >
                  Decision reason
                </label>
                <textarea
                  id="review-reason"
                  value={reason}
                  onChange={(event) => setReason(event.target.value)}
                  rows={4}
                  placeholder={
                    decision === "APPROVED"
                      ? "Explain what you verified and why this invoice should be paid…"
                      : "Explain why this invoice is being rejected…"
                  }
                  className={cx(INPUT_CLASS, "resize-y leading-relaxed")}
                  disabled={submitting}
                />
                <p className="mt-1.5 text-[11px] text-slate-400">
                  Required. Stored with your decision in the audit log.
                </p>
              </div>

              {error ? (
                <div className="rounded-xl border border-rose-200 bg-rose-50 p-4 text-sm text-rose-800">
                  <div className="flex items-start gap-2">
                    <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-rose-600" aria-hidden="true" />
                    <div>
                      <p className="font-semibold">{blocking?.title ?? "Could not record review"}</p>
                      <p className="mt-0.5 leading-relaxed">{error}</p>
                      {blocking ? (
                        <ul className="mt-2 list-disc space-y-1 pl-4 text-xs leading-relaxed">
                          {blocking.messages.map((message) => (
                            <li key={message}>{message}</li>
                          ))}
                        </ul>
                      ) : null}
                    </div>
                  </div>
                </div>
              ) : null}

              <div className="flex flex-wrap items-center justify-between gap-3 border-t border-slate-100 pt-4">
                <p className="flex items-start gap-1.5 text-[11px] leading-relaxed text-slate-400 sm:max-w-[60%]">
                  <Info className="mt-0.5 h-3.5 w-3.5 shrink-0" aria-hidden="true" />
                  Only changed fields are sent as corrections. Approval will be re-evaluated
                  against live vendor, PO, duplicate, and balance state.
                </p>
                <Button
                  onClick={() => void handleSubmit()}
                  loading={submitting}
                  variant={decision === "APPROVED" ? "success" : "danger"}
                >
                  {submitting
                    ? "Recording decision…"
                    : decision === "APPROVED"
                      ? "Approve invoice"
                      : "Reject invoice"}
                </Button>
              </div>
            </div>
          </Card>
        </div>

        <aside className="order-1 space-y-6 self-start xl:order-2 xl:sticky xl:top-6">
          {invoice.document ? (
            <PdfViewer
              invoiceId={invoice.id}
              filename={invoice.document.filename}
              heightClass="h-[620px]"
            />
          ) : (
            <Card className="p-5">
              <EmptyState
                title="Original PDF unavailable"
                description="This invoice has no stored document to inspect."
              />
            </Card>
          )}

          <Card className="border-indigo-100 bg-indigo-50/40 p-5">
            <div className="flex items-center gap-2 text-indigo-700">
              <Info className="h-4 w-4" aria-hidden="true" />
              <h2 className="text-sm font-semibold">Tips for a clean review</h2>
            </div>
            <ul className="mt-3 space-y-2 text-xs leading-relaxed text-indigo-900/80">
              <li className="flex gap-2">
                <span className="mt-1.5 h-1.5 w-1.5 shrink-0 rounded-full bg-indigo-400" />
                Compare vendor tax ID and PO reference characters carefully against the PDF.
              </li>
              <li className="flex gap-2">
                <span className="mt-1.5 h-1.5 w-1.5 shrink-0 rounded-full bg-indigo-400" />
                Fixing a blocking finding lets the normal rule engine approve the invoice without
                an override.
              </li>
              <li className="flex gap-2">
                <span className="mt-1.5 h-1.5 w-1.5 shrink-0 rounded-full bg-indigo-400" />
                Overrideable findings such as a close vendor name match can be approved with a
                reason.
              </li>
              <li className="flex gap-2">
                <span className="mt-1.5 h-1.5 w-1.5 shrink-0 rounded-full bg-indigo-400" />
                Hard-reject findings never allow approval, even with corrections.
              </li>
            </ul>
          </Card>
        </aside>
      </div>
    </>
  );
}

export function ReviewDetailPage() {
  const params = useParams<{ invoiceId: string }>();
  const invoiceId = Number(params.invoiceId);
  const validId = Number.isInteger(invoiceId) && invoiceId > 0;

  const invoiceQuery = useQuery({
    queryKey: ["invoice", invoiceId],
    queryFn: () => getInvoice(invoiceId),
    enabled: validId,
  });

  if (!validId) {
    return (
      <ErrorState
        title="Invalid invoice reference"
        message="The invoice identifier in the address is not valid."
      />
    );
  }
  if (invoiceQuery.isLoading) return <LoadingState label="Loading invoice for review…" />;
  if (invoiceQuery.isError || !invoiceQuery.data) {
    return (
      <ErrorState
        title="Invoice unavailable"
        message={errorMessage(invoiceQuery.error)}
        onRetry={() => void invoiceQuery.refetch()}
      />
    );
  }

  const invoice = invoiceQuery.data;
  if (invoice.status !== "NEEDS_REVIEW") {
    return (
      <div className="page-enter">
        <Link
          to={`/invoices/${invoice.id}`}
          className="mb-4 inline-flex items-center gap-1.5 text-xs font-semibold text-slate-500 transition hover:text-indigo-600"
        >
          <ArrowLeft className="h-3.5 w-3.5" aria-hidden="true" />
          Back to invoice
        </Link>
        <Card>
          <EmptyState
            title="This invoice is not awaiting review"
            description={`Invoice #${invoice.id} is currently ${
              invoice.status === "APPROVED"
                ? "approved"
                : invoice.status === "REJECTED"
                  ? "rejected"
                  : invoice.status.toLowerCase()
            }. Only invoices in the review queue can be manually reviewed.`}
            action={
              <Link to={`/invoices/${invoice.id}`} className={buttonClass("primary")}>
                View invoice details
              </Link>
            }
          />
        </Card>
      </div>
    );
  }

  return (
    <div className="page-enter">
      <ReviewWorkspace key={`${invoice.id}-${invoice.updated_at}`} invoice={invoice} />
    </div>
  );
}
