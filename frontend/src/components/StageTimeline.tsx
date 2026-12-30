import {
  AlertTriangle,
  CheckCircle2,
  Circle,
  Loader2,
  XCircle,
} from "lucide-react";

import { formatBytes, formatDuration, formatTime } from "../lib/format";
import { STAGE_META, prettyLabel } from "../lib/labels";
import type { StageSummary } from "../types/api";
import { FindingCodeChips } from "./FindingsList";
import { Card, cx } from "./ui";

interface Fact {
  label: string;
  value: string;
}

function record(value: unknown): Record<string, unknown> | null {
  return value && typeof value === "object" ? (value as Record<string, unknown>) : null;
}

function fact(label: string, value: unknown): Fact | null {
  if (value === null || value === undefined || value === "" || typeof value === "object") return null;
  if (typeof value === "boolean") return { label, value: value ? "Yes" : "No" };
  return { label, value: String(value) };
}

function stageFacts(stage: StageSummary): Fact[] {
  const summary = record(stage.summary);
  if (!summary) return [];
  const result = record(summary.result);
  switch (stage.stage) {
    case "upload":
      return [
        fact("File", summary.filename),
        fact("Size", typeof summary.size_bytes === "number" ? formatBytes(summary.size_bytes) : null),
      ].filter((item): item is Fact => item !== null);
    case "extraction":
      return [
        fact("Method", summary.method),
        fact("Pages", summary.page_count),
        fact("OCR", summary.ocr_used),
        fact("LLM", summary.llm_used),
      ].filter((item): item is Fact => item !== null);
    case "validation": {
      const arithmetic = record(summary.arithmetic);
      if (!arithmetic) return [];
      const facts: Fact[] = [];
      for (const key of ["subtotal_plus_tax", "line_items_total", "ok", "match"]) {
        const entry = fact(prettyLabel(key), arithmetic[key]);
        if (entry) facts.push(entry);
      }
      return facts;
    }
    case "vendor_verification": {
      if (!result) return [];
      const matched = record(result.matched_vendor);
      return [
        fact("Method", result.method),
        fact("Vendor", matched?.name),
        fact("Name score", result.name_similarity),
      ].filter((item): item is Fact => item !== null);
    }
    case "po_matching": {
      if (!result) return [];
      const po = record(result.purchase_order);
      return [
        fact("Method", result.method),
        fact("Purchase order", po?.po_number),
        fact("Reason", result.reason),
      ].filter((item): item is Fact => item !== null);
    }
    case "duplicate_detection":
      return [
        fact("Exact duplicate", summary.exact_duplicate),
        fact("Potential duplicate", summary.potential_duplicate),
        fact("Exact matches", summary.exact_matches),
        fact("Fuzzy matches", summary.fuzzy_matches),
      ].filter((item): item is Fact => item !== null);
    case "reconciliation":
      return [
        fact("Status", summary.status),
        fact("Reconciled", summary.reconciled),
        fact("Balance", summary.balance_band),
        fact("Tax", summary.tax_band),
      ].filter((item): item is Fact => item !== null);
    case "decision":
      return [fact("Decision", summary.decision)].filter((item): item is Fact => item !== null);
    default:
      return [];
  }
}

function StatusGlyph({ status }: { status: StageSummary["status"] }) {
  if (status === "completed") {
    return <CheckCircle2 className="h-5 w-5 text-emerald-600" aria-hidden="true" />;
  }
  if (status === "running") {
    return <Loader2 className="h-5 w-5 animate-spin text-indigo-600" aria-hidden="true" />;
  }
  if (status === "failed") {
    return <XCircle className="h-5 w-5 text-rose-600" aria-hidden="true" />;
  }
  if (status === "interrupted") {
    return <AlertTriangle className="h-5 w-5 text-amber-600" aria-hidden="true" />;
  }
  return <Circle className="h-5 w-5 text-slate-300" aria-hidden="true" />;
}

const CARD_STATUS: Record<StageSummary["status"], string> = {
  completed: "border-slate-200 bg-white",
  running: "border-indigo-300 bg-indigo-50/50 ring-1 ring-indigo-100",
  failed: "border-rose-200 bg-rose-50/50",
  interrupted: "border-amber-200 bg-amber-50/50",
  pending: "border-slate-200/70 bg-slate-50/40",
};

export function StageTimeline({ stages }: { stages: StageSummary[] }) {
  const byStage = new Map(stages.map((stage) => [stage.stage, stage]));
  return (
    <Card className="overflow-hidden">
      <div className="border-b border-slate-100 px-5 py-4">
        <div className="flex items-center justify-between gap-3">
          <div>
            <h2 className="text-base font-semibold text-slate-950">Processing pipeline</h2>
            <p className="mt-0.5 text-sm text-slate-500">
              Eight deterministic stages with a complete audit trail.
            </p>
          </div>
          <span className="hidden rounded-full bg-slate-100 px-2.5 py-1 text-[11px] font-semibold text-slate-600 sm:inline-flex">
            {stages.filter((stage) => stage.status === "completed").length}/{STAGE_META.length} complete
          </span>
        </div>
      </div>
      <ol className="space-y-2.5 p-4 sm:p-5">
        {STAGE_META.map((meta, index) => {
          const stage: StageSummary = byStage.get(meta.key) ?? {
            stage: meta.key,
            status: "pending",
            started_at: null,
            completed_at: null,
            duration_ms: null,
            findings_count: null,
            finding_codes: [],
            summary: null,
            error: null,
          };
          const facts = stageFacts(stage);
          const isPending = stage.status === "pending";
          return (
            <li
              key={meta.key}
              className={cx(
                "flex gap-3 rounded-2xl border p-3.5 transition-colors sm:gap-4 sm:p-4",
                CARD_STATUS[stage.status],
              )}
            >
              <div
                className={cx(
                  "flex h-8 w-8 shrink-0 items-center justify-center rounded-full border text-xs font-bold sm:h-9 sm:w-9",
                  stage.status === "completed"
                    ? "border-emerald-200 bg-emerald-50 text-emerald-700"
                    : stage.status === "running"
                      ? "border-indigo-200 bg-white text-indigo-700"
                      : stage.status === "failed"
                        ? "border-rose-200 bg-white text-rose-700"
                        : "border-slate-200 bg-white text-slate-400",
                )}
              >
                {stage.status === "completed" || stage.status === "running" || stage.status === "failed" ? (
                  <StatusGlyph status={stage.status} />
                ) : (
                  String(index + 1).padStart(2, "0")
                )}
              </div>
              <div className="min-w-0 flex-1">
                <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
                  <h3
                    className={cx(
                      "text-sm font-semibold",
                      isPending ? "text-slate-500" : "text-slate-900",
                    )}
                  >
                    {meta.label}
                  </h3>
                  {stage.status !== "pending" ? (
                    <span
                      className={cx(
                        "rounded-full px-2 py-0.5 text-[10px] font-bold uppercase tracking-wide",
                        stage.status === "completed"
                          ? "bg-emerald-100 text-emerald-700"
                          : stage.status === "running"
                            ? "bg-indigo-100 text-indigo-700"
                            : stage.status === "failed"
                              ? "bg-rose-100 text-rose-700"
                              : "bg-amber-100 text-amber-700",
                      )}
                    >
                      {stage.status === "interrupted" ? "interrupted" : stage.status}
                    </span>
                  ) : null}
                  {stage.status === "running" ? (
                    <span className="text-[11px] font-medium text-indigo-600 soft-pulse">
                      Working…
                    </span>
                  ) : null}
                </div>
                <p className={cx("mt-0.5 text-xs", isPending ? "text-slate-400" : "text-slate-500")}>
                  {meta.description}
                </p>

                {stage.started_at ? (
                  <div className="mt-2 flex flex-wrap items-center gap-x-3 gap-y-1 text-[11px] text-slate-500">
                    <span>
                      Started <span className="font-medium text-slate-700">{formatTime(stage.started_at)}</span>
                    </span>
                    {stage.completed_at ? (
                      <span>
                        Finished{" "}
                        <span className="font-medium text-slate-700">{formatTime(stage.completed_at)}</span>
                      </span>
                    ) : null}
                    {stage.duration_ms !== null ? (
                      <span className="rounded-md bg-slate-100 px-1.5 py-0.5 font-medium text-slate-600">
                        {formatDuration(stage.duration_ms)}
                      </span>
                    ) : null}
                  </div>
                ) : null}

                {facts.length > 0 ? (
                  <div className="mt-2 flex flex-wrap gap-1.5">
                    {facts.map((item) => (
                      <span
                        key={`${item.label}-${item.value}`}
                        className="inline-flex max-w-full items-center gap-1 rounded-lg border border-slate-200/70 bg-white/80 px-2 py-0.5 text-[11px] text-slate-600"
                      >
                        <span className="text-slate-400">{item.label}</span>
                        <span className="truncate font-medium text-slate-700">{item.value}</span>
                      </span>
                    ))}
                  </div>
                ) : null}

                {stage.finding_codes.length > 0 ? (
                  <div className="mt-2">
                    <FindingCodeChips codes={stage.finding_codes} />
                  </div>
                ) : null}

                {stage.error ? (
                  <div className="mt-2.5 flex gap-2 rounded-lg border border-rose-200 bg-rose-50 px-3 py-2 text-xs text-rose-800">
                    <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0" aria-hidden="true" />
                    <span className="break-words">{stage.error}</span>
                  </div>
                ) : null}
              </div>
            </li>
          );
        })}
      </ol>
    </Card>
  );
}
