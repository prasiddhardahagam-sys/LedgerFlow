import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import {
  processInvoice,
  uploadInvoice,
} from "../services/api";
import {
  makeInvoiceSummary,
  makeRunDetail,
  makeRunSummary,
} from "../test/fixtures";
import { UploadPage } from "./UploadPage";

vi.mock("../services/api", async (importOriginal) => {
  const actual = await importOriginal<typeof import("../services/api")>();
  return {
    ...actual,
    uploadInvoice: vi.fn(),
    processInvoice: vi.fn(),
  };
});

const mockedUpload = vi.mocked(uploadInvoice);
const mockedProcess = vi.mocked(processInvoice);

function renderUploadPage() {
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  return render(
    <QueryClientProvider client={queryClient}>
      <MemoryRouter initialEntries={["/upload"]}>
        <Routes>
          <Route path="/upload" element={<UploadPage />} />
          <Route path="/runs/:runId" element={<div>Live processing route</div>} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

describe("UploadPage", () => {
  beforeEach(() => {
    mockedUpload.mockReset();
    mockedProcess.mockReset();
  });

  it("blocks non-PDF files before any API request", async () => {
    renderUploadPage();

    const input = screen.getByTestId("file-input");
    const file = new File(["hello"], "notes.txt", { type: "text/plain" });
    fireEvent.change(input, { target: { files: [file] } });

    expect(await screen.findByText("Only PDF files are accepted.")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Upload PDF/i })).toBeDisabled();
    expect(mockedUpload).not.toHaveBeenCalled();
  });

  it("uploads a PDF, shows the queued run, and starts processing", async () => {
    const user = userEvent.setup();
    mockedUpload.mockResolvedValue({
      message: "Invoice uploaded.",
      invoice: makeInvoiceSummary({ status: "UPLOADED", latest_run: null }),
      run: makeRunSummary({
        status: "QUEUED",
        decision: null,
        decision_reason: null,
        next_action: null,
        started_at: null,
        completed_at: null,
      }),
    });
    mockedProcess.mockResolvedValue({
      invoice_id: 1,
      synchronous: false,
      run: makeRunDetail({
        status: "QUEUED",
        decision: null,
        decision_reason: null,
        next_action: null,
      }),
    });

    renderUploadPage();
    const input = screen.getByTestId("file-input");
    await user.upload(
      input,
      new File(["%PDF-1.4 invoice content"], "INV-2048.pdf", {
        type: "application/pdf",
      }),
    );

    expect(screen.getByText("INV-2048.pdf")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: /Upload PDF/i }));

    expect(await screen.findByText("Invoice uploaded and queued")).toBeInTheDocument();
    expect(screen.getByText("RUN-0007")).toBeInTheDocument();
    expect(mockedUpload).toHaveBeenCalledTimes(1);

    await user.click(screen.getByRole("button", { name: /Start processing/i }));

    await waitFor(() => expect(mockedProcess).toHaveBeenCalledWith(1));
    expect(await screen.findByText("Live processing route")).toBeInTheDocument();
  });

  it("shows a server upload error without clearing the selected file", async () => {
    const user = userEvent.setup();
    mockedUpload.mockRejectedValue(new Error("Upload service unavailable."));

    renderUploadPage();
    await user.upload(
      screen.getByTestId("file-input"),
      new File(["%PDF-1.4 content"], "invoice.pdf", { type: "application/pdf" }),
    );
    await user.click(screen.getByRole("button", { name: /Upload PDF/i }));

    expect(await screen.findByText("Upload failed")).toBeInTheDocument();
    expect(screen.getByText("Upload service unavailable.")).toBeInTheDocument();
    expect(screen.getByText("invoice.pdf")).toBeInTheDocument();
  });
});
