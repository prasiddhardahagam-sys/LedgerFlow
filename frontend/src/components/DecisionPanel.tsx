import type { ReactNode } from "react";
import { ArrowRight, CheckCircle2, Wallet } from "lucide-react";

import { formatMoney, formatPercent, formatNumber } from "../lib/format";
import { prettyLabel } from "../lib/labels";
import type { DecisionCounts, DecisionExplanation, Decision, Finding } from "../types/api";
import { BandBadge, DecisionBadge } from "./badges";
import { Card, cx } from "./ui";

function countFindings(findings: Finding[]): DecisionCounts {
  return {
    hard_reject: findings.filter((finding) => finding.policy === "HARD_REJECT").length,
    review_blocking: findings.filter((finding) => finding.policy === "REVIEW_BLOCKING").length,
    review_overrideable: findings.filter((finding) => finding.policy === "REVIEW_OVERRIDEABLE").length,
    info: findings.filter((finding) => finding.policy === "INFO").length,
    total: findings.length,
  };
}

const DECISION_SURFACE: Record<
  Decision,
  { wrapper: string; icon: ReactNode; eyebrow: string }
> = {
  APPROVED: {
    wrapper: "border-emerald-200 bg-gradient-to-br from-emerald-50 to-white",
    icon: <CheckCircle2 className="h-5 w-5 text-emerald-600" aria-hidden="true" />,
    eyebrow: "text-emerald-700",
  },
  NEEDS_REVIEW: {
    wrapper: "border-amber-200 bg-gradient-to-br from-amber-50 to-white",
    icon: <Wallet className="h-5 w-5 text-amber-600" aria-hidden="true" />,
    eyebrow: "text-amber-700",
  },
  REJECTED: {
    wrapper: "border-rose-200 bg-gradient-to-br from-rose-50 to-white",
    icon: <Wallet className="h-5 w-5 text-rose-600" aria-hidden="true" />,
    eyebrow: "text-rose-700",
  },
};

export function DecisionPanel({
  decision,
  reason,
  nextAction,
  explanation,
  findings = [],
  compact = false,
}: {
  decision: Decision | null | undefined;
  reason?: string | null;
  nextAction?: string | null;
  explanation?: DecisionExplanation | null;
  findings?: Finding[];
  compact?: boolean;
}) {
  if (!decision) {
    return (
      <Card className={cx("p-5", compact && "p-4")}>
        <div className="flex items-center gap-3">
          <span className="flex h-9 w-9 items-center justify-center rounded-xl bg-slate-100 text-slate-400">
            <Wallet className="h-4 w-4" aria-hidden="true" />
          </span>
          <div>
            <p className="text-[11px] font-bold uppercase tracking-wider text-slate-400">
              Decision
            </p>
            <p className="text-sm font-semibold text-slate-600">Awaiting final evaluation</p>
          </div>
        </div>
      </Card>
    );
  }

  const surface = DECISION_SURFACE[decision];
  const counts = explanation?.summary ?? countFindings(findings);
  const resolvedReason = reason ?? explanation?.reason ?? null;
  const resolvedNext = nextAction ?? explanation?.next_action ?? null;

  return (
    <section className={cx("rounded-2xl border p-5 shadow-sm", surface.wrapper, compact && "p-4")}>
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-3">
          <span className="flex h-10 w-10 items-center justify-center rounded-xl bg-white shadow-sm ring-1 ring-black/5">
            {surface.icon}
          </span>
          <div>
            <p className={cx("text-[11px] font-bold uppercase tracking-[0.16em]", surface.eyebrow)}>
              Decision
            </p>
            <div className="mt-1">
              <DecisionBadge decision={decision} />
            </div>
          </div>
        </div>
        <div className="flex flex-wrap gap-1.5 text-[11px]">
          {counts.hard_reject ? (
            <span className="rounded-full bg-rose-100 px-2.5 py-1 font-semibold text-rose-700">
              {counts.hard_reject} hard reject
            </span>
          ) : null}
          {counts.review_blocking ? (
            <span className="rounded-full bg-orange-100 px-2.5 py-1 font-semibold text-orange-700">
              {counts.review_blocking} blocking
            </span>
          ) : null}
          {counts.review_overrideable ? (
            <span className="rounded-full bg-amber-100 px-2.5 py-1 font-semibold text-amber-700">
              {counts.review_overrideable} overrideable
            </span>
          ) : null}
          {counts.info ? (
            <span className="rounded-full bg-sky-100 px-2.5 py-1 font-semibold text-sky-700">
              {counts.info} info
            </span>
          ) : null}
          {!counts.hard_reject &&
          !counts.review_blocking &&
          !counts.review_overrideable &&
          !counts.info ? (
            <span className="rounded-full bg-emerald-100 px-2.5 py-1 font-semibold text-emerald-700">
              No findings
            </span>
          ) : null}
        </div>
      </div>

      {resolvedReason ? (
        <p className="mt-4 text-sm leading-relaxed text-slate-800">{resolvedReason}</p>
      ) : null}

      {resolvedNext ? (
        <div className="mt-3 flex items-start gap-2 rounded-xl bg-white/70 px-3.5 py-2.5 text-sm text-slate-700 ring-1 ring-black/5">
          <ArrowRight className="mt-0.5 h-4 w-4 shrink-0 text-slate-400" aria-hidden="true" />
          <span>
            <span className="font-semibold">Next step: </span>
            {resolvedNext}
          </span>
        </div>
      ) : null}
    </section>
  );
}

interface BalanceShape {
  po_total_amount?: string | number;
  consumed_before?: string | number;
  remaining_before?: string | number;
  invoice_total?: string | number;
  cumulative_after?: string | number;
  remaining_after?: string | number;
  tolerance_percentage?: string | number;
  band?: string;
}

interface TaxShape {
  invoice_subtotal?: string | number;
  invoice_tax_amount?: string | number;
  po_subtotal?: string | number;
  po_tax_amount?: string | number;
  invoice_tax_rate_percentage?: string | number;
  po_tax_rate_percentage?: string | number;
  difference_percentage_points?: string | number;
  tolerance_percentage_points?: string | number;
  band?: string;
}

function Row({
  label,
  value,
  strong = false,
}: {
  label: string;
  value: ReactNode;
  strong?: boolean;
}) {
  return (
    <div className="flex items-center justify-between gap-4 py-1.5">
      <span className="text-xs text-slate-500">{label}</span>
      <span className={cx("text-right text-xs tabular-nums", strong ? "font-bold text-slate-900" : "font-medium text-slate-700")}>
        {value}
      </span>
    </div>
  );
}

export function ReconciliationPanel({
  data,
  currency = "INR",
}: {
  data: import("../types/api").ReconciliationData | null;
  currency?: string | null;
}) {
  if (!data) {
    return (
      <Card className="p-5">
        <h2 className="text-base font-semibold text-slate-950">Reconciliation</h2>
        <p className="mt-2 rounded-xl border border-dashed border-slate-200 px-4 py-4 text-sm text-slate-500">
          Reconciliation results will appear after the reconciliation stage completes.
        </p>
      </Card>
    );
  }

  if (data.status === "skipped") {
    return (
      <Card className="p-5">
        <h2 className="text-base font-semibold text-slate-950">Reconciliation</h2>
        <p className="mt-2 rounded-xl border border-amber-200 bg-amber-50/60 px-4 py-3 text-sm text-amber-800">
          Reconciliation was skipped: {prettyLabel(String(data.reason ?? "no usable purchase order"))}.
        </p>
      </Card>
    );
  }

  const balance = (data.balance ?? {}) as BalanceShape;
  const tax = (data.tax ?? {}) as TaxShape;
  const lines = data.line_items ?? [];

  return (
    <Card className="overflow-hidden">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-100 px-5 py-4">
        <div>
          <h2 className="text-base font-semibold text-slate-950">Reconciliation</h2>
          <p className="mt-0.5 text-sm text-slate-500">
            Budget, tax, and line-item comparison against the matched PO.
          </p>
        </div>
        <BandBadge band={balance.band} />
      </div>

      <div className="grid gap-4 p-4 sm:p-5 lg:grid-cols-2">
        <div className="rounded-xl border border-slate-200 bg-slate-50/40 p-4">
          <div className="mb-2 flex items-center justify-between">
            <h3 className="text-sm font-semibold text-slate-900">PO balance</h3>
            <BandBadge band={balance.band} />
          </div>
          <div className="divide-y divide-slate-100">
            <Row label="PO total" value={formatMoney(balance.po_total_amount, currency)} />
            <Row label="Consumed before" value={formatMoney(balance.consumed_before, currency)} />
            <Row label="Remaining before" value={formatMoney(balance.remaining_before, currency)} />
            <Row label="This invoice" value={formatMoney(balance.invoice_total, currency)} />
            <Row
              label="Cumulative after"
              value={formatMoney(balance.cumulative_after, currency)}
              strong
            />
            {balance.remaining_after !== undefined ? (
              <Row label="Remaining after" value={formatMoney(balance.remaining_after, currency)} />
            ) : null}
            <Row
              label="Tolerance"
              value={
                balance.tolerance_percentage !== undefined
                  ? `${formatNumber(balance.tolerance_percentage, 2)}%`
                  : "—"
              }
            />
          </div>
        </div>

        <div className="rounded-xl border border-slate-200 bg-slate-50/40 p-4">
          <div className="mb-2 flex items-center justify-between">
            <h3 className="text-sm font-semibold text-slate-900">Tax comparison</h3>
            <BandBadge band={tax.band} />
          </div>
          <div className="divide-y divide-slate-100">
            <Row label="Invoice subtotal" value={formatMoney(tax.invoice_subtotal, currency)} />
            <Row label="PO subtotal" value={formatMoney(tax.po_subtotal, currency)} />
            <Row label="Invoice tax" value={formatMoney(tax.invoice_tax_amount, currency)} />
            <Row label="PO tax" value={formatMoney(tax.po_tax_amount, currency)} />
            <Row
              label="Tax rate"
              value={
                tax.invoice_tax_rate_percentage !== undefined &&
                tax.invoice_tax_rate_percentage !== null
                  ? `${formatPercent(Number(tax.invoice_tax_rate_percentage), 2)} vs ${
                      tax.po_tax_rate_percentage !== undefined && tax.po_tax_rate_percentage !== null
                        ? formatPercent(Number(tax.po_tax_rate_percentage), 2)
                        : "—"
                    }`
                  : "—"
              }
            />
            <Row
              label="Rate difference"
              value={
                tax.difference_percentage_points !== undefined &&
                tax.difference_percentage_points !== null
                  ? `${Number(tax.difference_percentage_points) > 0 ? "+" : ""}${Number(
                      tax.difference_percentage_points,
                    ).toFixed(2)} pp`
                  : "—"
              }
            />
            <Row
              label="Tolerance"
              value={
                tax.tolerance_percentage_points !== undefined
                  ? `${formatNumber(tax.tolerance_percentage_points, 2)} pp`
                  : "—"
              }
            />
          </div>
        </div>
      </div>

      <div className="border-t border-slate-100 px-4 py-4 sm:px-5">
        <h3 className="mb-2.5 text-sm font-semibold text-slate-900">Line-item reconciliation</h3>
        {lines.length === 0 ? (
          <p className="rounded-xl border border-dashed border-slate-200 px-4 py-3 text-sm text-slate-500">
            No invoice line items were available for reconciliation.
          </p>
        ) : (
          <div className="overflow-x-auto rounded-xl border border-slate-200">
            <table className="w-full min-w-[760px] text-left text-sm">
              <thead className="bg-slate-50 text-[11px] uppercase tracking-wide text-slate-500">
                <tr>
                  <th className="px-3.5 py-2.5 font-semibold">#</th>
                  <th className="px-3.5 py-2.5 font-semibold">Invoice line</th>
                  <th className="px-3.5 py-2.5 font-semibold">PO line</th>
                  <th className="px-3.5 py-2.5 font-semibold">Match</th>
                  <th className="px-3.5 py-2.5 text-right font-semibold">Unit price</th>
                  <th className="px-3.5 py-2.5 text-right font-semibold">Price check</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {lines.map((raw, index) => {
                  const entry = raw as Record<string, unknown>;
                  const priceCheck = (entry.unit_price_check && typeof entry.unit_price_check === "object"
                    ? entry.unit_price_check
                    : {}) as Record<string, unknown>;
                  const matched = entry.matched === true;
                  const lineNumber = entry.invoice_line_number ?? index + 1;
                  return (
                    <tr key={`${lineNumber}-${index}`} className="align-top text-slate-700">
                      <td className="px-3.5 py-2.5 text-xs text-slate-400">{String(lineNumber)}</td>
                      <td className="px-3.5 py-2.5">
                        <p className="font-medium text-slate-900">
                          {String(entry.description ?? "Unlabelled item")}
                        </p>
                        <p className="mt-0.5 text-[11px] text-slate-400">
                          Qty {formatNumber(entry.quantity as string | number | null, 4)} · line total{" "}
                          {formatMoney(entry.total as string | number | null, currency)}
                        </p>
                      </td>
                      <td className="px-3.5 py-2.5">
                        {matched ? (
                          <>
                            <p className="font-medium text-slate-900">
                              {entry.po_line_number !== undefined
                                ? `Line ${String(entry.po_line_number)}`
                                : "Matched"}
                            </p>
                            <p className="mt-0.5 text-[11px] text-slate-400">
                              {String(entry.po_description ?? "")}
                            </p>
                          </>
                        ) : (
                          <span className="text-xs text-slate-400">
                            {prettyLabel(String(entry.reason ?? "unmatched"))}
                          </span>
                        )}
                      </td>
                      <td className="px-3.5 py-2.5">
                        <span
                          className={cx(
                            "inline-flex rounded-full px-2 py-0.5 text-[11px] font-semibold",
                            matched
                              ? "bg-emerald-50 text-emerald-700"
                              : "bg-rose-50 text-rose-700",
                          )}
                        >
                          {matched ? "Matched" : "Unmatched"}
                        </span>
                      </td>
                      <td className="px-3.5 py-2.5 text-right text-xs tabular-nums">
                        <div>{formatMoney(entry.unit_price as string | number | null, currency)}</div>
                        {matched ? (
                          <div className="text-slate-400">
                            PO {formatMoney(entry.po_unit_price as string | number | null, currency)}
                          </div>
                        ) : null}
                      </td>
                      <td className="px-3.5 py-2.5 text-right">
                        {matched ? (
                          <div className="flex flex-col items-end gap-1">
                            <BandBadge band={String(priceCheck.band ?? "not_evaluated")} />
                            {priceCheck.variance_percentage !== undefined &&
                            priceCheck.variance_percentage !== null ? (
                              <span className="text-[11px] tabular-nums text-slate-500">
                                {Number(priceCheck.variance_percentage) > 0 ? "+" : ""}
                                {Number(priceCheck.variance_percentage).toFixed(2)}%
                              </span>
                            ) : null}
                          </div>
                        ) : (
                          <span className="text-xs text-slate-400">—</span>
                        )}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </Card>
  );
}
