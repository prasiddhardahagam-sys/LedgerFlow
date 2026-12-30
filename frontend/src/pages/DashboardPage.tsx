import { useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Activity,
  ArrowRight,
  CheckCircle2,
  Clock3,
  FileText,
  RefreshCw,
  ShieldAlert,
  ShieldCheck,
  UploadCloud,
  UserCheck,
  XCircle,
} from "lucide-react";
import type { ReactNode } from "react";
import { Link } from "react-router-dom";

import { InvoiceStatusBadge, Pill } from "../components/badges";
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
  formatMoney,
  formatRelativeTime,
  formatDateTime,
} from "../lib/format";
import { STAGE_META, activityTitle, stageLabel } from "../lib/labels";
import { errorMessage, getDashboard, getReviewQueue } from "../services/api";
import type { RecentActivity } from "../types/api";

function ActivityGlyph({ event }: { event: RecentActivity }) {
  if (event.event_type === "manual_review") {
    return (
      <span className="flex h-8 w-8 items-center justify-center rounded-xl bg-violet-50 text-violet-600">
        <UserCheck className="h-4 w-4" aria-hidden="true" />
      </span>
    );
  }
  if (event.event_type === "stage_failed") {
    return (
      <span className="flex h-8 w-8 items-center justify-center rounded-xl bg-rose-50 text-rose-600">
        <XCircle className="h-4 w-4" aria-hidden="true" />
      </span>
    );
  }
  if (event.event_type === "run_completed") {
    return (
      <span className="flex h-8 w-8 items-center justify-center rounded-xl bg-emerald-50 text-emerald-600">
        <CheckCircle2 className="h-4 w-4" aria-hidden="true" />
      </span>
    );
  }
  if (event.event_type === "stage_completed") {
    return (
      <span className="flex h-8 w-8 items-center justify-center rounded-xl bg-indigo-50 text-indigo-600">
        <ShieldCheck className="h-4 w-4" aria-hidden="true" />
      </span>
    );
  }
  if (event.event_type === "stage_started") {
    return (
      <span className="flex h-8 w-8 items-center justify-center rounded-xl bg-slate-100 text-slate-500">
        <Clock3 className="h-4 w-4" aria-hidden="true" />
      </span>
    );
  }
  return (
    <span className="flex h-8 w-8 items-center justify-center rounded-xl bg-slate-100 text-slate-500">
      <Activity className="h-4 w-4" aria-hidden="true" />
    </span>
  );
}

function activitySnippet(event: RecentActivity): string | null {
  const details = event.details;
  if (!details) return null;
  if (event.event_type === "manual_review") {
    const reason = details.reason;
    return typeof reason === "string" ? reason : null;
  }
  if (event.event_type === "run_completed") {
    const next = details.next_action;
    return typeof next === "string" ? next : null;
  }
  if (event.event_type === "stage_started") return null;
  if (typeof details.summary === "string") return details.summary;
  return null;
}

interface StatCardProps {
  label: string;
  value: string | number;
  caption: string;
  icon: ReactNode;
  iconClass: string;
  to: string;
  accent: string;
}

function StatCard({ label, value, caption, icon, iconClass, to, accent }: StatCardProps) {
  return (
    <Link
      to={to}
      className="group relative overflow-hidden rounded-2xl border border-slate-200/80 bg-white p-5 shadow-[0_1px_2px_rgba(15,23,42,0.04),0_8px_24px_-16px_rgba(15,23,42,0.18)] transition hover:-translate-y-0.5 hover:border-slate-300 hover:shadow-[0_12px_32px_-18px_rgba(15,23,42,0.35)]"
    >
      <span className={cx("absolute inset-x-0 top-0 h-1", accent)} aria-hidden="true" />
      <div className="flex items-start justify-between gap-3">
        <div>
          <p className="text-[11px] font-bold uppercase tracking-[0.14em] text-slate-500">{label}</p>
          <p className="mt-2 text-3xl font-bold tracking-tight text-slate-950">{value}</p>
        </div>
        <span className={cx("flex h-10 w-10 items-center justify-center rounded-xl", iconClass)}>
          {icon}
        </span>
      </div>
      <p className="mt-3 text-xs leading-relaxed text-slate-500">{caption}</p>
      <span className="mt-3 inline-flex items-center gap-1 text-[11px] font-semibold text-indigo-600 opacity-0 transition group-hover:opacity-100">
        View details
        <ArrowRight className="h-3 w-3" aria-hidden="true" />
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

  if (dashboard.isLoading) return <LoadingState label="Loading your AP workspace…" />;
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
  const activity = data.recent_activity.slice(0, 10);
  const queueItems = (queue.data?.items ?? []).slice(0, 3);

  return (
    <div className="page-enter">
      <PageHeader
        eyebrow="Operations overview"
        title="Accounts payable, at a glance"
        description="Track every invoice from upload to a policy-controlled decision. Open items that need a human decision are collected in one place."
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

      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <StatCard
          label="Total invoices"
          value={data.total_invoices}
          caption={`${data.processing_invoices} processing · ${data.uploaded_invoices} waiting to start`}
          icon={<FileText className="h-5 w-5" aria-hidden="true" />}
          iconClass="bg-indigo-50 text-indigo-600"
          accent="bg-indigo-500"
          to="/invoices"
        />
        <StatCard
          label="Approved"
          value={data.approved_invoices}
          caption={`${formatMoney(data.approved_total_amount, "INR", { compact: true })} in approved invoice value`}
          icon={<CheckCircle2 className="h-5 w-5" aria-hidden="true" />}
          iconClass="bg-emerald-50 text-emerald-600"
          accent="bg-emerald-500"
          to="/invoices?status=APPROVED"
        />
        <StatCard
          label="Needs review"
          value={data.needs_review_invoices}
          caption="Waiting on a reviewer to inspect or override"
          icon={<ShieldAlert className="h-5 w-5" aria-hidden="true" />}
          iconClass="bg-amber-50 text-amber-600"
          accent="bg-amber-400"
          to="/review"
        />
        <StatCard
          label="Rejected"
          value={data.rejected_invoices}
          caption={`${data.failed_invoices} failed processing run${data.failed_invoices === 1 ? "" : "s"}`}
          icon={<XCircle className="h-5 w-5" aria-hidden="true" />}
          iconClass="bg-rose-50 text-rose-600"
          accent="bg-rose-500"
          to="/invoices?status=REJECTED"
        />
      </div>

      <div className="mt-6 grid grid-cols-1 gap-6 xl:grid-cols-[minmax(0,1.55fr)_minmax(320px,1fr)]">
        <Card className="overflow-hidden">
          <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-100 px-5 py-4">
            <SectionTitle
              icon={<Activity className="h-4 w-4" aria-hidden="true" />}
              title="Recent processing activity"
              description="Latest audit events across your invoice runs."
            />
            <Link
              to="/invoices"
              className="inline-flex items-center gap-1 text-xs font-semibold text-indigo-600 hover:text-indigo-700"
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
                const snippet = activitySnippet(event);
                const target = event.invoice_id
                  ? `/invoices/${event.invoice_id}`
                  : `/runs/${event.run_id}`;
                const reference =
                  event.invoice_number ?? event.original_filename ?? `Invoice #${event.invoice_id ?? "—"}`;
                return (
                  <li key={event.id}>
                    <Link
                      to={target}
                      className="flex items-start gap-3 px-5 py-3.5 transition hover:bg-slate-50/70"
                    >
                      <ActivityGlyph event={event} />
                      <div className="min-w-0 flex-1">
                        <div className="flex flex-wrap items-baseline justify-between gap-x-3 gap-y-0.5">
                          <p className="text-sm font-semibold text-slate-800">
                            {activityTitle(event)}
                          </p>
                          <time
                            dateTime={event.timestamp}
                            title={formatDateTime(event.timestamp)}
                            className="shrink-0 text-[11px] font-medium text-slate-400"
                          >
                            {formatRelativeTime(event.timestamp)}
                          </time>
                        </div>
                        <p className="mt-0.5 truncate text-xs text-slate-500">{reference}</p>
                        {snippet ? (
                          <p className="mt-1 line-clamp-2 text-xs leading-relaxed text-slate-500">
                            {snippet}
                          </p>
                        ) : null}
                        <div className="mt-1.5 flex flex-wrap items-center gap-1.5">
                          {event.event_type !== "manual_review" ? (
                            <Pill tone="slate" className="px-2 py-0.5 text-[10px]">
                              {stageLabel(event.stage)}
                            </Pill>
                          ) : (
                            <Pill tone="violet" className="px-2 py-0.5 text-[10px]">
                              Manual review
                            </Pill>
                          )}
                          {event.event_type === "manual_review" && event.details?.decision ? (
                            <Pill tone="slate" className="px-2 py-0.5 text-[10px]">
                              {String(event.details.decision)}
                            </Pill>
                          ) : null}
                        </div>
                      </div>
                    </Link>
                  </li>
                );
              })}
            </ul>
          )}
        </Card>

        <div className="space-y-6">
          <Card className="overflow-hidden">
            <div className="flex items-center justify-between gap-3 border-b border-slate-100 px-5 py-4">
              <SectionTitle
                icon={<ShieldAlert className="h-4 w-4" aria-hidden="true" />}
                title="Needs attention"
                description="Invoices waiting for human intervention."
              />
              {data.review_queue_count > 0 ? (
                <span className="rounded-full bg-amber-100 px-2.5 py-1 text-xs font-bold text-amber-800">
                  {data.review_queue_count}
                </span>
              ) : null}
            </div>
            <div className="p-4">
              {queue.isError ? (
                <InlineNotice tone="warning">
                  The review queue could not be loaded right now. Open the queue to retry.
                </InlineNotice>
              ) : queue.isLoading ? (
                <div className="space-y-2.5">
                  {[0, 1, 2].map((index) => (
                    <div key={index} className="h-20 animate-pulse rounded-xl bg-slate-100" />
                  ))}
                </div>
              ) : queueItems.length === 0 ? (
                <div className="flex flex-col items-center rounded-xl border border-dashed border-emerald-200 bg-emerald-50/40 px-4 py-7 text-center">
                  <span className="flex h-10 w-10 items-center justify-center rounded-full bg-emerald-100 text-emerald-600">
                    <CheckCircle2 className="h-5 w-5" aria-hidden="true" />
                  </span>
                  <p className="mt-2 text-sm font-semibold text-emerald-900">Review queue is clear</p>
                  <p className="mt-1 text-xs text-emerald-700">
                    Every processed invoice has been decided.
                  </p>
                </div>
              ) : (
                <ul className="space-y-2.5">
                  {queueItems.map((item) => (
                    <li key={item.id}>
                      <Link
                        to={`/review/${item.id}`}
                        className="block rounded-xl border border-slate-200 bg-white p-3.5 transition hover:border-indigo-300 hover:bg-indigo-50/30"
                      >
                        <div className="flex items-start justify-between gap-2">
                          <div className="min-w-0">
                            <p className="truncate text-sm font-semibold text-slate-900">
                              {item.vendor_name ?? "Unknown vendor"}
                            </p>
                            <p className="mt-0.5 truncate text-xs text-slate-500">
                              {item.invoice_number ?? item.original_filename}
                            </p>
                          </div>
                          <InvoiceStatusBadge status={item.status} />
                        </div>
                        <div className="mt-2.5 flex flex-wrap items-center gap-1.5">
                          {item.hard_reject_count > 0 ? (
                            <Pill tone="rose" className="px-2 py-0.5 text-[10px]">
                              {item.hard_reject_count} hard reject
                            </Pill>
                          ) : null}
                          {item.review_blocking_count > 0 ? (
                            <Pill tone="orange" className="px-2 py-0.5 text-[10px]">
                              {item.review_blocking_count} blocking
                            </Pill>
                          ) : null}
                          {item.review_overrideable_count > 0 ? (
                            <Pill tone="amber" className="px-2 py-0.5 text-[10px]">
                              {item.review_overrideable_count} overrideable
                            </Pill>
                          ) : null}
                          <span className="ml-auto text-xs font-semibold tabular-nums text-slate-700">
                            {formatMoney(item.total_amount, item.currency)}
                          </span>
                        </div>
                      </Link>
                    </li>
                  ))}
                </ul>
              )}
              {data.review_queue_count > 0 ? (
                <Link
                  to="/review"
                  className={buttonClass("secondary", "mt-3 w-full")}
                >
                  Open review queue
                  <ArrowRight className="h-4 w-4" aria-hidden="true" />
                </Link>
              ) : null}
            </div>
          </Card>

          <Card className="overflow-hidden bg-slate-950 text-white">
            <div className="px-5 py-5">
              <p className="text-[11px] font-bold uppercase tracking-[0.16em] text-indigo-300">
                Processing pipeline
              </p>
              <h2 className="mt-1.5 text-base font-semibold text-white">
                From PDF to policy-controlled decision
              </h2>
              <p className="mt-1.5 text-sm leading-relaxed text-slate-400">
                Every stage is recorded with timestamps, findings, and an audit event you can inspect later.
              </p>
              <ol className="mt-4 grid grid-cols-2 gap-x-3 gap-y-2.5">
                {STAGE_META.map((stage, index) => (
                  <li key={stage.key} className="flex items-center gap-2">
                    <span className="flex h-5 w-5 shrink-0 items-center justify-center rounded-md bg-white/10 text-[10px] font-bold text-indigo-200">
                      {index + 1}
                    </span>
                    <span className="truncate text-xs text-slate-300">{stage.label}</span>
                  </li>
                ))}
              </ol>
              <Link
                to="/upload"
                className="mt-5 inline-flex w-full items-center justify-center gap-2 rounded-xl bg-indigo-500 px-4 py-2.5 text-sm font-semibold text-white transition hover:bg-indigo-400"
              >
                <UploadCloud className="h-4 w-4" aria-hidden="true" />
                Process a new invoice
              </Link>
            </div>
          </Card>
        </div>
      </div>
    </div>
  );
}
