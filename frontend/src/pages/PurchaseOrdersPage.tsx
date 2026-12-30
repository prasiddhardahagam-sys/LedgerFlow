import { useQuery, useQueryClient } from "@tanstack/react-query";
import {
  ArrowRight,
  Building2,
  History,
  ReceiptText,
  RefreshCw,
  Search,
  Wallet,
} from "lucide-react";
import { useMemo, useState } from "react";
import { Link } from "react-router-dom";

import {
  PurchaseOrderStatusBadge,
  VendorStatusBadge,
  Pill,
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
import {
  errorMessage,
  getPurchaseOrder,
  listPurchaseOrders,
  listVendors,
} from "../services/api";
import type { PurchaseOrderDetail, PurchaseOrderSummary } from "../types/api";

function progressInfo(po: {
  total_amount: string | number;
  consumed_amount: string | number;
  remaining_amount: string | number;
}) {
  const total = Number(po.total_amount);
  const consumed = Number(po.consumed_amount);
  const remaining = Number(po.remaining_amount);
  const pct = total > 0 ? clampPercent((consumed / total) * 100) : consumed > 0 ? 100 : 0;
  const over = remaining < 0;
  const high = !over && pct >= 90;
  return { total, consumed, remaining, pct, over, high };
}

function progressBarClass(over: boolean, high: boolean): string {
  return over ? "bg-rose-500" : high ? "bg-amber-400" : "bg-emerald-500";
}

function progressTextClass(over: boolean, high: boolean): string {
  return over ? "text-rose-600" : high ? "text-amber-600" : "text-emerald-600";
}

function PurchaseOrderListItem({
  po,
  active,
  onSelect,
}: {
  po: PurchaseOrderSummary;
  active: boolean;
  onSelect: () => void;
}) {
  const info = progressInfo(po);
  return (
    <button
      type="button"
      onClick={onSelect}
      aria-pressed={active}
      className={cx(
        "w-full rounded-2xl border p-4 text-left transition focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-indigo-500 focus-visible:ring-offset-2",
        active
          ? "border-indigo-300 bg-indigo-50/50 ring-1 ring-indigo-100"
          : "border-slate-200 bg-white hover:border-slate-300 hover:bg-slate-50/60",
      )}
    >
      <div className="flex items-start justify-between gap-2">
        <div className="min-w-0">
          <p className="truncate text-sm font-bold text-slate-950">{po.po_number}</p>
          <p className="mt-0.5 truncate text-xs text-slate-500">
            {po.vendor_name ?? "Unknown vendor"}
          </p>
        </div>
        <PurchaseOrderStatusBadge status={po.status} />
      </div>
      <div className="mt-3.5">
        <div className="mb-1.5 flex items-center justify-between text-xs">
          <span className="text-slate-500">
            {formatMoney(po.consumed_amount, po.currency)} consumed
          </span>
          <span className={cx("font-semibold tabular-nums", progressTextClass(info.over, info.high))}>
            {formatMoney(po.remaining_amount, po.currency)} left
          </span>
        </div>
        <div className="h-1.5 overflow-hidden rounded-full bg-slate-100">
          <div
            className={cx("h-full rounded-full", progressBarClass(info.over, info.high))}
            style={{ width: `${info.pct}%` }}
          />
        </div>
      </div>
      <div className="mt-2.5 flex items-center justify-between text-[11px] text-slate-400">
        <span>{po.items.length} line item{po.items.length === 1 ? "" : "s"}</span>
        <span className="inline-flex items-center gap-1 font-semibold text-indigo-600">
          Inspect
          <ArrowRight className="h-3 w-3" aria-hidden="true" />
        </span>
      </div>
    </button>
  );
}

function PurchaseOrderDetailPanel({
  po,
  vendor,
}: {
  po: PurchaseOrderDetail;
  vendor:
    | {
        name: string;
        tax_id: string | null;
        registration_number: string | null;
        status: import("../types/api").VendorStatus;
        purchase_orders_count?: number;
      }
    | null
    | undefined;
}) {
  const info = progressInfo(po);
  const remainingPct = info.total > 0 ? Math.max(0, 100 - info.pct) : 0;

  return (
    <div id="po-detail" className="space-y-6">
      <Card className="overflow-hidden">
        <div className="flex flex-wrap items-start justify-between gap-4 border-b border-slate-100 px-5 py-5">
          <div>
            <div className="flex flex-wrap items-center gap-2">
              <h2 className="text-xl font-bold tracking-tight text-slate-950">{po.po_number}</h2>
              <PurchaseOrderStatusBadge status={po.status} />
            </div>
            <p className="mt-1 text-sm text-slate-500">
              {po.vendor_name ?? "Unknown vendor"} · created {formatDate(po.created_at)}
            </p>
          </div>
          <div className="text-left sm:text-right">
            <p className="text-[10px] font-bold uppercase tracking-wide text-slate-400">
              Purchase order total
            </p>
            <p className="mt-1 text-2xl font-bold tabular-nums text-slate-950">
              {formatMoney(po.total_amount, po.currency)}
            </p>
            <p className="mt-0.5 text-[11px] text-slate-400">
              {po.currency} · tolerance {formatNumber(po.tolerance_percentage, 2)}%
            </p>
          </div>
        </div>

        <div className="grid grid-cols-1 gap-4 p-4 sm:grid-cols-3 sm:p-5">
          <div className="rounded-xl border border-slate-200 bg-slate-50/50 p-4">
            <p className="text-[10px] font-bold uppercase tracking-wide text-slate-400">
              Total budget
            </p>
            <p className="mt-1.5 text-lg font-bold tabular-nums text-slate-900">
              {formatMoney(po.total_amount, po.currency)}
            </p>
            <p className="mt-0.5 text-[11px] text-slate-400">Subtotal + tax</p>
          </div>
          <div className="rounded-xl border border-slate-200 bg-slate-50/50 p-4">
            <p className="text-[10px] font-bold uppercase tracking-wide text-slate-400">
              Consumed
            </p>
            <p className="mt-1.5 text-lg font-bold tabular-nums text-slate-900">
              {formatMoney(po.consumed_amount, po.currency)}
            </p>
            <p className="mt-0.5 text-[11px] text-slate-400">
              {info.pct.toFixed(0)}% of budget committed
            </p>
          </div>
          <div
            className={cx(
              "rounded-xl border p-4",
              info.over
                ? "border-rose-200 bg-rose-50/60"
                : info.high
                  ? "border-amber-200 bg-amber-50/60"
                  : "border-emerald-200 bg-emerald-50/60",
            )}
          >
            <p
              className={cx(
                "text-[10px] font-bold uppercase tracking-wide",
                info.over
                  ? "text-rose-500"
                  : info.high
                    ? "text-amber-600"
                    : "text-emerald-600",
              )}
            >
              {info.over ? "Over committed" : "Remaining balance"}
            </p>
            <p
              className={cx(
                "mt-1.5 text-lg font-bold tabular-nums",
                progressTextClass(info.over, info.high),
              )}
            >
              {formatMoney(po.remaining_amount, po.currency)}
            </p>
            <p className="mt-0.5 text-[11px] text-slate-500">
              {info.over ? "Invoices exceed this PO" : `${remainingPct.toFixed(0)}% still available`}
            </p>
          </div>
        </div>

        <div className="px-4 pb-5 sm:px-5">
          <div className="h-2.5 overflow-hidden rounded-full bg-slate-100">
            <div
              className={cx("h-full rounded-full transition-all", progressBarClass(info.over, info.high))}
              style={{ width: `${info.pct}%` }}
            />
          </div>
        </div>
      </Card>

      <Card className="overflow-hidden">
        <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-100 px-5 py-4">
          <SectionTitle
            icon={<ReceiptText className="h-4 w-4" aria-hidden="true" />}
            title="Line items and balances"
            description="Track ordered, consumed, and remaining quantities and amounts per line."
          />
          <span className="rounded-full bg-slate-100 px-2.5 py-1 text-[11px] font-bold text-slate-600">
            {po.items.length} line{po.items.length === 1 ? "" : "s"}
          </span>
        </div>
        <div className="overflow-x-auto">
          <table className="w-full min-w-[900px] text-left text-sm">
            <thead className="bg-slate-50 text-[10px] uppercase tracking-[0.1em] text-slate-500">
              <tr>
                <th className="px-4 py-3 font-bold">#</th>
                <th className="px-4 py-3 font-bold">Description</th>
                <th className="px-4 py-3 text-right font-bold">Unit price</th>
                <th className="px-4 py-3 text-right font-bold">Ordered</th>
                <th className="px-4 py-3 text-right font-bold">Consumed</th>
                <th className="px-4 py-3 text-right font-bold">Remaining</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {po.items.map((item) => {
                const ordered = Number(item.quantity);
                const consumed = Number(item.consumed_quantity);
                const pct = ordered > 0 ? clampPercent((consumed / ordered) * 100) : 0;
                const over = Number(item.remaining_quantity) < 0;
                const high = !over && pct >= 90;
                return (
                  <tr key={item.id} className="align-top text-slate-700">
                    <td className="px-4 py-3.5 text-xs text-slate-400">{item.line_number}</td>
                    <td className="px-4 py-3.5">
                      <p className="font-semibold text-slate-900">{item.description}</p>
                      <div className="mt-1.5 flex items-center gap-2">
                        <div className="h-1 w-20 overflow-hidden rounded-full bg-slate-100">
                          <div
                            className={cx("h-full rounded-full", progressBarClass(over, high))}
                            style={{ width: `${pct}%` }}
                          />
                        </div>
                        <span className="text-[10px] text-slate-400">{pct.toFixed(0)}% used</span>
                      </div>
                    </td>
                    <td className="px-4 py-3.5 text-right text-xs tabular-nums">
                      {formatMoney(item.unit_price, po.currency)}
                    </td>
                    <td className="px-4 py-3.5 text-right">
                      <p className="text-xs font-semibold tabular-nums text-slate-800">
                        {formatNumber(item.quantity, 4)} units
                      </p>
                      <p className="mt-0.5 text-[11px] tabular-nums text-slate-400">
                        {formatMoney(item.total_amount, po.currency)}
                      </p>
                    </td>
                    <td className="px-4 py-3.5 text-right">
                      <p className="text-xs font-semibold tabular-nums text-slate-800">
                        {formatNumber(item.consumed_quantity, 4)} units
                      </p>
                      <p className="mt-0.5 text-[11px] tabular-nums text-slate-400">
                        {formatMoney(item.consumed_amount, po.currency)}
                      </p>
                    </td>
                    <td className="px-4 py-3.5 text-right">
                      <p
                        className={cx(
                          "text-xs font-bold tabular-nums",
                          over ? "text-rose-600" : high ? "text-amber-600" : "text-emerald-700",
                        )}
                      >
                        {formatNumber(item.remaining_quantity, 4)} units
                      </p>
                      <p className="mt-0.5 text-[11px] tabular-nums text-slate-400">
                        {formatMoney(item.remaining_amount, po.currency)}
                      </p>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </Card>

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
        <Card className="overflow-hidden">
          <div className="border-b border-slate-100 px-5 py-4">
            <SectionTitle
              icon={<History className="h-4 w-4" aria-hidden="true" />}
              title="Consumption history"
              description="Approved invoices that have drawn down this purchase order."
            />
          </div>
          {po.consumptions.length === 0 ? (
            <div className="px-5 py-6">
              <EmptyState
                icon={<Wallet className="h-5 w-5" aria-hidden="true" />}
                title="No consumption yet"
                description="Approved invoices linked to this PO will consume its balance and appear here."
              />
            </div>
          ) : (
            <ul className="divide-y divide-slate-100">
              {[...po.consumptions].reverse().map((consumption) => (
                <li key={consumption.id} className="px-5 py-3.5">
                  <div className="flex items-start justify-between gap-3">
                    <div>
                      <Link
                        to={`/invoices/${consumption.invoice_id}`}
                        className="text-sm font-semibold text-slate-900 hover:text-indigo-700"
                      >
                        {consumption.invoice_number ?? `Invoice #${consumption.invoice_id}`}
                      </Link>
                      <p className="mt-0.5 text-[11px] text-slate-400">
                        {formatDateTime(consumption.created_at)} ·{" "}
                        {consumption.lines.length} line alloc
                        {consumption.lines.length === 1 ? "" : "s"}
                      </p>
                    </div>
                    <div className="text-right">
                      <p className="text-sm font-bold tabular-nums text-slate-900">
                        {formatMoney(consumption.amount, po.currency)}
                      </p>
                      <div className="mt-1 flex justify-end">
                        <Pill
                          tone={consumption.source === "MANUAL" ? "violet" : "emerald"}
                          className="px-2 py-0.5 text-[10px]"
                        >
                          {prettyLabel(consumption.source)}
                        </Pill>
                      </div>
                    </div>
                  </div>
                </li>
              ))}
            </ul>
          )}
        </Card>

        <Card className="overflow-hidden">
          <div className="border-b border-slate-100 px-5 py-4">
            <SectionTitle
              icon={<Building2 className="h-4 w-4" aria-hidden="true" />}
              title="Associated vendor"
              description="Supplier master record linked to this purchase order."
            />
          </div>
          <div className="p-5">
            {vendor ? (
              <>
                <div className="flex items-start justify-between gap-3">
                  <div>
                    <p className="text-base font-bold text-slate-950">{vendor.name}</p>
                    <p className="mt-0.5 text-xs text-slate-500">
                      {vendor.tax_id ? `Tax ID ${vendor.tax_id}` : "No tax ID on record"}
                    </p>
                  </div>
                  <VendorStatusBadge status={vendor.status} />
                </div>
                <dl className="mt-4 grid grid-cols-2 gap-3 border-t border-slate-100 pt-4 text-sm">
                  <div>
                    <dt className="text-[10px] font-bold uppercase tracking-wide text-slate-400">
                      Registration
                    </dt>
                    <dd className="mt-1 font-semibold text-slate-800">
                      {vendor.registration_number ?? "—"}
                    </dd>
                  </div>
                  <div>
                    <dt className="text-[10px] font-bold uppercase tracking-wide text-slate-400">
                      Vendor POs
                    </dt>
                    <dd className="mt-1 font-semibold text-slate-800">
                      {vendor.purchase_orders_count ?? "—"}
                    </dd>
                  </div>
                </dl>
              </>
            ) : (
              <div className="flex items-start gap-3 rounded-xl border border-slate-200 bg-slate-50/60 p-4 text-sm text-slate-600">
                <Building2 className="mt-0.5 h-4 w-4 shrink-0 text-slate-400" aria-hidden="true" />
                <div>
                  <p className="font-semibold text-slate-800">
                    {po.vendor_name ?? "Unknown vendor"}
                  </p>
                  <p className="mt-0.5 text-xs text-slate-500">
                    Vendor master details are not available for this supplier.
                  </p>
                </div>
              </div>
            )}
            <div className="mt-4 flex flex-wrap items-center gap-2 text-xs">
              <Link
                to="/invoices"
                className="inline-flex items-center gap-1 font-semibold text-indigo-600 hover:text-indigo-700"
              >
                View all invoices
                <ArrowRight className="h-3.5 w-3.5" aria-hidden="true" />
              </Link>
              <span className="text-slate-300">·</span>
              <span className="text-slate-500">
                Updated {formatRelativeTime(po.created_at)}
              </span>
            </div>
          </div>
        </Card>
      </div>
    </div>
  );
}

export function PurchaseOrdersPage() {
  const queryClient = useQueryClient();
  const [selectedId, setSelectedId] = useState<number | null>(null);
  const [vendorFilter, setVendorFilter] = useState<string>("all");
  const [search, setSearch] = useState("");

  const ordersQuery = useQuery({
    queryKey: ["purchase-orders", "list"],
    queryFn: listPurchaseOrders,
  });
  const vendorsQuery = useQuery({
    queryKey: ["vendors"],
    queryFn: listVendors,
    staleTime: 30_000,
  });

  const purchaseOrders = ordersQuery.data?.items ?? [];
  const vendorMap = useMemo(
    () => new Map((vendorsQuery.data?.items ?? []).map((vendor) => [vendor.id, vendor])),
    [vendorsQuery.data?.items],
  );
  const vendorsInOrders = useMemo(() => {
    const map = new Map<number, string>();
    for (const po of purchaseOrders) {
      if (!map.has(po.vendor_id)) map.set(po.vendor_id, po.vendor_name ?? `Vendor #${po.vendor_id}`);
    }
    return [...map.entries()].map(([id, name]) => ({ id, name }));
  }, [purchaseOrders]);

  const filteredOrders = useMemo(() => {
    const needle = search.trim().toLowerCase();
    return purchaseOrders.filter((po) => {
      if (vendorFilter !== "all" && String(po.vendor_id) !== vendorFilter) return false;
      if (!needle) return true;
      const haystack = [po.po_number, po.vendor_name, ...po.items.map((item) => item.description)]
        .filter(Boolean)
        .join(" ")
        .toLowerCase();
      return haystack.includes(needle);
    });
  }, [purchaseOrders, search, vendorFilter]);

  const effectiveSelectedId =
    selectedId && filteredOrders.some((po) => po.id === selectedId)
      ? selectedId
      : (filteredOrders[0]?.id ?? null);

  const detailQuery = useQuery({
    queryKey: ["purchase-orders", effectiveSelectedId],
    queryFn: () => getPurchaseOrder(effectiveSelectedId!),
    enabled: effectiveSelectedId !== null,
  });

  const stats = useMemo(() => {
    const totalBudget = purchaseOrders.reduce((sum, po) => sum + Number(po.total_amount), 0);
    const totalRemaining = purchaseOrders.reduce((sum, po) => sum + Number(po.remaining_amount), 0);
    const totalConsumed = purchaseOrders.reduce((sum, po) => sum + Number(po.consumed_amount), 0);
    const approved = purchaseOrders.filter((po) => po.status === "APPROVED").length;
    const overCommitted = purchaseOrders.filter((po) => Number(po.remaining_amount) < 0).length;
    return { totalBudget, totalRemaining, totalConsumed, approved, overCommitted };
  }, [purchaseOrders]);

  const refresh = () => {
    void queryClient.invalidateQueries({ queryKey: ["purchase-orders"] });
    void queryClient.invalidateQueries({ queryKey: ["vendors"] });
  };

  const selectOrder = (id: number) => {
    setSelectedId(id);
    if (typeof window !== "undefined" && window.innerWidth < 1280) {
      window.setTimeout(() => {
        document.getElementById("po-detail")?.scrollIntoView({ behavior: "smooth", block: "start" });
      }, 50);
    }
  };

  return (
    <div className="page-enter">
      <PageHeader
        eyebrow="Commitments"
        title="Purchase orders"
        description="Inspect approved purchase orders, supplier relationships, line-item balances, and every invoice that has consumed budget."
        actions={
          <button type="button" onClick={refresh} className={buttonClass("secondary")}>
            <RefreshCw
              className={cx("h-4 w-4", ordersQuery.isFetching && "animate-spin")}
              aria-hidden="true"
            />
            Refresh
          </button>
        }
      />

      <div className="mb-6 grid grid-cols-2 gap-4 lg:grid-cols-4">
        <Card className="p-4">
          <p className="text-[10px] font-bold uppercase tracking-wide text-slate-400">
            Purchase orders
          </p>
          <p className="mt-1.5 text-2xl font-bold text-slate-950">{purchaseOrders.length}</p>
          <p className="mt-0.5 text-[11px] text-slate-500">{stats.approved} approved for invoicing</p>
        </Card>
        <Card className="p-4">
          <p className="text-[10px] font-bold uppercase tracking-wide text-slate-400">
            Combined budget
          </p>
          <p className="mt-1.5 text-2xl font-bold tabular-nums text-slate-950">
            {formatMoney(stats.totalBudget, "INR", { compact: true })}
          </p>
          <p className="mt-0.5 text-[11px] text-slate-500">Across all listed purchase orders</p>
        </Card>
        <Card className="p-4">
          <p className="text-[10px] font-bold uppercase tracking-wide text-slate-400">
            Consumed to date
          </p>
          <p className="mt-1.5 text-2xl font-bold tabular-nums text-slate-950">
            {formatMoney(stats.totalConsumed, "INR", { compact: true })}
          </p>
          <p className="mt-0.5 text-[11px] text-slate-500">Only approved invoices consume budget</p>
        </Card>
        <Card
          className={cx(
            "p-4",
            stats.totalRemaining < 0 || stats.overCommitted > 0
              ? "border-rose-200 bg-rose-50/50"
              : "border-emerald-200 bg-emerald-50/50",
          )}
        >
          <p
            className={cx(
              "text-[10px] font-bold uppercase tracking-wide",
              stats.totalRemaining < 0 || stats.overCommitted > 0
                ? "text-rose-500"
                : "text-emerald-600",
            )}
          >
            Remaining balance
          </p>
          <p
            className={cx(
              "mt-1.5 text-2xl font-bold tabular-nums",
              stats.totalRemaining < 0 || stats.overCommitted > 0
                ? "text-rose-700"
                : "text-emerald-700",
            )}
          >
            {formatMoney(stats.totalRemaining, "INR", { compact: true })}
          </p>
          <p className="mt-0.5 text-[11px] text-slate-500">
            {stats.overCommitted > 0
              ? `${stats.overCommitted} PO${stats.overCommitted === 1 ? "" : "s"} over committed`
              : "Available for future invoices"}
          </p>
        </Card>
      </div>

      {ordersQuery.isLoading ? (
        <LoadingState label="Loading purchase orders…" />
      ) : ordersQuery.isError ? (
        <ErrorState
          title="Purchase orders unavailable"
          message={errorMessage(ordersQuery.error)}
          onRetry={() => void ordersQuery.refetch()}
        />
      ) : purchaseOrders.length === 0 ? (
        <Card>
          <EmptyState
            icon={<ReceiptText className="h-5 w-5" aria-hidden="true" />}
            title="No purchase orders yet"
            description="Purchase orders define the budgets and line items that invoices are matched against. Create one through the API to get started."
          />
        </Card>
      ) : (
        <>
          <Card className="mb-5 p-4">
            <div className="flex flex-col gap-3 sm:flex-row sm:items-center">
              <div className="relative flex-1">
                <Search
                  className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-400"
                  aria-hidden="true"
                />
                <input
                  type="search"
                  value={search}
                  onChange={(event) => setSearch(event.target.value)}
                  placeholder="Search PO number, vendor, or line description…"
                  aria-label="Search purchase orders"
                  className="w-full rounded-xl border border-slate-200 bg-white py-2.5 pl-9 pr-3 text-sm text-slate-800 placeholder:text-slate-400 focus:border-indigo-400 focus:outline-none focus:ring-2 focus:ring-indigo-100"
                />
              </div>
              <select
                aria-label="Filter by vendor"
                value={vendorFilter}
                onChange={(event) => setVendorFilter(event.target.value)}
                className="rounded-xl border border-slate-200 bg-white px-3.5 py-2.5 text-sm font-medium text-slate-700 focus:border-indigo-400 focus:outline-none focus:ring-2 focus:ring-indigo-100"
              >
                <option value="all">All vendors</option>
                {vendorsInOrders.map((vendor) => (
                  <option key={vendor.id} value={String(vendor.id)}>
                    {vendor.name}
                  </option>
                ))}
              </select>
            </div>
            <p className="mt-3 text-xs text-slate-500">
              Showing {filteredOrders.length} of {purchaseOrders.length} purchase order
              {purchaseOrders.length === 1 ? "" : "s"}
              {vendorFilter !== "all" ? " for the selected vendor" : ""}.
            </p>
          </Card>

          {filteredOrders.length === 0 ? (
            <Card>
              <EmptyState
                icon={<Search className="h-5 w-5" aria-hidden="true" />}
                title="No purchase orders match your filters"
                description="Try a different keyword or clear the vendor filter to see all commitments."
                action={
                  <button
                    type="button"
                    onClick={() => {
                      setSearch("");
                      setVendorFilter("all");
                    }}
                    className={buttonClass("secondary")}
                  >
                    Clear filters
                  </button>
                }
              />
            </Card>
          ) : (
            <div className="grid grid-cols-1 gap-6 xl:grid-cols-[340px_minmax(0,1fr)]">
              <div className="space-y-3 xl:max-h-[calc(100vh-10rem)] xl:overflow-y-auto xl:pr-1">
                {filteredOrders.map((po) => (
                  <PurchaseOrderListItem
                    key={po.id}
                    po={po}
                    active={po.id === effectiveSelectedId}
                    onSelect={() => selectOrder(po.id)}
                  />
                ))}
              </div>

              <div>
                {detailQuery.isLoading ? (
                  <LoadingState label="Loading purchase order details…" />
                ) : detailQuery.isError || !detailQuery.data ? (
                  <ErrorState
                    title="Purchase order details unavailable"
                    message={errorMessage(detailQuery.error)}
                    onRetry={() => void detailQuery.refetch()}
                  />
                ) : (
                  <PurchaseOrderDetailPanel
                    po={detailQuery.data}
                    vendor={vendorMap.get(detailQuery.data.vendor_id)}
                  />
                )}
                {vendorsQuery.isError ? (
                  <InlineNotice tone="warning" className="mt-4">
                    Vendor master details could not be loaded. Purchase order balances are still
                    current.
                  </InlineNotice>
                ) : null}
              </div>
            </div>
          )}
        </>
      )}
    </div>
  );
}
