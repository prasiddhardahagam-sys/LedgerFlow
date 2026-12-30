import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { ApiError, getInvoice, submitReview } from "../services/api";
import {
  makeInvoiceDetail,
  makeInvoiceSummary,
  makeReviewDecision,
} from "../test/fixtures";
import { ReviewDetailPage } from "./ReviewDetailPage";

vi.mock("../services/api", async (importOriginal) => {
  const actual = await importOriginal<typeof import("../services/api")>();
  return {
    ...actual,
    getInvoice: vi.fn(),
    submitReview: vi.fn(),
  };
});

const mockedGetInvoice = vi.mocked(getInvoice);
const mockedSubmitReview = vi.mocked(submitReview);

function renderReviewPage() {
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  return render(
    <QueryClientProvider client={queryClient}>
      <MemoryRouter initialEntries={["/review/1"]}>
        <Routes>
          <Route path="/review/:invoiceId" element={<ReviewDetailPage />} />
          <Route path="/invoices/:invoiceId" element={<div>Invoice detail route</div>} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

describe("ReviewDetailPage", () => {
  beforeEach(() => {
    mockedGetInvoice.mockReset();
    mockedSubmitReview.mockReset();
  });

  it("submits changed fields and navigates back to the invoice", async () => {
    const user = userEvent.setup();
    mockedGetInvoice.mockResolvedValue(makeInvoiceDetail());
    mockedSubmitReview.mockResolvedValue({
      review: makeReviewDecision({
        decision: "APPROVED",
        reviewer_name: "Priya Sharma",
        reason: "Verified against source document and PO.",
      }),
      invoice: makeInvoiceSummary({ status: "APPROVED" }),
    });

    renderReviewPage();
    const vendorInput = await screen.findByLabelText("Vendor name");
    expect(vendorInput).toHaveValue("Acme Supplies Pvt Ltd");
    expect(
      screen.getByText("Vendor name is a close but non-exact match to the master record."),
    ).toBeInTheDocument();

    await user.clear(vendorInput);
    await user.type(vendorInput, "Acme Supplies Private Limited");
    await user.type(screen.getByLabelText("Reviewer name"), "Priya Sharma");
    await user.type(
      screen.getByLabelText("Decision reason"),
      "Verified against source document and PO.",
    );
    await user.click(screen.getByRole("button", { name: "Approve invoice" }));

    await waitFor(() => expect(mockedSubmitReview).toHaveBeenCalledTimes(1));
    expect(mockedSubmitReview).toHaveBeenCalledWith(1, {
      reviewer_name: "Priya Sharma",
      decision: "APPROVED",
      reason: "Verified against source document and PO.",
      corrections: { vendor_name: "Acme Supplies Private Limited" },
    });
    expect(await screen.findByText("Invoice detail route")).toBeInTheDocument();
    expect(window.localStorage.getItem("ledgerflow.reviewer")).toBe("Priya Sharma");
  });

  it("requires reviewer name and reason before calling the API", async () => {
    const user = userEvent.setup();
    mockedGetInvoice.mockResolvedValue(makeInvoiceDetail());

    renderReviewPage();
    await screen.findByLabelText("Vendor name");

    await user.click(screen.getByRole("button", { name: "Approve invoice" }));
    expect(
      await screen.findByText("Enter your name before recording a decision."),
    ).toBeInTheDocument();

    await user.type(screen.getByLabelText("Reviewer name"), "Priya Sharma");
    await user.click(screen.getByRole("button", { name: "Approve invoice" }));
    expect(
      await screen.findByText(
        "Provide a reason for your decision. It is stored in the audit log.",
      ),
    ).toBeInTheDocument();
    expect(mockedSubmitReview).not.toHaveBeenCalled();
  });

  it("shows server blocking details when an approval is rejected", async () => {
    const user = userEvent.setup();
    mockedGetInvoice.mockResolvedValue(makeInvoiceDetail());
    mockedSubmitReview.mockRejectedValue(
      new ApiError("Approval is blocked by remaining findings.", {
        code: "APPROVAL_BLOCKED",
        status: 409,
        details: {
          review_blocking_findings: [
            { message: "Invoice total does not equal subtotal plus tax." },
          ],
        },
      }),
    );

    renderReviewPage();
    await screen.findByLabelText("Vendor name");
    await user.type(screen.getByLabelText("Reviewer name"), "Priya Sharma");
    await user.type(screen.getByLabelText("Decision reason"), "Attempting approval.");
    await user.click(screen.getByRole("button", { name: "Approve invoice" }));

    expect(
      await screen.findByText("Approval is blocked by remaining findings"),
    ).toBeInTheDocument();
    expect(
      screen.getByText("Invoice total does not equal subtotal plus tax."),
    ).toBeInTheDocument();
  });
});
