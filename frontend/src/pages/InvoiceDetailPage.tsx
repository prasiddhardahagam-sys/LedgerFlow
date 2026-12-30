import { useQuery, useQueryClient } from "@tanstack/react-query";
import {
  ArrowLeft,
  ArrowRight,
  CheckCircle2,
  Clock3,
  ExternalLink,
  FileText,
  History,
  ReceiptText,
  RefreshCw,
  ShieldAlert,
  UserCheck,
} from "lucide-react";
import type { ReactNode } from "react";
import { Link, useParams } from "react-router-dom";

import { DecisionPanel, ReconciliationPanel } from "../components/DecisionPanel";
import { ExtractedDataPanel } from "../components/ExtractedDataPanel";
import { FindingsList } from "../components/FindingsList";
import { PdfViewer } from "../components/PdfViewer";
import {
  DecisionBadge,
  InvoiceStatusBadge,
  Pill,
  PurchaseOrderStatusBadge,
  RunStatusBadge,
} from "../components/badges";
import {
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
import {
  clampPercent,
  formatDate,
  formatDateTime,
  formatMoney,
  formatNumber,
  formatRelativeTime,
} from "../lib/format";
import { prettyLabel } from "../lib/labels";
import { documentUrl, errorMessage, getInvoice } from "../services/api";

function MetaField({
  label,
  children,
  mono = false,
}: {
  label: string;
  children: ReactNode;
  mono?: boolean;
}) {
  return (
    <div className="min-w-0">
      <dt className="text-[10px] font-bold uppercase tracking-[0.12em] text-slate-400">{label}</dt>
      <dd
        className={cx(
          "mt-1 break-words text-sm font-semibold text-slate-800",
          mono && "font-mono text-[13px]",
        )}
      >
        {children}
      </dd>
    </div>
  );
}

export function InvoiceDetailPage() {
  const params = useParams<{ invoiceId: string }>();
  const invoiceId = Number(params.invoiceId);
  const validId = Number.isInteger(invoiceId) && invoiceId > 0;
  const queryClient = useQueryClient();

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
  if (invoiceQuery.isLoading) return <LoadingState label="Loading invoice details…" />;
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
  const latestRun = invoice.latest_run;
  const purchaseOrder = invoice.purchase_order;
  const needsReview = invoice.status === "NEEDS_REVIEW";
  const reviews = [...invoice.review_decisions].reverse();
  const history = [...invoice.processing_history].reverse();

  const poTotal = Number(purchaseOrder?.total_amount ?? 0);
  const poConsumed = Number(purchaseOrder?.consumed_amount ?? 0);
  const poRemaining = Number(purchaseOrder?.remaining_amount ?? 0);
  const consumedPct =
    poTotal > 0 ? clampPercent((poConsumed / poTotal) * 100) : 0;
  const overCommitted = poTotal > 0 && poRemaining < 0;
  const heavilyUsed = poTotal > 0 && consumedPct >= 90 && !overCommitted;
  const poCurrency = purchaseOrder?.currency ?? invoice.currency ?? "INR";

  const refresh = () => {
    void queryClient.invalidateQueries({ queryKey: ["invoice", invoiceId] });
  };

  return (
    <div className="page-enter">
      <Link
        to="/invoices"
        className="mb-4 inline-flex items-center gap-1.5 text-xs font-semibold text-slate-500 transition hover:text-indigo-600"
      >
        <ArrowLeft className="h-3.5 w-3.5" aria-hidden="true" />
        Back to invoices
      </Link>

      <PageHeader
        eyebrow={`Invoice record · #${invoice.id}`}
        title={invoice.invoice_number ?? invoice.original_filename}
        description={`${invoice.original_filename} · uploaded ${formatDateTime(invoice.created_at)}`}
        actions={
          <>
            <button type="button" onClick={refresh} className={buttonClass("secondary")}>
              <RefreshCw
                className={cx("h-4 w-4", invoiceQuery.isFetching && "animate-spin")}
                aria-hidden="true"
              />
              Refresh
            </button>
            {latestRun ? (
              <Link to={`/runs/${latestRun.id}`} className={buttonClass("secondary")}>
                <History className="h-4 w-4" aria-hidden="true" />
                View live run
              </Link>
            ) : null}
            {invoice.document ? (
              <a
                href={documentUrl(invoice.id)}
                target="_blank"
                rel="noreferrer"
                className={buttonClass("secondary")}
              >
                <ExternalLink className="h-4 w-4" aria-hidden="true" />
                Open PDF
              </a>
            ) : null}
            {needsReview ? (
              <Link to={`/review/${invoice.id}`} className={buttonClass("primary")}>
                <ShieldAlert className="h-4 w-4" aria-hidden="true" />
                Review invoice
              </Link>
            ) : null}
          </>
        }
      />

      <Card className="mb-6 overflow-hidden">
        <div className="flex flex-wrap items-center gap-2.5 border-b border-slate-100 px-5 py-4">
          <InvoiceStatusBadge status={invoice.status} />
          {latestRun ? (
            <>
              <RunStatusBadge status={latestRun.status} />
              <DecisionBadge decision={latestRun.decision} />
              <Pill tone="slate">Run #{latestRun.id}</Pill>
              <Pill tone="slate">Attempt {latestRun.attempt}</Pill>
            </>
          ) : (
            <Pill tone="slate">Not processed yet</Pill>
          )}
          <span className="ml-auto text-xs text-slate-500">
            {invoice.decided_at
              ? `Decided ${formatRelativeTime(invoice.decided_at)}`
              : `Last updated ${formatRelativeTime(invoice.updated_at)}`}
          </span>
        </div>
        <dl className="grid grid-cols-2 gap-4 px-5 py-4 sm:grid-cols-4">
          <MetaField label="Vendor">
            <span className="block truncate">{invoice.vendor_name ?? "Unidentified"}</span>
            {invoice.vendor ? (
              <span className="mt-0.5 block text-[11px] font-medium text-slate-400">
                {prettyLabel(invoice.vendor.status)} · {invoice.vendor.tax_id ?? "No tax ID"}
              </span>
            ) : invoice.vendor_name_raw ? (
              <span className="mt-0.5 block text-[11px] font-medium text-amber-600">
                Not matched to master
              </span>
            ) : null}
          </MetaField>
          <MetaField label="Invoice total">
            <span className="block text-base font-bold tabular-nums">
              {formatMoney(invoice.total_amount, invoice.currency)}
            </span>
            <span className="mt-0.5 block text-[11px] font-medium text-slate-400">
              Subtotal {formatMoney(invoice.subtotal, invoice.currency)} · tax{" "}
              {formatMoney(invoice.tax_amount, invoice.currency)}
            </span>
          </MetaField>
          <MetaField label="Invoice date">
            <span className="block">{formatDate(invoice.invoice_date)}</span>
            <span className="mt-0.5 block text-[11px] font-medium text-slate-400">
              Due {formatDate(invoice.due_date)}
            </span>
          </MetaField>
          <MetaField label="Matched purchase order">
            {purchaseOrder ? (
              <>
                <span className="block">{purchaseOrder.po_number}</span>
                <span className="mt-0.5 block text-[11px] font-medium text-slate-400">
                  Remaining {formatMoney(poRemaining, poCurrency)}
                </span>
              </>
            ) : (
              <span className="block text-slate-400">Not matched</span>
            )}
          </MetaField>
        </dl>
      </Card>

      <div className="grid grid-cols-1 gap-6 xl:grid-cols-[minmax(0,1fr)_400px]">
        <div className="order-2 space-y-6 xl:order-1">
          <DecisionPanel
            decision={latestRun?.decision}
            reason={latestRun?.decision_reason}
            nextAction={latestRun?.next_action}
            explanation={latestRun?.explanation}
            findings={latestRun?.findings ?? []}
          />

          {latestRun?.status === "FAILED" ? (
            <InlineNotice tone="danger" title="Latest processing run failed">
              {latestRun.decision_reason ?? "The run could not complete."}{" "}
              {latestRun.next_action ? latestRun.next_action : null}
              <Link
                to={`/runs/${latestRun.id}`}
                className="ml-1 inline-flex items-center gap-0.5 font-semibold underline underline-offset-2"
              >
                Inspect run
                <ArrowRight className="h-3 w-3" aria-hidden="true" />
              </Link>
            </InlineNotice>
          ) : null}

          <Card className="overflow-hidden">
            <div className="flex items-center justify-between gap-3 border-b border-slate-100 px-5 py-4">
              <SectionTitle
                icon={<FileText className="h-4 w-4" aria-hidden="true" />}
                title="Invoice information"
                description="Persisted values after the latest extraction or manual correction."
              />
            </div>
            <dl className="grid grid-cols-1 gap-x-8 gap-y-4 p-4 sm:grid-cols-2 sm:p-5">
              <MetaField label="Vendor name">{invoice.vendor_name_raw ?? invoice.vendor_name ?? "—"}</MetaField>
              <MetaField label="Vendor tax ID">
                {invoice.vendor_tax_id_raw ?? invoice.vendor?.tax_id ?? "—"}
              </MetaField>
              <MetaField label="Invoice number">{invoice.invoice_number ?? "—"}</MetaField>
              <MetaField label="PO reference">{invoice.po_number_raw ?? invoice.po_number ?? "—"}</MetaField>
              <MetaField label="Invoice date">{formatDate(invoice.invoice_date)}</MetaField>
              <MetaField label="Due date">{formatDate(invoice.due_date)}</MetaField>
              <MetaField label="Currency">{invoice.currency ?? "—"}</MetaField>
              <MetaField label="Original filename">{invoice.original_filename}</MetaField>
              <MetaField label="Subtotal">
                {formatMoney(invoice.subtotal, invoice.currency)}
              </MetaField>
              <MetaField label="Tax amount">
                {formatMoney(invoice.tax_amount, invoice.currency)}
              </MetaField>
              <MetaField label="Total amount">
                <span className="text-base font-bold">
                  {formatMoney(invoice.total_amount, invoice.currency)}
                </span>
              </MetaField>
              <MetaField label="File fingerprint" mono>
                <span className="block truncate" title={invoice.content_sha256}>
                  {invoice.content_sha256.slice(0, 24)}…
                </span>
              </MetaField>
            </dl>
          </Card>

          <Card className="overflow-hidden">
            <div className="flex items-center justify-between gap-3 border-b border-slate-100 px-5 py-4">
              <SectionTitle
                icon={<ReceiptText className="h-4 w-4" aria-hidden="true" />}
                title="Line items"
                description="Invoice lines used for matching and reconciliation."
              />
              <span className="rounded-full bg-slate-100 px-2.5 py-1 text-[11px] font-bold text-slate-600">
                {invoice.line_items.length}
              </span>
            </div>
            {invoice.line_items.length === 0 ? (
              <p className="px-5 py-6 text-sm text-slate-500">
                No line items have been persisted for this invoice.
              </p>
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full min-w-[620px] text-left text-sm">
                  <thead className="bg-slate-50 text-[10px] uppercase tracking-[0.12em] text-slate-500">
                    <tr>
                      <th className="px-5 py-3 font-bold">#</th>
                      <th className="px-4 py-3 font-bold">Description</th>
                      <th className="px-4 py-3 text-right font-bold">Qty</th>
                      <th className="px-4 py-3 text-right font-bold">Unit price</th>
                      <th className="px-5 py-3 text-right font-bold">Total</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100">
                    {invoice.line_items.map((line) => (
                      <tr key={line.id} className="text-slate-700">
                        <td className="px-5 py-3 text-xs text-slate-400">{line.line_number}</td>
                        <td className="px-4 py-3 font-medium text-slate-900">
                          {line.description || "Unlabelled item"}
                        </td>
                        <td className="px-4 py-3 text-right tabular-nums">
                          {formatNumber(line.quantity, 4)}
                        </td>
                        <td className="px-4 py-3 text-right tabular-nums">
                          {formatMoney(line.unit_price, invoice.currency)}
                        </td>
                        <td className="px-5 py-3 text-right font-semibold tabular-nums text-slate-900">
                          {formatMoney(line.total_amount, invoice.currency)}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </Card>

          {latestRun ? (
            <ReconciliationPanel
              data={latestRun.reconciliation_data}
              currency={invoice.currency}
            />
          ) : null}

          <Card className="overflow-hidden">
            <div className="flex items-center justify-between gap-3 border-b border-slate-100 px-5 py-4">
              <SectionTitle
                icon={<ShieldAlert className="h-4 w-4" aria-hidden="true" />}
                title="Latest findings"
                description={
                  latestRun
                    ? `From run #${latestRun.id} · ${latestRun.findings.length} finding${latestRun.findings.length === 1 ? "" : "s"}`
                    : "No processing run yet"
                }
              />
            </div>
            <div className="p-4 sm:p-5">
              {latestRun ? (
                <FindingsList findings={latestRun.findings} />
              ) : (
                <EmptyState
                  title="No findings to display"
                  description="Process this invoice to generate findings."
                />
              )}
            </div>
          </Card>

          {latestRun?.extraction_data ? (
            <ExtractedDataPanel
              extraction={latestRun.extraction_data}
              currency={invoice.currency}
              title="Extraction snapshot"
            />
          ) : null}

          <Card className="overflow-hidden">
            <div className="flex items-center justify-between gap-3 border-b border-slate-100 px-5 py-4">
              <SectionTitle
                icon={<History className="h-4 w-4" aria-hidden="true" />}
                title="Processing history"
                description="All runs for this invoice, including retries."
              />
            </div>
            {history.length === 0 ? (
              <p className="px-5 py-6 text-sm text-slate-500">No processing runs recorded.</p>
            ) : (
              <ol className="divide-y divide-slate-100">
                {history.map((run) => (
                  <li key={run.id} className="flex flex-wrap items-center gap-3 px-5 py-3.5">
                    <div className="min-w-0 flex-1">
                      <div className="flex flex-wrap items-center gap-2">
                        <Link
                          to={`/runs/${run.id}`}
                          className="text-sm font-semibold text-slate-900 hover:text-indigo-700"
                        >
                          Run #{run.id}
                        </Link>
                        <Pill tone="slate">Attempt {run.attempt}</Pill>
                        <Pill tone="slate">{prettyLabel(run.trigger)}</Pill>
                        <RunStatusBadge status={run.status} />
                      </div>
                      <p className="mt-1 text-xs text-slate-500">
                        {run.decision_reason ?? "No decision reason recorded."}
                      </p>
                      <p className="mt-1 text-[11px] text-slate-400">
                        Created {formatDateTime(run.created_at)}
                        {run.completed_at ? ` · finished ${formatDateTime(run.completed_at)}` : ""}
                      </p>
                    </div>
                    <div className="flex items-center gap-2">
                      {run.decision ? <DecisionBadge decision={run.decision} /> : null}
                      <Link
                        to={`/runs/${run.id}`}
                        className="inline-flex h-8 w-8 items-center justify-center rounded-lg text-slate-400 hover:bg-indigo-50 hover:text-indigo-600"
                        aria-label={`View run ${run.id}`}
                      >
                        <ArrowRight className="h-4 w-4" aria-hidden="true" />
                      </Link>
                    </div>
                  </li>
                ))}
              </ol>
            )}
          </Card>
        </div>

        <aside className="order-1 space-y-6 self-start xl:order-2 xl:sticky xl:top-6">
          {invoice.document ? (
            <PdfViewer invoiceId={invoice.id} filename={invoice.document.filename} heightClass="h-[420px]" />
          ) : (
            <Card className="p-5">
              <p className="text-sm text-slate-500">Original document is not available.</p>
            </Card>
          )}

          <Card className="overflow-hidden">
            <div className="flex items-center justify-between gap-2 border-b border-slate-100 px-5 py-4">
              <SectionTitle
                icon={<ReceiptText className="h-4 w-4" aria-hidden="true" />}
                title="Matched purchase order"
              />
              {purchaseOrder ? <PurchaseOrderStatusBadge status={purchaseOrder.status} /> : null}
            </div>
            {purchaseOrder ? (
              <div className="p-4 sm:p-5">
                <div className="flex items-start justify-between gap-3">
                  <div>
                    <p className="text-lg font-bold text-slate-950">{purchaseOrder.po_number}</p>
                    <p className="mt-0.5 text-xs text-slate-500">
                      {purchaseOrder.vendor_name ?? "Unknown vendor"} · {poCurrency}
                    </p>
                  </div>
                  <p className="text-right text-sm font-bold tabular-nums text-slate-900">
                    {formatMoney(purchaseOrder.total_amount, poCurrency)}
                  </p>
                </div>

                <div className="mt-4">
                  <div className="mb-1.5 flex items-center justify-between text-[11px] font-medium text-slate-500">
                    <span>Consumed {formatMoney(poConsumed, poCurrency)}</span>
                    <span
                      className={cx(
                        "font-semibold",
                        overCommitted
                          ? "text-rose-600"
                          : heavilyUsed
                            ? "text-amber-600"
                            : "text-emerald-600",
                      )}
                    >
                      {overCommitted ? "Over committed" : `${formatMoney(poRemaining, poCurrency)} remaining`}
                    </span>
                  </div>
                  <div className="h-2 overflow-hidden rounded-full bg-slate-100">
                    <div
                      className={cx(
                        "h-full rounded-full transition-all",
                        overCommitted
                          ? "bg-rose-500"
                          : heavilyUsed
                            ? "bg-amber-400"
                            : "bg-emerald-500",
                      )}
                      style={{ width: `${consumedPct}%` }}
                    />
                  </div>
                  <p className="mt-1.5 text-right text-[11px] text-slate-400">
                    {consumedPct.toFixed(0)}% consumed · tolerance{" "}
                    {formatNumber(purchaseOrder.tolerance_percentage, 2)}%
                  </p>
                </div>

                {invoice.consumption ? (
                  <div className="mt-3 flex items-center gap-2 rounded-xl border border-emerald-200 bg-emerald-50/60 px-3 py-2.5 text-xs text-emerald-800">
                    <CheckCircle2 className="h-4 w-4 shrink-0" aria-hidden="true" />
                    <span>
                      This invoice consumed{" "}
                      <strong>{formatMoney(invoice.consumption.amount, poCurrency)}</strong> on{" "}
                      {formatDate(invoice.consumption.created_at)} via{" "}
                      {prettyLabel(invoice.consumption.source)}.
                    </span>
                  </div>
                ) : null}

                <div className="mt-4">
                  <h3 className="mb-2 text-[11px] font-bold uppercase tracking-wide text-slate-400">
                    PO line items
                  </h3>
                  <ul className="space-y-1.5">
                    {purchaseOrder.items.map((item) => (
                      <li
                        key={item.id}
                        className="rounded-lg border border-slate-100 bg-slate-50/60 px-3 py-2 text-xs"
                      >
                        <div className="flex items-start justify-between gap-2">
                          <span className="font-medium text-slate-700">{item.description}</span>
                          <span className="shrink-0 font-semibold tabular-nums text-slate-800">
                            {formatMoney(item.total_amount, poCurrency)}
                          </span>
                        </div>
                        <p className="mt-0.5 text-[11px] text-slate-400">
                          Qty {formatNumber(item.quantity, 4)} × {formatMoney(item.unit_price, poCurrency)}
                        </p>
                      </li>
                    ))}
                  </ul>
                </div>

                <Link
                  to="/purchase-orders"
                  className="mt-4 inline-flex items-center gap-1 text-xs font-semibold text-indigo-600 hover:text-indigo-700"
                >
                  Track all PO balances
                  <ArrowRight className="h-3.5 w-3.5" aria-hidden="true" />
                </Link>
              </div>
            ) : (
              <div className="p-4 sm:p-5">
                <p className="rounded-xl border border-dashed border-amber-200 bg-amber-50/50 px-4 py-4 text-sm text-amber-800">
                  No purchase order is associated with this invoice yet. If it is awaiting review,
                  add or correct the PO reference in the review form.
                </p>
                <Link
                  to="/purchase-orders"
                  className="mt-3 inline-flex items-center gap-1 text-xs font-semibold text-indigo-600 hover:text-indigo-700"
                >
                  View purchase orders
                  <ArrowRight className="h-3.5 w-3.5" aria-hidden="true" />
                </Link>
              </div>
            )}
          </Card>

          <Card className="overflow-hidden">
            <div className="flex items-center justify-between gap-2 border-b border-slate-100 px-5 py-4">
              <SectionTitle
                icon={<UserCheck className="h-4 w-4" aria-hidden="true" />}
                title="Review history"
                description="Manual decisions recorded on this invoice."
              />
            </div>
            {reviews.length === 0 ? (
              <div className="px-5 py-5 text-sm text-slate-500">
                <span className="flex items-center gap-2">
                  <Clock3 className="h-4 w-4 text-slate-400" aria-hidden="true" />
                  No manual review has been recorded.
                </span>
                {needsReview ? (
                  <Link
                    to={`/review/${invoice.id}`}
                    className={buttonClass("primary", "mt-3 w-full")}
                  >
                    Start review
                    <ArrowRight className="h-4 w-4" aria-hidden="true" />
                  </Link>
                ) : null}
              </div>
            ) : (
              <ul className="divide-y divide-slate-100">
                {reviews.map((review) => (
                  <li key={review.id} className="px-4 py-4 sm:px-5">
                    <div className="flex flex-wrap items-center gap-2">
                      <DecisionBadge decision={review.decision} />
                      <span className="text-xs font-semibold text-slate-700">
                        {review.reviewer_name}
                      </span>
                      <span className="ml-auto text-[11px] text-slate-400">
                        {formatRelativeTime(review.created_at)}
                      </span>
                    </div>
                    <p className="mt-2 text-xs leading-relaxed text-slate-600">{review.reason}</p>
                    {review.corrections ? (
                      <details className="mt-2 text-xs text-slate-500">
                        <summary className="cursor-pointer font-medium text-slate-500 hover:text-slate-700">
                          Corrections applied
                        </summary>
                        <pre className="mt-2 max-h-48 overflow-auto rounded-lg bg-slate-950/95 p-3 font-mono text-[11px] leading-relaxed text-slate-200">
                          {JSON.stringify(review.corrections, null, 2)}
                        </pre>
                      </details>
                    ) : null}
                  </li>
                ))}
              </ul>
            )}
          </Card>
        </aside>
      </div>
    </div>
  );
}
