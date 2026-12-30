import { useQuery } from "@tanstack/react-query";
import {
  FileText,
  LayoutDashboard,
  Plus,
  ReceiptText,
  ShieldAlert,
  ShieldCheck,
  Sparkles,
  UploadCloud,
} from "lucide-react";
import { Link, NavLink, Outlet } from "react-router-dom";

import { getDashboard } from "../services/api";
import { cx } from "./ui";

const NAV_ITEMS = [
  { to: "/", label: "Dashboard", icon: LayoutDashboard, end: true },
  { to: "/upload", label: "Upload invoice", icon: UploadCloud, end: false },
  { to: "/review", label: "Review queue", icon: ShieldAlert, end: false, badge: "review" as const },
  { to: "/invoices", label: "Invoices", icon: FileText, end: false },
  { to: "/purchase-orders", label: "Purchase orders", icon: ReceiptText, end: false },
];

function Brand() {
  return (
    <Link to="/" className="flex items-center gap-3">
      <span className="relative flex h-10 w-10 items-center justify-center rounded-xl bg-gradient-to-br from-indigo-500 to-sky-400 text-white shadow-lg shadow-indigo-950/40">
        <span className="text-lg font-black tracking-tight">L</span>
        <span className="absolute -right-0.5 -top-0.5 h-2.5 w-2.5 rounded-full border-2 border-slate-950 bg-emerald-400" />
      </span>
      <span>
        <span className="block text-base font-bold tracking-tight text-white">LedgerFlow</span>
        <span className="block text-[10px] font-semibold uppercase tracking-[0.18em] text-slate-500">
          Accounts payable
        </span>
      </span>
    </Link>
  );
}

export function Layout() {
  const dashboard = useQuery({
    queryKey: ["dashboard"],
    queryFn: getDashboard,
    staleTime: 15_000,
    retry: false,
  });
  const reviewCount = dashboard.data?.review_queue_count ?? 0;

  return (
    <div className="min-h-screen bg-[#060a13] lg:pl-72">
      <a
        href="#main-content"
        className="sr-only focus:not-sr-only focus:fixed focus:left-4 focus:top-4 focus:z-50 focus:rounded-xl focus:bg-slate-900 focus:px-4 focus:py-2 focus:text-sm focus:font-semibold focus:text-indigo-300 focus:shadow-lg"
      >
        Skip to content
      </a>

      <aside className="fixed inset-y-0 left-0 z-40 hidden w-72 flex-col overflow-y-auto bg-slate-950 text-slate-300 lg:flex">
        <div className="border-b border-white/5 px-6 py-6">
          <Brand />
        </div>

        <nav className="flex-1 px-4 py-5" aria-label="Primary navigation">
          <p className="px-3 pb-2 text-[10px] font-bold uppercase tracking-[0.18em] text-[#64748b]">
            Workspace
          </p>
          <ul className="space-y-1">
            {NAV_ITEMS.map((item) => {
              const Icon = item.icon;
              return (
                <li key={item.to}>
                  <NavLink
                    to={item.to}
                    end={item.end}
                    className={({ isActive }) =>
                      cx(
                        "group flex items-center gap-3 rounded-xl px-3 py-2.5 text-sm font-medium transition",
                        isActive
                          ? "bg-white/10 text-white shadow-sm ring-1 ring-white/10"
                          : "text-slate-400 hover:bg-white/5 hover:text-slate-100",
                      )
                    }
                  >
                    {({ isActive }) => (
                      <>
                        <Icon
                          className={cx(
                            "h-5 w-5 shrink-0 transition",
                            isActive ? "text-indigo-300" : "text-slate-500 group-hover:text-slate-300",
                          )}
                          aria-hidden="true"
                        />
                        <span className="flex-1">{item.label}</span>
                        {item.badge === "review" && reviewCount > 0 ? (
                          <span className="rounded-full bg-amber-400/90 px-2 py-0.5 text-[10px] font-bold text-[#0f172a]">
                            {reviewCount}
                          </span>
                        ) : null}
                      </>
                    )}
                  </NavLink>
                </li>
              );
            })}
          </ul>

          <div className="mt-6 px-3">
            <Link
              to="/upload"
              className="flex items-center justify-center gap-2 rounded-xl bg-indigo-600 px-4 py-2.5 text-sm font-semibold text-white shadow-lg shadow-indigo-950/40 transition hover:bg-indigo-500"
            >
              <Plus className="h-4 w-4" aria-hidden="true" />
              New invoice
            </Link>
          </div>
        </nav>

        <div className="px-4 pb-5">
          <div className="rounded-2xl border border-white/10 bg-white/[0.04] p-4">
            <div className="flex items-center gap-2 text-indigo-300">
              <Sparkles className="h-4 w-4" aria-hidden="true" />
              <span className="text-[11px] font-bold uppercase tracking-wider">Policy controlled</span>
            </div>
            <p className="mt-2 text-xs leading-relaxed text-slate-400">
              Automated checks decide what can be paid. Every human override is captured in the audit trail.
            </p>
            <div className="mt-3 flex items-center gap-2 border-t border-white/5 pt-3 text-[11px] text-slate-500">
              <ShieldCheck className="h-3.5 w-3.5 text-emerald-400" aria-hidden="true" />
              Auditable by design
            </div>
          </div>
          <p className="mt-4 px-1 text-[10px] text-[#475569]">LedgerFlow · Invoice operations</p>
        </div>
      </aside>

      <header className="sticky top-0 z-30 border-b border-white/10 bg-slate-950/95 backdrop-blur lg:hidden">
        <div className="flex items-center justify-between gap-3 px-4 py-3">
          <Link to="/" className="flex items-center gap-2.5">
            <span className="flex h-8 w-8 items-center justify-center rounded-lg bg-gradient-to-br from-indigo-500 to-sky-400 text-sm font-black text-white">
              L
            </span>
            <span className="text-base font-bold tracking-tight text-slate-950">LedgerFlow</span>
          </Link>
          <Link
            to="/upload"
            className="inline-flex items-center gap-1.5 rounded-lg bg-indigo-600 px-3 py-2 text-xs font-semibold text-white shadow-sm hover:bg-indigo-500"
          >
            <Plus className="h-3.5 w-3.5" aria-hidden="true" />
            Upload
          </Link>
        </div>
        <nav className="overflow-x-auto px-2 pb-2" aria-label="Mobile navigation">
          <div className="flex min-w-max gap-1">
            {NAV_ITEMS.map((item) => {
              const Icon = item.icon;
              return (
                <NavLink
                  key={item.to}
                  to={item.to}
                  end={item.end}
                  className={({ isActive }) =>
                    cx(
                      "flex items-center gap-1.5 rounded-lg px-3 py-2 text-xs font-semibold transition",
                      isActive
                        ? "bg-indigo-50 text-indigo-700"
                        : "text-slate-500 hover:bg-slate-100 hover:text-slate-800",
                    )
                  }
                >
                  <Icon className="h-3.5 w-3.5" aria-hidden="true" />
                  {item.label}
                  {item.badge === "review" && reviewCount > 0 ? (
                    <span className="rounded-full bg-amber-100 px-1.5 py-0.5 text-[10px] font-bold text-amber-800">
                      {reviewCount}
                    </span>
                  ) : null}
                </NavLink>
              );
            })}
          </div>
        </nav>
      </header>

      <main id="main-content" className="app-canvas min-h-screen">
        <div className="mx-auto w-full max-w-[1480px] px-4 py-6 sm:px-6 lg:px-10 lg:py-8">
          <Outlet />
        </div>
      </main>
    </div>
  );
}
