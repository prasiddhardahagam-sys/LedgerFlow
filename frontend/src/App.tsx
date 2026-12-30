import { Route, Routes } from "react-router-dom";
import { Link } from "react-router-dom";
import { ArrowLeft } from "lucide-react";

import { Layout } from "./components/Layout";
import { DashboardPage } from "./pages/DashboardPage";
import { InvoiceDetailPage } from "./pages/InvoiceDetailPage";
import { InvoicesPage } from "./pages/InvoicesPage";
import { LiveProcessingPage } from "./pages/LiveProcessingPage";
import { PurchaseOrdersPage } from "./pages/PurchaseOrdersPage";
import { ReviewDetailPage } from "./pages/ReviewDetailPage";
import { ReviewQueuePage } from "./pages/ReviewQueuePage";
import { UploadPage } from "./pages/UploadPage";
import { buttonClass } from "./components/ui";

function NotFoundPage() {
  return (
    <div className="flex min-h-[60vh] flex-col items-center justify-center text-center">
      <p className="font-mono text-xs font-bold uppercase tracking-[0.2em] text-indigo-600">404</p>
      <h1 className="mt-2 text-2xl font-bold text-slate-950">This page doesn&apos;t exist</h1>
      <p className="mt-2 max-w-md text-sm text-slate-500">
        The page you were looking for may have moved, or the link is no longer valid.
      </p>
      <Link to="/" className={buttonClass("primary", "mt-5")}>
        <ArrowLeft className="h-4 w-4" aria-hidden="true" />
        Back to dashboard
      </Link>
    </div>
  );
}

export default function App() {
  return (
    <Routes>
      <Route element={<Layout />}>
        <Route index element={<DashboardPage />} />
        <Route path="upload" element={<UploadPage />} />
        <Route path="runs/:runId" element={<LiveProcessingPage />} />
        <Route path="invoices" element={<InvoicesPage />} />
        <Route path="invoices/:invoiceId" element={<InvoiceDetailPage />} />
        <Route path="review" element={<ReviewQueuePage />} />
        <Route path="review/:invoiceId" element={<ReviewDetailPage />} />
        <Route path="purchase-orders" element={<PurchaseOrdersPage />} />
        <Route path="*" element={<NotFoundPage />} />
      </Route>
    </Routes>
  );
}
