import { useQueryClient } from "@tanstack/react-query";
import { AlertTriangle, Loader2, Trash2, X } from "lucide-react";
import { useEffect, useState } from "react";
import type { FormEvent } from "react";
import { useNavigate } from "react-router-dom";

import { errorMessage, resetDemoData } from "../services/api";
import { Button } from "./ui";

export function ResetDemoModal({
  open,
  onClose,
}: {
  open: boolean;
  onClose: () => void;
}) {
  const queryClient = useQueryClient();
  const navigate = useNavigate();
  const [password, setPassword] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!open) return;
    setPassword("");
    setError(null);
  }, [open]);

  useEffect(() => {
    if (!open) return;
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape" && !submitting) onClose();
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [open, submitting, onClose]);

  if (!open) return null;

  const handleSubmit = async (event: FormEvent) => {
    event.preventDefault();
    if (!password.trim()) {
      setError("Enter the demo reset password.");
      return;
    }
    setSubmitting(true);
    setError(null);
    try {
      await resetDemoData(password);
      await queryClient.resetQueries();
      onClose();
      navigate("/", { replace: true });
    } catch (caught) {
      setError(errorMessage(caught));
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 p-4 backdrop-blur-sm"
      role="presentation"
      onMouseDown={(event) => {
        if (event.target === event.currentTarget && !submitting) onClose();
      }}
    >
      <div
        role="dialog"
        aria-modal="true"
        aria-labelledby="reset-demo-title"
        className="w-full max-w-md rounded-2xl border border-slate-200/80 bg-white p-6 shadow-2xl"
      >
        <div className="flex items-start justify-between gap-4">
          <span className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-rose-500/15 text-rose-300">
            <AlertTriangle className="h-5 w-5" aria-hidden="true" />
          </span>
          <button
            type="button"
            onClick={onClose}
            disabled={submitting}
            aria-label="Close reset dialog"
            className="rounded-lg p-1.5 text-slate-400 transition hover:bg-slate-100 hover:text-slate-800 disabled:opacity-50"
          >
            <X className="h-4 w-4" aria-hidden="true" />
          </button>
        </div>

        <h2 id="reset-demo-title" className="mt-4 text-lg font-semibold tracking-[-0.02em] text-slate-950">
          Clear all demo data?
        </h2>
        <p className="mt-2 text-sm leading-relaxed text-slate-600">
          This permanently deletes all uploaded invoices and PDFs, processing runs, findings, audit
          history, review decisions, and PO consumption records.
        </p>
        <p className="mt-2 text-sm leading-relaxed text-slate-600">
          Seeded vendors and purchase orders are kept, and every PO balance is reset to its original
          amount.
        </p>

        <form onSubmit={(event) => void handleSubmit(event)} className="mt-5">
          <label htmlFor="demo-reset-password" className="mb-1.5 block font-mono text-[11px] font-medium text-slate-600">
            Demo reset password
          </label>
          <input
            id="demo-reset-password"
            type="password"
            autoFocus
            autoComplete="off"
            value={password}
            onChange={(event) => setPassword(event.target.value)}
            disabled={submitting}
            placeholder="Enter reset password"
            className="w-full rounded-xl border border-slate-200 bg-white px-3.5 py-2.5 text-sm text-slate-900 shadow-sm transition placeholder:text-slate-400 focus:border-indigo-400 focus:outline-none focus:ring-2 focus:ring-indigo-100 disabled:opacity-60"
          />

          {error ? (
            <p role="alert" className="mt-3 rounded-xl border border-rose-500/30 bg-rose-500/10 px-3 py-2 text-xs text-rose-200">
              {error}
            </p>
          ) : null}

          <div className="mt-5 flex items-center justify-end gap-2">
            <Button type="button" variant="secondary" onClick={onClose} disabled={submitting}>
              Cancel
            </Button>
            <Button
              type="submit"
              variant="danger"
              disabled={!password.trim() || submitting}
              className="min-w-[10.5rem]"
            >
              {submitting ? (
                <>
                  <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />
                  Clearing data...
                </>
              ) : (
                <>
                  <Trash2 className="h-4 w-4" aria-hidden="true" />
                  Clear demo data
                </>
              )}
            </Button>
          </div>
        </form>
      </div>
    </div>
  );
}
