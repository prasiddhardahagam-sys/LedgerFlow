import { useQuery, useQueryClient } from "@tanstack/react-query";
import {
  AlertTriangle,
  ArrowLeft,
  ArrowRight,
  CheckCircle2,
  Clock3,
  FileText,
  Play,
  RefreshCw,
  ShieldAlert,
  Wifi,
  WifiOff,
} from "lucide-react";
import { useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";

import { DecisionPanel } from "../components/DecisionPanel";
import { ExtractedDataPanel } from "../components/ExtractedDataPanel";
import { FindingsList } from "../components/FindingsList";
import { StageTimeline } from "../components/StageTimeline";
import {
  DecisionBadge,
  InvoiceStatusBadge,
  Pill,
  RunStatusBadge,
} from "../components/badges";
import {
  Button,
  Card,
  ErrorState,
  InlineNotice,
  LoadingState,
  PageHeader,
  SectionTitle,
  buttonClass,
  cx,
} from "../components/ui";
import { useRunStream } from "../hooks/useRunStream";
import {
  formatDateTime,
  formatMoney,
  formatRelativeTime,
  formatTime,
  clampPercent,
} from "../lib/format";
import { STAGE_META, activityTitle, eventLabel, stageLabel } from "../lib/labels";
import {
  errorMessage,
  getInvoice,
  getRun,
  processInvoice,
} from "../services/api";
import type { AuditEvent, RunDetail } from "../types/api";

function eventSnippet(event: AuditEvent): string | null {
  const details = event.details;
  if (!details) return null;
  if (typeof details.message === "string") return details.message;
  if (typeof details.reason === "string") return details.reason;
  if (typeof details.next_action === "string") return details.next_action;
  if (typeof details.summary === "string") return details.summary;
  return null;
}

function connectionCopy(
  connection: ReturnType<typeof useRunStream>["connection"],
  run: RunDetail,
): { label: string; tone: "emerald" | "amber" | "slate" | "rose" } {
  if (run.status === "FAILED") return { label: "Run failed", tone: "rose" };
  if (run.status === "COMPLETED") return { label: "Run complete", tone: "emerald" };
  if (connection === "live") return { label: "Live updates", tone: "emerald" };
  if (connection === "reconnecting") return { label: "Reconnecting…", tone: "amber" };
  if (connection === "connecting") return { label: "Connecting…", tone: "slate" };
  return { label: "Waiting for processing", tone: "slate" };
}

const STREAM_TONE_CLASSES = {
  emerald: "border-emerald-200 bg-emerald-50 text-emerald-700",
  amber: "border-amber-200 bg-amber-50 text-amber-800",
  rose: "border-rose-200 bg-rose-50 text-rose-700",
  slate: "border-slate-200 bg-slate-50 text-slate-600",
};

export function LiveProcessingPage() {
  const params = useParams<{ runId: string }>();
  const runId = Number(params.runId);
  const validId = Number.isInteger(runId) && runId > 0;
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const [actionError, setActionError] = useState<string | null>(null);
  const [acting, setActing] = useState(false);

  const runQuery = useQuery({
    queryKey: ["run", runId],
    queryFn: () => getRun(runId),
    enabled: validId,
  });
  const run = runQuery.data;
  const terminal = run?.status === "COMPLETED" || run?.status === "FAILED";

  const invoiceQuery = useQuery({
    queryKey: ["invoice", run?.invoice_id],
    queryFn: () => getInvoice(run!.invoice_id),
    enabled: Boolean(run?.invoice_id),
  });
  const invoice = invoiceQuery.data;

  const stream = useRunStream(validId ? runId : null, Boolean(run && !terminal));

  if (!validId) {
    return (
      <ErrorState
        title="Invalid run reference"
        message="The processing run identifier in the address is not valid."
      />
    );
  }

  if (runQuery.isLoading) return <LoadingState label="Loading processing run…" />;
  if (runQuery.isError || !run) {
    return (
      <ErrorState
        title="Processing run unavailable"
        message={errorMessage(runQuery.error)}
        onRetry={() => void runQuery.refetch()}
      />
    );
  }

  const combinedEventsMap = new Map<number, AuditEvent>();
  for (const event of run.audit_events) combinedEventsMap.set(event.id, event);
  for (const event of stream.events) combinedEventsMap.set(event.id, event);
  const combinedEvents = [...combinedEventsMap.values()].sort((a, b) => a.id - b.id);

  const completedStages = run.stages.filter((stage) => stage.status === "completed").length;
  const progress = clampPercent((completedStages / STAGE_META.length) * 100);
  const liveCopy = connectionCopy(stream.connection, run);
  const isQueued = run.status === "QUEUED";
  const needsReview =
    run.decision === "NEEDS_REVIEW" || invoice?.status === "NEEDS_REVIEW";

  const startOrRetry = async () => {
    setActing(true);
    setActionError(null);
    try {
      const response = await processInvoice(run.invoice_id);
      void queryClient.invalidateQueries({ queryKey: ["run", runId] });
      void queryClient.invalidateQueries({ queryKey: ["invoice", run.invoice_id] });
      void queryClient.invalidateQueries({ queryKey: ["dashboard"] });
      if (response.run.id !== runId) {
        navigate(`/runs/${response.run.id}`);
      }
    } catch (error) {
      setActionError(errorMessage(error));
    } finally {
      setActing(false);
    }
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
        eyebrow={`Processing run · RUN-${String(run.id).padStart(4, "0")}`}
        title={invoice?.original_filename ?? `Invoice ${run.invoice_id}`}
        description={`Attempt ${run.attempt} · ${run.trigger.toLowerCase()} trigger · Started ${formatDateTime(run.started_at ?? run.created_at)}`}
        actions={
          <>
            {isQueued ? (
              <Button onClick={() => void startOrRetry()} loading={acting}>
                <Play className="h-4 w-4" aria-hidden="true" />
                Start processing
              </Button>
            ) : null}
            {run.status === "FAILED" ? (
              <Button variant="secondary" onClick={() => void startOrRetry()} loading={acting}>
                <RefreshCw className="h-4 w-4" aria-hidden="true" />
                Retry processing
              </Button>
            ) : null}
            {needsReview ? (
              <Link to={`/review/${run.invoice_id}`} className={buttonClass("primary")}>
                <ShieldAlert className="h-4 w-4" aria-hidden="true" />
                Review invoice
              </Link>
            ) : null}
            {terminal ? (
              <Link
                to={`/invoices/${run.invoice_id}`}
                className={buttonClass(needsReview ? "secondary" : "primary")}
              >
                Invoice details
                <ArrowRight className="h-4 w-4" aria-hidden="true" />
              </Link>
            ) : null}
          </>
        }
      />

      {actionError ? (
        <InlineNotice tone="danger" title="Action failed" className="mb-5">
          {actionError}
        </InlineNotice>
      ) : null}

      <Card className="mb-6 overflow-hidden">
        <div className="flex flex-col gap-4 p-5 lg:flex-row lg:items-center lg:justify-between">
          <div className="flex flex-wrap items-center gap-2.5">
            <RunStatusBadge status={run.status} />
            <DecisionBadge decision={run.decision} />
            {invoice ? <InvoiceStatusBadge status={invoice.status} /> : null}
            <span
              className={cx(
                "inline-flex items-center gap-1.5 rounded-full border px-2.5 py-1 text-[11px] font-semibold",
                STREAM_TONE_CLASSES[liveCopy.tone],
              )}
            >
              {liveCopy.tone === "emerald" ? (
                <Wifi
                  className={cx("h-3.5 w-3.5", !terminal && "soft-pulse")}
                  aria-hidden="true"
                />
              ) : liveCopy.label.startsWith("Run") ? (
                <CheckCircle2 className="h-3.5 w-3.5" aria-hidden="true" />
              ) : (
                <WifiOff className="h-3.5 w-3.5" aria-hidden="true" />
              )}
              {liveCopy.label}
            </span>
          </div>
          <div className="flex flex-wrap items-center gap-4 text-xs text-slate-500">
            {invoice ? (
              <>
                <span>
                  <span className="text-slate-400">Vendor </span>
                  <span className="font-semibold text-slate-700">
                    {invoice.vendor_name ?? "Unidentified"}
                  </span>
                </span>
                <span>
                  <span className="text-slate-400">Total </span>
                  <span className="font-semibold tabular-nums text-slate-800">
                    {formatMoney(invoice.total_amount, invoice.currency)}
                  </span>
                </span>
              </>
            ) : null}
            {invoice?.invoice_number ? (
              <span>
                <span className="text-slate-400">Invoice # </span>
                <span className="font-semibold text-slate-700">{invoice.invoice_number}</span>
              </span>
            ) : null}
          </div>
        </div>
        <div className="border-t border-slate-100 bg-slate-50/60 px-5 py-4">
          <div className="mb-2 flex flex-wrap items-center justify-between gap-2 text-xs">
            <span className="font-semibold text-slate-700">
              {completedStages} of {STAGE_META.length} stages complete
            </span>
            <span className="text-slate-500">
              {run.completed_at
                ? `Finished ${formatRelativeTime(run.completed_at)}`
                : run.started_at
                  ? `Running for ${formatRelativeTime(run.started_at).replace(" ago", "")}`
                  : "Waiting to start"}
            </span>
          </div>
          <div className="h-2 overflow-hidden rounded-full bg-slate-200">
            <div
              className={cx(
                "h-full rounded-full transition-all duration-500",
                run.status === "FAILED"
                  ? "bg-rose-500"
                  : run.status === "COMPLETED"
                    ? "bg-emerald-500"
                    : "bg-indigo-500",
              )}
              style={{ width: `${progress}%` }}
            />
          </div>
        </div>
      </Card>

      {isQueued ? (
        <InlineNotice tone="info" title="This run is queued" className="mb-5">
          Processing hasn&apos;t started yet. Use <strong>Start processing</strong> above to launch
          the extraction pipeline; this page will update live over SSE.
        </InlineNotice>
      ) : null}

      {run.status === "FAILED" ? (
        <InlineNotice tone="danger" title="Processing failed" className="mb-5">
          {run.decision_reason ?? "The run could not complete. Inspect the findings and retry."}
          {run.next_action ? <span className="mt-1 block">{run.next_action}</span> : null}
        </InlineNotice>
      ) : null}

      <div className="grid grid-cols-1 gap-6 xl:grid-cols-[minmax(0,1.25fr)_minmax(0,0.9fr)]">
        <StageTimeline stages={run.stages} />

        <div className="space-y-6">
          {run.decision ? (
            <DecisionPanel
              decision={run.decision}
              reason={run.decision_reason}
              nextAction={run.next_action}
              explanation={run.explanation}
              findings={run.findings}
            />
          ) : run.status === "FAILED" ? (
            <Card className="border-rose-200 bg-rose-50/40 p-5">
              <div className="flex items-start gap-3">
                <span className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-white text-rose-600 shadow-sm ring-1 ring-rose-100">
                  <AlertTriangle className="h-5 w-5" aria-hidden="true" />
                </span>
                <div>
                  <p className="text-[11px] font-bold uppercase tracking-[0.16em] text-rose-600">
                    Processing failed
                  </p>
                  <p className="mt-1 text-sm font-semibold text-rose-950">
                    No decision was granted
                  </p>
                  <p className="mt-2 text-sm leading-relaxed text-rose-800">
                    {run.decision_reason ?? "An unexpected error interrupted processing."}
                  </p>
                  {run.next_action ? (
                    <p className="mt-2 text-sm leading-relaxed text-rose-700">
                      {run.next_action}
                    </p>
                  ) : null}
                </div>
              </div>
            </Card>
          ) : (
            <Card className="p-5">
              <div className="flex items-center gap-3">
                <span className="flex h-10 w-10 items-center justify-center rounded-xl bg-indigo-50 text-indigo-600">
                  {run.status === "RUNNING" ? (
                    <Clock3 className="h-5 w-5 soft-pulse" aria-hidden="true" />
                  ) : (
                    <Clock3 className="h-5 w-5" aria-hidden="true" />
                  )}
                </span>
                <div>
                  <p className="text-[11px] font-bold uppercase tracking-[0.16em] text-slate-400">
                    Decision
                  </p>
                  <p className="text-sm font-semibold text-slate-700">
                    {run.status === "RUNNING"
                      ? "Evaluating business rules and matching records…"
                      : "Waiting for processing to start"}
                  </p>
                </div>
              </div>
              <p className="mt-3 text-xs leading-relaxed text-slate-500">
                The final decision is recorded only after validation, vendor verification, PO
                matching, duplicate detection, and reconciliation complete.
              </p>
            </Card>
          )}

          <Card className="overflow-hidden">
            <div className="flex items-center justify-between gap-3 border-b border-slate-100 px-5 py-4">
              <SectionTitle
                icon={<ShieldAlert className="h-4 w-4" aria-hidden="true" />}
                title="Findings"
                description="Rules triggered during this run."
              />
              <span className="rounded-full bg-slate-100 px-2.5 py-1 text-[11px] font-bold text-slate-600">
                {run.findings.length}
              </span>
            </div>
            <div className="p-4">
              <FindingsList
                findings={run.findings}
                emptyMessage={
                  run.status === "RUNNING"
                    ? "No findings recorded so far."
                    : "No policy findings were raised for this run."
                }
                compact
              />
            </div>
          </Card>
        </div>
      </div>

      <div className="mt-6">
        <ExtractedDataPanel
          extraction={run.extraction_data}
          currency={invoice?.currency ?? null}
          title="Extracted invoice data"
        />
      </div>

      <Card className="mt-6 overflow-hidden">
        <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-100 px-5 py-4">
          <SectionTitle
            icon={<FileText className="h-4 w-4" aria-hidden="true" />}
            title="Audit trail"
            description="Every stage transition and event persisted for this run."
          />
          <span className="rounded-full bg-slate-100 px-2.5 py-1 text-[11px] font-bold text-slate-600">
            {combinedEvents.length} event{combinedEvents.length === 1 ? "" : "s"}
          </span>
        </div>
        {combinedEvents.length === 0 ? (
          <p className="px-5 py-6 text-sm text-slate-500">No events recorded yet.</p>
        ) : (
          <ol className="max-h-[420px] divide-y divide-slate-100 overflow-y-auto">
            {combinedEvents.map((event) => {
              const snippet = eventSnippet(event);
              const isFailure = event.event_type === "stage_failed";
              return (
                <li key={event.id} className="flex gap-3 px-5 py-3">
                  <span
                    className={cx(
                      "mt-1.5 h-2 w-2 shrink-0 rounded-full",
                      isFailure
                        ? "bg-rose-500"
                        : event.event_type === "run_completed" ||
                            event.event_type === "stage_completed"
                          ? "bg-emerald-500"
                          : event.event_type === "manual_review"
                            ? "bg-violet-500"
                            : "bg-indigo-400",
                    )}
                    aria-hidden="true"
                  />
                  <div className="min-w-0 flex-1">
                    <div className="flex flex-wrap items-baseline justify-between gap-x-3 gap-y-0.5">
                      <p className="text-sm font-semibold text-slate-800">
                        {activityTitle(event)}
                      </p>
                      <time
                        dateTime={event.timestamp}
                        title={formatDateTime(event.timestamp)}
                        className="shrink-0 text-[11px] font-medium tabular-nums text-slate-400"
                      >
                        {formatTime(event.timestamp)}
                      </time>
                    </div>
                    <div className="mt-0.5 flex flex-wrap items-center gap-1.5 text-[11px] text-slate-500">
                      <Pill tone="slate" className="px-2 py-0.5 text-[10px]">
                        {event.event_type === "manual_review"
                          ? "Manual review"
                          : stageLabel(event.stage)}
                      </Pill>
                      <span>{eventLabel(event.event_type)}</span>
                      <span>·</span>
                      <span>{event.actor}</span>
                    </div>
                    {snippet ? (
                      <p className="mt-1 line-clamp-2 text-xs leading-relaxed text-slate-500">
                        {snippet}
                      </p>
                    ) : null}
                  </div>
                </li>
              );
            })}
          </ol>
        )}
      </Card>
    </div>
  );
}
