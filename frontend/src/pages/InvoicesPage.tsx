import { useQuery, useQueryClient } from "@tanstack/react-query";
import {
  ArrowRight,
  FileText,
  Receipt,
  RefreshCw,
  Search,
  UploadCloud,
  X,
} from "lucide-react";
import { useMemo, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";

import {
  DecisionBadge,
  InvoiceStatusBadge,
  Pill,
} from "../components/badges";
import {
  Card,
  EmptyState,
  ErrorState,
  LoadingState,
  PageHeader,
  buttonClass,
  cx,
} from "../components/ui";
import {
  formatDate,
  formatDateTime,
  formatMoney,
  formatRelativeTime,
} from "../lib/format";
import { INVOICE_STATUS_LABEL } from "../lib/labels";
import { errorMessage, listInvoices } from "../services/api";
import type { InvoiceStatus, InvoiceSummary } from "../types/api";

const FILTERS: Array<{ label: string; value: InvoiceStatus | "" }> = [
  { label: "All invoices", value: "" },
  { label: "Needs review", value: "NEEDS_REVIEW" },
  { label: "Approved", value: "APPROVED" },
  { label: "Rejected", value: "REJECTED" },
  { label: "Processing", value: "PROCESSING" },
  { label: "Failed", value: "FAILED" },
  { label: "Uploaded", value: "UPLOADED" },
];

const VALID_STATUSES = new Set<string>(
  Object.keys(INVOICE_STATUS_LABEL),
);

function invoiceSearchText(invoice: InvoiceSummary): string {
  return [
    invoice.invoice_number,
    invoice.vendor_name,
    invoice.original_filename,
    invoice.purchase_order_number,
    invoice.po_number,
  ]
    .filter(Boolean)
    .join(" ")
    .toLowerCase();
}

function InvoiceRow({ invoice }: { invoice: InvoiceSummary }) {
  return (
    <tr className="group transition hover:bg-slate-50/80">
      <td className="px-4 py-3.5">
        <div className="flex items-start gap-3">
          <span className="mt-0.5 flex h-9 w-9 shrink-0 items-center justify-center rounded-xl bg-slate-100 text-slate-500 group-hover:bg-indigo-50 group-hover:text-indigo-600">
            <FileText className="h-4 w-4" aria-hidden="true" />
          </span>
          <div className="min-w-0">
            <Link
              to={`/invoices/${invoice.id}`}
              className="block max-w-[260px] truncate text-sm font-semibold text-slate-900 hover:text-indigo-700"
            >
              {invoice.invoice_number ?? invoice.original_filename}
            </Link>
            <p className="mt-0.5 max-w-[260px] truncate text-xs text-slate-400">
              {invoice.invoice_number ? invoice.original_filename : `Invoice #${invoice.id}`}
            </p>
          </div>
        </div>
      </td>
      <td className="px-4 py-3.5">
        <p className="max-w-[180px] truncate text-sm font-medium text-slate-700">
          {invoice.vendor_name ?? "Unknown vendor"}
        </p>
        <p className="mt-0.5 text-xs text-slate-400">
          {formatDate(invoice.invoice_date ?? invoice.created_at)}
        </p>
      </td>
      <td className="px-4 py-3.5">
        {invoice.purchase_order_number ? (
          <Pill tone="slate">{invoice.purchase_order_number}</Pill>
        ) : (
          <span className="text-xs text-slate-400">Not matched</span>
        )}
      </td>
      <td className="px-4 py-3.5 text-right">
        <p className="text-sm font-semibold tabular-nums text-slate-900">
          {formatMoney(invoice.total_amount, invoice.currency)}
        </p>
        {invoice.latest_run ? (
          <p className="mt-0.5 text-[11px] text-slate-400">
            Run #{invoice.latest_run.id} · attempt {invoice.latest_run.attempt}
          </p>
        ) : null}
      </td>
      <td className="px-4 py-3.5">
        <div className="flex flex-col items-start gap-1.5">
          <InvoiceStatusBadge status={invoice.status} />
          {invoice.latest_run?.decision ? (
            <DecisionBadge decision={invoice.latest_run.decision} />
          ) : null}
        </div>
      </td>
      <td className="px-4 py-3.5">
        <p className="text-xs font-medium text-slate-600">
          {formatRelativeTime(invoice.created_at)}
        </p>
        <p title={formatDateTime(invoice.created_at)} className="mt-0.5 text-[11px] text-slate-400">
          {formatDate(invoice.created_at)}
        </p>
      </td>
      <td className="px-4 py-3.5 text-right">
        <Link
          to={`/invoices/${invoice.id}`}
          className="inline-flex h-8 w-8 items-center justify-center rounded-lg text-slate-400 transition hover:bg-indigo-50 hover:text-indigo-600"
          aria-label={`View invoice ${invoice.invoice_number ?? invoice.id}`}
        >
          <ArrowRight className="h-4 w-4" aria-hidden="true" />
        </Link>
      </td>
    </tr>
  );
}

function InvoiceCard({ invoice }: { invoice: InvoiceSummary }) {
  return (
    <Link
      to={`/invoices/${invoice.id}`}
      className="block rounded-2xl border border-slate-200 bg-white p-4 shadow-sm transition hover:border-indigo-300 hover:shadow-md"
    >
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <p className="truncate text-sm font-semibold text-slate-900">
            {invoice.invoice_number ?? invoice.original_filename}
          </p>
          <p className="mt-0.5 truncate text-xs text-slate-500">
            {invoice.vendor_name ?? "Unknown vendor"} · {formatDate(invoice.invoice_date ?? invoice.created_at)}
          </p>
        </div>
        <InvoiceStatusBadge status={invoice.status} />
      </div>
      <div className="mt-3 flex flex-wrap items-center justify-between gap-2 border-t border-slate-100 pt-3">
        <div className="flex flex-wrap items-center gap-1.5">
          {invoice.purchase_order_number ? (
            <Pill tone="slate">{invoice.purchase_order_number}</Pill>
          ) : (
            <span className="text-[11px] text-slate-400">No PO matched</span>
          )}
          {invoice.latest_run?.decision ? (
            <DecisionBadge decision={invoice.latest_run.decision} />
          ) : null}
        </div>
        <span className="text-sm font-bold tabular-nums text-slate-900">
          {formatMoney(invoice.total_amount, invoice.currency)}
        </span>
      </div>
    </Link>
  );
}

export function InvoicesPage() {
  const [searchParams, setSearchParams] = useSearchParams();
  const [search, setSearch] = useState("");
  const queryClient = useQueryClient();
  const rawStatus = searchParams.get("status") ?? "";
  const status = (VALID_STATUSES.has(rawStatus) ? rawStatus : "") as InvoiceStatus | "";
  const activeFilterLabel = FILTERS.find((filter) => filter.value === status)?.label ?? "All invoices";

  const invoicesQuery = useQuery({
    queryKey: ["invoices", status],
    queryFn: () => listInvoices({ status: status || undefined, limit: 200 }),
  });

  const filtered = useMemo(() => {
    const items = invoicesQuery.data?.items ?? [];
    const needle = search.trim().toLowerCase();
    if (!needle) return items;
    return items.filter((invoice) => invoiceSearchText(invoice).includes(needle));
  }, [invoicesQuery.data?.items, search]);

  const setStatus = (value: InvoiceStatus | "") => {
    const next = new URLSearchParams(searchParams);
    if (value) next.set("status", value);
    else next.delete("status");
    setSearchParams(next, { replace: true });
  };

  const refresh = () => {
    void queryClient.invalidateQueries({ queryKey: ["invoices"] });
  };

  return (
    <div className="page-enter">
      <PageHeader
        eyebrow="Invoice register"
        title="Invoices"
        description="Every uploaded invoice, its current processing state, and the latest policy outcome."
        actions={
          <>
            <button type="button" onClick={refresh} className={buttonClass("secondary")}>
              <RefreshCw
                className={cx("h-4 w-4", invoicesQuery.isFetching && "animate-spin")}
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

      <Card className="mb-5 p-4">
        <div className="flex flex-col gap-3 lg:flex-row lg:items-center lg:justify-between">
          <div className="flex flex-wrap gap-1.5">
            {FILTERS.map((filter) => {
              const active = filter.value === status;
              return (
                <button
                  key={filter.label}
                  type="button"
                  onClick={() => setStatus(filter.value)}
                  className={cx(
                    "rounded-lg px-3 py-2 text-xs font-semibold transition",
                    active
                      ? "bg-slate-900 text-white shadow-sm"
                      : "bg-slate-50 text-slate-600 hover:bg-slate-100 hover:text-slate-900",
                  )}
                >
                  {filter.label}
                </button>
              );
            })}
          </div>
          <div className="relative w-full lg:w-72">
            <Search
              className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-400"
              aria-hidden="true"
            />
            <input
              type="search"
              value={search}
              onChange={(event) => setSearch(event.target.value)}
              placeholder="Search invoice, vendor, PO…"
              aria-label="Search invoices"
              className="w-full rounded-xl border border-slate-200 bg-white py-2.5 pl-9 pr-8 text-sm text-slate-800 placeholder:text-slate-400 focus:border-indigo-400 focus:outline-none focus:ring-2 focus:ring-indigo-100"
            />
            {search ? (
              <button
                type="button"
                onClick={() => setSearch("")}
                className="absolute right-2.5 top-1/2 -translate-y-1/2 rounded p-1 text-slate-400 hover:text-slate-700"
                aria-label="Clear search"
              >
                <X className="h-3.5 w-3.5" aria-hidden="true" />
              </button>
            ) : null}
          </div>
        </div>
        {invoicesQuery.data ? (
          <p className="mt-3 text-xs text-slate-500">
            {activeFilterLabel} · showing {filtered.length} of {invoicesQuery.data.total} invoice
            {invoicesQuery.data.total === 1 ? "" : "s"}
            {status ? ` with status “${INVOICE_STATUS_LABEL[status]}”` : ""}.
          </p>
        ) : null}
      </Card>

      {invoicesQuery.isLoading ? (
        <LoadingState label="Loading invoices…" />
      ) : invoicesQuery.isError ? (
        <ErrorState
          title="Invoices unavailable"
          message={errorMessage(invoicesQuery.error)}
          onRetry={() => void invoicesQuery.refetch()}
        />
      ) : (invoicesQuery.data?.items.length ?? 0) === 0 ? (
        <Card>
          <EmptyState
            icon={<Receipt className="h-5 w-5" aria-hidden="true" />}
            title={status ? `No ${INVOICE_STATUS_LABEL[status].toLowerCase()} invoices` : "No invoices yet"}
            description={
              status
                ? "Try another filter to see the rest of your invoice register."
                : "Upload your first PDF invoice to begin extraction and policy-based processing."
            }
            action={
              status ? (
                <button type="button" onClick={() => setStatus("")} className={buttonClass("secondary")}>
                  Show all invoices
                </button>
              ) : (
                <Link to="/upload" className={buttonClass("primary")}>
                  <UploadCloud className="h-4 w-4" aria-hidden="true" />
                  Upload invoice
                </Link>
              )
            }
          />
        </Card>
      ) : filtered.length === 0 ? (
        <Card>
          <EmptyState
            icon={<Search className="h-5 w-5" aria-hidden="true" />}
            title="No invoices match your search"
            description={`Nothing matched “${search}” in this view. Try a different keyword or clear the search.`}
            action={
              <button type="button" onClick={() => setSearch("")} className={buttonClass("secondary")}>
                Clear search
              </button>
            }
          />
        </Card>
      ) : (
        <>
          <Card className="hidden overflow-hidden md:block">
            <div className="overflow-x-auto">
              <table className="w-full min-w-[980px] text-left">
                <thead className="border-b border-slate-200 bg-slate-50/80 text-[10px] uppercase tracking-[0.12em] text-slate-500">
                  <tr>
                    <th className="px-4 py-3 font-bold">Invoice</th>
                    <th className="px-4 py-3 font-bold">Vendor / date</th>
                    <th className="px-4 py-3 font-bold">Purchase order</th>
                    <th className="px-4 py-3 text-right font-bold">Amount</th>
                    <th className="px-4 py-3 font-bold">Status</th>
                    <th className="px-4 py-3 font-bold">Uploaded</th>
                    <th className="px-4 py-3" />
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {filtered.map((invoice) => (
                    <InvoiceRow key={invoice.id} invoice={invoice} />
                  ))}
                </tbody>
              </table>
            </div>
          </Card>

          <div className="grid gap-3 md:hidden">
            {filtered.map((invoice) => (
              <InvoiceCard key={invoice.id} invoice={invoice} />
            ))}
          </div>
        </>
      )}
    </div>
  );
}
