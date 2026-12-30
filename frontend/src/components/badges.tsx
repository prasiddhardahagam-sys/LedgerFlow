import type { ReactNode } from "react";
import { AlertTriangle, CheckCircle2, Clock3, Loader2, ShieldAlert, XCircle } from "lucide-react";

import {
  FINDING_POLICY_LABEL,
  INVOICE_STATUS_LABEL,
  RUN_STATUS_LABEL,
  STAGE_STATUS_LABEL,
  prettyLabel,
} from "../lib/labels";
import type {
  Decision,
  FindingPolicy,
  InvoiceStatus,
  RunStatus,
  StageStatus,
  VendorStatus,
  PurchaseOrderStatus,
} from "../types/api";
import { cx } from "./ui";

export type PillTone =
  | "slate"
  | "indigo"
  | "emerald"
  | "amber"
  | "rose"
  | "sky"
  | "violet"
  | "orange";

const TONES: Record<PillTone, string> = {
  slate: "border-slate-200 bg-slate-100 text-slate-700",
  indigo: "border-indigo-200 bg-indigo-50 text-indigo-700",
  emerald: "border-emerald-200 bg-emerald-50 text-emerald-700",
  amber: "border-amber-200 bg-amber-50 text-amber-800",
  rose: "border-rose-200 bg-rose-50 text-rose-700",
  sky: "border-sky-200 bg-sky-50 text-sky-700",
  violet: "border-violet-200 bg-violet-50 text-violet-700",
  orange: "border-orange-200 bg-orange-50 text-orange-700",
};

export function Pill({
  tone = "slate",
  children,
  icon,
  className,
}: {
  tone?: PillTone;
  children: ReactNode;
  icon?: ReactNode;
  className?: string;
}) {
  return (
    <span
      className={cx(
        "inline-flex items-center gap-1.5 whitespace-nowrap rounded-full border px-2.5 py-1 font-mono text-[11px] font-medium leading-none tracking-[-0.01em]",
        TONES[tone],
        className,
      )}
    >
      {icon}
      {children}
    </span>
  );
}

export function InvoiceStatusBadge({ status }: { status: InvoiceStatus }) {
  if (status === "APPROVED") {
    return (
      <Pill tone="emerald" icon={<CheckCircle2 className="h-3.5 w-3.5" aria-hidden="true" />}>
        {INVOICE_STATUS_LABEL[status]}
      </Pill>
    );
  }
  if (status === "NEEDS_REVIEW") {
    return (
      <Pill tone="amber" icon={<AlertTriangle className="h-3.5 w-3.5" aria-hidden="true" />}>
        {INVOICE_STATUS_LABEL[status]}
      </Pill>
    );
  }
  if (status === "REJECTED" || status === "FAILED") {
    return (
      <Pill tone="rose" icon={<XCircle className="h-3.5 w-3.5" aria-hidden="true" />}>
        {INVOICE_STATUS_LABEL[status]}
      </Pill>
    );
  }
  if (status === "PROCESSING") {
    return (
      <Pill tone="indigo" icon={<Loader2 className="h-3.5 w-3.5 animate-spin" aria-hidden="true" />}>
        {INVOICE_STATUS_LABEL[status]}
      </Pill>
    );
  }
  return (
    <Pill tone="slate" icon={<Clock3 className="h-3.5 w-3.5" aria-hidden="true" />}>
      {INVOICE_STATUS_LABEL[status]}
    </Pill>
  );
}

export function RunStatusBadge({ status }: { status: RunStatus }) {
  if (status === "RUNNING") {
    return (
      <Pill tone="indigo" icon={<Loader2 className="h-3.5 w-3.5 animate-spin" aria-hidden="true" />}>
        {RUN_STATUS_LABEL[status]}
      </Pill>
    );
  }
  if (status === "COMPLETED") {
    return (
      <Pill tone="emerald" icon={<CheckCircle2 className="h-3.5 w-3.5" aria-hidden="true" />}>
        {RUN_STATUS_LABEL[status]}
      </Pill>
    );
  }
  if (status === "FAILED") {
    return (
      <Pill tone="rose" icon={<XCircle className="h-3.5 w-3.5" aria-hidden="true" />}>
        {RUN_STATUS_LABEL[status]}
      </Pill>
    );
  }
  return (
    <Pill tone="slate" icon={<Clock3 className="h-3.5 w-3.5" aria-hidden="true" />}>
      {RUN_STATUS_LABEL[status]}
    </Pill>
  );
}

export function DecisionBadge({ decision }: { decision: Decision | null | undefined }) {
  if (!decision) return <Pill tone="slate">Pending</Pill>;
  if (decision === "APPROVED") {
    return (
      <Pill tone="emerald" icon={<CheckCircle2 className="h-3.5 w-3.5" aria-hidden="true" />}>
        Approved
      </Pill>
    );
  }
  if (decision === "NEEDS_REVIEW") {
    return (
      <Pill tone="amber" icon={<ShieldAlert className="h-3.5 w-3.5" aria-hidden="true" />}>
        Needs review
      </Pill>
    );
  }
  return (
    <Pill tone="rose" icon={<XCircle className="h-3.5 w-3.5" aria-hidden="true" />}>
      Rejected
    </Pill>
  );
}

export function PolicyBadge({ policy }: { policy: FindingPolicy }) {
  const tone: PillTone =
    policy === "HARD_REJECT"
      ? "rose"
      : policy === "REVIEW_BLOCKING"
        ? "orange"
        : policy === "REVIEW_OVERRIDEABLE"
          ? "amber"
          : "sky";
  return <Pill tone={tone}>{FINDING_POLICY_LABEL[policy]}</Pill>;
}

export function StageStatusBadge({ status }: { status: StageStatus }) {
  const tone: PillTone =
    status === "completed"
      ? "emerald"
      : status === "running"
        ? "indigo"
        : status === "failed"
          ? "rose"
          : status === "interrupted"
            ? "amber"
            : "slate";
  return (
    <Pill
      tone={tone}
      icon={
        status === "running" ? (
          <Loader2 className="h-3.5 w-3.5 animate-spin" aria-hidden="true" />
        ) : undefined
      }
    >
      {STAGE_STATUS_LABEL[status]}
    </Pill>
  );
}

export function PurchaseOrderStatusBadge({ status }: { status: PurchaseOrderStatus }) {
  const tone: PillTone =
    status === "APPROVED"
      ? "emerald"
      : status === "DRAFT"
        ? "sky"
        : status === "CLOSED"
          ? "slate"
          : "rose";
  return <Pill tone={tone}>{prettyLabel(status)}</Pill>;
}

export function VendorStatusBadge({ status }: { status: VendorStatus }) {
  const tone: PillTone =
    status === "APPROVED"
      ? "emerald"
      : status === "PENDING"
        ? "amber"
        : status === "SUSPENDED"
          ? "rose"
          : "slate";
  return <Pill tone={tone}>{prettyLabel(status)}</Pill>;
}

export function BandBadge({ band }: { band: string | null | undefined }) {
  if (!band) return <Pill tone="slate">Not evaluated</Pill>;
  const normalized = band.toLowerCase();
  const tone: PillTone =
    ["ok", "within_tolerance"].includes(normalized)
      ? "emerald"
      : ["within_material_tolerance", "within_tolerance_blocking"].includes(normalized)
        ? "amber"
        : ["missing_value", "missing", "not_evaluated"].includes(normalized)
          ? "slate"
          : "rose";
  return <Pill tone={tone}>{prettyLabel(band)}</Pill>;
}
