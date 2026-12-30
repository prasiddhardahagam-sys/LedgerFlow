import { ShieldCheck } from "lucide-react";

import { fieldLabel, findingCodeLabel, stageLabel } from "../lib/labels";
import type { Finding } from "../types/api";
import { PolicyBadge } from "./badges";
import { cx } from "./ui";

const POLICY_STYLES: Record<Finding["policy"], string> = {
  HARD_REJECT: "border-l-rose-400 bg-rose-50/50",
  REVIEW_BLOCKING: "border-l-orange-400 bg-orange-50/50",
  REVIEW_OVERRIDEABLE: "border-l-amber-400 bg-amber-50/50",
  INFO: "border-l-sky-400 bg-sky-50/40",
};

export function FindingsList({
  findings,
  emptyMessage = "No findings were recorded.",
  compact = false,
}: {
  findings: Finding[];
  emptyMessage?: string;
  compact?: boolean;
}) {
  if (findings.length === 0) {
    return (
      <div className="flex items-center gap-2.5 rounded-xl border border-emerald-200/70 bg-emerald-50/50 px-4 py-3 text-sm text-emerald-800">
        <ShieldCheck className="h-4 w-4 shrink-0 text-emerald-600" aria-hidden="true" />
        <span>{emptyMessage}</span>
      </div>
    );
  }

  return (
    <div className={cx("space-y-2.5", compact && "space-y-2")}>
      {findings.map((finding) => (
        <article
          key={finding.id}
          className={cx(
            "rounded-xl border border-slate-200/80 border-l-4 bg-white p-4 shadow-sm",
            POLICY_STYLES[finding.policy],
            compact && "p-3",
          )}
        >
          <div className="flex flex-wrap items-center gap-2">
            <PolicyBadge policy={finding.policy} />
            <span className="font-mono text-[11px] font-semibold uppercase tracking-wide text-slate-500">
              {findingCodeLabel(finding.code)}
            </span>
            <span className="ml-auto text-[11px] font-medium text-slate-400">
              {stageLabel(finding.stage)}
              {finding.field ? ` · ${fieldLabel(finding.field)}` : ""}
            </span>
          </div>
          <p className="mt-2 text-sm leading-relaxed text-slate-700">{finding.message}</p>
          {finding.details && Object.keys(finding.details).length > 0 ? (
            <details className="mt-2.5 text-xs text-slate-500">
              <summary className="cursor-pointer select-none font-medium text-slate-500 hover:text-slate-700">
                Technical details
              </summary>
              <pre className="mt-2 max-h-52 overflow-auto rounded-lg bg-slate-950/95 p-3 font-mono text-[11px] leading-relaxed text-slate-200">
                {JSON.stringify(finding.details, null, 2)}
              </pre>
            </details>
          ) : null}
        </article>
      ))}
    </div>
  );
}

export function FindingCodeChips({ codes }: { codes: string[] }) {
  if (codes.length === 0) return null;
  return (
    <div className="flex flex-wrap gap-1.5">
      {codes.map((code) => (
        <span
          key={code}
          className="rounded-md bg-slate-100 px-2 py-0.5 font-mono text-[10px] font-medium uppercase tracking-wide text-slate-600"
        >
          {findingCodeLabel(code)}
        </span>
      ))}
    </div>
  );
}
