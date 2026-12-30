import { useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Activity,
  ArrowRight,
  CheckCircle2,
  RefreshCw,
  UploadCloud,
  UserCheck,
  XCircle,
} from "lucide-react";
import { Link } from "react-router-dom";

import { PixelIcon, type PixelIconName } from "../components/PixelIcon";
import {
  Card,
  EmptyState,
  ErrorState,
  InlineNotice,
  LoadingState,
  PageHeader,
  buttonClass,
  cx,
} from "../components/ui";
import { formatDateTime, formatMoney, formatRelativeTime } from "../lib/format";
import { activityTitle } from "../lib/labels";
import { errorMessage, getDashboard, getReviewQueue } from "../services/api";
import type { RecentActivity } from "../types/api";

function ActivityGlyph({ event }: { event: RecentActivity }) {
  const base = "flex h-7 w-7 shrink-0 items-center justify-center rounded-lg";

  if (event.event_type === "manual_review") {
    return (
      <span className={cx(base, "bg-violet-50 text-violet-600")}>
        <UserCheck className="h-3.5 w-3.5" aria-hidden="true" />
      </span>
    );
  }
  if (event.event_type === "stage_failed") {
    return (
      <span className={cx(base, "bg-rose-50 text-rose-600")}>
        <XCircle className="h-3.5 w-3.5" aria-hidden="true" />
      </span>
    );
  }
  if (event.event_type === "run_completed") {
    return (
      <span className={cx(base, "bg-emerald-50 text-emerald-600")}>
        <CheckCircle2 className="h-3.5 w-3.5" aria-hidden="true" />
      </span>
    );
  }
  return (
    <span className={cx(base, "bg-slate-100 text-slate-500")}>
      <Activity className="h-3.5 w-3.5" aria-hidden="true" />
    </span>
  );
}

function StatCard({
  label,
  value,
  icon,
  tone,
  to,
}: {
  label: string;
  value: number;
  icon: PixelIconName;
  tone: string;
  to: string;
}) {
  return (
    <Link
      to={to}
      className="group flex items-center justify-between gap-4 rounded-xl border border-slate-200/80 bg-white px-4 py-3.5 transition hover:border-slate-300"
    >
      <div className="min-w-0">
        <p className="font-mono text-[10px] font-medium uppercase tracking-[0.12em] text-slate-500">
          {label}
        </p>
        <p className="mt-1.5 text-2xl font-semibold tabular-nums tracking-[-0.03em] text-slate-950">
          {value}
        </p>
      </div>
      <span className={cx("flex h-9 w-9 shrink-0 items-center justify-center rounded-lg", tone)}>
        <PixelIcon name={icon} className="h-[18px] w-[18px]" />
      </span>
    </Link>
  );
}

export function DashboardPage() {
  const queryClient = useQueryClient();
  const dashboard = useQuery({
    queryKey: ["dashboard"],
    queryFn: getDashboard,
  });
  const queue = useQuery({
    queryKey: ["review-queue"],
    queryFn: getReviewQueue,
    staleTime: 15_000,
  });

  if (dashboard.isLoading) return <LoadingState label="Loading your AP workspace." />;
  if (dashboard.isError || !dashboard.data) {
    return (
      <ErrorState
        title="Dashboard unavailable"
        message={errorMessage(dashboard.error)}
        onRetry={() => void dashboard.refetch()}
      />
    );
  }

  const data = dashboard.data;
  const activity = data.recent_activity
    .filter((event) =>
      ["run_completed", "manual_review", "stage_failed"].includes(event.event_type),
    )
    .slice(0, 6);
  const queueItems = (queue.data?.items ?? []).slice(0, 3);

  return (
    <div className="page-enter">
      <PageHeader
        eyebrow="Operations overview"
        title="Accounts payable, at a glance"
        description="Invoice intake, checks, and decisions in one shared queue."
        actions={
          <>
            <button
              type="button"
              onClick={() => {
                void dashboard.refetch();
                void queryClient.invalidateQueries({ queryKey: ["review-queue"] });
              }}
              className={buttonClass("secondary")}
            >
              <RefreshCw
                className={cx("h-4 w-4", dashboard.isFetching && "animate-spin")}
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

      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-4">
        <StatCard
          label="Total invoices"
          value={data.total_invoices}
          icon="invoice"
          tone="bg-indigo-50 text-indigo-600"
          to="/invoices"
        />
        <StatCard
          label="Approved"
          value={data.approved_invoices}
          icon="check"
          tone="bg-emerald-50 text-emerald-600"
          to="/invoices?status=APPROVED"
        />
        <StatCard
          label="Needs review"
          value={data.needs_review_invoices}
          icon="alert"
          tone="bg-amber-50 text-amber-600"
          to="/review"
        />
        <StatCard
          label="Rejected"
          value={data.rejected_invoices}
          icon="reject"
          tone="bg-rose-50 text-rose-600"
          to="/invoices?status=REJECTED"
        />
      </div>

      <div className="mt-5 grid grid-cols-1 gap-5 xl:grid-cols-[minmax(0,1.5fr)_minmax(300px,1fr)]">
        <Card className="overflow-hidden">
          <div className="flex items-center justify-between gap-3 border-b border-slate-100 px-5 py-4">
            <div>
              <h2 className="text-sm font-semibold tracking-[-0.02em] text-slate-900">
                Recent activity
              </h2>
              <p className="mt-0.5 text-xs text-slate-500">
                Completed runs, failed checks, and manual reviews.
              </p>
            </div>
            <Link
              to="/invoices"
              className="inline-flex shrink-0 items-center gap-1 font-mono text-[11px] font-medium text-indigo-600 hover:text-indigo-700"
            >
              All invoices
              <ArrowRight className="h-3.5 w-3.5" aria-hidden="true" />
            </Link>
          </div>

          {activity.length === 0 ? (
            <div className="p-5">
              <EmptyState
                icon={<UploadCloud className="h-5 w-5" aria-hidden="true" />}
                title="No processing activity yet"
                description="Upload your first invoice to see extraction, validation, matching, and decisions recorded here."
                action={
                  <Link to="/upload" className={buttonClass("primary")}>
                    Upload invoice
                  </Link>
                }
              />
            </div>
          ) : (
            <ul className="divide-y divide-slate-100">
              {activity.map((event) => {
                const target = event.invoice_id
                  ? `/invoices/${event.invoice_id}`
                  : `/runs/${event.run_id}`;
                const reference =
                  event.invoice_number ??
                  event.original_filename ??
                  `Invoice #${event.invoice_id ?? "-"}`;

                return (
                  <li key={event.id}>
                    <Link
                      to={target}
                      className="flex items-start gap-3 px-5 py-3 transition hover:bg-slate-50/70"
                    >
                      <ActivityGlyph event={event} />
                      <div className="min-w-0 flex-1">
                        <div className="flex items-baseline justify-between gap-3">
                          <p className="truncate text-sm font-medium text-slate-800">
                            {activityTitle(event)}
                          </p>
                          <time
                            dateTime={event.timestamp}
                            title={formatDateTime(event.timestamp)}
                            className="shrink-0 font-mono text-[10px] text-slate-400"
                          >
                            {formatRelativeTime(event.timestamp)}
                          </time>
                        </div>
                        <p className="mt-0.5 truncate text-xs text-slate-500">{reference}</p>
                      </div>
                    </Link>
                  </li>
                );
              })}
            </ul>
          )}
        </Card>

        <Card className="overflow-hidden self-start">
          <div className="flex items-center justify-between gap-3 border-b border-slate-100 px-5 py-4">
            <div>
              <h2 className="text-sm font-semibold tracking-[-0.02em] text-slate-900">
                Needs attention
              </h2>
              <p className="mt-0.5 text-xs text-slate-500">Invoices waiting on a reviewer.</p>
            </div>
            {data.review_queue_count > 0 ? (
              <span className="rounded-full bg-amber-100 px-2 py-0.5 font-mono text-[10px] font-medium text-amber-800">
                {data.review_queue_count} open
              </span>
            ) : null}
          </div>

          {queue.isError ? (
            <div className="p-4">
              <InlineNotice tone="warning">
                The review queue could not be loaded right now.
              </InlineNotice>
            </div>
          ) : queue.isLoading ? (
            <div className="space-y-2.5 p-4">
              {[0, 1, 2].map((index) => (
                <div key={index} className="h-12 animate-pulse rounded-lg bg-slate-100" />
              ))}
            </div>
          ) : queueItems.length === 0 ? (
            <div className="px-5 py-8 text-center">
              <p className="text-sm text-slate-500">Nothing waiting for review.</p>
            </div>
          ) : (
            <ul className="divide-y divide-slate-100">
              {queueItems.map((item) => (
                <li key={item.id}>
                  <Link
                    to={`/review/${item.id}`}
                    className="flex items-center justify-between gap-3 px-5 py-3 transition hover:bg-slate-50/70"
                  >
                    <div className="min-w-0">
                      <p className="truncate text-sm font-medium text-slate-900">
                        {item.vendor_name ?? "Unknown vendor"}
                      </p>
                      <p className="mt-0.5 truncate text-xs text-slate-500">
                        {item.invoice_number ?? item.original_filename}
                      </p>
                    </div>
                    <div className="flex shrink-0 items-center gap-2.5">
                      <span className="font-mono text-xs font-medium tabular-nums text-slate-600">
                        {formatMoney(item.total_amount, item.currency)}
                      </span>
                      <ArrowRight className="h-3.5 w-3.5 text-slate-400" aria-hidden="true" />
                    </div>
                  </Link>
                </li>
              ))}
            </ul>
          )}

          {data.review_queue_count > 0 ? (
            <div className="border-t border-slate-100 px-5 py-3">
              <Link
                to="/review"
                className="inline-flex items-center gap-1 font-mono text-[11px] font-medium text-indigo-600 hover:text-indigo-700"
              >
                Open review queue
                <ArrowRight className="h-3.5 w-3.5" aria-hidden="true" />
              </Link>
            </div>
          ) : null}
        </Card>
      </div>
    </div>
  );
}
