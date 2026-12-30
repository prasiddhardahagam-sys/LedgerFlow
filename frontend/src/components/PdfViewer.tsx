import { ExternalLink, FileText } from "lucide-react";

import { documentUrl } from "../services/api";
import { Card } from "./ui";

export function PdfViewer({
  invoiceId,
  filename,
  className,
  heightClass = "h-[560px]",
}: {
  invoiceId: number;
  filename: string;
  className?: string;
  heightClass?: string;
}) {
  const url = documentUrl(invoiceId);
  return (
    <Card className={className ? `overflow-hidden ${className}` : "overflow-hidden"}>
      <div className="flex items-center justify-between gap-3 border-b border-slate-100 px-4 py-3">
        <div className="flex min-w-0 items-center gap-2.5">
          <span className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-rose-50 text-rose-600">
            <FileText className="h-4 w-4" aria-hidden="true" />
          </span>
          <div className="min-w-0">
            <p className="text-[11px] font-bold uppercase tracking-wide text-slate-400">
              Original document
            </p>
            <p className="truncate text-xs font-semibold text-slate-700">{filename}</p>
          </div>
        </div>
        <a
          href={url}
          target="_blank"
          rel="noreferrer"
          className="inline-flex shrink-0 items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-xs font-semibold text-slate-600 transition hover:border-slate-300 hover:text-slate-900"
        >
          Open PDF
          <ExternalLink className="h-3.5 w-3.5" aria-hidden="true" />
        </a>
      </div>
      <iframe
        src={url}
        title={`Original PDF: ${filename}`}
        className={`${heightClass} w-full border-0 bg-slate-100`}
      />
    </Card>
  );
}
