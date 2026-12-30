import { useQueryClient } from "@tanstack/react-query";
import {
  AlertCircle,
  ArrowRight,
  Check,
  FileText,
  Loader2,
  Play,
  ShieldCheck,
  UploadCloud,
  X,
} from "lucide-react";
import { useRef, useState } from "react";
import type { ChangeEvent, DragEvent } from "react";
import { Link, useNavigate } from "react-router-dom";

import {
  Button,
  Card,
  InlineNotice,
  PageHeader,
  buttonClass,
  cx,
} from "../components/ui";
import { fileValidationError, STAGE_META } from "../lib/labels";
import { formatBytes } from "../lib/format";
import {
  errorMessage,
  processInvoice,
  uploadInvoice,
} from "../services/api";
import type { UploadResponse } from "../types/api";

const STEPS = [
  { title: "Select PDF", caption: "Choose an invoice file" },
  { title: "Upload & validate", caption: "Stored securely in the database" },
  { title: "Start processing", caption: "Launch the eight-stage pipeline" },
];

export function UploadPage() {
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const inputRef = useRef<HTMLInputElement>(null);
  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [isDragging, setIsDragging] = useState(false);
  const [clientError, setClientError] = useState<string | null>(null);
  const [uploading, setUploading] = useState(false);
  const [uploadError, setUploadError] = useState<string | null>(null);
  const [uploadResult, setUploadResult] = useState<UploadResponse | null>(null);
  const [starting, setStarting] = useState(false);
  const [startError, setStartError] = useState<string | null>(null);

  const acceptFile = (file: File | null | undefined) => {
    if (!file) return;
    const validation = fileValidationError(file);
    setUploadError(null);
    setStartError(null);
    if (validation) {
      setClientError(validation);
      setSelectedFile(null);
      return;
    }
    setClientError(null);
    setSelectedFile(file);
    setUploadResult(null);
  };

  const onInputChange = (event: ChangeEvent<HTMLInputElement>) => {
    const file = event.target.files?.[0];
    acceptFile(file);
    event.target.value = "";
  };

  const onDrop = (event: DragEvent<HTMLDivElement>) => {
    event.preventDefault();
    setIsDragging(false);
    const file = event.dataTransfer.files?.[0];
    acceptFile(file);
  };

  const onDragOver = (event: DragEvent<HTMLDivElement>) => {
    event.preventDefault();
    if (!isDragging) setIsDragging(true);
  };

  const handleUpload = async () => {
    if (!selectedFile) {
      setClientError("Choose a PDF invoice to continue.");
      return;
    }
    const validation = fileValidationError(selectedFile);
    if (validation) {
      setClientError(validation);
      return;
    }
    setUploading(true);
    setUploadError(null);
    setClientError(null);
    try {
      const response = await uploadInvoice(selectedFile);
      setUploadResult(response);
      setSelectedFile(null);
      void queryClient.invalidateQueries({ queryKey: ["dashboard"] });
      void queryClient.invalidateQueries({ queryKey: ["invoices"] });
    } catch (error) {
      setUploadError(errorMessage(error));
    } finally {
      setUploading(false);
    }
  };

  const handleStartProcessing = async () => {
    if (!uploadResult) return;
    setStarting(true);
    setStartError(null);
    try {
      const response = await processInvoice(uploadResult.invoice.id);
      void queryClient.invalidateQueries({ queryKey: ["dashboard"] });
      void queryClient.invalidateQueries({ queryKey: ["invoices"] });
      navigate(`/runs/${response.run.id}`);
    } catch (error) {
      setStartError(errorMessage(error));
    } finally {
      setStarting(false);
    }
  };

  const resetAll = () => {
    setSelectedFile(null);
    setUploadResult(null);
    setClientError(null);
    setUploadError(null);
    setStartError(null);
    if (inputRef.current) inputRef.current.value = "";
  };

  const activeStep = uploadResult ? 2 : selectedFile ? 1 : 0;

  return (
    <div className="page-enter">
      <PageHeader
        eyebrow="New submission"
        title="Upload an invoice"
        description="Submit a PDF invoice for extraction, validation, matching, and a policy-controlled decision. You can watch each stage execute live."
      />

      <div className="grid grid-cols-1 gap-6 xl:grid-cols-[minmax(0,1fr)_360px]">
        <div className="space-y-6">
          <Card className="overflow-hidden">
            <ol className="grid grid-cols-1 divide-y divide-slate-100 border-b border-slate-100 sm:grid-cols-3 sm:divide-x sm:divide-y-0">
              {STEPS.map((step, index) => {
                const complete = index < activeStep;
                const active = index === activeStep;
                return (
                  <li key={step.title} className="flex items-center gap-3 px-5 py-4">
                    <span
                      className={cx(
                        "flex h-8 w-8 shrink-0 items-center justify-center rounded-full border text-xs font-bold",
                        complete
                          ? "border-emerald-200 bg-emerald-50 text-emerald-700"
                          : active
                            ? "border-indigo-200 bg-indigo-50 text-indigo-700"
                            : "border-slate-200 bg-slate-50 text-slate-400",
                      )}
                    >
                      {complete ? <Check className="h-4 w-4" aria-hidden="true" /> : index + 1}
                    </span>
                    <div className="min-w-0">
                      <p
                        className={cx(
                          "text-sm font-semibold",
                          active || complete ? "text-slate-900" : "text-slate-400",
                        )}
                      >
                        {step.title}
                      </p>
                      <p className="truncate text-[11px] text-slate-400">{step.caption}</p>
                    </div>
                  </li>
                );
              })}
            </ol>

            <div className="p-5 sm:p-6">
              {uploadResult ? (
                <div className="space-y-5">
                  <InlineNotice
                    tone="success"
                    title="Invoice uploaded and queued"
                  >
                    <span className="font-medium">{uploadResult.invoice.original_filename}</span>{" "}
                    is stored and ready to process. Keep the run identifier below for audit
                    reference.
                  </InlineNotice>

                  <div className="grid gap-3 sm:grid-cols-3">
                    <div className="rounded-xl border border-slate-200 bg-slate-50/60 p-4">
                      <p className="text-[10px] font-bold uppercase tracking-wider text-slate-400">
                        Invoice ID
                      </p>
                      <p className="mt-1 font-mono text-lg font-bold text-slate-900">
                        #{uploadResult.invoice.id}
                      </p>
                    </div>
                    <div className="rounded-xl border border-indigo-200 bg-indigo-50/60 p-4">
                      <p className="text-[10px] font-bold uppercase tracking-wider text-indigo-500">
                        Processing run
                      </p>
                      <p className="mt-1 font-mono text-lg font-bold text-indigo-900">
                        RUN-{String(uploadResult.run.id).padStart(4, "0")}
                      </p>
                    </div>
                    <div className="rounded-xl border border-slate-200 bg-slate-50/60 p-4">
                      <p className="text-[10px] font-bold uppercase tracking-wider text-slate-400">
                        Status
                      </p>
                      <p className="mt-1 text-lg font-bold capitalize text-slate-900">
                        {uploadResult.run.status.toLowerCase()}
                      </p>
                    </div>
                  </div>

                  <div className="flex flex-wrap items-center gap-3">
                    <Button onClick={() => void handleStartProcessing()} loading={starting}>
                      {starting ? (
                        "Starting processing…"
                      ) : (
                        <>
                          <Play className="h-4 w-4" aria-hidden="true" />
                          Start processing
                        </>
                      )}
                    </Button>
                    <button type="button" onClick={resetAll} className={buttonClass("secondary")}>
                      Upload another PDF
                    </button>
                  </div>

                  {startError ? (
                    <InlineNotice tone="danger" title="Could not start processing">
                      {startError}
                    </InlineNotice>
                  ) : null}

                  <div className="rounded-xl border border-dashed border-slate-200 bg-slate-50/50 p-4 text-xs leading-relaxed text-slate-500">
                    Starting processing queues the extraction pipeline. You will be taken to the
                    live run view, which updates over SSE as each stage completes.
                  </div>
                </div>
              ) : (
                <div className="space-y-5">
                  <div
                    onDrop={onDrop}
                    onDragOver={onDragOver}
                    onDragLeave={() => setIsDragging(false)}
                    className={cx(
                      "flex flex-col items-center justify-center rounded-2xl border-2 border-dashed px-6 py-10 text-center transition sm:py-12",
                      isDragging
                        ? "border-indigo-400 bg-indigo-50/70"
                        : "border-slate-300 bg-slate-50/50 hover:border-indigo-300 hover:bg-indigo-50/30",
                    )}
                  >
                    <span
                      className={cx(
                        "flex h-14 w-14 items-center justify-center rounded-2xl shadow-sm ring-1 ring-black/5 transition",
                        isDragging ? "bg-indigo-600 text-white" : "bg-white text-indigo-600",
                      )}
                    >
                      <UploadCloud className="h-6 w-6" aria-hidden="true" />
                    </span>
                    <h2 className="mt-4 text-lg font-semibold text-slate-900">
                      {isDragging ? "Drop the PDF to select it" : "Drag and drop your invoice PDF"}
                    </h2>
                    <p className="mt-1.5 max-w-md text-sm text-slate-500">
                      Or choose a file from your computer. PDF only, up to 10 MB and 10 pages.
                    </p>
                    <button
                      type="button"
                      onClick={() => inputRef.current?.click()}
                      className={buttonClass("secondary", "mt-4")}
                    >
                      <FileText className="h-4 w-4" aria-hidden="true" />
                      Browse files
                    </button>
                    <input
                      ref={inputRef}
                      id="invoice-file"
                      data-testid="file-input"
                      type="file"
                      accept="application/pdf,.pdf"
                      className="sr-only"
                      onChange={onInputChange}
                    />
                    <p className="mt-3 text-[11px] text-slate-400">
                      Your original document is stored privately and never shared.
                    </p>
                  </div>

                  {selectedFile ? (
                    <div className="flex flex-wrap items-center gap-4 rounded-xl border border-indigo-200 bg-indigo-50/40 p-4">
                      <span className="flex h-11 w-11 shrink-0 items-center justify-center rounded-xl bg-white text-rose-600 shadow-sm ring-1 ring-slate-200">
                        <FileText className="h-5 w-5" aria-hidden="true" />
                      </span>
                      <div className="min-w-0 flex-1">
                        <p className="truncate text-sm font-semibold text-slate-900">
                          {selectedFile.name}
                        </p>
                        <p className="mt-0.5 text-xs text-slate-500">
                          {formatBytes(selectedFile.size)} · PDF document
                        </p>
                      </div>
                      <button
                        type="button"
                        onClick={resetAll}
                        disabled={uploading}
                        className="inline-flex items-center gap-1 rounded-lg px-2.5 py-1.5 text-xs font-semibold text-slate-500 hover:bg-white hover:text-slate-800 disabled:opacity-50"
                      >
                        <X className="h-3.5 w-3.5" aria-hidden="true" />
                        Remove
                      </button>
                    </div>
                  ) : null}

                  {clientError ? (
                    <InlineNotice tone="danger">
                      <span className="flex items-start gap-2">
                        <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
                        {clientError}
                      </span>
                    </InlineNotice>
                  ) : null}
                  {uploadError ? (
                    <InlineNotice tone="danger" title="Upload failed">
                      {uploadError}
                    </InlineNotice>
                  ) : null}

                  <div className="flex flex-wrap items-center justify-between gap-3">
                    <p className="text-xs text-slate-500">
                      {selectedFile
                        ? "The file is ready to upload and queue."
                        : "No file selected yet."}
                    </p>
                    <Button
                      onClick={() => void handleUpload()}
                      disabled={!selectedFile}
                      loading={uploading}
                    >
                      {uploading ? (
                        "Uploading…"
                      ) : (
                        <>
                          Upload PDF
                          <ArrowRight className="h-4 w-4" aria-hidden="true" />
                        </>
                      )}
                    </Button>
                  </div>

                  {uploading ? (
                    <p className="flex items-center gap-2 text-xs text-slate-500">
                      <Loader2 className="h-3.5 w-3.5 animate-spin" aria-hidden="true" />
                      Validating and storing your document securely…
                    </p>
                  ) : null}
                </div>
              )}
            </div>
          </Card>

          <div className="flex flex-wrap items-center gap-x-5 gap-y-2 px-1 text-xs text-slate-500">
            <span className="inline-flex items-center gap-1.5">
              <ShieldCheck className="h-3.5 w-3.5 text-emerald-500" aria-hidden="true" />
              Validated server-side
            </span>
            <span>PDF signature checked</span>
            <span>Private original retained</span>
            <span>Full audit trail</span>
          </div>
        </div>

        <aside className="space-y-6">
          <Card className="overflow-hidden">
            <div className="border-b border-slate-100 px-5 py-4">
              <h2 className="text-base font-semibold text-slate-950">What happens next</h2>
              <p className="mt-0.5 text-sm text-slate-500">
                Processing is deterministic and fully traceable.
              </p>
            </div>
            <ol className="p-4">
              {STAGE_META.map((stage, index) => (
                <li key={stage.key} className="flex gap-3 pb-4 last:pb-0">
                  <div className="flex flex-col items-center">
                    <span className="flex h-6 w-6 shrink-0 items-center justify-center rounded-full bg-indigo-50 text-[10px] font-bold text-indigo-700">
                      {index + 1}
                    </span>
                    {index < STAGE_META.length - 1 ? (
                      <span className="mt-1 h-full w-px bg-slate-200" aria-hidden="true" />
                    ) : null}
                  </div>
                  <div className="min-w-0 pb-0.5">
                    <p className="text-sm font-semibold text-slate-800">{stage.label}</p>
                    <p className="mt-0.5 text-xs leading-relaxed text-slate-500">
                      {stage.description}
                    </p>
                  </div>
                </li>
              ))}
            </ol>
          </Card>

          <Card className="p-5">
            <h2 className="text-sm font-semibold text-slate-900">Before you upload</h2>
            <ul className="mt-3 space-y-2.5 text-xs leading-relaxed text-slate-500">
              <li className="flex gap-2">
                <span className="mt-1.5 h-1.5 w-1.5 shrink-0 rounded-full bg-indigo-400" />
                Use a clean, text-based PDF for the most accurate extraction.
              </li>
              <li className="flex gap-2">
                <span className="mt-1.5 h-1.5 w-1.5 shrink-0 rounded-full bg-indigo-400" />
                Scanned invoices are supported with OCR and LLM fallback.
              </li>
              <li className="flex gap-2">
                <span className="mt-1.5 h-1.5 w-1.5 shrink-0 rounded-full bg-indigo-400" />
                Duplicate files are detected and rejected automatically.
              </li>
              <li className="flex gap-2">
                <span className="mt-1.5 h-1.5 w-1.5 shrink-0 rounded-full bg-indigo-400" />
                Need to test? Use the sample invoices in the repository&apos;s{" "}
                <code className="rounded bg-slate-100 px-1 py-0.5 font-mono text-[10px]">
                  sample_data/invoices
                </code>{" "}
                folder.
              </li>
            </ul>
            <Link
              to="/purchase-orders"
              className="mt-4 inline-flex items-center gap-1 text-xs font-semibold text-indigo-600 hover:text-indigo-700"
            >
              Review PO balances first
              <ArrowRight className="h-3.5 w-3.5" aria-hidden="true" />
            </Link>
          </Card>
        </aside>
      </div>
    </div>
  );
}
