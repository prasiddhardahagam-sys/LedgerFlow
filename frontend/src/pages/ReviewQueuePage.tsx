import { useQuery, useQueryClient } from "@tanstack/react-query";
import {
  ArrowRight,
  CheckCircle2,
  FileText,
  Info,
  RefreshCw,
  ShieldAlert,
  ShieldCheck,
  UploadCloud,
} from "lucide-react";
import { useMemo, useState } from "react";
import { Link } from "react-router-dom";

import { InvoiceStatusBadge, Pill, PolicyBadge } from "../components/badges";
import {
  Card,
  EmptyState,
  ErrorState,
  LoadingState,
  PageHeader,
  buttonClass,
  cx,
} from "../components/ui";
import { formatDateTime, formatMoney, formatRelativeTime } from "../lib/format";
import { errorMessage, getReviewQueue } from "../services/api";

type QueueFilter = "all" | "eligible" | "blocked";

export function ReviewQueuePage() {
  const queryClient = useQueryClient();
  const [filter, setFilter] = useState<QueueFilter>("all");
  const queueQuery = useQuery({
    queryKey: ["review-queue"],
    queryFn: getReviewQueue,
  });

  const items = queueQuery.data?.items ?? [];
  const eligible = items.filter((item) => item.can_approve);
  const blocked = items.filter((item) => !item.can_approve);

  const visibleItems = useMemo(() => {
    if (filter === "eligible") return items.filter((item) => item.can_approve);
    if (filter === "blocked") return items.filter((item) => !item.can_approve);
    return items;
  }, [filter, items]);

  const refresh = () => {
    void queryClient.invalidateQueries({ queryKey: ["review-queue"] });
    void queryClient.invalidateQueries({ queryKey: ["dashboard"] });
  };

  return (
    <div className="page-enter">
      <PageHeader
        eyebrow="Human in the loop"
        title="Review queue"
        description="Invoices that need a reviewer to inspect complex findings, verify the source document, or record a documented override."
        actions={
          <>
            <button type="button" onClick={refresh} className={buttonClass("secondary")}>
              <RefreshCw
                className={cx("h-4 w-4", queueQuery.isFetching && "animate-spin")}
                aria-hidden="true"
              />
              Refresh
            </button>
            <Link to="/upload" className={buttonClass("primary")}>
              <UploadCloud className="h-4 w-4" aria-hidden="true" />
              Upload invoice
            </Link>
          </>
        }
      />

      {queueQuery.isLoading ? (
        <LoadingState label="Loading review queue…" />
      ) : queueQuery.isError ? (
        <ErrorState
          title="Review queue unavailable"
          message={errorMessage(queueQuery.error)}
          onRetry={() => void queueQuery.refetch()}
        />
      ) : items.length === 0 ? (
        <Card>
          <EmptyState
            icon={<CheckCircle2 className="h-5 w-5" aria-hidden="true" />}
            title="Everything is reviewed"
            description="There are no invoices waiting for human intervention. New items will appear here when policy requires a review or a reviewer overrides an automated decision."
            action={
              <Link to="/invoices" className={buttonClass("secondary")}>
                Browse all invoices
              </Link>
            }
          />
        </Card>
      ) : (
        <div className="grid grid-cols-1 gap-6 xl:grid-cols-[minmax(0,1fr)_320px]">
          <div className="space-y-4">
            <div className="flex flex-wrap gap-1.5">
              {(
                [
                  { key: "all", label: `All ${items.length}` },
                  { key: "eligible", label: `Approval eligible ${eligible.length}` },
                  { key: "blocked", label: `Approval blocked ${blocked.length}` },
                ] as const
              ).map((entry) => (
                <button
                  key={entry.key}
                  type="button"
                  onClick={() => setFilter(entry.key)}
                  className={cx(
                    "rounded-lg px-3 py-2 text-xs font-semibold transition",
                    filter === entry.key
                      ? "bg-slate-900 text-white shadow-sm"
                      : "bg-white text-slate-600 ring-1 ring-slate-200 hover:bg-slate-50",
                  )}
                >
                  {entry.label}
                </button>
              ))}
            </div>

            {visibleItems.length === 0 ? (
              <Card>
                <EmptyState
                  title={filter === "eligible" ? "No approval-eligible invoices" : "No blocked invoices"}
                  description="Try another filter to see the rest of the review queue."
                  action={
                    <button
                      type="button"
                      onClick={() => setFilter("all")}
                      className={buttonClass("secondary")}
                    >
                      Show all
                    </button>
                  }
                />
              </Card>
            ) : (
              <ul className="space-y-4">
                {visibleItems.map((item) => (
                  <li key={item.id}>
                    <Card className="overflow-hidden transition hover:border-indigo-200 hover:shadow-[0_10px_30px_-18px_rgba(15,23,42,0.35)]">
                      <div className="p-4 sm:p-5">
                        <div className="flex flex-wrap items-start justify-between gap-3">
                          <div className="flex min-w-0 items-start gap-3">
                            <span className="flex h-11 w-11 shrink-0 items-center justify-center rounded-xl bg-slate-900 text-sm font-bold text-white">
                              {(item.vendor_name ?? "?").slice(0, 2).toUpperCase()}
                            </span>
                            <div className="min-w-0">
                              <div className="flex flex-wrap items-center gap-2">
                                <h2 className="text-base font-semibold text-slate-950">
                                  {item.vendor_name ?? "Unknown vendor"}
                                </h2>
                                <InvoiceStatusBadge status={item.status} />
                              </div>
                              <p className="mt-0.5 text-xs text-slate-500">
                                {item.invoice_number ?? "No invoice number"}
                                {item.purchase_order_number ? ` · PO ${item.purchase_order_number}` : ""}
                                {item.invoice_date ? ` · ${item.invoice_date}` : ""}
                              </p>
                              <p className="mt-1 inline-flex items-center gap-1.5 text-[11px] text-slate-400">
                                <FileText className="h-3 w-3" aria-hidden="true" />
                                {item.original_filename}
                              </p>
                            </div>
                          </div>
                          <div className="text-left sm:text-right">
                            <p className="text-lg font-bold tabular-nums text-slate-950">
                              {formatMoney(item.total_amount, item.currency)}
                            </p>
                            <p
                              className="mt-0.5 text-[11px] text-slate-400"
                              title={formatDateTime(item.created_at)}
                            >
                              Uploaded {formatRelativeTime(item.created_at)}
                            </p>
                          </div>
                        </div>

                        <div className="mt-4 flex flex-wrap items-center gap-1.5">
                          {item.hard_reject_count > 0 ? (
                            <Pill tone="rose">{item.hard_reject_count} hard reject</Pill>
                          ) : null}
                          {item.review_blocking_count > 0 ? (
                            <Pill tone="orange">{item.review_blocking_count} blocking</Pill>
                          ) : null}
                          {item.review_overrideable_count > 0 ? (
                            <Pill tone="amber">{item.review_overrideable_count} overrideable</Pill>
                          ) : null}
                          {item.info_count > 0 ? (
                            <Pill tone="sky">{item.info_count} informational</Pill>
                          ) : null}
                          <span className="ml-auto">
                            {item.can_approve ? (
                              <Pill tone="emerald">Approval eligible</Pill>
                            ) : (
                              <Pill tone="rose">Approval blocked</Pill>
                            )}
                          </span>
                        </div>

                        {item.findings.length > 0 ? (
                          <div className="mt-4 rounded-xl border border-slate-200 bg-slate-50/60 p-3">
                            <p className="mb-2 text-[10px] font-bold uppercase tracking-[0.12em] text-slate-400">
                              Key findings
                            </p>
                            <ul className="space-y-2">
                              {item.findings.slice(0, 2).map((finding) => (
                                <li key={finding.id} className="flex items-start gap-2">
                                  <PolicyBadge policy={finding.policy} />
                                  <span className="text-xs leading-relaxed text-slate-600">
                                    {finding.message}
                                  </span>
                                </li>
                              ))}
                            </ul>
                            {item.findings.length > 2 ? (
                              <p className="mt-2 pl-1 text-[11px] font-medium text-slate-400">
                                + {item.findings.length - 2} more finding
                                {item.findings.length - 2 === 1 ? "" : "s"}
                              </p>
                            ) : null}
                          </div>
                        ) : null}

                        <div className="mt-4 flex flex-wrap items-center justify-between gap-3">
                          <Link
                            to={`/invoices/${item.id}`}
                            className="inline-flex items-center gap-1 text-xs font-semibold text-slate-500 hover:text-indigo-700"
                          >
                            View invoice details
                          </Link>
                          <Link
                            to={`/review/${item.id}`}
                            className={buttonClass(
                              item.can_approve ? "primary" : "secondary",
                            )}
                          >
                            <ShieldAlert className="h-4 w-4" aria-hidden="true" />
                            Review invoice
                            <ArrowRight className="h-4 w-4" aria-hidden="true" />
                          </Link>
                        </div>
                      </div>
                    </Card>
                  </li>
                ))}
              </ul>
            )}
          </div>

          <aside className="space-y-5 xl:sticky xl:top-6 xl:self-start">
            <Card className="p-5">
              <div className="flex items-center gap-2">
                <span className="flex h-9 w-9 items-center justify-center rounded-xl bg-amber-50 text-amber-600">
                  <ShieldAlert className="h-4 w-4" aria-hidden="true" />
                </span>
                <h2 className="text-sm font-semibold text-slate-900">Review checklist</h2>
              </div>
              <ol className="mt-4 space-y-3">
                {[
                  "Open the original PDF and confirm the extracted fields.",
                  "Inspect each finding and its policy: hard reject, blocking, overrideable, or informational.",
                  "Correct any fields that differ from the source invoice.",
                  "Record an approve or reject decision with a clear reason.",
                ].map((step, index) => (
                  <li key={step} className="flex gap-2.5 text-xs leading-relaxed text-slate-600">
                    <span className="flex h-5 w-5 shrink-0 items-center justify-center rounded-full bg-slate-100 text-[10px] font-bold text-slate-600">
                      {index + 1}
                    </span>
                    <span>{step}</span>
                  </li>
                ))}
              </ol>
            </Card>

            <Card className="border-indigo-100 bg-indigo-50/40 p-5">
              <div className="flex items-center gap-2 text-indigo-700">
                <Info className="h-4 w-4" aria-hidden="true" />
                <h2 className="text-sm font-semibold">How decisions are enforced</h2>
              </div>
              <ul className="mt-3 space-y-2 text-xs leading-relaxed text-indigo-900/80">
                <li className="flex gap-2">
                  <span className="mt-1.5 h-1.5 w-1.5 shrink-0 rounded-full bg-rose-400" />
                  Hard reject findings can never be overridden.
                </li>
                <li className="flex gap-2">
                  <span className="mt-1.5 h-1.5 w-1.5 shrink-0 rounded-full bg-orange-400" />
                  Blocking findings must be resolved with corrections before approval.
                </li>
                <li className="flex gap-2">
                  <span className="mt-1.5 h-1.5 w-1.5 shrink-0 rounded-full bg-amber-400" />
                  Overrideable findings require a documented reason when approved.
                </li>
              </ul>
            </Card>

            <Card className="p-5">
              <div className="flex items-center gap-2 text-emerald-700">
                <ShieldCheck className="h-4 w-4" aria-hidden="true" />
                <h2 className="text-sm font-semibold">Queue at a glance</h2>
              </div>
              <div className="mt-3 grid grid-cols-2 gap-2">
                <div className="rounded-xl bg-emerald-50 px-3 py-2.5">
                  <p className="text-2xl font-bold text-emerald-700">{eligible.length}</p>
                  <p className="text-[11px] font-medium text-emerald-700/80">eligible to approve</p>
                </div>
                <div className="rounded-xl bg-rose-50 px-3 py-2.5">
                  <p className="text-2xl font-bold text-rose-700">{blocked.length}</p>
                  <p className="text-[11px] font-medium text-rose-700/80">blocked for now</p>
                </div>
              </div>
            </Card>
          </aside>
        </div>
      )}
    </div>
  );
}
